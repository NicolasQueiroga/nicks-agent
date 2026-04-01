"""Tests for skill service — catalog, prompt loading, caching, formatting."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.db.models.skill import Skill


def _make_skill(**overrides: object) -> Skill:
    """Create a Skill model instance with sensible defaults."""
    defaults = {
        "id": "skill-1",
        "name": "resumo",
        "display_name": "Resumo de Conversa",
        "description": "Resumir conversas e salvar pontos-chave.",
        "prompt": "# Resumo\n\nInstruções de resumo...",
        "category": "memory",
        "tools_required": ["recall_memory_search"],
        "is_active": True,
        "is_system": True,
    }
    defaults.update(overrides)
    skill = MagicMock(spec=Skill)
    for k, v in defaults.items():
        setattr(skill, k, v)
    return skill


# ---------------------------------------------------------------------------
# Catalog
# ---------------------------------------------------------------------------


class TestGetSkillCatalog:
    """Tests for get_skill_catalog."""

    @pytest.mark.asyncio
    async def test_returns_catalog_from_db(self, mock_redis, mock_db, monkeypatch):
        """Catalog is loaded from DB when cache is empty."""
        from app.services.tools import skills

        monkeypatch.setattr(skills, "get_redis", AsyncMock(return_value=mock_redis))
        mock_redis.get = AsyncMock(return_value=None)  # cache miss

        skill = _make_skill()
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [skill]
        mock_db.execute = AsyncMock(return_value=mock_result)

        catalog = await skills.get_skill_catalog(mock_db)
        assert len(catalog) == 1
        assert catalog[0]["name"] == "resumo"
        assert catalog[0]["description"] == "Resumir conversas e salvar pontos-chave."
        assert catalog[0]["category"] == "memory"

    @pytest.mark.asyncio
    async def test_returns_catalog_from_cache(self, mock_redis, mock_db, monkeypatch):
        """Catalog is returned from Redis cache when available."""
        from app.core.json import json_dumps
        from app.services.tools import skills

        cached = [{"name": "cached", "display_name": "C", "description": "d", "category": None}]
        mock_redis.get = AsyncMock(return_value=json_dumps(cached))
        monkeypatch.setattr(skills, "get_redis", AsyncMock(return_value=mock_redis))

        catalog = await skills.get_skill_catalog(mock_db)
        assert len(catalog) == 1
        assert catalog[0]["name"] == "cached"
        mock_db.execute.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_empty_db_returns_empty(self, mock_redis, mock_db, monkeypatch):
        """When no skills exist, returns empty list."""
        from app.services.tools import skills

        monkeypatch.setattr(skills, "get_redis", AsyncMock(return_value=mock_redis))
        mock_redis.get = AsyncMock(return_value=None)

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []
        mock_db.execute = AsyncMock(return_value=mock_result)

        catalog = await skills.get_skill_catalog(mock_db)
        assert catalog == []


# ---------------------------------------------------------------------------
# Prompt loading
# ---------------------------------------------------------------------------


class TestGetSkillPrompt:
    """Tests for get_skill_prompt."""

    @pytest.mark.asyncio
    async def test_returns_prompt_from_db(self, mock_redis, mock_db, monkeypatch):
        """Prompt is loaded from DB when cache is empty."""
        from app.services.tools import skills

        monkeypatch.setattr(skills, "get_redis", AsyncMock(return_value=mock_redis))
        mock_redis.get = AsyncMock(return_value=None)

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = "# Resumo\n\nFull instructions."
        mock_db.execute = AsyncMock(return_value=mock_result)

        prompt = await skills.get_skill_prompt("resumo", mock_db)
        assert prompt == "# Resumo\n\nFull instructions."

    @pytest.mark.asyncio
    async def test_returns_none_for_missing(self, mock_redis, mock_db, monkeypatch):
        """Returns None when skill doesn't exist."""
        from app.services.tools import skills

        monkeypatch.setattr(skills, "get_redis", AsyncMock(return_value=mock_redis))
        mock_redis.get = AsyncMock(return_value=None)

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_db.execute = AsyncMock(return_value=mock_result)

        prompt = await skills.get_skill_prompt("nonexistent", mock_db)
        assert prompt is None

    @pytest.mark.asyncio
    async def test_returns_prompt_from_cache(self, mock_redis, mock_db, monkeypatch):
        """Prompt is returned from Redis cache when available."""
        from app.services.tools import skills

        mock_redis.get = AsyncMock(return_value="# Cached prompt")
        monkeypatch.setattr(skills, "get_redis", AsyncMock(return_value=mock_redis))

        prompt = await skills.get_skill_prompt("resumo", mock_db)
        assert prompt == "# Cached prompt"
        mock_db.execute.assert_not_awaited()


# ---------------------------------------------------------------------------
# Catalog formatting
# ---------------------------------------------------------------------------


class TestFormatSkillCatalog:
    """Tests for format_skill_catalog."""

    def test_empty_skills_returns_empty(self):
        """Empty skill list returns empty string."""
        from app.services.tools.skills import format_skill_catalog

        assert format_skill_catalog([]) == ""

    def test_full_format_with_descriptions(self, monkeypatch):
        """Skills are formatted as XML with name + description."""
        from app.services.tools.skills import format_skill_catalog

        monkeypatch.setattr(
            "app.services.tools.skills.get_settings",
            lambda: MagicMock(skill_catalog_max_chars=50000),
        )

        skills_data = [
            {
                "name": "resumo",
                "display_name": "R",
                "description": "Resumir conversas.",
                "category": "memory",
            },
        ]
        result = format_skill_catalog(skills_data)

        assert "<available_skills>" in result
        assert "<name>resumo</name>" in result
        assert "<description>Resumir conversas.</description>" in result
        assert "read_skill(name)" in result

    def test_over_budget_falls_back_to_compact(self, monkeypatch):
        """When over budget, descriptions are dropped (names only)."""
        from app.services.tools.skills import format_skill_catalog

        monkeypatch.setattr(
            "app.services.tools.skills.get_settings",
            lambda: MagicMock(skill_catalog_max_chars=50),  # very small
        )

        skills_data = [
            {"name": "resumo", "display_name": "R", "description": "A" * 200, "category": "memory"},
        ]
        result = format_skill_catalog(skills_data)

        assert "<name>resumo</name>" in result
        assert "<description>" not in result


# ---------------------------------------------------------------------------
# Executor: read_skill
# ---------------------------------------------------------------------------


class TestExecReadSkill:
    """Tests for _exec_read_skill handler in executor."""

    @pytest.mark.asyncio
    async def test_returns_prompt(self, mock_db, monkeypatch):
        """read_skill returns the full prompt when skill exists."""
        from app.services.tools import registry as registry_mod
        from app.services.tools import skills as skills_mod
        from app.services.tools.executor import _exec_read_skill

        monkeypatch.setattr(
            skills_mod,
            "get_skill_prompt",
            AsyncMock(return_value="# Resumo\nInstruções."),
        )
        monkeypatch.setattr(
            skills_mod,
            "get_skill_tools_required",
            AsyncMock(return_value=[]),
        )
        monkeypatch.setattr(
            registry_mod,
            "get_tool_type_map",
            AsyncMock(return_value={}),
        )

        result = await _exec_read_skill({"name": "resumo"}, mock_db)
        assert result["status"] == "ok"
        assert "prompt" in result
        assert "Instruções" in result["prompt"]

    @pytest.mark.asyncio
    async def test_returns_error_when_not_found(self, mock_db, monkeypatch):
        """read_skill returns error when skill doesn't exist."""
        from app.services.tools import skills as skills_mod
        from app.services.tools.executor import _exec_read_skill

        monkeypatch.setattr(
            skills_mod,
            "get_skill_prompt",
            AsyncMock(return_value=None),
        )
        monkeypatch.setattr(
            skills_mod,
            "get_skill_tools_required",
            AsyncMock(return_value=[]),
        )

        result = await _exec_read_skill({"name": "nonexistent"}, mock_db)
        assert result["status"] == "error"
        assert "not found" in result["message"]

    @pytest.mark.asyncio
    async def test_returns_error_when_name_missing(self, mock_db):
        """read_skill returns error when name is not provided."""
        from app.services.tools.executor import _exec_read_skill

        result = await _exec_read_skill({}, mock_db)
        assert result["status"] == "error"
        assert "'name' is required" in result["message"]


# ---------------------------------------------------------------------------
# Cache invalidation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_invalidate_skill_cache(mock_redis, monkeypatch):
    """invalidate_skill_cache deletes catalog + prompt cache keys."""
    from app.services.tools import skills

    monkeypatch.setattr(skills, "get_redis", AsyncMock(return_value=mock_redis))

    await skills.invalidate_skill_cache("resumo")
    mock_redis.delete.assert_awaited_once_with(
        "cache:skills:catalog",
        "cache:skill:prompt:resumo",
    )


@pytest.mark.asyncio
async def test_invalidate_skill_cache_without_name(mock_redis, monkeypatch):
    """invalidate_skill_cache without name only deletes catalog key."""
    from app.services.tools import skills

    monkeypatch.setattr(skills, "get_redis", AsyncMock(return_value=mock_redis))

    await skills.invalidate_skill_cache()
    mock_redis.delete.assert_awaited_once_with("cache:skills:catalog")


# ---------------------------------------------------------------------------
# Seed
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_seed_system_skills_upserts_all(mock_db):
    """seed_system_skills upserts every entry in SYSTEM_SKILLS."""
    from app.services.tools.skills import SYSTEM_SKILLS, seed_system_skills

    mock_db.execute = AsyncMock()
    mock_db.commit = AsyncMock()

    count = await seed_system_skills(mock_db)

    assert count == len(SYSTEM_SKILLS)
    assert mock_db.execute.await_count == len(SYSTEM_SKILLS)
    mock_db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_seed_system_skills_idempotent(mock_db):
    """Calling seed_system_skills twice should not raise errors (upsert logic)."""
    from app.services.tools.skills import seed_system_skills

    mock_db.execute = AsyncMock()
    mock_db.commit = AsyncMock()

    await seed_system_skills(mock_db)
    await seed_system_skills(mock_db)

    # Should complete without exceptions — idempotent ON CONFLICT DO UPDATE
    assert mock_db.commit.await_count == 2


# ---------------------------------------------------------------------------
# get_skill_tools_required
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_skill_tools_required_returns_list(mock_db):
    """get_skill_tools_required returns the tools_required list from DB."""
    from app.services.tools.skills import get_skill_tools_required

    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = ["recall_memory_search", "archival_memory_insert"]
    mock_db.execute = AsyncMock(return_value=mock_result)

    result = await get_skill_tools_required("resumo", mock_db)
    assert result == ["recall_memory_search", "archival_memory_insert"]


@pytest.mark.asyncio
async def test_get_skill_tools_required_returns_empty_for_missing(mock_db):
    """get_skill_tools_required returns [] when skill doesn't exist."""
    from app.services.tools.skills import get_skill_tools_required

    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = None
    mock_db.execute = AsyncMock(return_value=mock_result)

    result = await get_skill_tools_required("nonexistent", mock_db)
    assert result == []

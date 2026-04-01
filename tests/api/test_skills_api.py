"""Tests for admin skill CRUD API."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.db.models.skill import Skill


def _make_skill_row(**overrides: object) -> Skill:
    """Create a mock Skill row with sensible defaults."""
    defaults = {
        "id": "skill-1",
        "name": "resumo",
        "display_name": "Resumo de Conversa",
        "description": "Resumir conversas.",
        "prompt": "# Resumo\n\nInstruções.",
        "category": "memory",
        "tools_required": ["recall_memory_search", "archival_memory_insert"],
        "is_active": True,
        "is_system": True,
        "created_at": datetime(2026, 1, 1, tzinfo=UTC),
        "updated_at": datetime(2026, 1, 1, tzinfo=UTC),
    }
    defaults.update(overrides)
    skill = MagicMock(spec=Skill)
    for k, v in defaults.items():
        setattr(skill, k, v)
    return skill


# ---------------------------------------------------------------------------
# List skills
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_skills(mock_db, monkeypatch):
    """GET /v1/admin/skills returns list of skills."""
    from app.api.routes.skills import list_skills

    skills = [_make_skill_row(name="resumo"), _make_skill_row(name="organizador")]
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = skills
    mock_db.execute = AsyncMock(return_value=mock_result)

    monkeypatch.setattr("app.api.routes.skills.is_admin_key", lambda _: True)

    result = await list_skills(db=mock_db, api_key="test-api-key", is_active=None, category=None)
    assert len(result) == 2


@pytest.mark.asyncio
async def test_list_skills_filtered_by_active(mock_db, monkeypatch):
    """GET /v1/admin/skills?is_active=true filters correctly."""
    from app.api.routes.skills import list_skills

    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = [_make_skill_row()]
    mock_db.execute = AsyncMock(return_value=mock_result)

    monkeypatch.setattr("app.api.routes.skills.is_admin_key", lambda _: True)

    result = await list_skills(db=mock_db, api_key="test-api-key", is_active=True, category=None)
    assert len(result) == 1


@pytest.mark.asyncio
async def test_list_skills_filtered_by_category(mock_db, monkeypatch):
    """GET /v1/admin/skills?category=memory filters correctly."""
    from app.api.routes.skills import list_skills

    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = [_make_skill_row()]
    mock_db.execute = AsyncMock(return_value=mock_result)

    monkeypatch.setattr("app.api.routes.skills.is_admin_key", lambda _: True)

    result = await list_skills(
        db=mock_db, api_key="test-api-key", is_active=None, category="memory"
    )
    assert len(result) == 1


# ---------------------------------------------------------------------------
# Get skill by ID
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_skill(mock_db, monkeypatch):
    """GET /v1/admin/skills/{id} returns a single skill."""
    from app.api.routes.skills import get_skill

    skill = _make_skill_row()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = skill
    mock_db.execute = AsyncMock(return_value=mock_result)

    monkeypatch.setattr("app.api.routes.skills.is_admin_key", lambda _: True)

    result = await get_skill(skill_id="skill-1", db=mock_db, api_key="test-api-key")
    assert result.name == "resumo"


@pytest.mark.asyncio
async def test_get_skill_not_found(mock_db, monkeypatch):
    """GET /v1/admin/skills/{id} returns 404 for missing skill."""
    from fastapi import HTTPException

    from app.api.routes.skills import get_skill

    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = None
    mock_db.execute = AsyncMock(return_value=mock_result)

    monkeypatch.setattr("app.api.routes.skills.is_admin_key", lambda _: True)

    with pytest.raises(HTTPException) as exc_info:
        await get_skill(skill_id="nonexistent", db=mock_db, api_key="test-api-key")
    assert exc_info.value.status_code == 404


# ---------------------------------------------------------------------------
# Create skill
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_skill(mock_db, monkeypatch):
    """POST /v1/admin/skills creates a new skill and returns 201."""
    from app.api.routes.skills import create_skill
    from app.schemas.skill import CreateSkillRequest

    # No existing skill with that name
    mock_result_empty = MagicMock()
    mock_result_empty.scalar_one_or_none.return_value = None
    mock_db.execute = AsyncMock(return_value=mock_result_empty)

    async def mock_refresh(obj: object) -> None:
        obj.id = "skill-new"  # type: ignore[attr-defined]
        obj.created_at = datetime(2026, 1, 1, tzinfo=UTC)  # type: ignore[attr-defined]
        obj.updated_at = datetime(2026, 1, 1, tzinfo=UTC)  # type: ignore[attr-defined]

    mock_db.refresh = mock_refresh

    monkeypatch.setattr("app.api.routes.skills.is_admin_key", lambda _: True)
    monkeypatch.setattr("app.api.routes.skills.invalidate_skill_cache", AsyncMock())

    body = CreateSkillRequest(
        name="my_skill",
        display_name="My Skill",
        description="Does something useful.",
        prompt="# My Skill\n\nInstructions here.",
        category="analysis",
        tools_required=[],
    )

    result = await create_skill(body=body, db=mock_db, api_key="test-api-key")
    assert result.name == "my_skill"
    mock_db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_skill_duplicate(mock_db, monkeypatch):
    """POST /v1/admin/skills returns 409 for duplicate name."""
    from fastapi import HTTPException

    from app.api.routes.skills import create_skill
    from app.schemas.skill import CreateSkillRequest

    # Existing skill with same name
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = _make_skill_row()
    mock_db.execute = AsyncMock(return_value=mock_result)

    monkeypatch.setattr("app.api.routes.skills.is_admin_key", lambda _: True)

    body = CreateSkillRequest(
        name="resumo",
        display_name="Duplicate",
        description="Dup.",
        prompt="# Dup",
        category="memory",
        tools_required=[],
    )

    with pytest.raises(HTTPException) as exc_info:
        await create_skill(body=body, db=mock_db, api_key="test-api-key")
    assert exc_info.value.status_code == 409


# ---------------------------------------------------------------------------
# Update skill
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_update_skill(mock_db, monkeypatch):
    """PUT /v1/admin/skills/{id} updates the skill."""
    from app.api.routes.skills import update_skill
    from app.schemas.skill import UpdateSkillRequest

    skill = _make_skill_row()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = skill
    mock_db.execute = AsyncMock(return_value=mock_result)
    mock_db.refresh = AsyncMock()

    monkeypatch.setattr("app.api.routes.skills.is_admin_key", lambda _: True)
    monkeypatch.setattr("app.api.routes.skills.invalidate_skill_cache", AsyncMock())

    body = UpdateSkillRequest(description="Updated description")

    result = await update_skill(skill_id="skill-1", body=body, db=mock_db, api_key="test-api-key")
    assert result.description == "Updated description"
    mock_db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_update_skill_not_found(mock_db, monkeypatch):
    """PUT /v1/admin/skills/{id} returns 404 for missing skill."""
    from fastapi import HTTPException

    from app.api.routes.skills import update_skill
    from app.schemas.skill import UpdateSkillRequest

    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = None
    mock_db.execute = AsyncMock(return_value=mock_result)

    monkeypatch.setattr("app.api.routes.skills.is_admin_key", lambda _: True)

    with pytest.raises(HTTPException) as exc_info:
        await update_skill(
            skill_id="nonexistent",
            body=UpdateSkillRequest(description="x"),
            db=mock_db,
            api_key="test-api-key",
        )
    assert exc_info.value.status_code == 404


# ---------------------------------------------------------------------------
# Delete skill
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_delete_skill(mock_db, monkeypatch):
    """DELETE /v1/admin/skills/{id} deletes a non-system skill."""
    from app.api.routes.skills import delete_skill

    skill = _make_skill_row(is_system=False)
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = skill
    mock_db.execute = AsyncMock(return_value=mock_result)

    monkeypatch.setattr("app.api.routes.skills.is_admin_key", lambda _: True)
    monkeypatch.setattr("app.api.routes.skills.invalidate_skill_cache", AsyncMock())

    await delete_skill(skill_id="skill-1", db=mock_db, api_key="test-api-key")
    mock_db.delete.assert_awaited_once_with(skill)
    mock_db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_delete_system_skill_blocked(mock_db, monkeypatch):
    """DELETE /v1/admin/skills/{id} returns 403 for system skills."""
    from fastapi import HTTPException

    from app.api.routes.skills import delete_skill

    skill = _make_skill_row(is_system=True)
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = skill
    mock_db.execute = AsyncMock(return_value=mock_result)

    monkeypatch.setattr("app.api.routes.skills.is_admin_key", lambda _: True)

    with pytest.raises(HTTPException) as exc_info:
        await delete_skill(skill_id="skill-1", db=mock_db, api_key="test-api-key")
    assert exc_info.value.status_code == 403


@pytest.mark.asyncio
async def test_delete_skill_not_found(mock_db, monkeypatch):
    """DELETE /v1/admin/skills/{id} returns 404 for missing skill."""
    from fastapi import HTTPException

    from app.api.routes.skills import delete_skill

    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = None
    mock_db.execute = AsyncMock(return_value=mock_result)

    monkeypatch.setattr("app.api.routes.skills.is_admin_key", lambda _: True)

    with pytest.raises(HTTPException) as exc_info:
        await delete_skill(skill_id="nonexistent", db=mock_db, api_key="test-api-key")
    assert exc_info.value.status_code == 404


# ---------------------------------------------------------------------------
# Auth checks
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_non_admin_rejected(mock_db, monkeypatch):
    """Non-admin API key gets 403 on all skill endpoints."""
    from fastapi import HTTPException

    from app.api.routes.skills import list_skills

    monkeypatch.setattr("app.api.routes.skills.is_admin_key", lambda _: False)

    with pytest.raises(HTTPException) as exc_info:
        await list_skills(db=mock_db, api_key="user-key", is_active=None, category=None)
    assert exc_info.value.status_code == 403

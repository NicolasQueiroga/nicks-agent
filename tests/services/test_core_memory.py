"""Tests for core memory service layer."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.services.memory.core import format_core_memory_for_prompt


class TestFormatCoreMemoryForPrompt:
    """Tests for core memory prompt formatting."""

    def test_empty_entries_returns_empty_string(self):
        """Empty entries should produce empty string (no injection)."""
        assert format_core_memory_for_prompt([]) == ""

    def test_single_entry(self):
        """Single entry should format correctly."""
        entries = [{"key": "name", "value": "Nicolas", "updated_at": "2026-03-08T00:00:00"}]
        result = format_core_memory_for_prompt(entries)
        assert result == "Core facts about this user:\n- name: Nicolas"

    def test_multiple_entries(self):
        """Multiple entries should all appear."""
        entries = [
            {"key": "name", "value": "Nicolas", "updated_at": "2026-03-08T00:00:00"},
            {"key": "timezone", "value": "America/Sao_Paulo", "updated_at": "2026-03-08T00:00:00"},
            {"key": "language", "value": "Portuguese", "updated_at": "2026-03-08T00:00:00"},
        ]
        result = format_core_memory_for_prompt(entries)
        lines = result.split("\n")
        assert lines[0] == "Core facts about this user:"
        assert lines[1] == "- name: Nicolas"
        assert lines[2] == "- timezone: America/Sao_Paulo"
        assert lines[3] == "- language: Portuguese"

    def test_multiline_value(self):
        """Values with newlines should be included as-is."""
        entries = [{"key": "bio", "value": "Line 1\nLine 2", "updated_at": "2026-03-08T00:00:00"}]
        result = format_core_memory_for_prompt(entries)
        assert "- bio: Line 1\nLine 2" in result


class TestGetCoreMemory:
    """Tests for get_core_memory with mocked DB and Redis."""

    @pytest.mark.asyncio
    async def test_returns_from_cache_when_available(self, mock_redis, mock_db, monkeypatch):
        """Should return cached data without hitting DB."""
        from app.core.json import json_dumps
        from app.services.memory import core as core_mod

        # Mock get_redis at the module level where it's imported
        mock_get_redis = AsyncMock(return_value=mock_redis)
        monkeypatch.setattr(core_mod, "get_redis", mock_get_redis)

        cached_data = [{"key": "name", "value": "Nicolas", "updated_at": "2026-03-08T00:00:00"}]
        mock_redis.get = AsyncMock(return_value=json_dumps(cached_data))

        result = await core_mod.get_core_memory("user-123", mock_db)
        assert len(result) == 1
        assert result[0]["key"] == "name"
        # DB should not have been called
        mock_db.execute.assert_not_called()

    @pytest.mark.asyncio
    async def test_falls_back_to_db_when_no_cache(self, mock_redis, mock_db, monkeypatch):
        """Should query DB and warm cache when Redis miss."""
        from app.services.memory import core as core_mod

        # Mock get_redis at the module level
        mock_get_redis = AsyncMock(return_value=mock_redis)
        monkeypatch.setattr(core_mod, "get_redis", mock_get_redis)

        mock_redis.get = AsyncMock(return_value=None)

        # Mock DB result — .all() is synchronous on SQLAlchemy Result objects
        mock_row = MagicMock()
        mock_row.key = "timezone"
        mock_row.value = "UTC-3"
        mock_row.updated_at = MagicMock()
        mock_row.updated_at.isoformat.return_value = "2026-03-08T00:00:00"

        mock_result = MagicMock()
        mock_result.all.return_value = [mock_row]
        mock_db.execute = AsyncMock(return_value=mock_result)

        result = await core_mod.get_core_memory("user-123", mock_db)
        assert len(result) == 1
        assert result[0]["key"] == "timezone"
        assert result[0]["value"] == "UTC-3"

        # Should have warmed the cache
        mock_redis.set.assert_called_once()

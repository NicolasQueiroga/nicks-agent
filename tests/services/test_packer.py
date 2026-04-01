"""Tests for context packer (LLM message assembly)."""

from unittest.mock import AsyncMock

import pytest

from app.services.memory.packer import format_recalled_memories, pack_context


class TestFormatRecalledMemories:
    """Tests for formatting recalled memories as a system message block."""

    def test_empty_memories_returns_empty_string(self):
        assert format_recalled_memories([]) == ""

    def test_single_memory(self):
        memories = [
            {
                "text": "User likes dark mode",
                "type": "message",
                "score": 0.1,
                "created_at": "2026-03-07T12:00:00+00:00",
            }
        ]
        result = format_recalled_memories(memories)
        assert "Relevant memories from past conversations:" in result
        assert "- [message] User likes dark mode (2026-03-07)" in result

    def test_multiple_memories(self):
        memories = [
            {
                "text": "User likes Python",
                "type": "message",
                "score": 0.1,
                "created_at": "2026-03-07T12:00:00+00:00",
            },
            {
                "text": "User prefers Portuguese",
                "type": "archival",
                "score": 0.2,
                "created_at": "2026-03-05T10:00:00+00:00",
            },
        ]
        result = format_recalled_memories(memories)
        lines = result.split("\n")
        assert len(lines) == 3  # header + 2 memories
        assert "[message]" in lines[1]
        assert "[archival]" in lines[2]

    def test_missing_created_at(self):
        memories = [{"text": "Some fact", "type": "document", "score": 0.3, "created_at": None}]
        result = format_recalled_memories(memories)
        assert "- [document] Some fact ()" in result


MOCK_BLOCKS = [
    {
        "id": "block-1",
        "label": "human",
        "description": "What I've learned about the person.",
        "value": "Name: Nicolas",
        "char_limit": 100000,
        "is_read_only": False,
        "updated_at": "2026-03-08T00:00:00",
    },
]


class TestPackContext:
    """Tests for full context assembly."""

    @pytest.mark.asyncio
    async def test_no_user_id_skips_system_message(self, mock_db, monkeypatch):
        """Without user_id, no system message should be prepended."""
        from app.services.memory import packer as mod

        mock_get_or_load = AsyncMock(return_value=[{"role": "user", "content": "hello"}])
        monkeypatch.setattr(mod, "get_or_load_messages", mock_get_or_load)

        result = await pack_context(None, "thread-1", "hello", mock_db)

        assert len(result) == 1
        assert result[0]["role"] == "user"

    @pytest.mark.asyncio
    async def test_with_user_id_includes_system_message(self, mock_db, monkeypatch):
        """With user_id, system message should be first."""
        from app.services.memory import packer as mod

        mock_get_blocks = AsyncMock(return_value=[])
        mock_recall = AsyncMock(return_value=[])
        mock_get_or_load = AsyncMock(return_value=[{"role": "user", "content": "hello"}])
        mock_skill_catalog = AsyncMock(return_value=[])
        monkeypatch.setattr(mod, "get_memory_blocks", mock_get_blocks)
        monkeypatch.setattr(mod, "get_skill_catalog", mock_skill_catalog)
        monkeypatch.setattr(mod, "recall_memories", mock_recall)
        monkeypatch.setattr(mod, "get_or_load_messages", mock_get_or_load)

        result = await pack_context("user-1", "thread-1", "hello", mock_db)

        assert len(result) == 2
        assert result[0]["role"] == "system"
        assert "assistente prestativo" in result[0]["content"]
        assert result[1]["role"] == "user"

    @pytest.mark.asyncio
    async def test_memory_blocks_included_in_system(self, mock_db, monkeypatch):
        """Memory blocks should appear in the system message with XML tags."""
        from app.services.memory import packer as mod

        mock_get_blocks = AsyncMock(return_value=MOCK_BLOCKS)
        mock_recall = AsyncMock(return_value=[])
        mock_get_or_load = AsyncMock(return_value=[])
        mock_skill_catalog = AsyncMock(return_value=[])
        monkeypatch.setattr(mod, "get_memory_blocks", mock_get_blocks)
        monkeypatch.setattr(mod, "get_skill_catalog", mock_skill_catalog)
        monkeypatch.setattr(mod, "recall_memories", mock_recall)
        monkeypatch.setattr(mod, "get_or_load_messages", mock_get_or_load)

        result = await pack_context("user-1", "thread-1", "hello", mock_db)

        system_msg = result[0]["content"]
        assert "<memory_blocks>" in system_msg
        assert '<block label="human">' in system_msg
        assert "Name: Nicolas" in system_msg
        assert "</memory_blocks>" in system_msg

    @pytest.mark.asyncio
    async def test_recalled_memories_included_in_system(self, mock_db, monkeypatch):
        """Recalled memories should appear in the system message."""
        from app.services.memory import packer as mod

        mock_get_blocks = AsyncMock(return_value=[])
        mock_recall = AsyncMock(
            return_value=[
                {
                    "text": "User prefers dark mode",
                    "type": "message",
                    "score": 0.12,
                    "created_at": "2026-03-07T12:00:00+00:00",
                }
            ]
        )
        mock_get_or_load = AsyncMock(return_value=[])
        mock_skill_catalog = AsyncMock(return_value=[])
        monkeypatch.setattr(mod, "get_memory_blocks", mock_get_blocks)
        monkeypatch.setattr(mod, "get_skill_catalog", mock_skill_catalog)
        monkeypatch.setattr(mod, "recall_memories", mock_recall)
        monkeypatch.setattr(mod, "get_or_load_messages", mock_get_or_load)

        result = await pack_context("user-1", "thread-1", "preferences", mock_db)

        system_msg = result[0]["content"]
        assert "Relevant memories from past conversations:" in system_msg
        assert "User prefers dark mode" in system_msg

    @pytest.mark.asyncio
    async def test_message_order_is_correct(self, mock_db, monkeypatch):
        """Order: system (with blocks + recalled) -> conversation history."""
        from app.services.memory import packer as mod

        mock_get_blocks = AsyncMock(return_value=MOCK_BLOCKS)
        mock_recall = AsyncMock(
            return_value=[
                {
                    "text": "User likes Python",
                    "type": "message",
                    "score": 0.1,
                    "created_at": "2026-03-07T12:00:00+00:00",
                }
            ]
        )
        mock_get_or_load = AsyncMock(
            return_value=[
                {"role": "user", "content": "hi"},
                {"role": "assistant", "content": "hello"},
                {"role": "user", "content": "tell me about python"},
            ]
        )
        mock_skill_catalog = AsyncMock(return_value=[])
        monkeypatch.setattr(mod, "get_memory_blocks", mock_get_blocks)
        monkeypatch.setattr(mod, "get_skill_catalog", mock_skill_catalog)
        monkeypatch.setattr(mod, "recall_memories", mock_recall)
        monkeypatch.setattr(mod, "get_or_load_messages", mock_get_or_load)

        result = await pack_context("user-1", "thread-1", "tell me about python", mock_db)

        # 1 system + 3 conversation = 4
        assert len(result) == 4
        assert result[0]["role"] == "system"
        assert result[1]["role"] == "user"
        assert result[2]["role"] == "assistant"
        assert result[3]["role"] == "user"

        # System message has all three sections
        system = result[0]["content"]
        assert "assistente prestativo" in system
        assert "Name: Nicolas" in system
        assert "User likes Python" in system

    @pytest.mark.asyncio
    async def test_empty_query_skips_recall(self, mock_db, monkeypatch):
        """Empty query string should skip recall (no embedding call)."""
        from app.services.memory import packer as mod

        mock_get_blocks = AsyncMock(return_value=[])
        mock_recall = AsyncMock(return_value=[])
        mock_get_or_load = AsyncMock(return_value=[])
        mock_skill_catalog = AsyncMock(return_value=[])
        monkeypatch.setattr(mod, "get_memory_blocks", mock_get_blocks)
        monkeypatch.setattr(mod, "get_skill_catalog", mock_skill_catalog)
        monkeypatch.setattr(mod, "recall_memories", mock_recall)
        monkeypatch.setattr(mod, "get_or_load_messages", mock_get_or_load)

        await pack_context("user-1", "thread-1", "", mock_db)

        # recall_memories should not have been called with empty query
        mock_recall.assert_not_called()

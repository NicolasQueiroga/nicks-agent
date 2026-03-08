"""Tests for semantic memory retrieval (pgvector search)."""

from datetime import UTC
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.services.memory.retrieval import recall_memories


class TestRecallMemories:
    """Tests for recall_memories function."""

    @pytest.mark.asyncio
    async def test_returns_empty_when_disabled(self, mock_db, monkeypatch):
        """Should return empty list when recall is disabled."""
        from app.services.memory import retrieval as mod

        mock_settings = MagicMock()
        mock_settings.memory_recall_enabled = False
        monkeypatch.setattr(mod, "get_settings", lambda: mock_settings)

        result = await recall_memories("user-1", "hello", mock_db)
        assert result == []
        mock_db.execute.assert_not_called()

    @pytest.mark.asyncio
    async def test_returns_empty_for_stub_provider(self, mock_db, monkeypatch):
        """Should skip retrieval when using stub embedding provider."""
        from app.services.memory import retrieval as mod

        mock_settings = MagicMock()
        mock_settings.memory_recall_enabled = True
        mock_settings.memory_recall_k = 5
        mock_settings.memory_recall_threshold = 0.5
        monkeypatch.setattr(mod, "get_settings", lambda: mock_settings)

        stub = MagicMock()
        stub.name = "stub"
        monkeypatch.setattr(mod, "get_embedding_provider", lambda: stub)

        result = await recall_memories("user-1", "hello", mock_db)
        assert result == []
        mock_db.execute.assert_not_called()

    @pytest.mark.asyncio
    async def test_returns_empty_on_embedding_failure(self, mock_db, monkeypatch):
        """Should gracefully return empty on embedding provider error."""
        from app.services.embedding.base import EmbeddingUnavailable
        from app.services.memory import retrieval as mod

        mock_settings = MagicMock()
        mock_settings.memory_recall_enabled = True
        mock_settings.memory_recall_k = 5
        mock_settings.memory_recall_threshold = 0.5
        monkeypatch.setattr(mod, "get_settings", lambda: mock_settings)

        provider = AsyncMock()
        provider.name = "openai_compatible"
        provider.embed_single = AsyncMock(side_effect=EmbeddingUnavailable("server down"))
        monkeypatch.setattr(mod, "get_embedding_provider", lambda: provider)

        result = await recall_memories("user-1", "hello", mock_db)
        assert result == []

    @pytest.mark.asyncio
    async def test_returns_empty_on_db_error(self, mock_db, monkeypatch):
        """Should gracefully return empty on DB query failure."""
        from app.services.memory import retrieval as mod

        mock_settings = MagicMock()
        mock_settings.memory_recall_enabled = True
        mock_settings.memory_recall_k = 5
        mock_settings.memory_recall_threshold = 0.5
        monkeypatch.setattr(mod, "get_settings", lambda: mock_settings)

        provider = AsyncMock()
        provider.name = "openai_compatible"
        provider.embed_single = AsyncMock(return_value=[0.1] * 768)
        monkeypatch.setattr(mod, "get_embedding_provider", lambda: provider)

        mock_db.execute = AsyncMock(side_effect=Exception("DB connection lost"))

        result = await recall_memories("user-1", "hello", mock_db)
        assert result == []

    @pytest.mark.asyncio
    async def test_returns_memories_with_correct_shape(self, mock_db, monkeypatch):
        """Should return properly shaped memory dicts from DB results."""
        from datetime import datetime

        from app.services.memory import retrieval as mod

        mock_settings = MagicMock()
        mock_settings.memory_recall_enabled = True
        mock_settings.memory_recall_k = 5
        mock_settings.memory_recall_threshold = 0.5
        monkeypatch.setattr(mod, "get_settings", lambda: mock_settings)

        provider = AsyncMock()
        provider.name = "openai_compatible"
        provider.embed_single = AsyncMock(return_value=[0.1] * 768)
        monkeypatch.setattr(mod, "get_embedding_provider", lambda: provider)

        # Mock DB rows
        row1 = MagicMock()
        row1.text = "User likes Python"
        row1.type = "message"
        row1.distance = 0.15
        row1.created_at = datetime(2026, 3, 7, tzinfo=UTC)

        row2 = MagicMock()
        row2.text = "User lives in Sao Paulo"
        row2.type = "archival"
        row2.distance = 0.3
        row2.created_at = datetime(2026, 3, 5, tzinfo=UTC)

        mock_result = MagicMock()
        mock_result.all.return_value = [row1, row2]
        mock_db.execute = AsyncMock(return_value=mock_result)

        result = await recall_memories("user-1", "what does the user like?", mock_db)

        assert len(result) == 2
        assert result[0]["text"] == "User likes Python"
        assert result[0]["type"] == "message"
        assert result[0]["score"] == 0.15
        assert result[0]["created_at"] is not None
        assert result[1]["text"] == "User lives in Sao Paulo"

    @pytest.mark.asyncio
    async def test_respects_custom_k_and_threshold(self, mock_db, monkeypatch):
        """Should pass custom k and threshold to the query."""
        from app.services.memory import retrieval as mod

        mock_settings = MagicMock()
        mock_settings.memory_recall_enabled = True
        mock_settings.memory_recall_k = 5
        mock_settings.memory_recall_threshold = 0.5
        monkeypatch.setattr(mod, "get_settings", lambda: mock_settings)

        provider = AsyncMock()
        provider.name = "openai_compatible"
        provider.embed_single = AsyncMock(return_value=[0.1] * 768)
        monkeypatch.setattr(mod, "get_embedding_provider", lambda: provider)

        mock_result = MagicMock()
        mock_result.all.return_value = []
        mock_db.execute = AsyncMock(return_value=mock_result)

        await recall_memories("user-1", "test", mock_db, k=3, threshold=0.2)

        # Verify the DB was called (with custom params passed through)
        mock_db.execute.assert_called_once()
        call_args = mock_db.execute.call_args
        params = call_args[0][1]  # Second positional arg = params dict
        assert params["k"] == 3
        assert params["threshold"] == 0.2

"""Tests for hybrid memory retrieval (pgvector + FTS)."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.services.memory.retrieval import (
    _apply_temporal_decay,
    _jaccard,
    _mmr_rerank,
    _rrf_merge,
    recall_memories,
)


def _make_settings(**overrides):
    """Create a mock settings object with sensible defaults."""
    s = MagicMock()
    s.memory_recall_enabled = True
    s.memory_recall_k = 5
    s.memory_recall_threshold = 0.5
    s.memory_recall_hybrid_enabled = True
    s.memory_recall_candidate_multiplier = 3
    s.memory_recall_temporal_decay_enabled = False
    s.memory_recall_temporal_half_life_days = 90
    s.memory_recall_mmr_enabled = False
    s.memory_recall_mmr_lambda = 0.7
    for k, v in overrides.items():
        setattr(s, k, v)
    return s


class TestRecallMemories:
    """Tests for the top-level recall_memories function."""

    @pytest.mark.asyncio
    async def test_returns_empty_when_disabled(self, mock_db, monkeypatch):
        """Should return empty list when recall is disabled."""
        from app.services.memory import retrieval as mod

        monkeypatch.setattr(
            mod, "get_settings", lambda: _make_settings(memory_recall_enabled=False)
        )
        result = await recall_memories("user-1", "hello", mock_db)
        assert result == []

    @pytest.mark.asyncio
    async def test_returns_empty_for_stub_provider(self, mock_db, monkeypatch):
        """Stub provider + no FTS keywords → empty."""
        from app.services.memory import retrieval as mod

        monkeypatch.setattr(
            mod, "get_settings", lambda: _make_settings(memory_recall_hybrid_enabled=False)
        )
        stub = MagicMock()
        stub.name = "stub"
        monkeypatch.setattr(mod, "get_embedding_provider", lambda: stub)

        result = await recall_memories("user-1", "a", mock_db)
        assert result == []

    @pytest.mark.asyncio
    async def test_returns_empty_on_embedding_failure(self, mock_db, monkeypatch):
        """Should gracefully return empty on embedding provider error."""
        from app.services.embedding.base import EmbeddingUnavailable
        from app.services.memory import retrieval as mod

        monkeypatch.setattr(
            mod, "get_settings", lambda: _make_settings(memory_recall_hybrid_enabled=False)
        )
        provider = AsyncMock()
        provider.name = "openai_compatible"
        provider.embed_single = AsyncMock(side_effect=EmbeddingUnavailable("down"))
        monkeypatch.setattr(mod, "get_embedding_provider", lambda: provider)

        result = await recall_memories("user-1", "hello", mock_db)
        assert result == []

    @pytest.mark.asyncio
    async def test_returns_memories_with_correct_shape(self, mock_db, monkeypatch):
        """Should return properly shaped memory dicts from DB results."""
        from app.services.memory import retrieval as mod

        monkeypatch.setattr(
            mod, "get_settings", lambda: _make_settings(memory_recall_hybrid_enabled=False)
        )
        provider = AsyncMock()
        provider.name = "openai_compatible"
        provider.embed_single = AsyncMock(return_value=[0.1] * 768)
        monkeypatch.setattr(mod, "get_embedding_provider", lambda: provider)

        row1 = MagicMock()
        row1.id = "mem-1"
        row1.text = "User likes Python"
        row1.type = "message"
        row1.distance = 0.15
        row1.created_at = datetime(2026, 3, 7, tzinfo=UTC)

        row2 = MagicMock()
        row2.id = "mem-2"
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
        assert result[0]["score"] > 0
        assert result[0]["created_at"] is not None
        assert result[1]["text"] == "User lives in Sao Paulo"


class TestRRFMerge:
    """Tests for Reciprocal Rank Fusion merge."""

    def test_merges_two_lists(self):
        s = [{"id": "a", "text": "A", "score": 0.9}, {"id": "b", "text": "B", "score": 0.7}]
        f = [{"id": "b", "text": "B", "score": 0.8}, {"id": "c", "text": "C", "score": 0.6}]
        result = _rrf_merge(s, f, top_k=10)
        ids = [r["id"] for r in result]
        # "b" appears in both lists → highest RRF score
        assert ids[0] == "b"
        assert len(result) == 3

    def test_respects_top_k(self):
        s = [{"id": str(i), "text": str(i), "score": 0.5} for i in range(10)]
        result = _rrf_merge(s, [], top_k=3)
        assert len(result) == 3

    def test_deduplicates(self):
        same = [{"id": "x", "text": "X", "score": 0.5}]
        result = _rrf_merge(same, same, top_k=5)
        assert len(result) == 1


class TestTemporalDecay:
    """Tests for exponential temporal decay."""

    def test_recent_items_unaffected(self):
        now = datetime.now(UTC)
        items = [{"id": "1", "score": 1.0, "_created_at_dt": now}]
        result = _apply_temporal_decay(items, half_life_days=90)
        assert result[0]["score"] == 1.0  # < 1 day old → no decay

    def test_old_items_decay(self):
        old_date = datetime(2025, 1, 1, tzinfo=UTC)
        items = [{"id": "1", "score": 1.0, "_created_at_dt": old_date}]
        result = _apply_temporal_decay(items, half_life_days=90)
        assert result[0]["score"] < 0.5  # > 90 days → decayed past half

    def test_sort_order_after_decay(self):
        now = datetime.now(UTC)
        old = datetime(2025, 6, 1, tzinfo=UTC)
        items = [
            {"id": "old", "score": 0.9, "_created_at_dt": old},
            {"id": "new", "score": 0.7, "_created_at_dt": now},
        ]
        result = _apply_temporal_decay(items, half_life_days=90)
        # Newer item should rank higher after decay
        assert result[0]["id"] == "new"


class TestMMR:
    """Tests for Maximal Marginal Relevance re-ranking."""

    def test_returns_all_if_under_k(self):
        items = [{"id": "1", "text": "hello world", "score": 0.9}]
        result = _mmr_rerank(items, top_k=5)
        assert len(result) == 1

    def test_diversifies_similar_results(self):
        items = [
            {"id": "1", "text": "python async await programming", "score": 0.9},
            {"id": "2", "text": "python async await coding", "score": 0.85},
            {"id": "3", "text": "favorite food is sushi", "score": 0.8},
        ]
        result = _mmr_rerank(items, top_k=2, lam=0.5)
        ids = {r["id"] for r in result}
        # With lam=0.5 (balanced), should pick item 1 (highest relevance)
        # and item 3 (most diverse from item 1)
        assert "1" in ids
        assert "3" in ids

    def test_respects_top_k(self):
        items = [{"id": str(i), "text": f"text {i}", "score": 1.0 - i * 0.1} for i in range(10)]
        result = _mmr_rerank(items, top_k=3)
        assert len(result) == 3


class TestJaccard:
    """Tests for Jaccard similarity."""

    def test_identical_sets(self):
        assert _jaccard({"a", "b"}, {"a", "b"}) == 1.0

    def test_disjoint_sets(self):
        assert _jaccard({"a"}, {"b"}) == 0.0

    def test_empty_sets(self):
        assert _jaccard(set(), set()) == 0.0

    def test_partial_overlap(self):
        assert _jaccard({"a", "b", "c"}, {"b", "c", "d"}) == 0.5

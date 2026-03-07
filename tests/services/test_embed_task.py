"""Tests for embedding Celery tasks."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.mark.asyncio
async def test_compute_content_hash():
    """Test content hash computation is deterministic."""
    from app.services.redis.cache import compute_content_hash

    hash1 = compute_content_hash("Hello world")
    hash2 = compute_content_hash("Hello world")
    hash3 = compute_content_hash("Hello world!")

    assert hash1 == hash2  # Same input = same hash
    assert hash1 != hash3  # Different input = different hash
    assert len(hash1) == 64  # SHA-256 hex digest


@pytest.mark.asyncio
async def test_compute_content_hash_unicode():
    """Test content hash handles unicode correctly."""
    from app.services.redis.cache import compute_content_hash

    hash1 = compute_content_hash("こんにちは")
    hash2 = compute_content_hash("こんにちは")

    assert hash1 == hash2
    assert len(hash1) == 64


@pytest.mark.asyncio
async def test_embedding_cache_roundtrip(mock_redis):
    """Test embedding cache set/get roundtrip."""
    import orjson

    from app.services.redis.cache import get_cached_embedding

    content_hash = "abc123" * 10 + "abcd"

    # Mock get returning None (cache miss)
    mock_redis.get = AsyncMock(return_value=None)

    with patch("app.services.redis.cache.get_redis", return_value=mock_redis):
        result = await get_cached_embedding(content_hash)
        assert result is None

    # Mock get returning cached embedding
    embedding = [0.1, 0.2, 0.3]
    mock_redis.get = AsyncMock(return_value=orjson.dumps(embedding))

    with patch("app.services.redis.cache.get_redis", return_value=mock_redis):
        result = await get_cached_embedding(content_hash)
        assert result == embedding


@pytest.mark.asyncio
async def test_embedding_cache_set(mock_redis):
    """Test embedding cache set calls Redis setex."""
    with patch("app.services.redis.cache.get_redis", return_value=mock_redis):
        from app.services.redis.cache import set_cached_embedding

        await set_cached_embedding("test_hash", [0.1, 0.2, 0.3], ttl=3600)

        mock_redis.setex.assert_called_once()


@pytest.mark.asyncio
async def test_invalidate_all_embedding_cache(mock_redis):
    """Test bulk embedding cache invalidation."""
    # Simulate SCAN returning some keys, then empty
    mock_redis.scan = AsyncMock(
        side_effect=[
            (1, [b"cache:embedding:abc", b"cache:embedding:def"]),
            (0, []),
        ]
    )

    with patch("app.services.redis.cache.get_redis", return_value=mock_redis):
        from app.services.redis.cache import invalidate_all_embedding_cache

        await invalidate_all_embedding_cache()

        mock_redis.delete.assert_called_once_with(b"cache:embedding:abc", b"cache:embedding:def")


@pytest.mark.asyncio
async def test_enqueue_embed_messages_celery(monkeypatch):
    """Test enqueue_embed_messages uses Celery when configured."""
    monkeypatch.setenv("USE_CELERY", "true")

    from app.core.config import get_settings

    get_settings.cache_clear()

    mock_task = MagicMock()
    mock_task.id = "test-task-id"

    with patch("app.worker.tasks.embed_messages") as mock_embed:
        mock_embed.delay = MagicMock(return_value=mock_task)

        from app.worker.tasks import enqueue_embed_messages

        task_id = enqueue_embed_messages(["msg-1", "msg-2"], user_id="user-1")

        assert task_id == "test-task-id"
        mock_embed.delay.assert_called_once_with(["msg-1", "msg-2"], "user-1")


@pytest.mark.asyncio
async def test_enqueue_embed_messages_asyncio(monkeypatch):
    """Test enqueue_embed_messages falls back to asyncio when Celery is off."""
    # Patch the module-level settings object directly (it's a cached singleton)
    import app.worker.tasks as tasks_mod

    monkeypatch.setattr(tasks_mod.settings, "use_celery", False)

    from app.worker.tasks import enqueue_embed_messages

    # Should return None (asyncio mode, no task ID)
    task_id = enqueue_embed_messages(["msg-1"], user_id="user-1")
    assert task_id is None

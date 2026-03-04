"""Tests for rate limiting functionality."""

from unittest.mock import AsyncMock, MagicMock

import pytest


@pytest.fixture
def mock_redis_for_ratelimit():
    """Create a mock Redis client for rate limit tests."""
    redis = AsyncMock()

    # Pipeline mock
    pipe = AsyncMock()
    pipe.incr = AsyncMock()
    pipe.expire = AsyncMock()
    pipe.execute = AsyncMock(return_value=[1, True])
    pipe.__aenter__ = AsyncMock(return_value=pipe)
    pipe.__aexit__ = AsyncMock()

    redis.pipeline = MagicMock(return_value=pipe)
    redis.ttl = AsyncMock(return_value=60)
    redis.get = AsyncMock(return_value=None)

    return redis, pipe


@pytest.mark.asyncio
async def test_rate_limit_allows_under_limit(mock_redis_for_ratelimit, monkeypatch):
    """Test that requests under the limit are allowed."""
    redis, pipe = mock_redis_for_ratelimit
    pipe.execute = AsyncMock(return_value=[5, True])  # 5 requests made

    # Patch the redis client
    from app.services.redis import client as redis_client
    from app.services.redis import ratelimit as redis_ratelimit

    monkeypatch.setattr(redis_client, "_redis", redis)

    async def mock_get_redis():
        return redis

    monkeypatch.setattr(redis_client, "get_redis", mock_get_redis)
    monkeypatch.setattr(redis_ratelimit, "get_redis", mock_get_redis)

    from app.services.redis.ratelimit import check_rate_limit

    allowed, remaining, retry_after = await check_rate_limit("test-client", limit=60)

    assert allowed is True
    assert remaining == 55  # 60 - 5
    assert retry_after == 0


@pytest.mark.asyncio
async def test_rate_limit_blocks_over_limit(mock_redis_for_ratelimit, monkeypatch):
    """Test that requests over the limit are blocked."""
    redis, pipe = mock_redis_for_ratelimit
    pipe.execute = AsyncMock(return_value=[61, True])  # 61 requests made (over 60 limit)
    redis.ttl = AsyncMock(return_value=30)  # 30 seconds until reset

    # Patch the redis client
    from app.services.redis import client as redis_client
    from app.services.redis import ratelimit as redis_ratelimit

    monkeypatch.setattr(redis_client, "_redis", redis)

    async def mock_get_redis():
        return redis

    monkeypatch.setattr(redis_client, "get_redis", mock_get_redis)
    monkeypatch.setattr(redis_ratelimit, "get_redis", mock_get_redis)

    from app.services.redis.ratelimit import check_rate_limit

    allowed, remaining, retry_after = await check_rate_limit("test-client", limit=60)

    assert allowed is False
    assert remaining == 0
    assert retry_after == 30


@pytest.mark.asyncio
async def test_rate_limit_key_format(mock_redis_for_ratelimit, monkeypatch):
    """Test that rate limit keys are formatted correctly."""
    redis, pipe = mock_redis_for_ratelimit

    # Patch the redis client
    from app.services.redis import client as redis_client
    from app.services.redis import ratelimit as redis_ratelimit

    monkeypatch.setattr(redis_client, "_redis", redis)

    async def mock_get_redis():
        return redis

    monkeypatch.setattr(redis_client, "get_redis", mock_get_redis)
    monkeypatch.setattr(redis_ratelimit, "get_redis", mock_get_redis)

    from app.services.redis.ratelimit import _rate_limit_key

    key = _rate_limit_key("ip:192.168.1.1", 60)

    assert key.startswith("rl:ip:192.168.1.1:")
    # Key includes time window bucket
    assert len(key.split(":")) == 4


@pytest.mark.asyncio
async def test_rate_limit_info(mock_redis_for_ratelimit, monkeypatch):
    """Test getting rate limit info without incrementing."""
    redis, _ = mock_redis_for_ratelimit
    redis.get = AsyncMock(return_value="10")  # 10 requests made
    redis.ttl = AsyncMock(return_value=45)  # 45 seconds until reset

    # Patch the redis client
    from app.services.redis import client as redis_client
    from app.services.redis import ratelimit as redis_ratelimit

    monkeypatch.setattr(redis_client, "_redis", redis)

    async def mock_get_redis():
        return redis

    monkeypatch.setattr(redis_client, "get_redis", mock_get_redis)
    monkeypatch.setattr(redis_ratelimit, "get_redis", mock_get_redis)

    from app.services.redis.ratelimit import get_rate_limit_info

    info = await get_rate_limit_info("test-client", limit=60, window_seconds=60)

    assert info["limit"] == 60
    assert info["remaining"] == 50  # 60 - 10
    assert info["reset_in"] == 45
    assert info["window_seconds"] == 60

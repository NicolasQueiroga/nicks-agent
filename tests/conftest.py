"""Pytest configuration and fixtures."""

import asyncio
import os
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient

os.environ["ENV"] = "development"
os.environ["API_KEY"] = "test-api-key"
os.environ["DATABASE_URL"] = "postgresql+asyncpg://postgres:postgres@localhost:5432/nicks_api_test"
os.environ["REDIS_URL"] = "redis://localhost:6379/1"


@pytest.fixture(scope="session")
def event_loop():
    """Create event loop for async tests."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def api_key() -> str:
    """Test API key."""
    return "test-api-key"


@pytest.fixture
def auth_headers(api_key: str) -> dict[str, str]:
    """Headers with API key for authenticated requests."""
    return {"X-API-Key": api_key}


@pytest.fixture
def mock_redis():
    """Mock Redis client."""
    redis = AsyncMock()
    redis.ping = AsyncMock(return_value=True)
    redis.get = AsyncMock(return_value=None)
    redis.set = AsyncMock(return_value=True)
    redis.setex = AsyncMock()
    redis.delete = AsyncMock(return_value=1)
    redis.exists = AsyncMock(return_value=0)
    redis.incr = AsyncMock(return_value=1)
    redis.expire = AsyncMock()
    redis.ttl = AsyncMock(return_value=60)
    redis.eval = AsyncMock(return_value=0)
    redis.xadd = AsyncMock(return_value="1234567890-0")
    redis.xread = AsyncMock(return_value=[])
    redis.rpush = AsyncMock()
    redis.lpush = AsyncMock()
    redis.llen = AsyncMock(return_value=0)
    redis.lrem = AsyncMock(return_value=0)
    redis.ltrim = AsyncMock()
    redis.lrange = AsyncMock(return_value=[])
    redis.info = AsyncMock(return_value={"keyspace_hits": 0, "keyspace_misses": 0})
    redis.pipeline = MagicMock()

    # Pipeline mock
    pipe = AsyncMock()
    pipe.incr = AsyncMock()
    pipe.expire = AsyncMock()
    pipe.rpush = AsyncMock()
    pipe.ltrim = AsyncMock()
    pipe.delete = AsyncMock()
    pipe.execute = AsyncMock(return_value=[1, True])
    pipe.__aenter__ = AsyncMock(return_value=pipe)
    pipe.__aexit__ = AsyncMock()
    redis.pipeline.return_value = pipe

    return redis


@pytest.fixture
def mock_db():
    """Mock database session."""
    db = AsyncMock()
    db.execute = AsyncMock()
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()
    db.add = MagicMock()
    return db


@pytest.fixture
async def app_with_mocks(mock_redis, _mock_db, monkeypatch):
    """
    Create app with mocked dependencies.

    Use this for unit tests that don't need real DB/Redis.
    """
    from app.main import create_app

    # Mock Redis initialization
    async def mock_init_redis():
        return mock_redis

    async def mock_get_redis():
        return mock_redis

    from app.services.redis import client as redis_client_mod

    monkeypatch.setattr(redis_client_mod, "init_redis", mock_init_redis)
    monkeypatch.setattr(redis_client_mod, "get_redis", mock_get_redis)
    monkeypatch.setattr(redis_client_mod, "_redis", mock_redis)

    app = create_app()
    return app


@pytest.fixture
async def client(app_with_mocks, auth_headers) -> AsyncGenerator[AsyncClient, None]:
    """Async HTTP client for testing."""
    async with AsyncClient(
        transport=ASGITransport(app=app_with_mocks),
        base_url="http://test",
        headers=auth_headers,
    ) as ac:
        yield ac


@pytest.fixture
def sync_client(api_key: str) -> TestClient:
    """
    Synchronous test client.

    Note: Only use for tests that don't need async DB/Redis operations.
    """
    from app.main import app

    return TestClient(app, headers={"X-API-Key": api_key})

"""Tests for thread endpoints."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.core.config import settings


class MockThread:
    """Mock Thread model for testing."""

    def __init__(self, id=None, title=None, user_id=None, is_main=False):
        self.id = id or str(uuid4())
        self.title = title
        self.user_id = user_id
        self.is_main = is_main
        self.created_at = datetime.now(UTC)
        self.updated_at = datetime.now(UTC)


@pytest.mark.asyncio
async def test_create_thread_success(mock_db, mock_redis, monkeypatch):
    """Test successful thread creation."""
    # Setup mock
    mock_thread = MockThread(title="Test Thread")

    async def mock_flush():
        pass

    async def mock_refresh(obj):
        obj.id = mock_thread.id
        obj.created_at = mock_thread.created_at
        obj.updated_at = mock_thread.updated_at

    mock_db.flush = mock_flush
    mock_db.refresh = mock_refresh

    # Mock dependencies
    from app.db import session as db_session
    from app.services.redis import client as redis_client

    async def mock_get_db():
        yield mock_db
        await mock_db.commit()

    async def mock_get_redis():
        return mock_redis

    monkeypatch.setattr(db_session, "get_db", mock_get_db)
    monkeypatch.setattr(redis_client, "_redis", mock_redis)
    monkeypatch.setattr(redis_client, "get_redis", mock_get_redis)

    # Import after patching
    from app.api.routes.threads import create_thread
    from app.schemas import CreateThreadRequest

    request = CreateThreadRequest(title="Test Thread")
    # Use admin key (settings.api_key) so user=None (admin mode)
    result = await create_thread(request, mock_db, settings.api_key, user=None)

    assert result.title == "Test Thread"
    assert result.id is not None
    mock_db.add.assert_called_once()


@pytest.mark.asyncio
async def test_create_thread_without_title(mock_db, mock_redis, monkeypatch):
    """Test creating thread without title."""
    mock_thread = MockThread()

    async def mock_flush():
        pass

    async def mock_refresh(obj):
        obj.id = mock_thread.id
        obj.created_at = mock_thread.created_at
        obj.updated_at = mock_thread.updated_at

    mock_db.flush = mock_flush
    mock_db.refresh = mock_refresh

    from app.services.redis import client as redis_client

    async def mock_get_redis():
        return mock_redis

    monkeypatch.setattr(redis_client, "_redis", mock_redis)
    monkeypatch.setattr(redis_client, "get_redis", mock_get_redis)

    from app.api.routes.threads import create_thread
    from app.schemas import CreateThreadRequest

    request = CreateThreadRequest()
    # Use admin key (settings.api_key) so user=None (admin mode)
    result = await create_thread(request, mock_db, settings.api_key, user=None)

    assert result.title is None
    assert result.id is not None


@pytest.mark.asyncio
async def test_get_thread_success(mock_db):
    """Test getting a thread by ID."""
    mock_thread = MockThread(id="test-thread-id", title="Found Thread")

    # Mock the database query result
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = mock_thread
    mock_db.execute = AsyncMock(return_value=mock_result)

    from app.api.routes.threads import get_thread

    # Use admin key (settings.api_key) so user=None (admin mode)
    result = await get_thread("test-thread-id", mock_db, settings.api_key, user=None)

    assert result.id == "test-thread-id"
    assert result.title == "Found Thread"


@pytest.mark.asyncio
async def test_get_thread_not_found(mock_db):
    """Test getting a non-existent thread."""
    # Mock empty result
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = None
    mock_db.execute = AsyncMock(return_value=mock_result)

    from fastapi import HTTPException

    from app.api.routes.threads import get_thread

    with pytest.raises(HTTPException) as exc_info:
        # Use admin key (settings.api_key) so user=None (admin mode)
        await get_thread("non-existent-id", mock_db, settings.api_key, user=None)

    assert exc_info.value.status_code == 404
    assert "not found" in exc_info.value.detail.lower()

"""Tests for message endpoints."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest


class MockThread:
    """Mock Thread model."""

    def __init__(self, id=None):
        self.id = id or str(uuid4())


class MockMessage:
    """Mock Message model."""

    def __init__(self, thread_id, role="user", content="Test"):
        self.id = str(uuid4())
        self.thread_id = thread_id
        self.role = role
        self.content = content
        self.created_at = datetime.now(UTC)
        self.metadata_ = None


class MockRun:
    """Mock Run model."""

    def __init__(self, thread_id):
        self.id = str(uuid4())
        self.thread_id = thread_id
        self.status = "queued"
        self.created_at = datetime.now(UTC)
        self.started_at = None
        self.finished_at = None
        self.error = None
        self.metadata_ = {}


@pytest.mark.asyncio
async def test_create_message_success(mock_db, mock_redis, monkeypatch):
    """Test successful message creation with run."""
    thread_id = str(uuid4())
    mock_thread = MockThread(id=thread_id)
    mock_message = MockMessage(thread_id, "user", "Hello, assistant!")
    mock_run = MockRun(thread_id)

    # Mock DB queries
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = mock_thread
    mock_db.execute = AsyncMock(return_value=mock_result)

    def mock_add(obj):
        # Simulate DB setting server defaults on add
        if hasattr(obj, "role"):  # It's a message
            obj.id = mock_message.id
            obj.created_at = mock_message.created_at
        elif hasattr(obj, "status"):  # It's a run
            obj.id = mock_run.id
            obj.created_at = mock_run.created_at

    async def mock_flush():
        pass

    async def mock_refresh(obj):
        pass

    async def mock_commit():
        pass

    mock_db.add = mock_add
    mock_db.flush = mock_flush
    mock_db.refresh = mock_refresh
    mock_db.commit = mock_commit

    # Mock Redis
    from app.services import redis_client, redis_memory

    async def mock_get_redis():
        return mock_redis

    monkeypatch.setattr(redis_client, "_redis", mock_redis)
    monkeypatch.setattr(redis_client, "get_redis", mock_get_redis)

    # Mock the sync function
    monkeypatch.setattr(
        redis_memory, "sync_message_to_memory", AsyncMock()
    )

    # Mock the background task
    with patch("app.api.routes.messages.start_generation_task") as mock_start:
        mock_start.return_value = MagicMock()

        from app.api.routes.messages import create_message
        from app.schemas import CreateMessageRequest

        request = CreateMessageRequest(content="Hello, assistant!", role="user")
        result = await create_message(thread_id, request, mock_db, "test-api-key")

        assert result.message.content == "Hello, assistant!"
        assert result.message.role == "user"
        assert result.run.status == "queued"
        mock_start.assert_called_once()


@pytest.mark.asyncio
async def test_create_message_thread_not_found(mock_db):
    """Test message creation with non-existent thread."""
    # Mock empty result
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = None
    mock_db.execute = AsyncMock(return_value=mock_result)

    from fastapi import HTTPException

    from app.api.routes.messages import create_message
    from app.schemas import CreateMessageRequest

    request = CreateMessageRequest(content="Hello!", role="user")

    with pytest.raises(HTTPException) as exc_info:
        await create_message("non-existent-thread", request, mock_db, "test-api-key")

    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_list_messages(mock_db):
    """Test listing messages in a thread."""
    thread_id = str(uuid4())

    # Mock thread exists check
    thread_result = MagicMock()
    thread_result.scalar_one_or_none.return_value = thread_id

    # Mock messages result
    messages = [
        MockMessage(thread_id, "user", "Hello"),
        MockMessage(thread_id, "assistant", "Hi there!"),
    ]
    messages_result = MagicMock()
    messages_result.scalars.return_value.all.return_value = messages

    # Return different results for different queries
    mock_db.execute = AsyncMock(side_effect=[thread_result, messages_result])

    from app.api.routes.messages import list_messages

    result = await list_messages(thread_id, mock_db, "test-api-key")

    assert len(result) == 2
    assert result[0].role == "user"
    assert result[1].role == "assistant"

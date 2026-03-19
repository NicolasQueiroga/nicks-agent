"""Tests for message endpoints."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.config import settings


class MockThread:
    """Mock Thread model."""

    def __init__(self, id=None, user_id=None):
        self.id = id or str(uuid4())
        self.user_id = user_id


class MockMessage:
    """Mock Message model."""

    def __init__(self, thread_id, role="user", content="Test", status="completed"):
        self.id = str(uuid4())
        self.thread_id = thread_id
        self.role = role
        self.content = content
        self.status = status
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
async def test_create_message_simple_uses_main_thread(mock_db, monkeypatch):
    """Test simple /v1/messages endpoint uses main thread by default."""
    from starlette.requests import Request

    from app.api.routes import messages as messages_routes
    from app.schemas import (
        CreateMessageRequest,
        CreateMessageResponse,
        MessageResponse,
        RunResponse,
    )

    # Mock user and main thread
    user = MagicMock()
    user.id = "user-123"
    mock_thread = MockThread(id="thread-main", user_id=user.id)

    monkeypatch.setattr(
        messages_routes,
        "get_user_main_thread",
        AsyncMock(return_value=mock_thread),
    )

    now = datetime.now(UTC)
    expected_response = CreateMessageResponse(
        message=MessageResponse(
            id="msg-1",
            thread_id=mock_thread.id,
            role="user",
            content="Hello",
            created_at=now,
            metadata=None,
        ),
        run=RunResponse(
            id="run-1",
            thread_id=mock_thread.id,
            status="queued",
            created_at=now,
            started_at=None,
            finished_at=None,
            error=None,
            metadata=None,
        ),
    )

    async def mock_create_internal(thread_id, _payload, _db, user_param, _idempotency_key):
        assert thread_id == mock_thread.id
        assert user_param == user
        return expected_response

    monkeypatch.setattr(
        messages_routes,
        "_create_message_internal",
        AsyncMock(side_effect=mock_create_internal),
    )

    payload = CreateMessageRequest(content="Hello", role="user")
    http_request = Request({"type": "http", "headers": []})

    result = await messages_routes.create_message_simple(
        payload,
        mock_db,
        settings.api_key,
        user,
        http_request,
        stream=False,
        idempotency_key=None,
    )

    assert result == expected_response


@pytest.mark.asyncio
async def test_list_messages_simple_uses_main_thread(mock_db, monkeypatch):
    """Test simple /v1/messages list uses main thread by default."""
    from app.api.routes import messages as messages_routes
    from app.schemas import MessageResponse

    # Mock user and main thread
    user = MagicMock()
    user.id = "user-456"
    mock_thread = MockThread(id="thread-main", user_id=user.id)

    monkeypatch.setattr(
        messages_routes,
        "get_user_main_thread",
        AsyncMock(return_value=mock_thread),
    )

    expected_messages = [
        MessageResponse(
            id="msg-1",
            thread_id=mock_thread.id,
            role="user",
            content="Hello",
            created_at=datetime.now(UTC),
            metadata=None,
        )
    ]

    async def mock_list_messages(thread_id, _db, _api_key, user_param, _limit, _offset):
        assert thread_id == mock_thread.id
        assert user_param == user
        return expected_messages

    monkeypatch.setattr(
        messages_routes,
        "list_messages",
        AsyncMock(side_effect=mock_list_messages),
    )

    result = await messages_routes.list_messages_simple(
        mock_db,
        settings.api_key,
        user,
    )

    assert result == expected_messages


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
            obj.status = mock_message.status
        if (
            hasattr(obj, "status") and hasattr(obj, "thread_id") and not hasattr(obj, "role")
        ):  # It's a run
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
    mock_db.scalar = AsyncMock(return_value=0)  # backpressure: 0 active runs

    # Mock Redis
    from app.services.redis import client as redis_client
    from app.services.redis import memory as redis_memory
    from app.services.runs import lock as run_lock

    async def mock_get_redis():
        return mock_redis

    monkeypatch.setattr(redis_client, "_redis", mock_redis)
    monkeypatch.setattr(redis_client, "get_redis", mock_get_redis)

    # Mock the sync function
    monkeypatch.setattr(redis_memory, "sync_message_to_memory", AsyncMock())

    # Mock run_lock functions
    monkeypatch.setattr(run_lock, "check_idempotency", AsyncMock(return_value=(False, None, None)))
    monkeypatch.setattr(run_lock, "acquire_run_lock", AsyncMock(return_value=True))
    monkeypatch.setattr(run_lock, "store_idempotency", AsyncMock())

    # Mock the background task
    with patch("app.api.routes.messages.start_generation_task") as mock_start:
        mock_start.return_value = MagicMock()

        from app.api.routes.messages import create_message
        from app.schemas import CreateMessageRequest

        request = CreateMessageRequest(content="Hello, assistant!", role="user")
        # Use admin key (settings.api_key) so user=None (admin mode)
        result = await create_message(
            thread_id, request, mock_db, settings.api_key, user=None, idempotency_key=None
        )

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
        # Use admin key (settings.api_key) so user=None (admin mode)
        await create_message("non-existent-thread", request, mock_db, settings.api_key, user=None)

    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_list_messages(mock_db):
    """Test listing messages in a thread."""
    thread_id = str(uuid4())
    mock_thread = MockThread(id=thread_id)

    # Mock thread exists check - now returns full thread for access check
    thread_result = MagicMock()
    thread_result.scalar_one_or_none.return_value = mock_thread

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

    # Use admin key (settings.api_key) so user=None (admin mode)
    result = await list_messages(thread_id, mock_db, settings.api_key, user=None)

    assert len(result) == 2
    assert result[0].role == "user"
    assert result[1].role == "assistant"

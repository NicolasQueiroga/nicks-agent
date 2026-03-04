"""Tests for SSE streaming functionality."""

import json
from unittest.mock import AsyncMock

import pytest


@pytest.mark.asyncio
async def test_emit_event(mock_redis, monkeypatch):
    """Test emitting an event to Redis stream."""
    from app.services.redis import client as redis_client
    from app.services.redis import events as redis_events

    async def mock_get_redis():
        return mock_redis

    monkeypatch.setattr(redis_client, "_redis", mock_redis)
    monkeypatch.setattr(redis_client, "get_redis", mock_get_redis)
    monkeypatch.setattr(redis_events, "get_redis", mock_get_redis)

    from app.services.redis.events import emit_event

    entry_id = await emit_event(
        run_id="test-run-id",
        event_type="assistant.token",
        data={"token": "Hello"},
        seq=1,
    )

    assert entry_id == "1234567890-0"
    mock_redis.xadd.assert_called_once()

    # Check the call arguments
    call_args = mock_redis.xadd.call_args
    assert call_args[0][0] == "run:test-run-id:events"


@pytest.mark.asyncio
async def test_read_events_empty(mock_redis, monkeypatch):
    """Test reading events when stream is empty."""
    from app.services.redis import client as redis_client
    from app.services.redis import events as redis_events

    mock_redis.xread = AsyncMock(return_value=[])

    async def mock_get_redis():
        return mock_redis

    monkeypatch.setattr(redis_client, "_redis", mock_redis)
    monkeypatch.setattr(redis_client, "get_redis", mock_get_redis)
    monkeypatch.setattr(redis_events, "get_redis", mock_get_redis)

    from app.services.redis.events import read_events

    events = await read_events("test-run-id")

    assert events == []


@pytest.mark.asyncio
async def test_read_events_with_data(mock_redis, monkeypatch):
    """Test reading events with data from stream."""
    from app.services.redis import client as redis_client
    from app.services.redis import events as redis_events

    # Mock stream response
    mock_redis.xread = AsyncMock(
        return_value=[
            [
                "run:test-run-id:events",
                [
                    ("1234-0", {"type": "assistant.token", "data": '{"token": "Hello"}'}),
                    ("1234-1", {"type": "assistant.token", "data": '{"token": " world"}'}),
                ],
            ]
        ]
    )

    async def mock_get_redis():
        return mock_redis

    monkeypatch.setattr(redis_client, "_redis", mock_redis)
    monkeypatch.setattr(redis_client, "get_redis", mock_get_redis)
    monkeypatch.setattr(redis_events, "get_redis", mock_get_redis)

    from app.services.redis.events import read_events

    events = await read_events("test-run-id")

    assert len(events) == 2
    assert events[0][0] == "1234-0"
    assert events[0][1]["type"] == "assistant.token"


@pytest.mark.asyncio
async def test_stream_key_format():
    """Test the stream key formatting."""
    from app.services.redis.events import _run_stream_key

    key = _run_stream_key("my-run-123")
    assert key == "run:my-run-123:events"


@pytest.mark.asyncio
async def test_delete_stream(mock_redis, monkeypatch):
    """Test deleting a stream."""
    from app.services.redis import client as redis_client
    from app.services.redis import events as redis_events

    async def mock_get_redis():
        return mock_redis

    monkeypatch.setattr(redis_client, "_redis", mock_redis)
    monkeypatch.setattr(redis_client, "get_redis", mock_get_redis)
    monkeypatch.setattr(redis_events, "get_redis", mock_get_redis)

    mock_redis.delete = AsyncMock()

    from app.services.redis.events import delete_stream

    await delete_stream("test-run-id")

    mock_redis.delete.assert_called_once_with("run:test-run-id:events")


def test_sse_event_format():
    """Test SSE event format generation."""
    # Simulate what the SSE endpoint produces
    entry_id = "1234567890-0"
    event_type = "assistant.token"
    event_data = {"token": "Hello"}

    lines = [
        f"id: {entry_id}\n",
        f"event: {event_type}\n",
        f"data: {json.dumps(event_data)}\n\n",
    ]

    output = "".join(lines)

    assert "id: 1234567890-0" in output
    assert "event: assistant.token" in output
    assert 'data: {"token": "Hello"}' in output
    assert output.endswith("\n\n")

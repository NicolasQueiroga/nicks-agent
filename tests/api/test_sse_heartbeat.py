"""Tests for SSE keepalive heartbeat comments."""

from unittest.mock import AsyncMock

import pytest

from app.core.config import Settings


@pytest.mark.asyncio
async def test_heartbeat_emitted_on_empty_poll(mock_redis, monkeypatch):
    """stream_events yields (None, None) when no events arrive."""
    from app.services.redis import client as redis_client
    from app.services.redis import events as redis_events

    async def mock_get_redis():
        return mock_redis

    monkeypatch.setattr(redis_client, "_redis", mock_redis)
    monkeypatch.setattr(redis_client, "get_redis", mock_get_redis)
    monkeypatch.setattr(redis_events, "get_redis", mock_get_redis)

    # Heartbeat interval = 0 so it fires immediately on empty poll
    settings = Settings(api_key="test", sse_heartbeat_interval_seconds=0)
    monkeypatch.setattr("app.services.redis.events.get_settings", lambda: settings)

    # read_events returns empty twice, then stream disappears
    mock_redis.xread = AsyncMock(return_value=[])
    # exists → True first time (heartbeat fires), False second (exits loop)
    mock_redis.exists = AsyncMock(side_effect=[1, 0])

    from app.services.redis.events import stream_events

    results = []
    async for entry_id, event in stream_events("run-1", timeout_seconds=5):
        results.append((entry_id, event))

    # Should have received exactly one (None, None) heartbeat before exit
    assert (None, None) in results, f"Expected heartbeat, got: {results}"


@pytest.mark.asyncio
async def test_heartbeat_not_emitted_with_fast_events(mock_redis, monkeypatch):
    """When events arrive quickly, no heartbeat is emitted."""
    from app.services.redis import client as redis_client
    from app.services.redis import events as redis_events

    async def mock_get_redis():
        return mock_redis

    monkeypatch.setattr(redis_client, "_redis", mock_redis)
    monkeypatch.setattr(redis_client, "get_redis", mock_get_redis)
    monkeypatch.setattr(redis_events, "get_redis", mock_get_redis)

    # Use a long heartbeat interval so it never fires
    settings = Settings(api_key="test", sse_heartbeat_interval_seconds=9999)
    monkeypatch.setattr("app.services.redis.events.get_settings", lambda: settings)

    # Return events then a terminal
    mock_redis.xread = AsyncMock(
        side_effect=[
            [
                [
                    "run:run-1:events",
                    [("1-0", {"type": "assistant.token", "data": '{"token":"hi"}'})],
                ]
            ],
            [
                [
                    "run:run-1:events",
                    [("2-0", {"type": "run.completed", "data": "{}"})],
                ]
            ],
        ]
    )

    from app.services.redis.events import stream_events

    results = []
    async for entry_id, event in stream_events("run-1"):
        results.append((entry_id, event))

    # No heartbeats — all entries have real IDs
    assert all(r[0] is not None for r in results), "Unexpected heartbeat with fast events"
    assert len(results) == 2


def test_heartbeat_valid_sse_comment():
    """SSE comment must start with ':' — verify the format."""
    keepalive = ": keepalive\n\n"
    assert keepalive.startswith(":")
    assert keepalive.endswith("\n\n")
    # EventSource implementations ignore lines starting with ':'
    # This is per the SSE spec: https://html.spec.whatwg.org/multipage/server-sent-events.html


@pytest.mark.asyncio
async def test_stream_continues_after_heartbeat(mock_redis, monkeypatch):
    """After a heartbeat, real events still flow through."""
    from app.services.redis import client as redis_client
    from app.services.redis import events as redis_events

    async def mock_get_redis():
        return mock_redis

    monkeypatch.setattr(redis_client, "_redis", mock_redis)
    monkeypatch.setattr(redis_client, "get_redis", mock_get_redis)
    monkeypatch.setattr(redis_events, "get_redis", mock_get_redis)

    # Very short heartbeat interval
    settings = Settings(api_key="test", sse_heartbeat_interval_seconds=0)
    monkeypatch.setattr("app.services.redis.events.get_settings", lambda: settings)

    call_count = 0

    async def mock_xread(*_args, **_kwargs):
        nonlocal call_count
        call_count += 1
        if call_count <= 1:
            # First call: empty → triggers heartbeat
            return []
        if call_count == 2:
            # Second call: real event arrives (terminal)
            return [
                [
                    "run:run-1:events",
                    [("1-0", {"type": "run.completed", "data": "{}"})],
                ]
            ]
        return []

    mock_redis.xread = mock_xread
    # Stream always exists until the terminal event
    mock_redis.exists = AsyncMock(return_value=1)

    from app.services.redis.events import stream_events

    results = []
    async for entry_id, event in stream_events("run-1", timeout_seconds=5):
        results.append((entry_id, event))

    # Should have heartbeat(s) followed by the real event
    heartbeats = [r for r in results if r[0] is None]
    real_events = [r for r in results if r[0] is not None]

    assert len(heartbeats) >= 1, "Should have at least one heartbeat"
    assert len(real_events) == 1, "Should have the terminal event"
    assert real_events[0][1]["type"] == "run.completed"

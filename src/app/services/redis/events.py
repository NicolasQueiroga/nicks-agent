"""Redis Streams for SSE event coordination with DB fallback."""

import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.json import json_dumps, json_loads
from app.core.logging import get_logger
from app.services.redis.client import get_redis

logger = get_logger(__name__)


def _run_stream_key(run_id: str) -> str:
    """Get the Redis Stream key for a run's events."""
    return f"run:{run_id}:events"


async def emit_event(
    run_id: str,
    event_type: str,
    data: dict[str, Any] | None = None,
    seq: int | None = None,
) -> str:
    """
    Emit an event to the Redis Stream for a run.

    Args:
        run_id: The run identifier
        event_type: The event type (e.g., 'run.created', 'assistant.token')
        data: Optional event data
        seq: Optional sequence number

    Returns:
        The Redis Stream entry ID
    """
    redis = await get_redis()
    settings = get_settings()
    stream_key = _run_stream_key(run_id)

    event = {
        "type": event_type,
        "data": json_dumps(data) if data else "{}",
        "timestamp": datetime.now(UTC).isoformat(),
    }
    if seq is not None:
        event["seq"] = str(seq)

    entry_id = await redis.xadd(
        stream_key, event, maxlen=settings.redis_stream_maxlen, approximate=True
    )

    # Two-tier TTL: safety TTL on first event, shorter TTL on terminal events
    if event_type == "run.created":
        await redis.expire(stream_key, settings.redis_stream_safety_ttl_seconds)
    elif event_type in ("run.completed", "run.failed", "error"):
        await redis.expire(stream_key, settings.redis_stream_ttl_seconds)

    # Suppress per-token debug logs — too noisy at scale (~200 lines/run)
    if not event_type.endswith(".token") and event_type != "run.thinking_step":
        logger.debug("event_emitted", run_id=run_id, type=event_type, entry_id=entry_id)
    return entry_id


async def emit_events_batch(
    run_id: str,
    events: list[tuple[str, dict[str, Any] | None, int | None]],
) -> None:
    """
    Emit multiple events to a Redis Stream in a single pipeline.

    Avoids N sequential round trips for lifecycle events emitted
    before the first token (run.created, run.started, llm.request, etc.).

    Args:
        run_id: The run identifier
        events: List of (event_type, data, seq) tuples
    """
    redis = await get_redis()
    settings = get_settings()
    stream_key = _run_stream_key(run_id)

    async with redis.pipeline(transaction=False) as pipe:
        set_safety_ttl = False
        set_completion_ttl = False

        for event_type, data, seq in events:
            entry: dict[str, str] = {
                "type": event_type,
                "data": json_dumps(data) if data else "{}",
                "timestamp": datetime.now(UTC).isoformat(),
            }
            if seq is not None:
                entry["seq"] = str(seq)

            await pipe.xadd(
                stream_key, entry, maxlen=settings.redis_stream_maxlen, approximate=True
            )

            if event_type == "run.created":
                set_safety_ttl = True
            elif event_type in ("run.completed", "run.failed", "error"):
                set_completion_ttl = True

        # Set TTL once (safety or completion)
        if set_completion_ttl:
            await pipe.expire(stream_key, settings.redis_stream_ttl_seconds)
        elif set_safety_ttl:
            await pipe.expire(stream_key, settings.redis_stream_safety_ttl_seconds)

        await pipe.execute()

    # Log non-token events
    for event_type, _data, _seq in events:
        if not event_type.endswith(".token") and event_type != "run.thinking_step":
            logger.debug("event_emitted_batch", run_id=run_id, type=event_type)


async def read_events(
    run_id: str,
    last_id: str = "0-0",
    block_ms: int = 5000,
    count: int = 100,
) -> list[tuple[str, dict[str, str]]]:
    """
    Read events from a run's Redis Stream.

    Args:
        run_id: The run identifier
        last_id: Read events after this ID (default: from beginning)
        block_ms: Block timeout in milliseconds (0 = no block)
        count: Maximum number of events to read

    Returns:
        List of (entry_id, event_data) tuples
    """
    redis = await get_redis()
    stream_key = _run_stream_key(run_id)

    # XREAD returns: [[stream_name, [(id, data), ...]]]
    result = await redis.xread({stream_key: last_id}, block=block_ms, count=count)

    if not result:
        return []

    # Extract events from the nested structure
    events = []
    for _stream_name, entries in result:
        for entry_id, data in entries:
            events.append((entry_id, data))

    return events


async def stream_events(
    run_id: str,
    last_id: str = "0-0",
    block_ms: int = 5000,
    timeout_seconds: int = 300,
) -> AsyncIterator[tuple[str | None, dict[str, Any] | None]]:
    """Stream events from a run's Redis Stream as an async iterator.

    Yields events as they become available, blocking between reads.
    Stops when a terminal event is received (run.completed, run.failed, error).

    Periodically yields ``(None, None)`` as a **heartbeat** sentinel so
    the SSE layer can emit ``: keepalive`` comments and prevent proxy
    idle-timeout disconnections.

    Args:
        run_id: The run identifier
        last_id: Start reading after this ID
        block_ms: Block timeout per read in milliseconds
        timeout_seconds: Overall timeout in seconds

    Yields:
        Tuples of (entry_id, parsed_event_data) for real events, or
        (None, None) for heartbeat signals.
    """
    redis = await get_redis()
    stream_key = _run_stream_key(run_id)
    current_id = last_id

    start_time = time.monotonic()
    last_event_time = start_time
    heartbeat_interval = float(get_settings().sse_heartbeat_interval_seconds)
    terminal_events = {"run.completed", "run.failed", "error"}

    while True:
        # Check overall timeout
        elapsed = time.monotonic() - start_time
        if elapsed > timeout_seconds:
            logger.warning("event_stream_timeout", run_id=run_id, elapsed=elapsed)
            break

        events = await read_events(run_id, last_id=current_id, block_ms=block_ms, count=50)

        if not events:
            # Emit heartbeat if enough time has passed since last event
            if time.monotonic() - last_event_time >= heartbeat_interval:
                yield None, None
                last_event_time = time.monotonic()

            # Check if stream exists but is empty (run might have completed)
            exists = await redis.exists(stream_key)
            if not exists:
                logger.debug("event_stream_not_found", run_id=run_id)
                break
            continue

        for entry_id, raw_data in events:
            current_id = entry_id
            last_event_time = time.monotonic()

            # Parse the event data
            event_type = raw_data.get("type", "unknown")
            data_str = raw_data.get("data", "{}")
            try:
                data = json_loads(data_str)
            except Exception:
                data = {"raw": data_str}

            event = {
                "id": entry_id,
                "type": event_type,
                "data": data,
                "timestamp": raw_data.get("timestamp"),
            }
            if "seq" in raw_data:
                event["seq"] = int(raw_data["seq"])

            yield entry_id, event

            # Check for terminal events
            if event_type in terminal_events:
                logger.debug("event_stream_terminal", run_id=run_id, type=event_type)
                return


async def cleanup_stream(run_id: str, max_age_seconds: int = 3600) -> None:
    """
    Clean up old events from a run's stream.

    Args:
        run_id: The run identifier
        max_age_seconds: Delete events older than this
    """
    redis = await get_redis()
    stream_key = _run_stream_key(run_id)

    # Calculate the minimum timestamp
    min_timestamp = int((datetime.now(UTC).timestamp() - max_age_seconds) * 1000)
    min_id = f"{min_timestamp}-0"

    # XTRIM with MINID
    deleted = await redis.xtrim(stream_key, minid=min_id)
    if deleted > 0:
        logger.debug("event_stream_trimmed", run_id=run_id, deleted=deleted)


async def delete_stream(run_id: str) -> None:
    """
    Delete a run's event stream entirely.

    Args:
        run_id: The run identifier
    """
    redis = await get_redis()
    stream_key = _run_stream_key(run_id)
    await redis.delete(stream_key)
    logger.debug("event_stream_deleted", run_id=run_id)


async def get_events_from_db(
    db: AsyncSession,
    run_id: str,
    after_seq: int = 0,
) -> list[dict[str, Any]]:
    """
    Get events from the database for replay.

    Used when Redis stream is expired/unavailable.

    Args:
        db: Database session
        run_id: The run identifier
        after_seq: Only return events with seq > this value

    Returns:
        List of events with id, type, data, seq, timestamp
    """
    from app.db.models import RunEvent

    result = await db.execute(
        select(RunEvent)
        .where(RunEvent.run_id == run_id)
        .where(RunEvent.seq > after_seq)
        .order_by(RunEvent.seq)
    )
    events = result.scalars().all()

    return [
        {
            "id": f"db-{event.id}",
            "type": event.type,
            "data": event.data or {},
            "seq": event.seq,
            "timestamp": event.created_at.isoformat() if event.created_at else None,
        }
        for event in events
    ]


async def stream_exists(run_id: str) -> bool:
    """
    Check if a Redis stream exists for a run.

    Args:
        run_id: The run identifier

    Returns:
        True if the stream exists
    """
    redis = await get_redis()
    stream_key = _run_stream_key(run_id)
    return await redis.exists(stream_key) > 0

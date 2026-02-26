"""Redis Streams for SSE event coordination."""

import json
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any

from app.core.logging import get_logger
from app.services.redis_client import get_redis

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
    stream_key = _run_stream_key(run_id)

    event = {
        "type": event_type,
        "data": json.dumps(data) if data else "{}",
        "timestamp": datetime.utcnow().isoformat(),
    }
    if seq is not None:
        event["seq"] = str(seq)

    entry_id = await redis.xadd(stream_key, event)
    logger.debug("event_emitted", run_id=run_id, type=event_type, entry_id=entry_id)
    return entry_id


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
) -> AsyncIterator[tuple[str, dict[str, Any]]]:
    """
    Stream events from a run's Redis Stream as an async iterator.

    Yields events as they become available, blocking between reads.
    Stops when a terminal event is received (run.completed, run.failed, error).

    Args:
        run_id: The run identifier
        last_id: Start reading after this ID
        block_ms: Block timeout per read in milliseconds
        timeout_seconds: Overall timeout in seconds

    Yields:
        Tuples of (entry_id, parsed_event_data)
    """
    redis = await get_redis()
    stream_key = _run_stream_key(run_id)
    current_id = last_id

    import asyncio

    start_time = asyncio.get_event_loop().time()
    terminal_events = {"run.completed", "run.failed", "error"}

    while True:
        # Check overall timeout
        elapsed = asyncio.get_event_loop().time() - start_time
        if elapsed > timeout_seconds:
            logger.warning("event_stream_timeout", run_id=run_id, elapsed=elapsed)
            break

        events = await read_events(run_id, last_id=current_id, block_ms=block_ms, count=50)

        if not events:
            # Check if stream exists but is empty (run might have completed)
            exists = await redis.exists(stream_key)
            if not exists:
                logger.debug("event_stream_not_found", run_id=run_id)
                break
            continue

        for entry_id, raw_data in events:
            current_id = entry_id

            # Parse the event data
            event_type = raw_data.get("type", "unknown")
            data_str = raw_data.get("data", "{}")
            try:
                data = json.loads(data_str)
            except json.JSONDecodeError:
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
    min_timestamp = int((datetime.utcnow().timestamp() - max_age_seconds) * 1000)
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

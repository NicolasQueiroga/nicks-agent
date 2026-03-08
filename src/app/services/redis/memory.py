"""Redis short-term memory for conversation context."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.json import json_dumps, json_loads
from app.core.logging import get_logger
from app.db.models import Message
from app.services.redis.client import get_redis

logger = get_logger(__name__)


def _thread_memory_key(thread_id: str) -> str:
    """Get the Redis key for a thread's short-term memory."""
    return f"thread:{thread_id}:recent"


async def push_message(
    thread_id: str,
    message: dict[str, Any],
    max_messages: int | None = None,
) -> None:
    """
    Push a message to the thread's short-term memory.

    Maintains a fixed-size list of recent messages.

    Args:
        thread_id: The thread identifier
        message: Message dict with role, content, etc.
        max_messages: Maximum messages to keep (default: from settings)
    """
    redis = await get_redis()
    key = _thread_memory_key(thread_id)
    max_messages = max_messages or settings.short_term_memory_size

    # Serialize message
    serialized = json_dumps(message)

    # Push to list and trim in a pipeline
    async with redis.pipeline(transaction=True) as pipe:
        await pipe.rpush(key, serialized)
        await pipe.ltrim(key, -max_messages, -1)  # Keep only last N messages
        await pipe.expire(key, 86400)  # Expire after 24 hours of inactivity
        await pipe.execute()

    logger.debug("memory_push", thread_id=thread_id, role=message.get("role"))


async def get_recent_messages(
    thread_id: str,
    count: int | None = None,
) -> list[dict[str, Any]]:
    """
    Get recent messages from short-term memory.

    Args:
        thread_id: The thread identifier
        count: Number of messages to retrieve (default: all in memory)

    Returns:
        List of message dicts, oldest first
    """
    redis = await get_redis()
    key = _thread_memory_key(thread_id)

    if count:
        messages = await redis.lrange(key, -count, -1)
    else:
        messages = await redis.lrange(key, 0, -1)

    return [json_loads(msg) for msg in messages]


async def get_or_load_messages(
    thread_id: str,
    db: AsyncSession,
    count: int | None = None,
) -> list[dict[str, Any]]:
    """
    Get messages from Redis, falling back to Postgres if empty.

    This ensures we always have context even if Redis was flushed.

    Args:
        thread_id: The thread identifier
        db: Database session for fallback
        count: Number of messages to retrieve

    Returns:
        List of message dicts
    """
    count = count or settings.short_term_memory_size

    # Try Redis first
    messages = await get_recent_messages(thread_id, count)
    if messages:
        logger.debug("memory_cache_hit", thread_id=thread_id, count=len(messages))
        return messages

    # Fallback to Postgres — only load columns needed for LLM prompt (avoids
    # transferring metadata_ and other large fields over the wire)
    logger.debug("memory_cache_miss", thread_id=thread_id)
    result = await db.execute(
        select(Message.id, Message.role, Message.content, Message.created_at)
        .where(Message.thread_id == thread_id)
        .order_by(Message.created_at.desc())
        .limit(count)
    )
    rows = result.all()

    # Convert to dicts and reverse to get chronological order
    messages = [
        {
            "id": row.id,
            "role": row.role,
            "content": row.content,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in reversed(rows)
    ]

    # Warm the cache if we got messages from DB
    if messages:
        redis = await get_redis()
        key = _thread_memory_key(thread_id)
        serialized = [json_dumps(m) for m in messages]

        async with redis.pipeline(transaction=True) as pipe:
            await pipe.delete(key)
            if serialized:
                await pipe.rpush(key, *serialized)
            await pipe.expire(key, 86400)
            await pipe.execute()

        logger.debug("memory_cache_warmed", thread_id=thread_id, count=len(messages))

    return messages


async def clear_thread_memory(thread_id: str) -> None:
    """
    Clear a thread's short-term memory.

    Args:
        thread_id: The thread identifier
    """
    redis = await get_redis()
    key = _thread_memory_key(thread_id)
    await redis.delete(key)
    logger.debug("memory_cleared", thread_id=thread_id)


async def sync_message_to_memory(
    thread_id: str,
    message_id: str,
    role: str,
    content: str,
) -> None:
    """
    Sync a single message to short-term memory.

    Called after persisting a message to Postgres.

    Args:
        thread_id: The thread identifier
        message_id: The message ID
        role: Message role
        content: Message content
    """
    message = {
        "id": message_id,
        "role": role,
        "content": content,
        "created_at": datetime.now(UTC).isoformat(),
    }
    await push_message(thread_id, message)

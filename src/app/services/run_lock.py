"""Run locking service for concurrent run protection.

Ensures only one run is active per thread at a time.
"""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Literal

from app.core.logging import get_logger
from app.services.redis_client import get_redis

logger = get_logger(__name__)

# Lock configuration
LOCK_PREFIX = "lock:thread:"
LOCK_SUFFIX = ":run"
DEFAULT_LOCK_TTL = 600  # 10 minutes max lock time (safety)
LOCK_ACQUIRE_TIMEOUT = 0.1  # Don't wait, fail fast

# Policy for handling concurrent runs
ConcurrentRunPolicy = Literal["reject", "queue", "cancel_previous"]

# Lua script: atomic check-and-delete (release only if we hold the lock)
_LUA_RELEASE_IF_OWNER = """
if redis.call("get", KEYS[1]) == ARGV[1] then
    return redis.call("del", KEYS[1])
else
    return 0
end
"""


def _lock_key(thread_id: str) -> str:
    """Get the Redis key for a thread's run lock."""
    return f"{LOCK_PREFIX}{thread_id}{LOCK_SUFFIX}"


async def acquire_run_lock(
    thread_id: str,
    run_id: str,
    ttl_seconds: int = DEFAULT_LOCK_TTL,
) -> bool:
    """
    Attempt to acquire a run lock for a thread.

    Args:
        thread_id: The thread to lock
        run_id: The run that wants the lock
        ttl_seconds: Lock expiry time (safety mechanism)

    Returns:
        True if lock acquired, False if another run holds the lock
    """
    redis = await get_redis()
    key = _lock_key(thread_id)

    # SET NX (only if not exists) with expiry
    acquired = await redis.set(key, run_id, nx=True, ex=ttl_seconds)

    if acquired:
        logger.debug("run_lock_acquired", thread_id=thread_id, run_id=run_id)
    else:
        # Check who holds the lock
        holder = await redis.get(key)
        logger.debug(
            "run_lock_denied",
            thread_id=thread_id,
            run_id=run_id,
            held_by=holder if holder else "unknown",
        )

    return bool(acquired)


async def release_run_lock(thread_id: str, run_id: str) -> bool:
    """
    Release a run lock (only if we hold it).

    Uses a Lua script for atomic check-and-delete.

    Args:
        thread_id: The thread to unlock
        run_id: The run releasing the lock

    Returns:
        True if lock released, False if we didn't hold it
    """
    redis = await get_redis()
    key = _lock_key(thread_id)

    result = await redis.eval(_LUA_RELEASE_IF_OWNER, 1, key, run_id)
    released = bool(result)

    if released:
        logger.debug("run_lock_released", thread_id=thread_id, run_id=run_id)
    else:
        logger.debug("run_lock_release_failed", thread_id=thread_id, run_id=run_id)

    return released


async def get_lock_holder(thread_id: str) -> str | None:
    """
    Get the run_id currently holding the lock.

    Args:
        thread_id: The thread to check

    Returns:
        The run_id holding the lock, or None if unlocked
    """
    redis = await get_redis()
    key = _lock_key(thread_id)
    holder = await redis.get(key)
    return holder if holder else None


async def force_release_lock(thread_id: str) -> bool:
    """
    Force release a lock (admin operation).

    Args:
        thread_id: The thread to unlock

    Returns:
        True if lock existed and was deleted
    """
    redis = await get_redis()
    key = _lock_key(thread_id)
    result = await redis.delete(key)
    logger.warning("run_lock_force_released", thread_id=thread_id)
    return bool(result)


@asynccontextmanager
async def run_lock(
    thread_id: str,
    run_id: str,
    ttl_seconds: int = DEFAULT_LOCK_TTL,
) -> AsyncGenerator[bool, None]:
    """
    Context manager for run locking.

    Usage:
        async with run_lock(thread_id, run_id) as acquired:
            if not acquired:
                raise HTTPException(409, "Another run is in progress")
            # Do work...

    Args:
        thread_id: The thread to lock
        run_id: The run acquiring the lock
        ttl_seconds: Lock expiry time

    Yields:
        True if lock acquired, False otherwise
    """
    acquired = await acquire_run_lock(thread_id, run_id, ttl_seconds)
    try:
        yield acquired
    finally:
        if acquired:
            await release_run_lock(thread_id, run_id)


# Idempotency key management
IDEMPOTENCY_PREFIX = "idempotency:"
IDEMPOTENCY_TTL = 86400  # 24 hours


async def check_idempotency(
    idempotency_key: str,
) -> tuple[bool, str | None, str | None]:
    """
    Check if an idempotency key has been used.

    Args:
        idempotency_key: The client-provided idempotency key

    Returns:
        Tuple of (is_duplicate, message_id, run_id) if duplicate,
        or (False, None, None) if new request
    """
    redis = await get_redis()
    key = f"{IDEMPOTENCY_PREFIX}{idempotency_key}"
    data = await redis.hgetall(key)

    if data:
        return (
            True,
            data.get("message_id") or None,
            data.get("run_id") or None,
        )
    return False, None, None


async def store_idempotency(
    idempotency_key: str,
    message_id: str,
    run_id: str,
    ttl_seconds: int = IDEMPOTENCY_TTL,
) -> None:
    """
    Store an idempotency key result.

    Args:
        idempotency_key: The client-provided idempotency key
        message_id: The created message ID
        run_id: The created run ID
        ttl_seconds: How long to remember this key
    """
    redis = await get_redis()
    key = f"{IDEMPOTENCY_PREFIX}{idempotency_key}"

    await redis.hset(key, mapping={"message_id": message_id, "run_id": run_id})
    await redis.expire(key, ttl_seconds)

    logger.debug(
        "idempotency_stored",
        idempotency_key=idempotency_key[:16] + "...",
        message_id=message_id,
        run_id=run_id,
    )


# Run cancellation
CANCEL_PREFIX = "cancel:run:"
CANCEL_TTL = 3600  # 1 hour


async def request_cancellation(run_id: str) -> bool:
    """
    Request cancellation of a run.

    Args:
        run_id: The run to cancel

    Returns:
        True if cancellation flag was set
    """
    redis = await get_redis()
    key = f"{CANCEL_PREFIX}{run_id}"
    await redis.set(key, "1", ex=CANCEL_TTL)
    logger.info("run_cancellation_requested", run_id=run_id)
    return True


async def is_cancellation_requested(run_id: str) -> bool:
    """
    Check if cancellation has been requested for a run.

    Args:
        run_id: The run to check

    Returns:
        True if cancellation was requested
    """
    redis = await get_redis()
    key = f"{CANCEL_PREFIX}{run_id}"
    result = await redis.get(key)
    return result is not None


async def clear_cancellation(run_id: str) -> None:
    """
    Clear the cancellation flag for a run.

    Args:
        run_id: The run to clear
    """
    redis = await get_redis()
    key = f"{CANCEL_PREFIX}{run_id}"
    await redis.delete(key)

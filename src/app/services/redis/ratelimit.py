"""Redis-based rate limiting using sliding window."""

from app.core.config import settings
from app.core.logging import get_logger
from app.services.redis.client import get_redis

logger = get_logger(__name__)


def _rate_limit_key(identifier: str, window: int) -> str:
    """
    Get the rate limit key for an identifier and time window.

    Args:
        identifier: The client identifier (IP or API key prefix)
        window: The time window in seconds

    Returns:
        The Redis key
    """
    import time

    current_window = int(time.time()) // window
    return f"rl:{identifier}:{current_window}"


async def check_rate_limit(
    identifier: str,
    limit: int | None = None,
    window_seconds: int | None = None,
) -> tuple[bool, int, int]:
    """
    Check if a request is within rate limits using sliding window counter.

    Args:
        identifier: The client identifier (e.g., "ip:192.168.1.1" or "key:abc123")
        limit: Maximum requests allowed (default: from settings)
        window_seconds: Time window in seconds (default: from settings)

    Returns:
        Tuple of (allowed: bool, remaining: int, retry_after: int)
        - allowed: Whether the request should be permitted
        - remaining: Number of requests remaining in the window
        - retry_after: Seconds until the limit resets (only meaningful if not allowed)
    """
    redis = await get_redis()
    limit = limit or settings.rate_limit_requests
    window_seconds = window_seconds or settings.rate_limit_window_seconds

    key = _rate_limit_key(identifier, window_seconds)

    # Increment counter and set expiry atomically using pipeline
    async with redis.pipeline(transaction=True) as pipe:
        await pipe.incr(key)
        await pipe.expire(key, window_seconds)
        results = await pipe.execute()

    current_count = results[0]
    remaining = max(0, limit - current_count)

    if current_count > limit:
        # Calculate time until window expires
        ttl = await redis.ttl(key)
        retry_after = max(1, ttl)
        logger.warning(
            "rate_limit_exceeded",
            identifier=identifier,
            count=current_count,
            limit=limit,
            retry_after=retry_after,
        )
        return False, 0, retry_after

    logger.debug(
        "rate_limit_check",
        identifier=identifier,
        count=current_count,
        remaining=remaining,
    )
    return True, remaining, 0


async def get_rate_limit_info(
    identifier: str,
    limit: int | None = None,
    window_seconds: int | None = None,
) -> dict[str, int]:
    """
    Get rate limit information for a client without incrementing.

    Args:
        identifier: The client identifier
        limit: Maximum requests allowed
        window_seconds: Time window in seconds

    Returns:
        Dict with limit info
    """
    redis = await get_redis()
    limit = limit or settings.rate_limit_requests
    window_seconds = window_seconds or settings.rate_limit_window_seconds

    key = _rate_limit_key(identifier, window_seconds)

    current = await redis.get(key)
    current_count = int(current) if current else 0
    ttl = await redis.ttl(key)

    return {
        "limit": limit,
        "remaining": max(0, limit - current_count),
        "reset_in": max(0, ttl) if ttl > 0 else window_seconds,
        "window_seconds": window_seconds,
    }


async def reset_rate_limit(identifier: str, window_seconds: int | None = None) -> None:
    """
    Reset rate limit for a client (admin use).

    Args:
        identifier: The client identifier
        window_seconds: Time window in seconds
    """
    redis = await get_redis()
    window_seconds = window_seconds or settings.rate_limit_window_seconds

    key = _rate_limit_key(identifier, window_seconds)
    await redis.delete(key)
    logger.info("rate_limit_reset", identifier=identifier)

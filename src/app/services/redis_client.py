"""Redis client management."""

from redis.asyncio import Redis, from_url

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

# Global Redis client
_redis: Redis | None = None


async def get_redis() -> Redis:
    """
    Get the Redis client instance.

    Returns:
        The Redis async client

    Raises:
        RuntimeError: If Redis is not initialized
    """
    global _redis
    if _redis is None:
        raise RuntimeError("Redis not initialized. Call init_redis() first.")
    return _redis


async def init_redis() -> Redis:
    """
    Initialize the Redis connection.

    Returns:
        The Redis client instance
    """
    global _redis
    if _redis is None:
        _redis = from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            max_connections=settings.redis_max_connections,
            socket_keepalive=True,
        )
        # Verify connection
        await _redis.ping()
        logger.info("redis_connection_established", url=settings.redis_url.split("@")[-1])
    return _redis


async def close_redis() -> None:
    """Close the Redis connection."""
    global _redis
    if _redis is not None:
        await _redis.aclose()
        _redis = None
        logger.info("redis_connection_closed")

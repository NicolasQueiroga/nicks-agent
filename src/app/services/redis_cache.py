"""Redis caching for LLM responses."""

import hashlib
from typing import Any

import orjson

from app.core.config import settings
from app.core.logging import get_logger
from app.services.redis_client import get_redis

logger = get_logger(__name__)


def _cache_key(prompt_hash: str) -> str:
    """Get the cache key for a prompt hash."""
    return f"cache:llm:{prompt_hash}"


def compute_prompt_hash(messages: list[dict[str, Any]]) -> str:
    """
    Compute a hash of the prompt messages for caching.

    Args:
        messages: List of message dicts with role and content

    Returns:
        SHA256 hash of the messages
    """
    # Normalize and serialize messages
    normalized = []
    for msg in messages:
        normalized.append({"role": msg.get("role", ""), "content": msg.get("content", "")})

    content = orjson.dumps(normalized, option=orjson.OPT_SORT_KEYS)
    return hashlib.sha256(content).hexdigest()[:32]  # Use first 32 chars


async def get_cached_response(prompt_hash: str) -> str | None:
    """
    Get a cached LLM response.

    Args:
        prompt_hash: The hash of the prompt messages

    Returns:
        The cached response content, or None if not found
    """
    redis = await get_redis()
    key = _cache_key(prompt_hash)

    cached = await redis.get(key)
    if cached:
        logger.info("cache_hit", prompt_hash=prompt_hash)
        return cached

    return None


async def set_cached_response(
    prompt_hash: str,
    response: str,
    ttl: int | None = None,
) -> None:
    """
    Cache an LLM response.

    Args:
        prompt_hash: The hash of the prompt messages
        response: The full response content
        ttl: Cache TTL in seconds (default: from settings)
    """
    redis = await get_redis()
    key = _cache_key(prompt_hash)
    ttl = ttl or settings.llm_cache_ttl

    await redis.setex(key, ttl, response)
    logger.debug("cache_set", prompt_hash=prompt_hash, ttl=ttl)


async def invalidate_cache(prompt_hash: str) -> None:
    """
    Invalidate a cached response.

    Args:
        prompt_hash: The hash to invalidate
    """
    redis = await get_redis()
    key = _cache_key(prompt_hash)
    await redis.delete(key)
    logger.debug("cache_invalidated", prompt_hash=prompt_hash)


async def get_cache_stats() -> dict[str, Any]:
    """
    Get cache statistics.

    Returns:
        Dict with cache info
    """
    redis = await get_redis()
    info = await redis.info("stats")

    # Count cache keys using SCAN (non-blocking, unlike KEYS)
    count = 0
    async for _ in redis.scan_iter(match="cache:llm:*", count=100):
        count += 1

    return {
        "cache_keys": count,
        "keyspace_hits": info.get("keyspace_hits", 0),
        "keyspace_misses": info.get("keyspace_misses", 0),
    }

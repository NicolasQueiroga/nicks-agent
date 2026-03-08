"""Redis caching for LLM responses."""

import hashlib
from typing import Any

import orjson

from app.core.config import settings
from app.core.logging import get_logger
from app.services.redis.client import get_redis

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


# --- Embedding cache ---


def _embedding_cache_key(content_hash: str) -> str:
    """Get the Redis key for a cached embedding."""
    return f"cache:embedding:{content_hash}"


def compute_content_hash(text: str) -> str:
    """
    Compute a SHA-256 hash of text content for embedding dedup.

    Args:
        text: The text to hash

    Returns:
        Full 64-char SHA-256 hex digest
    """
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


async def get_cached_embedding(content_hash: str) -> list[float] | None:
    """
    Get a cached embedding vector by content hash.

    Args:
        content_hash: SHA-256 hash of the text

    Returns:
        The cached embedding vector, or None if not found
    """
    redis = await get_redis()
    key = _embedding_cache_key(content_hash)

    cached = await redis.get(key)
    if cached:
        logger.debug("embedding_cache_hit", content_hash=content_hash[:16])
        result: list[float] = orjson.loads(cached)
        return result

    return None


async def set_cached_embedding(
    content_hash: str,
    embedding: list[float],
    ttl: int | None = None,
) -> None:
    """
    Cache an embedding vector by content hash.

    Args:
        content_hash: SHA-256 hash of the text
        embedding: The embedding vector
        ttl: Cache TTL in seconds (default: from settings)
    """
    redis = await get_redis()
    key = _embedding_cache_key(content_hash)
    ttl = ttl or settings.embedding_cache_ttl

    serialized = orjson.dumps(embedding)
    await redis.setex(key, ttl, serialized)
    logger.debug("embedding_cache_set", content_hash=content_hash[:16], ttl=ttl)


async def invalidate_all_embedding_cache() -> None:
    """
    Invalidate all cached embeddings.

    Called after a model change + re-embedding to clear stale cache.
    Uses SCAN to avoid blocking Redis with KEYS command.
    """
    redis = await get_redis()
    cursor: int = 0
    deleted = 0

    while True:
        cursor, keys = await redis.scan(cursor=cursor, match="cache:embedding:*", count=100)
        if keys:
            await redis.delete(*keys)
            deleted += len(keys)
        if cursor == 0:
            break

    if deleted:
        logger.info("embedding_cache_invalidated", deleted=deleted)


async def get_cache_stats() -> dict[str, Any]:
    """
    Get cache statistics.

    Uses Redis INFO for global hit/miss rates instead of scanning keys
    (SCAN is O(n) and too slow at scale).

    Returns:
        Dict with cache info
    """
    redis = await get_redis()
    info = await redis.info("stats")

    return {
        "keyspace_hits": info.get("keyspace_hits", 0),
        "keyspace_misses": info.get("keyspace_misses", 0),
    }

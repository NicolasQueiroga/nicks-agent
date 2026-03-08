"""Core memory service — CRUD, Redis cache, and prompt formatting."""

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.json import json_dumps, json_loads
from app.core.logging import get_logger
from app.db.models.core_memory import UserCoreMemory
from app.services.redis.client import get_redis

logger = get_logger(__name__)


def _cache_key(user_id: str) -> str:
    """Redis key for a user's core memory cache."""
    return f"core_memory:{user_id}"


async def get_core_memory(
    user_id: str,
    db: AsyncSession,
) -> list[dict[str, str]]:
    """
    Get all core memory entries for a user.

    Checks Redis cache first, falls back to Postgres.
    Returns a list of {key, value, updated_at} dicts ordered by key.
    """
    settings = get_settings()
    redis = await get_redis()
    cache_key = _cache_key(user_id)

    # Try Redis cache
    cached = await redis.get(cache_key)
    if cached is not None:
        entries: list[dict[str, str]] = json_loads(cached)
        logger.debug("core_memory_cache_hit", user_id=user_id, count=len(entries))
        return entries

    # Fallback to Postgres
    logger.debug("core_memory_cache_miss", user_id=user_id)
    result = await db.execute(
        select(UserCoreMemory.key, UserCoreMemory.value, UserCoreMemory.updated_at)
        .where(UserCoreMemory.user_id == user_id)
        .order_by(UserCoreMemory.key)
    )
    rows = result.all()

    entries = [
        {
            "key": row.key,
            "value": row.value,
            "updated_at": row.updated_at.isoformat() if row.updated_at else "",
        }
        for row in rows
    ]

    # Warm cache
    if entries:
        await redis.set(cache_key, json_dumps(entries), ex=settings.core_memory_cache_ttl)

    return entries


async def upsert_core_memory(
    user_id: str,
    key: str,
    value: str,
    db: AsyncSession,
) -> UserCoreMemory:
    """
    Create or update a core memory entry.

    Uses Postgres upsert (INSERT ... ON CONFLICT UPDATE) for atomicity.
    Invalidates the Redis cache after write.
    """
    settings = get_settings()

    # Check entry limit
    count_result = await db.execute(
        select(UserCoreMemory.id).where(UserCoreMemory.user_id == user_id)
    )
    existing_count = len(count_result.all())

    # Check if this key already exists (update doesn't increase count)
    exists_result = await db.execute(
        select(UserCoreMemory.id).where(
            UserCoreMemory.user_id == user_id,
            UserCoreMemory.key == key,
        )
    )
    is_update = exists_result.scalar_one_or_none() is not None

    if not is_update and existing_count >= settings.core_memory_max_entries:
        raise CoreMemoryLimitError(
            f"User has reached the maximum of {settings.core_memory_max_entries} core memory entries"
        )

    # Upsert via Postgres INSERT ... ON CONFLICT
    stmt = (
        pg_insert(UserCoreMemory)
        .values(user_id=user_id, key=key, value=value)
        .on_conflict_do_update(
            constraint="uq_user_core_memory_user_key",
            set_={"value": value, "updated_at": UserCoreMemory.__table__.c.updated_at.default},
        )
        .returning(UserCoreMemory)
    )
    result = await db.execute(stmt)
    entry = result.scalar_one()
    await db.commit()
    await db.refresh(entry)

    # Invalidate cache
    await _invalidate_cache(user_id)

    action = "updated" if is_update else "created"
    logger.info("core_memory_upserted", user_id=user_id, key=key, action=action)
    return entry


async def delete_core_memory(
    user_id: str,
    key: str,
    db: AsyncSession,
) -> bool:
    """
    Delete a core memory entry by key.

    Returns True if the entry existed and was deleted, False otherwise.
    """
    result = await db.execute(
        delete(UserCoreMemory).where(
            UserCoreMemory.user_id == user_id,
            UserCoreMemory.key == key,
        )
    )
    deleted: bool = (result.rowcount or 0) > 0  # type: ignore[attr-defined]
    await db.commit()

    if deleted:
        await _invalidate_cache(user_id)
        logger.info("core_memory_deleted", user_id=user_id, key=key)
    else:
        logger.debug("core_memory_delete_miss", user_id=user_id, key=key)

    return deleted


def format_core_memory_for_prompt(entries: list[dict[str, str]]) -> str:
    """
    Format core memory entries as a system message for LLM context.

    Returns empty string if no entries (caller should skip injection).

    Example output:
        Core facts about this user:
        - name: Nicolas
        - timezone: America/Sao_Paulo
        - preferred_language: Portuguese
    """
    if not entries:
        return ""

    lines = ["Core facts about this user:"]
    for entry in entries:
        lines.append(f"- {entry['key']}: {entry['value']}")
    return "\n".join(lines)


async def _invalidate_cache(user_id: str) -> None:
    """Invalidate the Redis cache for a user's core memory."""
    redis = await get_redis()
    await redis.delete(_cache_key(user_id))


class CoreMemoryLimitError(Exception):
    """Raised when a user exceeds the maximum number of core memory entries."""

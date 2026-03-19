"""Tool registry — loads active tools from DB with Redis caching.

The registry is the single source of truth for which tools are available
to the agent at run time.  Tools are stored in Postgres, cached in Redis
for 60 s, and returned in OpenAI function calling format.
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.json import json_dumps, json_loads
from app.core.logging import get_logger
from app.db.models.tool import Tool
from app.services.redis.client import get_redis

logger = get_logger(__name__)

_CACHE_KEY = "cache:tools:active"
_CACHE_TTL = 60  # seconds


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


async def get_active_tools(db: AsyncSession) -> list[dict[str, Any]]:
    """Load all active tools in OpenAI function calling format.

    Checks Redis cache first; falls back to Postgres on miss.

    Returns:
        List of tool definitions ready to pass to ``chat_complete(tools=...)``.
    """
    # Try Redis cache
    try:
        redis = await get_redis()
        cached = await redis.get(_CACHE_KEY)
        if cached:
            logger.debug("tools_cache_hit")
            result: list[dict[str, Any]] = json_loads(cached)
            return result
    except Exception:
        logger.debug("tools_cache_miss_redis_error")

    # Fallback: DB query
    tools = await _load_active_tools_from_db(db)
    openai_tools = [_tool_to_openai_format(t) for t in tools]

    # Populate cache (best-effort)
    try:
        redis = await get_redis()
        await redis.setex(_CACHE_KEY, _CACHE_TTL, json_dumps(openai_tools))
        logger.debug("tools_cache_set", count=len(openai_tools))
    except Exception:
        pass

    return openai_tools


async def get_tool_type_map(db: AsyncSession) -> dict[str, str]:
    """Return a mapping of ``{tool_name: tool_type}`` for active tools.

    Used by the executor to route tool calls to the correct handler.
    """
    tools = await _load_active_tools_from_db(db)
    return {t.name: t.tool_type for t in tools}


async def invalidate_tool_cache() -> None:
    """Clear the Redis tool cache.  Call after any tool CRUD mutation."""
    try:
        redis = await get_redis()
        await redis.delete(_CACHE_KEY)
        logger.debug("tools_cache_invalidated")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _load_active_tools_from_db(db: AsyncSession) -> list[Tool]:
    """Load all active Tool rows from Postgres."""
    result = await db.execute(select(Tool).where(Tool.is_active.is_(True)).order_by(Tool.name))
    tools = list(result.scalars().all())
    logger.debug("tools_loaded_from_db", count=len(tools))
    return tools


def _tool_to_openai_format(tool: Tool) -> dict[str, Any]:
    """Convert a Tool model row to OpenAI function calling spec."""
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.parameters_schema,
        },
    }

"""Tool execution dispatcher — routes tool calls to the correct handler.

This replaces the old ``execute_memory_tool`` as the single dispatch point
for all agent tool calls.  Each ``tool_type`` has its own handler function.
"""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.json import json_dumps, json_loads
from app.core.logging import get_logger

logger = get_logger(__name__)


async def execute_tool(
    tool_name: str,
    arguments_json: str,
    user_id: str,
    db: AsyncSession,
    tool_type_map: dict[str, str],
) -> dict[str, Any]:
    """Execute a registered tool by name.

    Routes to the appropriate handler based on ``tool_type``:
    - ``memory``    → core memory save/remove
    - ``retrieval`` → recall memory search (pgvector)
    - ``archival``  → archival memory insert

    Args:
        tool_name: Function name from the LLM tool call.
        arguments_json: JSON string of the function arguments.
        user_id: The user on whose behalf the tool runs.
        db: Active database session.
        tool_type_map: Mapping of ``{name: tool_type}`` from the registry.

    Returns:
        A dict describing the result (serializable to JSON for the
        tool-result message sent back to the LLM).
    """
    tool_type = tool_type_map.get(tool_name)
    if tool_type is None:
        return {"status": "error", "message": f"Unknown tool: {tool_name}"}

    args = _parse_args(arguments_json)
    if isinstance(args, dict) and args.get("_parse_error"):
        return {"status": "error", "message": args["_parse_error"]}

    if tool_type == "memory":
        return await _exec_memory_tool(tool_name, args, user_id, db)
    if tool_type == "retrieval":
        return await _exec_recall_search(args, user_id, db)
    if tool_type == "archival":
        return await _exec_archival_insert(args, user_id, db)

    return {"status": "error", "message": f"Unsupported tool type: {tool_type}"}


def format_tool_result_for_llm(
    tool_call_id: str,
    result: dict[str, Any],
) -> dict[str, Any]:
    """Format a tool execution result as a message for the LLM context.

    Uses the OpenAI ``tool`` role convention.
    """
    return {
        "role": "tool",
        "tool_call_id": tool_call_id,
        "content": json_dumps(result),
    }


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------


def _parse_args(arguments_json: str) -> dict[str, Any]:
    """Parse JSON tool arguments.  Returns a dict with ``_parse_error`` on failure."""
    try:
        result: dict[str, Any] = json_loads(arguments_json)
        return result
    except Exception:
        return {"_parse_error": f"Invalid JSON arguments: {arguments_json}"}


# ---------------------------------------------------------------------------
# Handler: memory (core_memory_save / core_memory_remove)
# ---------------------------------------------------------------------------


async def _exec_memory_tool(
    tool_name: str,
    args: dict[str, Any],
    user_id: str,
    db: AsyncSession,
) -> dict[str, Any]:
    """Dispatch core memory tools to the existing memory service."""
    from app.services.memory.core import (
        CoreMemoryLimitError,
        delete_core_memory,
        upsert_core_memory,
    )

    if tool_name == "core_memory_save":
        return await _exec_save(user_id, args, db, upsert_core_memory, CoreMemoryLimitError)
    if tool_name == "core_memory_remove":
        return await _exec_remove(user_id, args, db, delete_core_memory)

    return {"status": "error", "message": f"Unknown memory tool: {tool_name}"}


async def _exec_save(
    user_id: str,
    args: dict[str, Any],
    db: AsyncSession,
    upsert_fn: Any,
    limit_error: type[Exception],
) -> dict[str, Any]:
    key = args.get("key", "")
    value = args.get("value", "")
    if not key or not value:
        return {"status": "error", "message": "Both 'key' and 'value' are required."}

    try:
        entry = await upsert_fn(user_id, key, value, db)
        logger.info("tool_core_memory_save", user_id=user_id, key=key)
        return {"status": "ok", "message": f"Saved core memory: {key} = {entry.value}"}
    except limit_error as e:
        return {"status": "error", "message": str(e)}
    except Exception:
        logger.exception("tool_core_memory_save_failed", user_id=user_id, key=key)
        await db.rollback()
        return {"status": "error", "message": f"Failed to save core memory entry '{key}'."}


async def _exec_remove(
    user_id: str,
    args: dict[str, Any],
    db: AsyncSession,
    delete_fn: Any,
) -> dict[str, Any]:
    key = args.get("key", "")
    if not key:
        return {"status": "error", "message": "'key' is required."}

    try:
        deleted = await delete_fn(user_id, key, db)
        if deleted:
            logger.info("tool_core_memory_remove", user_id=user_id, key=key)
            return {"status": "ok", "message": f"Removed core memory entry: {key}"}
        return {"status": "not_found", "message": f"No core memory entry with key '{key}' found."}
    except Exception:
        logger.exception("tool_core_memory_remove_failed", user_id=user_id, key=key)
        await db.rollback()
        return {"status": "error", "message": f"Failed to remove core memory entry '{key}'."}


# ---------------------------------------------------------------------------
# Handler: retrieval (recall_memory_search)
# ---------------------------------------------------------------------------


async def _exec_recall_search(
    args: dict[str, Any],
    user_id: str,
    db: AsyncSession,
) -> dict[str, Any]:
    """Search long-term memory via pgvector cosine similarity."""
    from app.services.memory.retrieval import recall_memories

    query = args.get("query", "")
    if not query:
        return {"status": "error", "message": "'query' is required."}

    k = args.get("k", 5)
    if not isinstance(k, int) or k < 1:
        k = 5

    try:
        memories = await recall_memories(user_id, query, db, k=k)
    except Exception:
        logger.exception("tool_recall_search_failed", user_id=user_id)
        return {"status": "error", "message": "Memory search failed."}

    if not memories:
        return {"status": "ok", "message": "No relevant memories found.", "results": []}

    logger.info(
        "tool_recall_search",
        user_id=user_id,
        query=query[:80],
        result_count=len(memories),
    )
    return {
        "status": "ok",
        "message": f"Found {len(memories)} relevant memories.",
        "results": memories,
    }


# ---------------------------------------------------------------------------
# Handler: archival (archival_memory_insert)
# ---------------------------------------------------------------------------


async def _exec_archival_insert(
    args: dict[str, Any],
    user_id: str,
    db: AsyncSession,
) -> dict[str, Any]:
    """Store a fact in long-term archival memory with async embedding."""
    from app.db.models.memory import MemoryItem

    content = args.get("content", "")
    if not content:
        return {"status": "error", "message": "'content' is required."}

    metadata = args.get("metadata") or {}

    try:
        item = MemoryItem(
            user_id=user_id,
            type="archival",
            text=content,
            metadata_=metadata,
        )
        db.add(item)
        await db.flush()

        logger.info(
            "tool_archival_insert",
            user_id=user_id,
            item_id=item.id,
            content_length=len(content),
        )
        return {
            "status": "ok",
            "message": f"Stored in archival memory (id={item.id}). Will be searchable shortly.",
            "_archival_item_id": item.id,
        }
    except Exception:
        logger.exception("tool_archival_insert_failed", user_id=user_id)
        await db.rollback()
        return {"status": "error", "message": "Failed to store in archival memory."}


async def _embed_archival_item_async(item_id: str, user_id: str) -> None:
    """Background task: embed a single archival memory item."""
    import contextlib

    from sqlalchemy import select

    from app.db.session import get_db_context
    from app.services.embedding.selector import get_embedding_provider
    from app.services.redis.cache import compute_content_hash

    try:
        provider = get_embedding_provider()
        logger.info("archival_embed_start", item_id=item_id, provider=provider.name)
        if provider.name == "stub":
            logger.warning("archival_embed_skip_stub", item_id=item_id)
            return

        async with get_db_context() as db:
            from app.db.models.memory import MemoryItem

            result = await db.execute(select(MemoryItem).where(MemoryItem.id == item_id))
            item = result.scalar_one_or_none()
            if item is None or item.embedding is not None:
                return

            embedding = await provider.embed_single(item.text)
            item.embedding = embedding
            item.embedding_model = provider.model
            item.content_hash = compute_content_hash(item.text)
            await db.commit()

            logger.info("archival_item_embedded", item_id=item_id, user_id=user_id)
    except Exception:
        with contextlib.suppress(Exception):
            logger.exception("archival_embed_async_failed", item_id=item_id)

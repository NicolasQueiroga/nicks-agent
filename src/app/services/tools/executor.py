"""Tool execution dispatcher — routes tool calls to the correct handler.

This replaces the old ``execute_memory_tool`` as the single dispatch point
for all agent tool calls.  Each ``tool_type`` has its own handler function.
"""

import asyncio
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
    *,
    parent_run_id: str | None = None,
) -> dict[str, Any]:
    """Execute a registered tool by name.

    Routes to the appropriate handler based on ``tool_type``:
    - ``memory``    → block operations (append/replace/remove)
    - ``retrieval`` → recall memory search (hybrid pgvector + FTS)
    - ``archival``  → archival memory insert
    - ``skill``     → on-demand skill loading (read_skill)
    - ``subagent``  → spawn_task / get_task_result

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
    if tool_type == "skill":
        return await _exec_read_skill(args, db)
    if tool_type == "subagent":
        return await _exec_subagent_tool(tool_name, args, user_id, db, parent_run_id)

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
    """Dispatch block-based memory tools to the block service."""
    from app.services.memory.blocks import (
        BlockCharLimitError,
        BlockNotFoundError,
        BlockReadOnlyError,
        BlockTextNotFoundError,
        append_to_block,
        remove_from_block,
        replace_in_block,
    )

    if tool_name == "core_memory_append":
        label = args.get("label", "")
        content = args.get("content", "")
        if not label or not content:
            return {"status": "error", "message": "Both 'label' and 'content' are required."}
        try:
            return await append_to_block(user_id, label, content, db)
        except (BlockNotFoundError, BlockReadOnlyError, BlockCharLimitError) as e:
            return {"status": "error", "message": str(e)}
        except Exception:
            logger.exception("tool_core_memory_append_failed", user_id=user_id, label=label)
            await db.rollback()
            return {"status": "error", "message": f"Failed to append to block '{label}'."}

    if tool_name == "core_memory_replace":
        label = args.get("label", "")
        old_text = args.get("old_text", "")
        new_text = args.get("new_text", "")
        if not label or not old_text:
            return {"status": "error", "message": "'label' and 'old_text' are required."}
        try:
            return await replace_in_block(user_id, label, old_text, new_text, db)
        except (
            BlockNotFoundError,
            BlockReadOnlyError,
            BlockCharLimitError,
            BlockTextNotFoundError,
        ) as e:
            return {"status": "error", "message": str(e)}
        except Exception:
            logger.exception("tool_core_memory_replace_failed", user_id=user_id, label=label)
            await db.rollback()
            return {"status": "error", "message": f"Failed to replace in block '{label}'."}

    if tool_name == "core_memory_remove":
        label = args.get("label", "")
        content = args.get("content", "")
        if not label or not content:
            return {"status": "error", "message": "Both 'label' and 'content' are required."}
        try:
            return await remove_from_block(user_id, label, content, db)
        except (BlockNotFoundError, BlockReadOnlyError, BlockTextNotFoundError) as e:
            return {"status": "error", "message": str(e)}
        except Exception:
            logger.exception("tool_core_memory_remove_failed", user_id=user_id, label=label)
            await db.rollback()
            return {"status": "error", "message": f"Failed to remove from block '{label}'."}

    return {"status": "error", "message": f"Unknown memory tool: {tool_name}"}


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

    # Strip internal datetime objects not JSON-serializable by stdlib json
    clean_memories = [{k: v for k, v in m.items() if not k.startswith("_")} for m in memories]

    logger.info(
        "tool_recall_search",
        user_id=user_id,
        query=query[:80],
        result_count=len(clean_memories),
    )
    return {
        "status": "ok",
        "message": f"Found {len(clean_memories)} relevant memories.",
        "results": clean_memories,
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


# ---------------------------------------------------------------------------
# Handler: skill (read_skill)
# ---------------------------------------------------------------------------


async def _exec_read_skill(
    args: dict[str, Any],
    db: AsyncSession,
) -> dict[str, Any]:
    """Load the full markdown prompt of a skill.

    Also checks ``tools_required`` against the active tool registry.
    Missing tools are reported as a warning in the response so the agent
    knows which tools are unavailable before following the skill instructions.
    """
    from app.services.tools.registry import get_tool_type_map
    from app.services.tools.skills import get_skill_prompt, get_skill_tools_required

    name = args.get("name", "")
    if not name:
        return {"status": "error", "message": "'name' is required."}

    try:
        prompt, tools_required = await asyncio.gather(
            get_skill_prompt(name, db),
            get_skill_tools_required(name, db),
        )
    except Exception:
        logger.exception("tool_read_skill_failed", name=name)
        return {"status": "error", "message": f"Failed to load skill '{name}'."}

    if prompt is None:
        return {
            "status": "error",
            "message": f"Skill '{name}' not found or inactive.",
        }

    # Check if all required tools are active in the registry.
    # Graceful degradation: warn rather than block — the skill prompt may
    # still be partially useful, and the agent can decide how to proceed.
    missing_tools: list[str] = []
    if tools_required:
        try:
            active_tool_map = await get_tool_type_map(db)
            missing_tools = [t for t in tools_required if t not in active_tool_map]
        except Exception:
            logger.warning("tool_read_skill_registry_check_failed", name=name)

    logger.info(
        "tool_read_skill",
        name=name,
        prompt_length=len(prompt),
        missing_tools=missing_tools,
    )

    result: dict[str, Any] = {
        "status": "ok",
        "message": f"Skill '{name}' loaded. Follow the instructions below.",
        "prompt": prompt,
    }
    if missing_tools:
        result["warning"] = (
            f"The following required tools are not available: "
            f"{', '.join(missing_tools)}. Proceed with caution."
        )

    return result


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


# ---------------------------------------------------------------------------
# Handler: subagent (spawn_task, get_task_result)
# ---------------------------------------------------------------------------


async def _exec_subagent_tool(
    tool_name: str,
    args: dict[str, Any],
    user_id: str,
    db: AsyncSession,
    parent_run_id: str | None,
) -> dict[str, Any]:
    """Dispatch subagent tools — spawn_task and get_task_result."""
    from app.services.tasks.dispatch import get_task_result, spawn_task

    if tool_name == "spawn_task":
        skill_name = args.get("skill_name", "")
        prompt = args.get("prompt", "")
        if not skill_name or not prompt:
            return {
                "status": "error",
                "message": "'skill_name' and 'prompt' are required.",
            }
        if parent_run_id is None:
            return {"status": "error", "message": "No parent run context available."}
        return await spawn_task(skill_name, prompt, user_id, parent_run_id, db)

    if tool_name == "get_task_result":
        task_id = args.get("task_id", "")
        if not task_id:
            return {"status": "error", "message": "'task_id' is required."}
        return await get_task_result(task_id, user_id, db)

    return {"status": "error", "message": f"Unknown subagent tool: {tool_name}"}

"""Memory tools — function calling definitions and execution dispatcher.

These tools let the LLM agent manage a user's core memory during
conversation, following the Letta/MemGPT pattern of agent-managed memory.

The OpenAI function calling spec is used so that any compatible provider
(local Qwen3/vLLM, OpenAI, etc.) can invoke them natively.
"""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.json import json_dumps, json_loads
from app.core.logging import get_logger
from app.services.memory.core import (
    CoreMemoryLimitError,
    delete_core_memory,
    upsert_core_memory,
)

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Tool definitions (OpenAI function calling format)
# ---------------------------------------------------------------------------

MEMORY_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "core_memory_save",
            "description": (
                "Save or update a fact about the user in core memory. "
                "Core memory is always visible to you in every conversation. "
                "Use this to remember important user details like their name, "
                "preferences, timezone, language, projects, etc. "
                "If the key already exists, its value will be updated."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "key": {
                        "type": "string",
                        "description": (
                            "Short label for the fact (e.g. 'name', 'timezone', "
                            "'preferred_language', 'current_project'). "
                            "Use lowercase_snake_case."
                        ),
                    },
                    "value": {
                        "type": "string",
                        "description": (
                            "The value to store. Can be a single word, a sentence, "
                            "or a short paragraph."
                        ),
                    },
                },
                "required": ["key", "value"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "core_memory_remove",
            "description": (
                "Remove a fact from the user's core memory. "
                "Use this when a fact is no longer relevant or the user "
                "asks you to forget something."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "key": {
                        "type": "string",
                        "description": "The key of the fact to remove.",
                    },
                },
                "required": ["key"],
            },
        },
    },
]


# ---------------------------------------------------------------------------
# Tool execution dispatcher
# ---------------------------------------------------------------------------


async def execute_memory_tool(
    tool_name: str,
    arguments_json: str,
    user_id: str,
    db: AsyncSession,
) -> dict[str, Any]:
    """Execute a memory tool and return the result.

    Args:
        tool_name: The function name from the tool call.
        arguments_json: JSON string of the function arguments.
        user_id: The user whose memory is being modified.
        db: Active database session.

    Returns:
        A dict describing the result (serializable to JSON for the
        tool-result message sent back to the LLM).
    """
    try:
        args: dict[str, Any] = json_loads(arguments_json)
    except Exception:
        return {"status": "error", "message": f"Invalid JSON arguments: {arguments_json}"}

    if tool_name == "core_memory_save":
        return await _exec_save(user_id, args, db)
    elif tool_name == "core_memory_remove":
        return await _exec_remove(user_id, args, db)
    else:
        return {"status": "error", "message": f"Unknown tool: {tool_name}"}


async def _exec_save(user_id: str, args: dict[str, Any], db: AsyncSession) -> dict[str, Any]:
    key = args.get("key", "")
    value = args.get("value", "")
    if not key or not value:
        return {"status": "error", "message": "Both 'key' and 'value' are required."}

    try:
        entry = await upsert_core_memory(user_id, key, value, db)
        logger.info(
            "tool_core_memory_save",
            user_id=user_id,
            key=key,
        )
        return {
            "status": "ok",
            "message": f"Saved core memory: {key} = {entry.value}",
        }
    except CoreMemoryLimitError as e:
        return {"status": "error", "message": str(e)}
    except Exception:
        logger.exception("tool_core_memory_save_failed", user_id=user_id, key=key)
        await db.rollback()
        return {"status": "error", "message": f"Failed to save core memory entry '{key}'."}


async def _exec_remove(user_id: str, args: dict[str, Any], db: AsyncSession) -> dict[str, Any]:
    key = args.get("key", "")
    if not key:
        return {"status": "error", "message": "'key' is required."}

    try:
        deleted = await delete_core_memory(user_id, key, db)
        if deleted:
            logger.info(
                "tool_core_memory_remove",
                user_id=user_id,
                key=key,
            )
            return {"status": "ok", "message": f"Removed core memory entry: {key}"}
        else:
            return {
                "status": "not_found",
                "message": f"No core memory entry with key '{key}' found.",
            }
    except Exception:
        logger.exception("tool_core_memory_remove_failed", user_id=user_id, key=key)
        await db.rollback()
        return {"status": "error", "message": f"Failed to remove core memory entry '{key}'."}


def get_memory_tool_names() -> set[str]:
    """Return the set of all memory tool function names."""
    return {t["function"]["name"] for t in MEMORY_TOOLS}


def format_tool_result_for_llm(tool_call_id: str, result: dict[str, Any]) -> dict[str, Any]:
    """Format a tool execution result as a message for the LLM context.

    Uses the OpenAI ``tool`` role convention.
    """
    return {
        "role": "tool",
        "tool_call_id": tool_call_id,
        "content": json_dumps(result),
    }

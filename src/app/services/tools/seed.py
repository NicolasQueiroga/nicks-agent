"""Seed system tools into the database on startup.

Defines the built-in tool catalog and upserts them idempotently.
New tools can be added here and will appear after a restart.
"""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.models.tool import Tool

logger = get_logger(__name__)


SYSTEM_TOOLS: list[dict[str, Any]] = [
    {
        "name": "core_memory_append",
        "display_name": "Append to Memory Block",
        "description": (
            "Append content to a memory block. Memory blocks are always "
            "visible to you in every conversation. Each block has a label "
            "(e.g. 'human' for user facts). Use this to add new information "
            "you've learned about the user, such as their name, preferences, "
            "projects, or anything worth remembering."
        ),
        "parameters_schema": {
            "type": "object",
            "properties": {
                "label": {
                    "type": "string",
                    "description": (
                        "The block label to append to (e.g. 'human'). "
                        "Check your current memory blocks to see available labels."
                    ),
                },
                "content": {
                    "type": "string",
                    "description": (
                        "The text to append. Can be a fact, observation, or note. "
                        "Will be added on a new line at the end of the block."
                    ),
                },
            },
            "required": ["label", "content"],
        },
        "tool_type": "memory",
    },
    {
        "name": "core_memory_replace",
        "display_name": "Replace in Memory Block",
        "description": (
            "Find and replace text within a memory block. Use this to "
            "update outdated information (e.g. changing a user's current "
            "project or correcting a fact). The old_text must match exactly."
        ),
        "parameters_schema": {
            "type": "object",
            "properties": {
                "label": {
                    "type": "string",
                    "description": "The block label to edit (e.g. 'human').",
                },
                "old_text": {
                    "type": "string",
                    "description": "The exact text to find and replace.",
                },
                "new_text": {
                    "type": "string",
                    "description": "The replacement text.",
                },
            },
            "required": ["label", "old_text", "new_text"],
        },
        "tool_type": "memory",
    },
    {
        "name": "core_memory_remove",
        "display_name": "Remove from Memory Block",
        "description": (
            "Remove specific content from a memory block. Use this when "
            "a fact is no longer relevant or the user asks you to forget "
            "something. The content must match exactly."
        ),
        "parameters_schema": {
            "type": "object",
            "properties": {
                "label": {
                    "type": "string",
                    "description": "The block label to remove from (e.g. 'human').",
                },
                "content": {
                    "type": "string",
                    "description": "The exact text to remove from the block.",
                },
            },
            "required": ["label", "content"],
        },
        "tool_type": "memory",
    },
    {
        "name": "recall_memory_search",
        "display_name": "Search Memory",
        "description": (
            "Search your long-term memory for relevant information. "
            "Use this when passive recall didn't surface what you need, "
            "or when you want to check if you've seen something before. "
            "Returns the most relevant memories ranked by similarity."
        ),
        "parameters_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Natural language search query.",
                },
                "k": {
                    "type": "integer",
                    "description": "Maximum number of results to return (default 5).",
                },
            },
            "required": ["query"],
        },
        "tool_type": "retrieval",
    },
    {
        "name": "archival_memory_insert",
        "display_name": "Insert Archival Memory",
        "description": (
            "Store an important fact, observation, or note in long-term "
            "archival memory.  Unlike core memory (always visible), archival "
            "memories are searchable via recall_memory_search.  Use this for "
            "information worth remembering that doesn't belong in core memory."
        ),
        "parameters_schema": {
            "type": "object",
            "properties": {
                "content": {
                    "type": "string",
                    "description": "The text to store in archival memory.",
                },
                "metadata": {
                    "type": "object",
                    "description": ("Optional key-value metadata (e.g. source, topic)."),
                },
            },
            "required": ["content"],
        },
        "tool_type": "archival",
    },
]


async def seed_system_tools(db: AsyncSession) -> int:
    """Upsert all system tools into the database.

    Idempotent — safe to call on every startup.  Existing tools are
    updated (description, schema, etc.) while preserving their ID and
    ``is_active`` state.

    Returns:
        Number of tools upserted.
    """
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    count = 0
    for tool_def in SYSTEM_TOOLS:
        stmt = pg_insert(Tool).values(
            name=tool_def["name"],
            display_name=tool_def["display_name"],
            description=tool_def["description"],
            parameters_schema=tool_def["parameters_schema"],
            tool_type=tool_def["tool_type"],
        )
        stmt = stmt.on_conflict_do_update(
            constraint="uq_tools_name",
            set_={
                "display_name": stmt.excluded.display_name,
                "description": stmt.excluded.description,
                "parameters_schema": stmt.excluded.parameters_schema,
                "tool_type": stmt.excluded.tool_type,
            },
        )
        await db.execute(stmt)
        count += 1

    await db.commit()
    logger.info("tools_seeded", count=count)
    return count

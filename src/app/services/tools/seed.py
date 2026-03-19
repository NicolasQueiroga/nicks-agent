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
        "name": "core_memory_save",
        "display_name": "Save Core Memory",
        "description": (
            "Save or update a fact about the user in core memory. "
            "Core memory is always visible to you in every conversation. "
            "Use this to remember important user details like their name, "
            "preferences, timezone, language, projects, etc. "
            "If the key already exists, its value will be updated."
        ),
        "parameters_schema": {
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
        "tool_type": "memory",
    },
    {
        "name": "core_memory_remove",
        "display_name": "Remove Core Memory",
        "description": (
            "Remove a fact from the user's core memory. "
            "Use this when a fact is no longer relevant or the user "
            "asks you to forget something."
        ),
        "parameters_schema": {
            "type": "object",
            "properties": {
                "key": {
                    "type": "string",
                    "description": "The key of the fact to remove.",
                },
            },
            "required": ["key"],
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

"""Context packer — assembles the full LLM message list for a generation run.

Centralises the prompt-assembly logic that was previously inlined in the
generator.  The packer composes four layers in order:

1. **System prompt** — tool instructions + memory blocks + recalled memories
2. **Recalled memories** — semantically relevant long-term context (hybrid search)
3. **Short-term conversation history** — recent messages from Redis / DB

This separation keeps the generator focused on orchestration (streaming,
events, cancellation) while the packer owns *what* goes into the prompt.

Design for scale:
- Each layer is fetched independently (Redis, pgvector, Postgres) so they
  can be parallelised with ``asyncio.gather``.
- The recalled-memories block is bounded by ``memory_recall_k`` (default 5)
  and only included when relevant results exist — no wasted tokens.
- Memory blocks are cached in Redis (1h TTL) to avoid per-request DB hits.
"""

import asyncio
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.services.memory.blocks import format_blocks_for_prompt, get_memory_blocks
from app.services.memory.retrieval import recall_memories
from app.services.redis.memory import get_or_load_messages

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# System prompt (shared across runs; extracted as constant for clarity)
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = (
    "You are a helpful assistant with persistent memory.\n\n"
    "## Memory tools\n"
    "You have memory blocks that are always visible to you (shown below). "
    "Use these tools to manage them:\n"
    "- **core_memory_append**(label, content) — add new information to a block\n"
    "- **core_memory_replace**(label, old_text, new_text) — update existing info\n"
    "- **core_memory_remove**(label, content) — remove outdated info\n"
    "- **recall_memory_search**(query) — search long-term memory\n"
    "- **archival_memory_insert**(content) — store important facts in archival memory\n\n"
    "When the user shares personal information, append it to the 'human' block. "
    "When you need to recall something specific, use recall_memory_search. "
    "For important facts that don't belong in core memory, use archival_memory_insert."
)


def format_recalled_memories(memories: list[dict[str, Any]]) -> str:
    """Format recalled memories as a system-message block.

    Each memory is rendered as a bullet with its type tag and date::

        Relevant memories from past conversations:
        - [message] User mentioned they prefer dark mode (2026-03-07)
        - [archival] User's preferred language is Portuguese (2026-03-05)

    Returns empty string if no memories (caller should skip injection).
    """
    if not memories:
        return ""

    lines = ["Relevant memories from past conversations:"]
    for mem in memories:
        date = mem.get("created_at") or ""
        if date and "T" in date:
            date = date.split("T")[0]  # YYYY-MM-DD
        tag = mem.get("type", "memory")
        lines.append(f"- [{tag}] {mem['text']} ({date})")
    return "\n".join(lines)


async def pack_context(
    user_id: str | None,
    thread_id: str,
    query: str,
    db: AsyncSession,
) -> list[dict[str, Any]]:
    """Assemble the complete LLM message list for a generation run.

    Args:
        user_id: The user ID (``None`` for unauthenticated / admin direct).
        thread_id: The thread to load conversation history from.
        query: The latest user message text — used as the retrieval query.
        db: Active database session.

    Returns:
        Ordered list of message dicts ready for the LLM provider::

            [
                {"role": "system", "content": "...system + core memory + recalled..."},
                {"role": "user",   "content": "..."},
                {"role": "assistant", "content": "..."},
                ...
            ]
    """
    llm_messages: list[dict[str, Any]] = []

    # --- 1. System message (tool instructions + memory blocks + recalled memories) ---
    if user_id:
        system_parts: list[str] = [_SYSTEM_PROMPT]

        # Fetch memory blocks, recalled memories, and history in parallel
        # (major latency win: recall does embedding + pgvector, ~50-150ms saved).
        blocks_task = get_memory_blocks(user_id, db)
        recall_task = recall_memories(user_id, query, db) if query else None
        history_task = get_or_load_messages(thread_id, db)

        if recall_task is not None:
            blocks, memories, messages = await asyncio.gather(
                blocks_task, recall_task, history_task
            )
        else:
            blocks, messages = await asyncio.gather(blocks_task, history_task)
            memories = []

        blocks_prompt = format_blocks_for_prompt(blocks)
        if blocks_prompt:
            system_parts.append(blocks_prompt)

        recalled_prompt = format_recalled_memories(memories)
        if recalled_prompt:
            system_parts.append(recalled_prompt)

        llm_messages.append({"role": "system", "content": "\n\n".join(system_parts)})
    else:
        # No user — just load history
        messages = await get_or_load_messages(thread_id, db)

    # --- 2. Short-term conversation history ---
    llm_messages.extend({"role": m["role"], "content": m["content"]} for m in messages)

    logger.debug(
        "context_packed",
        user_id=user_id,
        thread_id=thread_id,
        total_messages=len(llm_messages),
    )

    return llm_messages

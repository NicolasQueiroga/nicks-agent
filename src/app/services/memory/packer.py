"""Context packer — assembles the full LLM message list for a generation run.

Centralises the prompt-assembly logic that was previously inlined in the
generator.  The packer composes four layers in order:

1. **System prompt** — tool instructions + core memory facts
2. **Recalled memories** — semantically relevant long-term context (pgvector)
3. **Short-term conversation history** — recent messages from Redis / DB

This separation keeps the generator focused on orchestration (streaming,
events, cancellation) while the packer owns *what* goes into the prompt.

Design for scale:
- Each layer is fetched independently (Redis, pgvector, Postgres) so they
  can be parallelised with ``asyncio.gather`` in a future optimisation pass.
- The recalled-memories block is bounded by ``memory_recall_k`` (default 5)
  and only included when relevant results exist — no wasted tokens.
- Core memory is cached in Redis (1h TTL) to avoid per-request DB hits.
"""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.services.memory.core import format_core_memory_for_prompt, get_core_memory
from app.services.memory.retrieval import recall_memories
from app.services.redis.memory import get_or_load_messages

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# System prompt (shared across runs; extracted as constant for clarity)
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = (
    "You are a helpful assistant with memory capabilities. "
    "You have tools to save and remove facts about the user. "
    "When the user tells you personal information (name, location, "
    "preferences, etc.), use core_memory_save to remember it. "
    "When asked to forget something, use core_memory_remove."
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

    # --- 1. System message (tool instructions + core memory + recalled memories) ---
    if user_id:
        system_parts: list[str] = [_SYSTEM_PROMPT]

        # Core memory — always-in-context facts
        core_entries = await get_core_memory(user_id, db)
        core_prompt = format_core_memory_for_prompt(core_entries)
        if core_prompt:
            system_parts.append(core_prompt)

        # Recalled memories — semantically relevant long-term context
        if query:
            memories = await recall_memories(user_id, query, db)
            recalled_prompt = format_recalled_memories(memories)
            if recalled_prompt:
                system_parts.append(recalled_prompt)

        llm_messages.append({"role": "system", "content": "\n\n".join(system_parts)})

    # --- 2. Short-term conversation history ---
    messages = await get_or_load_messages(thread_id, db)
    llm_messages.extend({"role": m["role"], "content": m["content"]} for m in messages)

    logger.debug(
        "context_packed",
        user_id=user_id,
        thread_id=thread_id,
        total_messages=len(llm_messages),
    )

    return llm_messages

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

from app.core.config import get_settings
from app.core.logging import get_logger
from app.services.memory.blocks import format_blocks_for_prompt, get_memory_blocks
from app.services.memory.retrieval import recall_memories
from app.services.redis.memory import get_or_load_messages
from app.services.tools.skills import format_skill_catalog, get_skill_catalog

logger = get_logger(__name__)


def _estimate_tokens(text: str) -> int:
    """Fast token count approximation (~3.3 chars/token for English).

    Conservative estimate — better to over-count than under-count when
    enforcing a budget.  Can be swapped to tiktoken later if precision
    matters.
    """
    return len(text) // 3


# ---------------------------------------------------------------------------
# System prompt (shared across runs; extracted as constant for clarity)
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = (
    "Você é um assistente prestativo com memória persistente.\n\n"
    "## Ferramentas de memória\n"
    "Você tem blocos de memória sempre visíveis (mostrados abaixo). "
    "Use estas ferramentas para gerenciá-los:\n"
    "- **core_memory_append**(label, content) — adicionar informação a um bloco\n"
    "- **core_memory_replace**(label, old_text, new_text) — atualizar informação\n"
    "- **core_memory_remove**(label, content) — remover informação desatualizada\n"
    "- **recall_memory_search**(query) — buscar na memória de longo prazo\n"
    "- **archival_memory_insert**(content) — armazenar fatos na memória arquival\n"
    "- **spawn_task**(skill_name, prompt) — criar tarefa em segundo plano com um subagente\n"
    "- **get_task_result**(task_id) — verificar resultado de uma tarefa criada\n\n"
    "Siga as instruções do bloco 'instrucoes'. "
    "Responda sempre em português brasileiro."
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

        # Fetch memory blocks, skill catalog, recalled memories, and history
        # in parallel (major latency win: recall does embedding + pgvector).
        blocks_task = get_memory_blocks(user_id, db)
        skills_task = get_skill_catalog(db)
        recall_task = recall_memories(user_id, query, db) if query else None
        history_task = get_or_load_messages(thread_id, db)

        if recall_task is not None:
            blocks, skill_catalog, memories, messages = await asyncio.gather(
                blocks_task, skills_task, recall_task, history_task
            )
        else:
            blocks, skill_catalog, messages = await asyncio.gather(
                blocks_task, skills_task, history_task
            )
            memories = []

        blocks_prompt = format_blocks_for_prompt(blocks)
        if blocks_prompt:
            system_parts.append(blocks_prompt)

        skills_prompt = format_skill_catalog(skill_catalog)
        if skills_prompt:
            system_parts.append(skills_prompt)

        recalled_prompt = format_recalled_memories(memories)
        if recalled_prompt:
            system_parts.append(recalled_prompt)

        llm_messages.append({"role": "system", "content": "\n\n".join(system_parts)})
    else:
        # No user — just load history
        messages = await get_or_load_messages(thread_id, db)

    # --- 2. Short-term conversation history ---
    llm_messages.extend({"role": m["role"], "content": m["content"]} for m in messages)

    # --- 3. Token budget enforcement ---
    llm_messages = _enforce_token_budget(llm_messages)

    logger.debug(
        "context_packed",
        user_id=user_id,
        thread_id=thread_id,
        total_messages=len(llm_messages),
    )

    return llm_messages


def _enforce_token_budget(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Trim context to fit within the configured token budget.

    Trimming strategy (in order of preference):
    1. Remove oldest conversation messages (keep at least last 3)
    2. If still over: log a warning (system message is untouched)

    Returns the (possibly trimmed) message list.
    """
    settings = get_settings()
    max_tokens = settings.context_max_tokens

    # 0 = unlimited — skip trimming entirely
    if max_tokens <= 0:
        return messages

    total = sum(_estimate_tokens(m.get("content", "")) for m in messages)
    if total <= max_tokens:
        return messages

    original_total = total
    original_count = len(messages)

    # Separate system message from conversation
    system_msgs = [m for m in messages if m["role"] == "system"]
    conv_msgs = [m for m in messages if m["role"] != "system"]

    # Trim oldest conversation messages (keep at least last 3)
    min_keep = 3
    while len(conv_msgs) > min_keep:
        total = sum(_estimate_tokens(m.get("content", "")) for m in system_msgs) + sum(
            _estimate_tokens(m.get("content", "")) for m in conv_msgs
        )
        if total <= max_tokens:
            break
        conv_msgs.pop(0)

    trimmed_count = original_count - len(system_msgs) - len(conv_msgs)

    if trimmed_count > 0:
        # Inject context note into the system message
        if system_msgs:
            system_msgs[0]["content"] += (
                "\n\n<context-note>"
                f"Older messages trimmed to fit context window "
                f"({trimmed_count} messages removed)."
                "</context-note>"
            )

        final_total = sum(_estimate_tokens(m.get("content", "")) for m in system_msgs + conv_msgs)
        logger.warning(
            "context_truncated",
            tokens_before=original_total,
            tokens_after=final_total,
            messages_trimmed=trimmed_count,
            max_tokens=max_tokens,
        )

    return system_msgs + conv_msgs

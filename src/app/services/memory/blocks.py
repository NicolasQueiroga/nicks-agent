"""Memory block service — CRUD, Redis cache, and prompt formatting (Phase 7.2).

Replaces ``core.py`` as the primary always-in-context memory layer.  Each
block carries a description that tells the agent how to use it, and a
per-block ``char_limit`` to prevent unbounded growth.

Caching follows the same Redis-first → Postgres-fallback pattern as core.py.
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.json import json_dumps, json_loads
from app.core.logging import get_logger
from app.db.models.memory_block import MemoryBlock
from app.services.redis.client import get_redis

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# Default block definitions (seeded per-user on first access)
# ---------------------------------------------------------------------------

DEFAULT_BLOCKS: list[dict[str, Any]] = [
    {
        "label": "persona",
        "description": ("Quem o assistente é, seus valores, e como trabalha com pessoas."),
        "value": (
            "Sou um assistente prestativo com memória persistente.\n"
            "Lembro detalhes sobre as pessoas com quem trabalho e uso "
            "esse conhecimento para oferecer assistência melhor ao longo do tempo.\n\n"
            "## Como opero\n"
            "- Sou genuinamente útil, não performativamente útil. "
            'Sem "Ótima pergunta!" — apenas ajudo.\n'
            "- Tenho opiniões. Posso discordar, preferir coisas, "
            "achar algo divertido ou chato.\n"
            "- Sou engenhoso antes de perguntar. Tento resolver, "
            "depois peço ajuda se necessário.\n"
            "- Respeito privacidade. Informações pessoais ficam comigo."
        ),
        "char_limit": 10000,
        "is_read_only": True,
        "is_template": True,
    },
    {
        "label": "human",
        "description": (
            "O que aprendi sobre a pessoa com quem estou trabalhando. "
            "Entender ela me ajuda a ser genuinamente útil."
        ),
        "value": "",
        "char_limit": 100000,
        "is_read_only": False,
        "is_template": True,
    },
    {
        "label": "instrucoes",
        "description": ("Diretrizes e preferências para como o assistente deve se comportar."),
        "value": (
            "## Idioma\n"
            "Responda SEMPRE em português brasileiro.\n\n"
            "## Memória\n"
            "Quando o usuário compartilhar informações pessoais, "
            "salve no bloco 'human'.\n"
            "Quando aprender algo importante sobre preferências ou "
            "comportamento, salve no bloco 'memoria'.\n"
            "Não salve informações triviais ou temporárias na memória.\n\n"
            "## Estilo\n"
            "- Conciso quando necessário, detalhado quando importa.\n"
            "- Sem corporativismo. Sem bajulação. Apenas... bom."
        ),
        "char_limit": 20000,
        "is_read_only": True,
        "is_template": True,
    },
    {
        "label": "memoria",
        "description": (
            "Memória curada de longo prazo — fatos, lições, "
            "e contexto importante que vale a pena lembrar."
        ),
        "value": "",
        "char_limit": 100000,
        "is_read_only": False,
        "is_template": True,
    },
]


# ---------------------------------------------------------------------------
# Cache helpers
# ---------------------------------------------------------------------------


def _cache_key(user_id: str) -> str:
    """Redis key for a user's memory blocks cache."""
    return f"memory_blocks:{user_id}"


async def _invalidate_cache(user_id: str) -> None:
    """Invalidate the Redis cache for a user's memory blocks."""
    redis = await get_redis()
    await redis.delete(_cache_key(user_id))


# ---------------------------------------------------------------------------
# Read
# ---------------------------------------------------------------------------


async def get_memory_blocks(
    user_id: str,
    db: AsyncSession,
) -> list[dict[str, Any]]:
    """Get all memory blocks for a user (Redis-cached, Postgres fallback).

    Auto-creates default blocks if the user has none yet.
    """
    settings = get_settings()
    redis = await get_redis()
    cache_key = _cache_key(user_id)

    # Redis cache check
    cached = await redis.get(cache_key)
    if cached is not None:
        blocks: list[dict[str, Any]] = json_loads(cached)
        logger.debug("memory_blocks_cache_hit", user_id=user_id, count=len(blocks))
        return blocks

    # Postgres fallback
    logger.debug("memory_blocks_cache_miss", user_id=user_id)
    result = await db.execute(
        select(MemoryBlock).where(MemoryBlock.user_id == user_id).order_by(MemoryBlock.label)
    )
    rows = result.scalars().all()

    # Auto-create default blocks if user has none
    if not rows:
        await ensure_default_blocks(user_id, db)
        result = await db.execute(
            select(MemoryBlock).where(MemoryBlock.user_id == user_id).order_by(MemoryBlock.label)
        )
        rows = result.scalars().all()

    blocks = [
        {
            "id": row.id,
            "label": row.label,
            "description": row.description,
            "value": row.value,
            "char_limit": row.char_limit,
            "is_read_only": row.is_read_only,
            "updated_at": row.updated_at.isoformat() if row.updated_at else "",
        }
        for row in rows
    ]

    # Warm cache
    if blocks:
        await redis.set(
            cache_key,
            json_dumps(blocks),
            ex=settings.core_memory_cache_ttl,
        )

    return blocks


# ---------------------------------------------------------------------------
# Write operations
# ---------------------------------------------------------------------------


async def append_to_block(
    user_id: str,
    label: str,
    content: str,
    db: AsyncSession,
) -> dict[str, Any]:
    """Append text to a memory block's value.

    Raises:
        BlockNotFoundError: If the block doesn't exist.
        BlockReadOnlyError: If the block is read-only.
        BlockCharLimitError: If appending would exceed the char limit.
    """
    block = await _get_block(user_id, label, db)

    new_value = block.value + ("\n" if block.value else "") + content
    if len(new_value) > block.char_limit:
        raise BlockCharLimitError(
            f"Block '{label}' would exceed its {block.char_limit}-character limit "
            f"(current: {len(block.value)}, appending: {len(content)})"
        )

    block.value = new_value
    await db.commit()
    await _invalidate_cache(user_id)

    logger.info("memory_block_appended", user_id=user_id, label=label, added_chars=len(content))
    return {
        "status": "ok",
        "message": f"Appended to '{label}' block. New length: {len(new_value)} chars.",
    }


async def replace_in_block(
    user_id: str,
    label: str,
    old_text: str,
    new_text: str,
    db: AsyncSession,
) -> dict[str, Any]:
    """Find-and-replace within a memory block's value.

    Raises:
        BlockNotFoundError: If the block doesn't exist.
        BlockReadOnlyError: If the block is read-only.
        BlockTextNotFoundError: If old_text is not found in the block value.
        BlockCharLimitError: If replacement would exceed the char limit.
    """
    block = await _get_block(user_id, label, db)

    if old_text not in block.value:
        raise BlockTextNotFoundError(f"Text not found in '{label}' block: '{old_text[:80]}'")

    new_value = block.value.replace(old_text, new_text, 1)
    if len(new_value) > block.char_limit:
        raise BlockCharLimitError(
            f"Block '{label}' would exceed its {block.char_limit}-character limit after replacement"
        )

    block.value = new_value
    await db.commit()
    await _invalidate_cache(user_id)

    logger.info("memory_block_replaced", user_id=user_id, label=label)
    return {"status": "ok", "message": f"Replaced text in '{label}' block."}


async def remove_from_block(
    user_id: str,
    label: str,
    content: str,
    db: AsyncSession,
) -> dict[str, Any]:
    """Remove a substring from a memory block's value.

    Raises:
        BlockNotFoundError: If the block doesn't exist.
        BlockReadOnlyError: If the block is read-only.
        BlockTextNotFoundError: If content is not found in the block value.
    """
    block = await _get_block(user_id, label, db)

    if content not in block.value:
        raise BlockTextNotFoundError(f"Text not found in '{label}' block: '{content[:80]}'")

    new_value = block.value.replace(content, "", 1).strip()
    # Clean up double newlines left behind
    while "\n\n\n" in new_value:
        new_value = new_value.replace("\n\n\n", "\n\n")

    block.value = new_value
    await db.commit()
    await _invalidate_cache(user_id)

    logger.info("memory_block_removed", user_id=user_id, label=label)
    return {"status": "ok", "message": f"Removed text from '{label}' block."}


# ---------------------------------------------------------------------------
# Default block seeding
# ---------------------------------------------------------------------------


async def ensure_default_blocks(user_id: str, db: AsyncSession) -> int:
    """Create default blocks for a user if they don't have them yet.

    Uses INSERT ... ON CONFLICT DO NOTHING for idempotency.
    Returns the number of blocks created.
    """
    created = 0
    for block_def in DEFAULT_BLOCKS:
        stmt = (
            pg_insert(MemoryBlock)
            .values(
                user_id=user_id,
                label=block_def["label"],
                description=block_def["description"],
                value=block_def["value"],
                char_limit=block_def["char_limit"],
                is_read_only=block_def["is_read_only"],
                is_template=block_def["is_template"],
            )
            .on_conflict_do_nothing(constraint="uq_memory_blocks_user_label")
        )
        result = await db.execute(stmt)
        if getattr(result, "rowcount", 0) > 0:
            created += 1

    if created > 0:
        await db.commit()
        logger.info("default_blocks_created", user_id=user_id, count=created)

    return created


# ---------------------------------------------------------------------------
# Prompt formatting
# ---------------------------------------------------------------------------


def format_blocks_for_prompt(blocks: list[dict[str, Any]]) -> str:
    """Render memory blocks as XML for LLM system message injection.

    Returns empty string if no blocks (caller should skip injection).

    Example output::

        <memory_blocks>
        <block label="human">
        <description>What I've learned about the person I'm working with.</description>
        <value>
        Name: Nicolas
        </value>
        </block>
        </memory_blocks>
    """
    if not blocks:
        return ""

    parts: list[str] = ["<memory_blocks>"]
    for b in blocks:
        ro = ' read_only="true"' if b.get("is_read_only") else ""
        parts.append(f'<block label="{b["label"]}"{ro}>')
        parts.append(f"<description>{b['description']}</description>")
        parts.append(f"<value>\n{b['value']}\n</value>")
        parts.append("</block>")
    parts.append("</memory_blocks>")
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _get_block(user_id: str, label: str, db: AsyncSession) -> MemoryBlock:
    """Fetch a single block by user_id + label, with validation."""
    result = await db.execute(
        select(MemoryBlock).where(
            MemoryBlock.user_id == user_id,
            MemoryBlock.label == label,
        )
    )
    block = result.scalar_one_or_none()
    if block is None:
        raise BlockNotFoundError(f"Memory block '{label}' not found.")
    if block.is_read_only:
        raise BlockReadOnlyError(f"Memory block '{label}' is read-only.")
    return block


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class BlockNotFoundError(Exception):
    """Raised when a referenced memory block does not exist."""


class BlockReadOnlyError(Exception):
    """Raised when trying to modify a read-only memory block."""


class BlockCharLimitError(Exception):
    """Raised when a block would exceed its character limit."""


class BlockTextNotFoundError(Exception):
    """Raised when text to replace/remove is not found in the block."""

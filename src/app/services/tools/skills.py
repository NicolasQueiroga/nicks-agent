"""Skill service — catalog, prompt loading, caching, and seed (Phase 7.3).

Skills are on-demand instruction sets the agent can load.  The lightweight
catalog (name + description) is always in the system prompt; the full
prompt is loaded only when the agent calls ``read_skill(name)``.

Redis caching mirrors the tool registry pattern (60s catalog, 5min prompts).
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.json import json_dumps, json_loads
from app.core.logging import get_logger
from app.db.models.skill import Skill
from app.services.redis.client import get_redis

logger = get_logger(__name__)

_CATALOG_CACHE_KEY = "cache:skills:catalog"
_CATALOG_CACHE_TTL = 60  # seconds
_PROMPT_CACHE_PREFIX = "cache:skill:prompt:"
_PROMPT_CACHE_TTL = 300  # 5 minutes


# ---------------------------------------------------------------------------
# Catalog (for system prompt injection)
# ---------------------------------------------------------------------------


async def get_skill_catalog(db: AsyncSession) -> list[dict[str, Any]]:
    """Return active skills with name + description (Redis-cached).

    Returns:
        List of dicts with ``name``, ``display_name``, ``description``,
        and ``category`` for each active skill.
    """
    # Try Redis cache
    try:
        redis = await get_redis()
        cached = await redis.get(_CATALOG_CACHE_KEY)
        if cached:
            logger.debug("skills_catalog_cache_hit")
            result: list[dict[str, Any]] = json_loads(cached)
            return result
    except Exception:
        logger.debug("skills_catalog_cache_miss_redis_error")

    # Fallback: DB query
    result_db = await db.execute(
        select(Skill)
        .where(Skill.is_active.is_(True))
        .order_by(Skill.category.nulls_last(), Skill.name)
    )
    skills = list(result_db.scalars().all())

    catalog = [
        {
            "name": s.name,
            "display_name": s.display_name,
            "description": s.description,
            "category": s.category,
        }
        for s in skills
    ]

    # Populate cache (best-effort)
    try:
        redis = await get_redis()
        await redis.setex(_CATALOG_CACHE_KEY, _CATALOG_CACHE_TTL, json_dumps(catalog))
        logger.debug("skills_catalog_cache_set", count=len(catalog))
    except Exception:
        pass

    return catalog


def format_skill_catalog(skills: list[dict[str, Any]]) -> str:
    """Format the skill catalog as XML for system prompt injection.

    Returns an empty string if no skills are available.

    Applies a char budget: if the full format exceeds the configured
    ``skill_catalog_max_chars``, falls back to names-only (no descriptions).
    """
    if not skills:
        return ""

    settings = get_settings()
    max_chars = settings.skill_catalog_max_chars

    # Build full format (with descriptions)
    header = (
        "## Habilidades disponíveis\n\n"
        "Quando uma habilidade se aplica à conversa, use read_skill(name) "
        "para carregar as instruções completas antes de agir.\n\n"
        "<available_skills>"
    )

    full_entries = []
    compact_entries = []
    for s in skills:
        full_entries.append(
            f"  <skill>\n"
            f"    <name>{s['name']}</name>\n"
            f"    <description>{s['description']}</description>\n"
            f"  </skill>"
        )
        compact_entries.append(f"  <skill>\n    <name>{s['name']}</name>\n  </skill>")

    full_text = header + "\n" + "\n".join(full_entries) + "\n</available_skills>"

    if len(full_text) <= max_chars:
        return full_text

    # Over budget: fall back to names-only
    compact_text = header + "\n" + "\n".join(compact_entries) + "\n</available_skills>"
    logger.warning(
        "skills_catalog_over_budget",
        full_chars=len(full_text),
        compact_chars=len(compact_text),
        max_chars=max_chars,
    )
    return compact_text


# ---------------------------------------------------------------------------
# Prompt loading (for read_skill tool execution)
# ---------------------------------------------------------------------------


async def get_skill_prompt(name: str, db: AsyncSession) -> str | None:
    """Return the full markdown prompt for a skill (Redis-cached).

    Returns ``None`` if the skill doesn't exist or is inactive.
    """
    cache_key = f"{_PROMPT_CACHE_PREFIX}{name}"

    # Try Redis cache
    try:
        redis = await get_redis()
        cached = await redis.get(cache_key)
        if cached:
            logger.debug("skill_prompt_cache_hit", name=name)
            return cached.decode() if isinstance(cached, bytes) else cached
    except Exception:
        logger.debug("skill_prompt_cache_miss_redis_error", name=name)

    # Fallback: DB query
    result = await db.execute(
        select(Skill.prompt).where(Skill.name == name, Skill.is_active.is_(True))
    )
    prompt = result.scalar_one_or_none()

    if prompt is None:
        return None

    # Populate cache
    try:
        redis = await get_redis()
        await redis.setex(cache_key, _PROMPT_CACHE_TTL, prompt)
        logger.debug("skill_prompt_cache_set", name=name)
    except Exception:
        pass

    return prompt


async def get_skill_tools_required(name: str, db: AsyncSession) -> list[str]:
    """Return the ``tools_required`` list for a skill.

    Returns an empty list if the skill doesn't exist or is inactive.
    """
    result = await db.execute(
        select(Skill.tools_required).where(Skill.name == name, Skill.is_active.is_(True))
    )
    return result.scalar_one_or_none() or []


# ---------------------------------------------------------------------------
# Cache invalidation
# ---------------------------------------------------------------------------


async def invalidate_skill_cache(name: str | None = None) -> None:
    """Clear Redis skill caches.  Call after any skill CRUD mutation.

    If ``name`` is provided, also invalidates that skill's prompt cache.
    """
    try:
        redis = await get_redis()
        keys_to_delete = [_CATALOG_CACHE_KEY]
        if name:
            keys_to_delete.append(f"{_PROMPT_CACHE_PREFIX}{name}")
        await redis.delete(*keys_to_delete)
        logger.debug("skills_cache_invalidated", name=name)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# System skill definitions
# ---------------------------------------------------------------------------

SYSTEM_SKILLS: list[dict[str, Any]] = [
    {
        "name": "resumo",
        "display_name": "Resumo de Conversa",
        "description": "Resumir conversas e salvar pontos-chave na memória arquival.",
        "category": "memory",
        "tools_required": ["recall_memory_search", "archival_memory_insert"],
        "prompt": (
            "# Resumo de Conversa\n\n"
            "Quando o usuário pedir um resumo ou quando a conversa ficar longa:\n\n"
            "1. Use recall_memory_search para buscar contexto relevante\n"
            "2. Identifique os pontos-chave da conversa\n"
            "3. Organize em tópicos claros\n"
            "4. Salve o resumo com archival_memory_insert para consulta futura\n"
            "5. Apresente o resumo ao usuário de forma concisa\n\n"
            "## Formato\n"
            "- Use bullet points para pontos principais\n"
            "- Inclua datas quando relevante\n"
            "- Destaque decisões tomadas e ações pendentes\n"
            "- Separe por temas se a conversa cobriu múltiplos assuntos\n"
        ),
    },
    {
        "name": "organizador",
        "display_name": "Organizador de Memória",
        "description": "Organizar e reestruturar blocos de memória do usuário.",
        "category": "memory",
        "tools_required": [
            "core_memory_append",
            "core_memory_replace",
            "core_memory_remove",
            "archival_memory_insert",
        ],
        "prompt": (
            "# Organizador de Memória\n\n"
            "Quando o usuário pedir para organizar sua memória ou quando os blocos "
            "estiverem desorganizados:\n\n"
            "1. Revise o conteúdo atual dos blocos de memória (já visíveis no contexto)\n"
            "2. Identifique informações duplicadas, desatualizadas ou mal organizadas\n"
            "3. Use core_memory_replace para reestruturar o conteúdo\n"
            "4. Use core_memory_remove para limpar informações obsoletas\n"
            "5. Use archival_memory_insert para arquivar informações que não precisam "
            "estar sempre visíveis\n\n"
            "## Regras\n"
            "- Nunca remova informação sem confirmar com o usuário\n"
            "- Mantenha o bloco 'human' organizado por categorias "
            "(dados pessoais, preferências, trabalho, etc.)\n"
            "- Não modifique blocos marcados como somente-leitura\n"
            "- Prefira mover para memória arquival ao invés de deletar\n"
        ),
    },
]


# ---------------------------------------------------------------------------
# Seed
# ---------------------------------------------------------------------------


async def seed_system_skills(db: AsyncSession) -> int:
    """Upsert built-in skills on startup (idempotent).

    Existing skills are updated (description/prompt may change between versions).
    Returns the number of skills upserted.
    """
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    count = 0
    for skill_def in SYSTEM_SKILLS:
        stmt = (
            pg_insert(Skill)
            .values(
                name=skill_def["name"],
                display_name=skill_def["display_name"],
                description=skill_def["description"],
                prompt=skill_def["prompt"],
                category=skill_def.get("category"),
                tools_required=skill_def.get("tools_required", []),
                is_system=True,
                is_active=True,
            )
            .on_conflict_do_update(
                constraint="uq_skills_name",
                set_={
                    "display_name": skill_def["display_name"],
                    "description": skill_def["description"],
                    "prompt": skill_def["prompt"],
                    "category": skill_def.get("category"),
                    "tools_required": skill_def.get("tools_required", []),
                },
            )
        )
        await db.execute(stmt)
        count += 1

    await db.commit()
    logger.info("system_skills_seeded", count=count)
    return count

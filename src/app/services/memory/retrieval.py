"""Semantic memory retrieval — pgvector cosine similarity search.

Embeds the user's query and finds the top-k most relevant memories from
``memory_items``.  Used by the context packer to inject relevant long-term
context into the LLM prompt, sitting between core memory and conversation
history.

Performance notes for 10M-user scale:
- HNSW index on ``memory_items.embedding`` keeps search sub-10ms even at
  millions of rows per user (approximate NN, not exact).
- Single round-trip: embedding + DB query are sequential but both fast
  (<50ms total with local embedding server).
- Graceful degradation: if the embedding provider is down or returns stub
  vectors, retrieval is silently skipped (never blocks generation).
"""

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.services.embedding.base import EmbeddingUnavailable
from app.services.embedding.selector import get_embedding_provider

logger = get_logger(__name__)


async def recall_memories(
    user_id: str,
    query_text: str,
    db: AsyncSession,
    *,
    k: int | None = None,
    threshold: float | None = None,
) -> list[dict[str, Any]]:
    """Retrieve the top-k most relevant memories for a user query.

    Uses pgvector ``<=>`` (cosine distance) operator against the HNSW index
    on ``memory_items.embedding``.  Lower distance = more relevant.

    Args:
        user_id: The user whose memories to search.
        query_text: The raw text to embed and search against.
        db: Active database session.
        k: Max results to return (default: ``settings.memory_recall_k``).
        threshold: Max cosine distance to include (default:
            ``settings.memory_recall_threshold``).

    Returns:
        List of dicts with ``text``, ``type``, ``score`` (cosine distance),
        and ``created_at``.  Ordered by relevance (lowest distance first).
        Empty list on any error (never raises).
    """
    settings = get_settings()

    if not settings.memory_recall_enabled:
        return []

    k = k if k is not None else settings.memory_recall_k
    threshold = threshold if threshold is not None else settings.memory_recall_threshold

    provider = get_embedding_provider()

    # Stub provider returns zero vectors — cosine distance is undefined,
    # so skip retrieval entirely.  This avoids garbage results in dev/test
    # when no real embedding server is configured.
    if provider.name == "stub":
        logger.debug("recall_skipped_stub_provider", user_id=user_id)
        return []

    try:
        query_embedding = await provider.embed_single(query_text)
    except EmbeddingUnavailable as exc:
        logger.warning(
            "recall_embedding_failed",
            user_id=user_id,
            error=str(exc),
        )
        return []

    # pgvector cosine distance search using raw SQL for optimal performance.
    # The HNSW index on ``ix_memory_items_embedding_hnsw`` is used
    # automatically when the planner sees ``<=>`` with ORDER BY + LIMIT.
    #
    # We use ``1 - (embedding <=> :vec)`` conceptually, but ``<=>`` already
    # returns *distance* (0 = identical, 2 = opposite), so we filter and
    # sort directly on distance.
    #
    # NOTE: Use ``CAST(:param AS vector)`` instead of ``::vector`` — the
    # ``::`` syntax collides with SQLAlchemy's ``:param`` binding.
    sql = text("""
        SELECT
            text,
            type,
            (embedding <=> CAST(:query_vec AS vector)) AS distance,
            created_at
        FROM memory_items
        WHERE user_id = :user_id
          AND embedding IS NOT NULL
          AND (embedding <=> CAST(:query_vec AS vector)) < :threshold
        ORDER BY embedding <=> CAST(:query_vec AS vector)
        LIMIT :k
    """)

    try:
        result = await db.execute(
            sql,
            {
                "user_id": user_id,
                "query_vec": str(query_embedding),
                "threshold": threshold,
                "k": k,
            },
        )
        rows = result.all()
    except Exception as exc:
        # Rollback to prevent poisoning the session — the caller (generator)
        # reuses this session for subsequent DB operations.
        await db.rollback()
        logger.error(
            "recall_db_query_failed",
            user_id=user_id,
            error=str(exc),
        )
        return []

    memories: list[dict[str, Any]] = [
        {
            "text": row.text,
            "type": row.type,
            "score": round(float(row.distance), 4),
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]

    if memories:
        logger.info(
            "recall_memories_found",
            user_id=user_id,
            count=len(memories),
            best_score=memories[0]["score"],
        )
    else:
        logger.debug("recall_no_memories", user_id=user_id)

    return memories

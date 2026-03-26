"""Hybrid memory retrieval — pgvector semantic + PostgreSQL FTS.

Five-stage pipeline:
1. **Query expansion** — extract keywords for FTS
2. **Parallel retrieval** — pgvector cosine + FTS in parallel
3. **RRF merge** — Reciprocal Rank Fusion to combine ranked lists
4. **Temporal decay** — score multiplier based on memory age
5. **MMR re-ranking** — Maximal Marginal Relevance for diversity

Performance notes for 10M-user scale:
- HNSW index on ``memory_items.embedding`` keeps vector search sub-10ms.
- GIN index on ``memory_items.fts_vector`` keeps FTS search sub-5ms.
- Composite index on ``(user_id) WHERE embedding IS NOT NULL`` narrows the
  HNSW scan per-user.
- Both searches run in parallel via ``asyncio.gather``.
- Graceful degradation: if embedding is down → FTS-only; if FTS empty →
  semantic-only; both empty → ``[]``.
"""

import asyncio
import math
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text as sa_text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.services.embedding.base import EmbeddingUnavailable
from app.services.embedding.selector import get_embedding_provider
from app.services.memory.query import build_tsquery, extract_keywords

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


async def recall_memories(
    user_id: str,
    query_text: str,
    db: AsyncSession,
    *,
    k: int | None = None,
    threshold: float | None = None,
) -> list[dict[str, Any]]:
    """Retrieve the top-k most relevant memories via hybrid search.

    Combines pgvector cosine similarity and PostgreSQL full-text search
    with post-processing (temporal decay, MMR diversity).

    Args:
        user_id: The user whose memories to search.
        query_text: The raw text to search against.
        db: Active database session.
        k: Max results to return (default: ``settings.memory_recall_k``).
        threshold: Max cosine distance for semantic search (default:
            ``settings.memory_recall_threshold``).

    Returns:
        List of dicts with ``text``, ``type``, ``score``, ``id``, and
        ``created_at``.  Ordered by relevance.  Empty on any error.
    """
    settings = get_settings()

    if not settings.memory_recall_enabled:
        return []

    k = k if k is not None else settings.memory_recall_k
    threshold = threshold if threshold is not None else settings.memory_recall_threshold
    candidate_k = k * settings.memory_recall_candidate_multiplier

    # --- Stage 1: Query expansion ---
    keywords = extract_keywords(query_text)
    tsquery = build_tsquery(keywords)

    # --- Stage 2: Parallel retrieval ---
    semantic_results: list[dict[str, Any]] = []
    fts_results: list[dict[str, Any]] = []

    provider = get_embedding_provider()
    can_embed = provider.name != "stub"

    # Build tasks
    tasks: list[asyncio.Task[list[dict[str, Any]]]] = []

    if can_embed:
        tasks.append(
            asyncio.ensure_future(
                _recall_semantic(user_id, query_text, provider, db, candidate_k, threshold)
            )
        )
    if tsquery and settings.memory_recall_hybrid_enabled:
        tasks.append(asyncio.ensure_future(_recall_fts(user_id, tsquery, db, candidate_k)))

    if not tasks:
        logger.debug("recall_skipped_no_providers", user_id=user_id)
        return []

    results = await asyncio.gather(*tasks, return_exceptions=True)

    # Unpack results based on which tasks were launched
    idx = 0
    if can_embed:
        r = results[idx]
        semantic_results = r if isinstance(r, list) else []
        idx += 1
    if tsquery and settings.memory_recall_hybrid_enabled:
        r = results[idx] if idx < len(results) else []
        fts_results = r if isinstance(r, list) else []

    # --- Stage 3: RRF merge ---
    if semantic_results and fts_results:
        merged = _rrf_merge(semantic_results, fts_results, top_k=candidate_k)
    elif semantic_results:
        merged = semantic_results
    elif fts_results:
        merged = fts_results
    else:
        return []

    # --- Stage 4: Temporal decay ---
    if settings.memory_recall_temporal_decay_enabled and merged:
        merged = _apply_temporal_decay(
            merged,
            half_life_days=settings.memory_recall_temporal_half_life_days,
        )

    # --- Stage 5: MMR re-ranking ---
    if settings.memory_recall_mmr_enabled and len(merged) > k:
        merged = _mmr_rerank(
            merged,
            top_k=k,
            lam=settings.memory_recall_mmr_lambda,
        )
    else:
        merged = merged[:k]

    if merged:
        logger.info(
            "recall_memories_found",
            user_id=user_id,
            count=len(merged),
            best_score=round(merged[0].get("score", 0), 4),
            pipeline="hybrid"
            if (semantic_results and fts_results)
            else "semantic"
            if semantic_results
            else "fts",
        )
    else:
        logger.debug("recall_no_memories", user_id=user_id)

    return merged


# ---------------------------------------------------------------------------
# Stage 2a: Semantic search (pgvector cosine)
# ---------------------------------------------------------------------------


async def _recall_semantic(
    user_id: str,
    query_text: str,
    provider: Any,
    db: AsyncSession,
    k: int,
    threshold: float,
) -> list[dict[str, Any]]:
    """pgvector cosine distance search using HNSW index."""
    try:
        query_embedding = await provider.embed_single(query_text)
    except EmbeddingUnavailable as exc:
        logger.warning("recall_embedding_failed", user_id=user_id, error=str(exc))
        return []

    sql = sa_text("""
        SELECT
            id,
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
        await db.rollback()
        logger.error("recall_semantic_failed", user_id=user_id, error=str(exc))
        return []

    return [
        {
            "id": str(row.id),
            "text": row.text,
            "type": row.type,
            "score": round(1.0 - float(row.distance), 4),  # convert distance → similarity
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "_created_at_dt": row.created_at,
        }
        for row in rows
    ]


# ---------------------------------------------------------------------------
# Stage 2b: Full-text search (PostgreSQL FTS)
# ---------------------------------------------------------------------------


async def _recall_fts(
    user_id: str,
    tsquery: str,
    db: AsyncSession,
    k: int,
) -> list[dict[str, Any]]:
    """PostgreSQL full-text search using GIN index on fts_vector."""
    fts_lang = get_settings().memory_fts_language

    sql = sa_text("""
        SELECT
            id,
            text,
            type,
            ts_rank(fts_vector, to_tsquery(:fts_lang, :tsquery)) AS rank,
            created_at
        FROM memory_items
        WHERE user_id = :user_id
          AND fts_vector @@ to_tsquery(:fts_lang, :tsquery)
        ORDER BY rank DESC
        LIMIT :k
    """)

    try:
        result = await db.execute(
            sql,
            {"user_id": user_id, "tsquery": tsquery, "k": k, "fts_lang": fts_lang},
        )
        rows = result.all()
    except Exception as exc:
        await db.rollback()
        logger.error("recall_fts_failed", user_id=user_id, error=str(exc))
        return []

    # Normalise FTS rank to [0, 1] range
    return [
        {
            "id": str(row.id),
            "text": row.text,
            "type": row.type,
            "score": round(float(row.rank) / (1.0 + float(row.rank)), 4),
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "_created_at_dt": row.created_at,
        }
        for row in rows
    ]


# ---------------------------------------------------------------------------
# Stage 3: Reciprocal Rank Fusion
# ---------------------------------------------------------------------------


def _rrf_merge(
    semantic: list[dict[str, Any]],
    fts: list[dict[str, Any]],
    *,
    top_k: int,
    rrf_k: int = 60,
) -> list[dict[str, Any]]:
    """Merge two ranked lists using Reciprocal Rank Fusion.

    ``score(doc) = sum(1 / (rank_in_list + k))`` across both lists.
    Standard constant k=60 (used by Elasticsearch, Weaviate, etc.).
    """
    scores: dict[str, float] = {}
    items: dict[str, dict[str, Any]] = {}

    for rank, item in enumerate(semantic):
        key = item["id"]
        scores[key] = scores.get(key, 0.0) + 1.0 / (rank + rrf_k)
        items[key] = item

    for rank, item in enumerate(fts):
        key = item["id"]
        scores[key] = scores.get(key, 0.0) + 1.0 / (rank + rrf_k)
        items.setdefault(key, item)

    ranked = sorted(scores, key=lambda k: scores[k], reverse=True)[:top_k]
    return [{**items[k], "score": round(scores[k], 6)} for k in ranked]


# ---------------------------------------------------------------------------
# Stage 4: Temporal decay
# ---------------------------------------------------------------------------


def _apply_temporal_decay(
    results: list[dict[str, Any]],
    *,
    half_life_days: int = 90,
) -> list[dict[str, Any]]:
    """Apply exponential time decay to scores.

    ``score *= exp(-lambda * age_days)`` where ``lambda = ln(2) / half_life``.
    Items less than 1 day old are unaffected.
    """
    lam = math.log(2) / half_life_days
    now = datetime.now(UTC)

    for r in results:
        created = r.get("_created_at_dt")
        if created is None:
            continue
        age_days = (now - created).total_seconds() / 86400
        if age_days > 1:
            r["score"] = round(r["score"] * math.exp(-lam * age_days), 6)

    results.sort(key=lambda r: r["score"], reverse=True)
    return results


# ---------------------------------------------------------------------------
# Stage 5: Maximal Marginal Relevance
# ---------------------------------------------------------------------------


def _mmr_rerank(
    results: list[dict[str, Any]],
    *,
    top_k: int,
    lam: float = 0.7,
) -> list[dict[str, Any]]:
    """Re-rank using Maximal Marginal Relevance (Carbonell & Goldstein 1998).

    Iteratively selects results that balance relevance and diversity.
    Similarity is measured via Jaccard on tokenised text (fast, no embeddings).
    """
    if len(results) <= top_k:
        return results

    # Pre-compute token sets
    token_cache: dict[str, set[str]] = {r["id"]: set(r["text"].lower().split()) for r in results}

    selected: list[dict[str, Any]] = []
    remaining = list(results)

    while len(selected) < top_k and remaining:
        best_idx = -1
        best_score = -float("inf")

        for i, cand in enumerate(remaining):
            relevance = cand["score"]
            max_sim = max(
                (_jaccard(token_cache[cand["id"]], token_cache[s["id"]]) for s in selected),
                default=0.0,
            )
            mmr = lam * relevance - (1 - lam) * max_sim
            if mmr > best_score:
                best_idx, best_score = i, mmr

        selected.append(remaining.pop(best_idx))

    return selected


def _jaccard(a: set[str], b: set[str]) -> float:
    """Jaccard similarity between two token sets."""
    if not a and not b:
        return 0.0
    return len(a & b) / len(a | b)

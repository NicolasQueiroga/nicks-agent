"""Celery tasks for background processing."""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from celery import Task
from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import select

from app.core.config import settings
from app.core.logging import get_logger
from app.db.models import Run
from app.db.session import get_db_context
from app.worker.celery_app import celery_app

# Redis key for the dead-letter list
DEAD_LETTER_KEY = "dead_letter:runs"
# Maximum dead-letter entries to keep
DEAD_LETTER_MAX = 1000

logger = get_logger(__name__)


class GenerationTask(Task):
    """Base task class with error handling and retries."""

    autoretry_for = (Exception,)
    retry_kwargs = {"max_retries": settings.run_max_retries}
    retry_backoff = True
    retry_backoff_max = settings.run_retry_max_delay_seconds
    retry_jitter = True

    def on_failure(
        self,
        exc: Exception,
        task_id: str,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        _einfo: Any,
    ) -> None:
        """Handle task failure after all retries exhausted."""
        run_id = args[0] if args else kwargs.get("run_id")
        logger.error(
            "celery_task_failed",
            task_id=task_id,
            run_id=run_id,
            error=str(exc),
            retries=self.request.retries,
        )

        # Push to Redis dead-letter list so admins can inspect permanently-failed tasks
        async def _push_dead_letter() -> None:
            from app.services.redis.client import get_redis

            redis = await get_redis()
            from app.core.json import json_dumps

            entry = json_dumps(
                {
                    "run_id": run_id,
                    "task_id": task_id,
                    "error": str(exc),
                    "retries": self.request.retries,
                    "ts": datetime.now(UTC).isoformat(),
                }
            )
            await redis.lpush(DEAD_LETTER_KEY, entry)
            # Cap the list at DEAD_LETTER_MAX entries (newest first)
            await redis.ltrim(DEAD_LETTER_KEY, 0, DEAD_LETTER_MAX - 1)

        try:
            _run_async(_push_dead_letter())
        except Exception as push_err:
            logger.error(
                "dead_letter_push_failed",
                run_id=run_id,
                error=str(push_err),
            )

    def on_retry(
        self,
        exc: Exception,
        task_id: str,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        _einfo: Any,
    ) -> None:
        """Log retry attempts."""
        run_id = args[0] if args else kwargs.get("run_id")
        logger.warning(
            "celery_task_retry",
            task_id=task_id,
            run_id=run_id,
            retry=self.request.retries,
            max_retries=self.max_retries,
            error=str(exc),
        )


def _run_async(coro: Any) -> Any:
    """Run an async coroutine in a synchronous context."""
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

    return loop.run_until_complete(coro)


@celery_app.task(
    bind=True,
    base=GenerationTask,
    name="app.worker.tasks.generate_run",
    queue="generation",
    acks_late=True,
    reject_on_worker_lost=True,
    time_limit=settings.celery_task_time_limit,
    soft_time_limit=settings.celery_task_soft_time_limit,
)
def generate_run(self: Task, run_id: str, thread_id: str) -> dict[str, Any]:
    """
    Celery task to execute run generation.

    This task wraps the async run_generation function and provides:
    - Automatic retries with exponential backoff
    - Time limits (soft and hard)
    - Proper error handling and logging

    Args:
        run_id: The run identifier
        thread_id: The thread identifier

    Returns:
        Dict with task result information
    """
    logger.info(
        "celery_task_started",
        task_id=self.request.id,
        run_id=run_id,
        thread_id=thread_id,
        retry=self.request.retries,
    )

    try:
        # Import here to avoid circular imports
        from app.services.runs.generator import run_generation as async_run_generation

        # Run the async generation function
        _run_async(async_run_generation(run_id, thread_id))

        logger.info(
            "celery_task_completed",
            task_id=self.request.id,
            run_id=run_id,
        )

        return {
            "status": "completed",
            "run_id": run_id,
            "thread_id": thread_id,
        }

    except SoftTimeLimitExceeded:
        logger.error(
            "celery_task_soft_timeout",
            task_id=self.request.id,
            run_id=run_id,
        )
        # Mark run as failed due to timeout
        from app.db.session import get_db_context
        from app.services.runs.generator import _update_run_status

        async def mark_timeout():
            async with get_db_context() as db:
                await _update_run_status(
                    db,
                    run_id,
                    "failed",
                    error="Task exceeded time limit",
                    finished=True,
                )

        _run_async(mark_timeout())
        raise

    except Exception as e:
        logger.error(
            "celery_task_error",
            task_id=self.request.id,
            run_id=run_id,
            error=str(e),
        )
        raise


def enqueue_generation(run_id: str, thread_id: str) -> str:
    """
    Enqueue a generation task to Celery.

    This is the main entry point for the API to trigger generation.

    Args:
        run_id: The run identifier
        thread_id: The thread identifier

    Returns:
        The Celery task ID
    """
    task = generate_run.delay(run_id, thread_id)

    logger.info(
        "generation_enqueued",
        task_id=task.id,
        run_id=run_id,
        thread_id=thread_id,
    )

    return task.id


@celery_app.task(
    name="app.worker.tasks.embed_messages",
    queue="embedding",
    autoretry_for=(Exception,),
    retry_kwargs={"max_retries": 3},
    retry_backoff=True,
    retry_backoff_max=60,
    retry_jitter=True,
)
def embed_messages(message_ids: list[str], user_id: str | None = None) -> dict[str, Any]:
    """
    Embed messages and store in memory_items for semantic retrieval.

    Triggered after run_generation completes. Fetches messages from DB,
    computes content hash, checks cache, embeds via provider, and upserts
    into memory_items. Idempotent: skips if content_hash already exists.

    Args:
        message_ids: List of message IDs to embed
        user_id: User who owns the messages (for memory_items.user_id)

    Returns:
        Dict with task result information
    """

    async def _embed() -> dict[str, Any]:
        from app.db.models import MemoryItem, Message
        from app.services.embedding.selector import get_embedding_provider
        from app.services.redis.cache import (
            compute_content_hash,
            get_cached_embedding,
            set_cached_embedding,
        )

        provider = get_embedding_provider()
        embedded = 0
        skipped = 0

        async with get_db_context() as db:
            # Fetch messages
            result = await db.execute(select(Message).where(Message.id.in_(message_ids)))
            messages = result.scalars().all()

            for msg in messages:
                if not msg.content or not msg.content.strip():
                    skipped += 1
                    continue

                content_hash = compute_content_hash(msg.content)

                # Check if already embedded (idempotent)
                existing = await db.execute(
                    select(MemoryItem.id).where(
                        MemoryItem.content_hash == content_hash,
                        MemoryItem.user_id == user_id,
                    )
                )
                if existing.scalar_one_or_none():
                    skipped += 1
                    continue

                # Check Redis embedding cache
                cached = await get_cached_embedding(content_hash)
                if cached:
                    embedding = cached
                else:
                    embedding = await provider.embed_single(msg.content)
                    await set_cached_embedding(content_hash, embedding)

                # Create memory item
                memory_item = MemoryItem(
                    user_id=user_id,
                    thread_id=msg.thread_id,
                    source_message_id=msg.id,
                    type="message",
                    text=msg.content,
                    embedding=embedding,
                    embedding_model=provider.model,
                    content_hash=content_hash,
                    metadata_={"role": msg.role, "message_id": msg.id},
                )
                db.add(memory_item)
                embedded += 1

            if embedded > 0:
                await db.commit()

        return {"embedded": embedded, "skipped": skipped}

    result: dict[str, Any] = _run_async(_embed())

    logger.info(
        "embed_messages_completed",
        message_ids=message_ids,
        user_id=user_id,
        **result,
    )

    return result


def enqueue_embed_messages(
    message_ids: list[str],
    user_id: str | None = None,
) -> str | None:
    """
    Enqueue an embedding task.

    Uses Celery if configured, otherwise runs as asyncio background task.

    Args:
        message_ids: List of message IDs to embed
        user_id: User who owns the messages

    Returns:
        Celery task ID if using Celery, None otherwise
    """
    if settings.use_celery:
        task = embed_messages.delay(message_ids, user_id)
        task_id: str = task.id
        logger.info(
            "embed_enqueued",
            task_id=task_id,
            message_count=len(message_ids),
            user_id=user_id,
        )
        return task_id
    else:
        # Fire-and-forget via asyncio
        import asyncio

        from app.db.models import MemoryItem, Message
        from app.services.embedding.selector import get_embedding_provider
        from app.services.redis.cache import (
            compute_content_hash,
            get_cached_embedding,
            set_cached_embedding,
        )

        async def _embed_async() -> None:
            try:
                provider = get_embedding_provider()
                async with get_db_context() as db:
                    result = await db.execute(select(Message).where(Message.id.in_(message_ids)))
                    messages = result.scalars().all()

                    embedded = 0
                    for msg in messages:
                        if not msg.content or not msg.content.strip():
                            continue

                        content_hash = compute_content_hash(msg.content)

                        existing = await db.execute(
                            select(MemoryItem.id).where(
                                MemoryItem.content_hash == content_hash,
                                MemoryItem.user_id == user_id,
                            )
                        )
                        if existing.scalar_one_or_none():
                            continue

                        cached = await get_cached_embedding(content_hash)
                        if cached:
                            embedding = cached
                        else:
                            embedding = await provider.embed_single(msg.content)
                            await set_cached_embedding(content_hash, embedding)

                        memory_item = MemoryItem(
                            user_id=user_id,
                            thread_id=msg.thread_id,
                            source_message_id=msg.id,
                            type="message",
                            text=msg.content,
                            embedding=embedding,
                            embedding_model=provider.model,
                            content_hash=content_hash,
                            metadata_={"role": msg.role, "message_id": msg.id},
                        )
                        db.add(memory_item)
                        embedded += 1

                    if embedded > 0:
                        await db.commit()

                    logger.info(
                        "embed_asyncio_task_completed",
                        message_count=len(message_ids),
                        embedded=embedded,
                        user_id=user_id,
                    )
            except Exception as e:
                logger.error(
                    "embed_asyncio_task_failed",
                    message_ids=message_ids,
                    user_id=user_id,
                    error=str(e),
                )

        try:
            loop = asyncio.get_running_loop()
            loop.create_task(_embed_async())
        except RuntimeError:
            pass

        logger.info(
            "embed_enqueued_asyncio",
            message_count=len(message_ids),
            user_id=user_id,
        )
        return None


@celery_app.task(
    name="app.worker.tasks.embed_memory_items",
    queue="embedding",
    autoretry_for=(Exception,),
    retry_kwargs={"max_retries": 3},
    retry_backoff=True,
    retry_backoff_max=60,
    retry_jitter=True,
)
def embed_memory_items(item_ids: list[str], user_id: str | None = None) -> dict[str, Any]:
    """
    Embed archival memory items that don't yet have embeddings.

    Similar to ``embed_messages`` but operates on ``MemoryItem`` rows directly
    (archival items inserted by the agent have no source message).

    Args:
        item_ids: List of MemoryItem IDs to embed
        user_id: User who owns the items (for logging)

    Returns:
        Dict with task result information
    """

    async def _embed() -> dict[str, Any]:
        from app.db.models import MemoryItem
        from app.services.embedding.selector import get_embedding_provider
        from app.services.redis.cache import compute_content_hash

        provider = get_embedding_provider()
        embedded = 0

        async with get_db_context() as db:
            result = await db.execute(select(MemoryItem).where(MemoryItem.id.in_(item_ids)))
            items = result.scalars().all()

            for item in items:
                if item.embedding is not None:
                    continue
                if not item.text or not item.text.strip():
                    continue

                embedding = await provider.embed_single(item.text)
                item.embedding = embedding
                item.embedding_model = provider.model
                item.content_hash = compute_content_hash(item.text)
                embedded += 1

            if embedded > 0:
                await db.commit()

        return {"embedded": embedded, "total": len(items)}

    result: dict[str, Any] = _run_async(_embed())

    logger.info(
        "embed_memory_items_completed",
        item_ids=item_ids,
        user_id=user_id,
        **result,
    )

    return result


def enqueue_embed_archival_items(
    item_ids: list[str],
    user_id: str,
) -> str | None:
    """Enqueue embedding for archival memory items.

    Uses Celery if configured, otherwise runs as an asyncio background task.
    Mirrors :func:`enqueue_embed_messages` but operates on ``MemoryItem`` rows
    directly (archival items have no source message).

    Args:
        item_ids: MemoryItem IDs to embed.
        user_id: User who owns the items.

    Returns:
        Celery task ID if using Celery, None otherwise.
    """
    if settings.use_celery:
        task = embed_memory_items.delay(item_ids, user_id)
        task_id: str = task.id
        logger.info(
            "archival_embed_enqueued",
            task_id=task_id,
            item_count=len(item_ids),
            user_id=user_id,
        )
        return task_id
    else:
        import asyncio

        from app.services.tools.executor import _embed_archival_item_async

        async def _embed_all() -> None:
            for item_id in item_ids:
                logger.info("archival_embed_scheduling", item_id=item_id)
                await _embed_archival_item_async(item_id, user_id)

        try:
            loop = asyncio.get_running_loop()
            loop.create_task(_embed_all())
        except RuntimeError:
            pass

        logger.info(
            "archival_embed_enqueued_asyncio",
            item_count=len(item_ids),
            user_id=user_id,
        )
        return None


@celery_app.task(
    name="app.worker.tasks.reembed_all",
    queue="embedding",
    time_limit=3600,  # 1 hour hard limit for full re-embed
    soft_time_limit=3500,
)
def reembed_all(batch_delay_ms: int = 0) -> dict[str, Any]:
    """
    Re-embed all memory items using the current embedding model.

    Safe, resumable, zero-downtime re-embedding job.
    Processes items where embedding_model != current model in batches.
    Each batch is committed independently, so crashes are resumable.

    Args:
        batch_delay_ms: Optional delay between batches to avoid overloading Ollama

    Returns:
        Dict with total processed, skipped, and error counts
    """
    import time

    async def _reembed() -> dict[str, Any]:
        from app.db.models import MemoryItem
        from app.services.embedding.selector import get_embedding_provider
        from app.services.redis.cache import invalidate_all_embedding_cache

        provider = get_embedding_provider()
        current_model = provider.model
        batch_size = settings.embedding_batch_size
        total_processed = 0
        total_errors = 0
        batch_num = 0

        while True:
            async with get_db_context() as db:
                # Fetch next batch of stale items
                result = await db.execute(
                    select(MemoryItem)
                    .where(
                        (MemoryItem.embedding_model != current_model)
                        | (MemoryItem.embedding_model.is_(None))
                        | (MemoryItem.embedding.is_(None))
                    )
                    .order_by(MemoryItem.id)
                    .limit(batch_size)
                )
                items = result.scalars().all()

                if not items:
                    break

                batch_num += 1
                texts = [item.text for item in items]

                try:
                    embeddings = await provider.embed(texts)

                    for item, emb in zip(items, embeddings, strict=True):
                        item.embedding = emb
                        item.embedding_model = current_model

                    await db.commit()
                    total_processed += len(items)

                    logger.info(
                        "reembed_batch_completed",
                        batch=batch_num,
                        batch_size=len(items),
                        total_processed=total_processed,
                    )
                except Exception as e:
                    logger.error(
                        "reembed_batch_failed",
                        batch=batch_num,
                        error=str(e),
                    )
                    total_errors += len(items)
                    await db.rollback()

            if batch_delay_ms > 0:
                time.sleep(batch_delay_ms / 1000.0)

        # Invalidate embedding cache after full re-embed
        if total_processed > 0:
            await invalidate_all_embedding_cache()

        return {
            "model": current_model,
            "total_processed": total_processed,
            "total_errors": total_errors,
            "batches": batch_num,
        }

    result: dict[str, Any] = _run_async(_reembed())

    logger.info("reembed_all_completed", **result)
    return result


@celery_app.task(
    name="app.worker.tasks.prune_old_runs",
    queue="default",
)
def prune_old_runs() -> dict[str, Any]:
    """
    Prune runs in two passes:

    1. Soft-delete runs older than event_retention_days (sets deleted_at).
    2. Hard-delete runs that were soft-deleted more than run_soft_delete_grace_days
       ago (permanent removal; cascades to run_events via FK).
    """
    soft_cutoff = datetime.now(UTC) - timedelta(days=settings.event_retention_days)
    hard_cutoff = datetime.now(UTC) - timedelta(days=settings.run_soft_delete_grace_days)

    async def _prune() -> tuple[int, int]:
        async with get_db_context() as db:
            # Pass 1: soft-delete runs past the retention window
            soft_result = await db.execute(
                select(Run).where(Run.created_at < soft_cutoff).where(Run.deleted_at.is_(None))
            )
            soft_runs = soft_result.scalars().all()
            now = datetime.now(UTC)
            for run in soft_runs:
                run.deleted_at = now

            # Pass 2: hard-delete runs past the grace period
            # Cascades to run_events automatically (FK ondelete=CASCADE)
            hard_result = await db.execute(
                select(Run).where(Run.deleted_at.is_not(None)).where(Run.deleted_at < hard_cutoff)
            )
            hard_runs = hard_result.scalars().all()
            for run in hard_runs:
                await db.delete(run)

            await db.commit()
            return len(soft_runs), len(hard_runs)

    soft_count, hard_count = _run_async(_prune())

    logger.info(
        "prune_old_runs_completed",
        soft_deleted=soft_count,
        hard_deleted=hard_count,
        soft_cutoff=soft_cutoff.isoformat(),
        hard_cutoff=hard_cutoff.isoformat(),
    )

    return {
        "soft_deleted": soft_count,
        "hard_deleted": hard_count,
        "soft_cutoff": soft_cutoff.isoformat(),
        "hard_cutoff": hard_cutoff.isoformat(),
    }


# ---------------------------------------------------------------------------
# Task: execute_agent_task (Phase 7.4 — subagent tasks)
# ---------------------------------------------------------------------------


@celery_app.task(
    name="app.worker.tasks.execute_agent_task",
    queue="subagents",
    autoretry_for=(Exception,),
    retry_kwargs={"max_retries": 2},
    retry_backoff=True,
    retry_backoff_max=30,
    retry_jitter=True,
    time_limit=settings.subagent_task_time_limit,
    soft_time_limit=settings.subagent_task_soft_time_limit,
)
def execute_agent_task(task_id: str, parent_run_id: str) -> dict:  # type: ignore[type-arg]
    """Execute a subagent task in the background.

    Runs a skill-driven mini ReAct loop with read-only tool access.
    """
    logger.info("celery_agent_task_started", task_id=task_id, parent_run_id=parent_run_id)

    from app.services.tasks.executor import execute_agent_task as async_execute

    _run_async(async_execute(task_id, parent_run_id))

    return {"status": "completed", "task_id": task_id}


def enqueue_agent_task(task_id: str, parent_run_id: str) -> str:
    """Enqueue a subagent task via Celery.  Returns the Celery task ID."""
    task = execute_agent_task.delay(task_id, parent_run_id)
    return task.id  # type: ignore[return-value]

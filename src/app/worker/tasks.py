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
        from app.services.chat_runner import run_generation as async_run_generation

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
        from app.services.chat_runner import _update_run_status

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
    name="app.worker.tasks.prune_old_runs",
    queue="default",
)
def prune_old_runs() -> dict[str, Any]:
    """
    Soft delete runs older than retention period.

    Sets deleted_at on runs older than event_retention_days.
    Hard deletion can be added later if needed.
    """
    cutoff = datetime.now(UTC) - timedelta(days=settings.event_retention_days)

    async def _soft_delete() -> int:
        async with get_db_context() as db:
            result = await db.execute(
                select(Run).where(Run.created_at < cutoff).where(Run.deleted_at.is_(None))
            )
            runs = result.scalars().all()
            for run in runs:
                run.deleted_at = datetime.now(UTC)
            await db.commit()
            return len(runs)

    deleted_count = _run_async(_soft_delete())

    logger.info(
        "prune_old_runs_completed",
        deleted_count=deleted_count,
        cutoff=cutoff.isoformat(),
    )

    return {
        "deleted": deleted_count,
        "cutoff": cutoff.isoformat(),
    }

"""Chat generation runner with Redis event streaming."""

import asyncio
import contextlib
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, cast, func, or_, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.models import Message, Run, RunEvent
from app.db.session import get_db_context
from app.services.llm.selector import stream_with_fallback
from app.services.redis_cache import compute_prompt_hash, get_cached_response, set_cached_response
from app.services.redis_events import emit_event
from app.services.redis_memory import get_or_load_messages, sync_message_to_memory
from app.services.run_lock import (
    clear_cancellation,
    is_cancellation_requested,
    release_run_lock,
)

logger = get_logger(__name__)


class CancellationError(Exception):
    """Raised when a run is cancelled by the user."""

    pass


async def _update_run_status(
    db: AsyncSession,
    run_id: str,
    status: str,
    error: str | None = None,
    started: bool = False,
    finished: bool = False,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Update run status in database."""
    values: dict[str, Any] = {"status": status}

    if error is not None:
        values["error"] = error
    if started:
        values["started_at"] = datetime.now(UTC)
    if finished:
        values["finished_at"] = datetime.now(UTC)
    if metadata:
        # Server-side JSONB merge using PostgreSQL || operator
        values["metadata_"] = func.coalesce(Run.metadata_, cast({}, JSONB)).op("||")(
            cast(metadata, JSONB)
        )

    await db.execute(update(Run).where(Run.id == run_id).values(**values))
    await db.commit()


async def _stage_event_to_db(
    db: AsyncSession,
    run_id: str,
    seq: int,
    event_type: str,
    data: dict[str, Any] | None = None,
) -> None:
    """Stage an event for DB insert. Caller must commit."""
    event = RunEvent(
        run_id=run_id,
        seq=seq,
        type=event_type,
        data=data,
    )
    db.add(event)
    # Don't commit here, let caller manage transactions


async def run_generation(
    run_id: str,
    thread_id: str,
    use_cache: bool = True,
) -> None:
    """
    Execute the generation flow for a run.

    This is the main background task that:
    1. Updates run status to running
    2. Assembles the prompt from conversation history
    3. Checks cache for existing response
    4. Streams tokens from LLM provider
    5. Persists the assistant message
    6. Updates short-term memory
    7. Emits completion events

    Args:
        run_id: The run identifier
        thread_id: The thread identifier
        use_cache: Whether to check/use cache (default: True)
    """
    seq = 0

    try:
        async with get_db_context() as db:
            # Check if already completed (idempotency)
            result = await db.execute(select(Run.status).where(Run.id == run_id))
            current_status = result.scalar()
            if current_status in ("completed", "failed", "cancelled"):
                logger.info("run_already_finished", run_id=run_id, status=current_status)
                return

            # Check if cancellation was requested before we started
            if await is_cancellation_requested(run_id):
                logger.info("run_cancelled_before_start", run_id=run_id)
                await _update_run_status(
                    db, run_id, "cancelled", error="Cancelled before start", finished=True
                )
                await emit_event(run_id, "run.cancelled", {"run_id": run_id}, 1)
                await release_run_lock(thread_id, run_id)
                await clear_cancellation(run_id)
                return

            # Update status to running
            await _update_run_status(db, run_id, "running", started=True)

            # Emit run.created event
            seq += 1
            await emit_event(run_id, "run.created", {"run_id": run_id, "thread_id": thread_id}, seq)

            # Get conversation history from Redis (with Postgres fallback)
            messages = await get_or_load_messages(thread_id, db)
            logger.debug("context_loaded", thread_id=thread_id, message_count=len(messages))

            # Convert to LLM format
            llm_messages = [{"role": m["role"], "content": m["content"]} for m in messages]

            # Check cache
            prompt_hash = compute_prompt_hash(llm_messages)
            cached_response = None

            if use_cache:
                cached_response = await get_cached_response(prompt_hash)

            provider_name = "cache"
            assistant_content = ""

            if cached_response:
                # Cache hit - emit event and use cached response
                logger.info("cache_hit", run_id=run_id, prompt_hash=prompt_hash)
                seq += 1
                await emit_event(run_id, "run.cache_hit", {"prompt_hash": prompt_hash}, seq)

                # Emit message created
                seq += 1
                await emit_event(
                    run_id,
                    "message.created",
                    {"role": "assistant", "source": "cache"},
                    seq,
                )

                # Stream cached response as tokens (for consistent client behavior)
                words = cached_response.split(" ")
                for i, word in enumerate(words):
                    # Check for cancellation
                    if await is_cancellation_requested(run_id):
                        logger.info("run_cancelled_during_cache_stream", run_id=run_id)
                        raise CancellationError("Run cancelled by user")

                    token = f" {word}" if i > 0 else word
                    seq += 1
                    await emit_event(run_id, "assistant.token", {"token": token}, seq)
                    assistant_content += token
                    # Small delay to avoid overwhelming clients
                    await asyncio.sleep(0.01)
            else:
                # No cache - stream from LLM
                token_stream, provider_name = await stream_with_fallback(llm_messages)

                # Emit message created event
                seq += 1
                await emit_event(
                    run_id,
                    "message.created",
                    {"role": "assistant", "provider": provider_name},
                    seq,
                )

                # Stream tokens with cancellation check
                try:
                    token_count = 0
                    async for token in token_stream:
                        # Check for cancellation every 10 tokens (balance responsiveness vs overhead)
                        token_count += 1
                        if token_count % 10 == 0 and await is_cancellation_requested(run_id):
                            logger.info("run_cancelled_during_stream", run_id=run_id)
                            raise CancellationError("Run cancelled by user")

                        seq += 1
                        await emit_event(run_id, "assistant.token", {"token": token}, seq)
                        assistant_content += token
                except CancellationError:
                    raise
                except Exception as e:
                    logger.error("token_stream_error", run_id=run_id, error=str(e))
                    raise

                # Cache the response
                if assistant_content and provider_name != "stub":
                    await set_cached_response(prompt_hash, assistant_content)

            # Emit completion event
            seq += 1
            await emit_event(
                run_id,
                "assistant.completed",
                {"content_length": len(assistant_content)},
                seq,
            )

            # Persist assistant message
            assistant_message = Message(
                thread_id=thread_id,
                role="assistant",
                content=assistant_content,
                metadata_={"run_id": run_id, "provider": provider_name},
            )
            db.add(assistant_message)
            await db.flush()

            # Update short-term memory
            await sync_message_to_memory(
                thread_id,
                assistant_message.id,
                "assistant",
                assistant_content,
            )

            # Save important events to DB for audit
            await _stage_event_to_db(db, run_id, 1, "run.created", {"thread_id": thread_id})
            await _stage_event_to_db(
                db,
                run_id,
                seq,
                "assistant.completed",
                {
                    "message_id": assistant_message.id,
                    "content_length": len(assistant_content),
                    "provider": provider_name,
                },
            )
            # Persist run.completed event
            await _stage_event_to_db(
                db,
                run_id,
                seq + 1,
                "run.completed",
                {
                    "message_id": assistant_message.id,
                    "provider": provider_name,
                },
            )

            # Update run to completed
            await _update_run_status(
                db,
                run_id,
                "completed",
                finished=True,
                metadata={
                    "provider": provider_name,
                    "message_id": assistant_message.id,
                    "token_count": len(assistant_content.split()),
                },
            )

            # Emit final run.completed event
            seq += 1
            await emit_event(
                run_id,
                "run.completed",
                {
                    "run_id": run_id,
                    "message_id": assistant_message.id,
                    "provider": provider_name,
                },
                seq,
            )

            logger.info(
                "run_completed",
                run_id=run_id,
                provider=provider_name,
                content_length=len(assistant_content),
            )

            # Release the run lock
            await release_run_lock(thread_id, run_id)

    except CancellationError:
        # Handle cancellation
        logger.info("run_cancelled", run_id=run_id, partial_content_length=len(assistant_content))

        try:
            async with get_db_context() as db:
                # Save partial message if there's any content
                if assistant_content:
                    # Get run's started_at for proper message ordering
                    run_result = await db.execute(select(Run.started_at).where(Run.id == run_id))
                    run_started_at = run_result.scalar_one_or_none()

                    partial_message = Message(
                        thread_id=thread_id,
                        role="assistant",
                        content=assistant_content,
                        status="partial",
                        metadata_={"run_id": run_id, "cancelled": True},
                    )
                    # Use run's started_at for proper ordering (before the override message)
                    if run_started_at:
                        partial_message.created_at = run_started_at
                    db.add(partial_message)
                    await db.flush()

                    logger.info(
                        "partial_message_saved",
                        run_id=run_id,
                        message_id=partial_message.id,
                        content_length=len(assistant_content),
                    )

                    # Store message_id in run metadata so we can link to it
                    await _update_run_status(
                        db,
                        run_id,
                        "cancelled",
                        error="Cancelled by user",
                        finished=True,
                        metadata={"message_id": partial_message.id},
                    )
                else:
                    # No partial message to save
                    await _update_run_status(
                        db, run_id, "cancelled", error="Cancelled by user", finished=True
                    )
                # Persist run.cancelled event
                await _stage_event_to_db(
                    db,
                    run_id,
                    seq + 1,
                    "run.cancelled",
                    {"partial_content_length": len(assistant_content)},
                )
                await db.commit()
        except Exception as db_error:
            logger.error("run_status_update_failed", run_id=run_id, error=str(db_error))

        # Emit cancellation event
        seq += 1
        await emit_event(run_id, "run.cancelled", {"run_id": run_id}, seq)

        # Clean up
        await release_run_lock(thread_id, run_id)
        await clear_cancellation(run_id)

    except Exception as e:
        logger.error("run_failed", run_id=run_id, error=str(e))

        # Update run to failed
        try:
            async with get_db_context() as db:
                await _update_run_status(db, run_id, "failed", error=str(e), finished=True)
                # Persist run.failed event
                await _stage_event_to_db(
                    db,
                    run_id,
                    seq + 1,
                    "run.failed",
                    {"error": str(e)},
                )
                await db.commit()
        except Exception as db_error:
            logger.error("run_status_update_failed", run_id=run_id, error=str(db_error))

        # Emit error event
        seq += 1
        await emit_event(run_id, "error", {"error": str(e)}, seq)
        seq += 1
        await emit_event(run_id, "run.failed", {"run_id": run_id, "error": str(e)}, seq)

        # Release the run lock
        await release_run_lock(thread_id, run_id)


def start_generation_task(run_id: str, thread_id: str) -> asyncio.Task[None] | str:
    """
    Start a background generation task.

    Uses Celery if USE_CELERY=true, otherwise uses asyncio.

    Args:
        run_id: The run identifier
        thread_id: The thread identifier

    Returns:
        The asyncio Task (if using asyncio) or Celery task ID (if using Celery)
    """
    settings = get_settings()

    if settings.use_celery:
        # Use Celery for production
        from app.worker.tasks import enqueue_generation

        task_id = enqueue_generation(run_id, thread_id)
        logger.info(
            "generation_started_celery",
            run_id=run_id,
            thread_id=thread_id,
            celery_task_id=task_id,
        )
        return task_id
    else:
        # Use asyncio for development
        task = asyncio.create_task(run_generation(run_id, thread_id))
        task.add_done_callback(lambda t: _task_done_callback(t, run_id))
        logger.info(
            "generation_started_asyncio",
            run_id=run_id,
            thread_id=thread_id,
        )
        return task


def _task_done_callback(task: asyncio.Task[None], run_id: str) -> None:
    """Handle task completion/failure."""
    if task.cancelled():
        logger.warning("generation_task_cancelled", run_id=run_id)
    elif task.exception():
        logger.error(
            "generation_task_exception",
            run_id=run_id,
            error=str(task.exception()),
        )


# ---------------------------------------------------------------------------
# Run cleanup (startup + periodic)
# ---------------------------------------------------------------------------


async def cleanup_stale_runs() -> None:
    """
    Mark any runs stuck in 'queued' or 'running' as 'failed'.

    Called during startup to clean up runs that were interrupted
    by a server restart.
    """
    async with get_db_context() as db:
        result = await db.execute(
            update(Run)
            .where(Run.status.in_(["queued", "running"]))
            .where(Run.deleted_at.is_(None))
            .values(
                status="failed",
                error="Server restarted before completion",
                finished_at=datetime.now(UTC),
            )
            .returning(Run.id)
        )
        failed_ids = [row[0] for row in result.fetchall()]
        await db.commit()

        if failed_ids:
            logger.warning(
                "stale_runs_cleaned",
                count=len(failed_ids),
                run_ids=failed_ids[:20],  # cap log size
            )
            # Emit run.failed events so SSE clients get a clean termination
            for run_id in failed_ids:
                with contextlib.suppress(Exception):  # Redis may not be available yet
                    await emit_event(
                        run_id,
                        "run.failed",
                        {"error": "Server restarted before completion", "run_id": run_id},
                    )
        else:
            logger.info("no_stale_runs_found")


# Periodic cleanup task
_cleanup_task: asyncio.Task[None] | None = None


async def _periodic_run_cleanup(
    interval: int,
    queued_timeout: int,
    running_timeout: int,
) -> None:
    """
    Periodically check for stuck runs and mark them as failed.

    Args:
        interval: Seconds between checks
        queued_timeout: Seconds after which a 'queued' run is considered stale
        running_timeout: Seconds after which a 'running' run is considered stale
    """
    while True:
        try:
            await asyncio.sleep(interval)
            queued_cutoff = datetime.now(UTC) - timedelta(seconds=queued_timeout)
            running_cutoff = datetime.now(UTC) - timedelta(seconds=running_timeout)

            async with get_db_context() as db:
                result = await db.execute(
                    update(Run)
                    .where(
                        or_(
                            and_(Run.status == "queued", Run.created_at < queued_cutoff),
                            and_(
                                Run.status == "running",
                                or_(
                                    Run.started_at.is_(None),
                                    Run.started_at < running_cutoff,
                                ),
                            ),
                        )
                    )
                    .where(Run.deleted_at.is_(None))
                    .values(
                        status="failed",
                        error=f"Stale run timeout (queued>{queued_timeout}s / running>{running_timeout}s)",
                        finished_at=datetime.now(UTC),
                    )
                    .returning(Run.id)
                )
                timed_out_ids = [row[0] for row in result.fetchall()]
                await db.commit()

                if timed_out_ids:
                    logger.warning(
                        "stale_runs_timed_out",
                        count=len(timed_out_ids),
                        run_ids=timed_out_ids[:20],
                    )
                    for run_id in timed_out_ids:
                        with contextlib.suppress(Exception):
                            await emit_event(
                                run_id,
                                "run.failed",
                                {"error": "Stale run timeout", "run_id": run_id},
                            )
                else:
                    logger.debug("periodic_cleanup_sweep", cleaned=0)

        except asyncio.CancelledError:
            logger.info("periodic_run_cleanup_cancelled")
            break
        except Exception:
            logger.exception("periodic_run_cleanup_error")


def start_periodic_cleanup() -> asyncio.Task[None]:
    """Start the periodic stale-run cleanup background task."""
    global _cleanup_task
    settings = get_settings()
    _cleanup_task = asyncio.create_task(
        _periodic_run_cleanup(
            interval=settings.stale_run_check_interval_seconds,
            queued_timeout=settings.stale_queued_timeout_seconds,
            running_timeout=settings.stale_running_timeout_seconds,
        )
    )
    logger.info(
        "periodic_cleanup_started",
        interval=settings.stale_run_check_interval_seconds,
        queued_timeout=settings.stale_queued_timeout_seconds,
        running_timeout=settings.stale_running_timeout_seconds,
    )
    return _cleanup_task


async def stop_periodic_cleanup() -> None:
    """Stop the periodic cleanup task."""
    global _cleanup_task
    if _cleanup_task is not None and not _cleanup_task.done():
        _cleanup_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await _cleanup_task
        _cleanup_task = None
        logger.info("periodic_cleanup_stopped")

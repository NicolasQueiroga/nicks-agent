"""Run cleanup: stale run detection and periodic sweep."""

import asyncio
import contextlib
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, or_, update

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.models import Run
from app.db.session import get_db_context
from app.services.redis.events import emit_event

logger = get_logger(__name__)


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

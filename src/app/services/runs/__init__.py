"""Run lifecycle services — generation, cleanup, locking."""

from app.services.runs.cleanup import (
    cleanup_stale_runs,
    start_periodic_cleanup,
    stop_periodic_cleanup,
)
from app.services.runs.generator import (
    CancellationError,
    run_generation,
    start_generation_task,
)
from app.services.runs.lock import (
    acquire_run_lock,
    clear_cancellation,
    force_release_lock,
    get_lock_holder,
    is_cancellation_requested,
    release_run_lock,
    request_cancellation,
)

__all__ = [
    # Generator
    "CancellationError",
    "run_generation",
    "start_generation_task",
    # Cleanup
    "cleanup_stale_runs",
    "start_periodic_cleanup",
    "stop_periodic_cleanup",
    # Lock
    "acquire_run_lock",
    "clear_cancellation",
    "force_release_lock",
    "get_lock_holder",
    "is_cancellation_requested",
    "release_run_lock",
    "request_cancellation",
]

"""Celery application configuration."""

from celery import Celery
from celery.schedules import crontab

from app.core.config import settings

# Create Celery app with Redis as broker
celery_app = Celery(
    "nicks-api",
    broker=settings.redis_url,
    backend=settings.redis_url,  # Optional: store task results
    include=["app.worker.tasks"],
)

# Celery configuration
celery_app.conf.update(
    # Task settings
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    # Task execution
    task_acks_late=True,  # Acknowledge after task completes (for reliability)
    task_reject_on_worker_lost=True,  # Reject task if worker dies
    # Time limits
    task_time_limit=settings.celery_task_time_limit,  # Hard limit (kill)
    task_soft_time_limit=settings.celery_task_soft_time_limit,  # Soft limit (exception)
    # Retry settings (can be overridden per-task)
    task_default_retry_delay=settings.run_retry_base_delay_seconds,
    # Worker settings
    worker_prefetch_multiplier=1,  # Fetch one task at a time (for long tasks)
    worker_concurrency=settings.celery_worker_concurrency,
    # Result backend settings
    result_expires=3600,  # Results expire after 1 hour
    # Task routing (optional, for future scaling)
    task_routes={
        "app.worker.tasks.generate_run": {"queue": "generation"},
        "app.worker.tasks.embed_messages": {"queue": "embedding"},
        "app.worker.tasks.reembed_all": {"queue": "embedding"},
        "app.worker.tasks.execute_agent_task": {"queue": "subagents"},
    },
    # Default queue
    task_default_queue="default",
    # Periodic tasks (Celery Beat)
    beat_schedule={
        "prune-old-runs": {
            "task": "app.worker.tasks.prune_old_runs",
            "schedule": crontab(hour=3, minute=0),  # Daily at 03:00 UTC
        },
    },
)

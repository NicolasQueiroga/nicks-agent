"""Dispatch helpers for subagent tasks — spawn + result retrieval.

Used by the tool executor to handle ``spawn_task`` and ``get_task_result``.
"""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.models.agent_task import AgentTask
from app.db.models.skill import Skill

logger = get_logger(__name__)


async def spawn_task(
    skill_name: str,
    prompt: str,
    user_id: str,
    parent_run_id: str,
    db: AsyncSession,
) -> dict[str, Any]:
    """Create an AgentTask and enqueue it for background execution.

    Returns a tool-result dict with ``task_id`` on success.
    """
    settings = get_settings()

    # Validate skill exists and is active
    result = await db.execute(
        select(Skill.id, Skill.name).where(
            Skill.name == skill_name,
            Skill.is_active.is_(True),
        )
    )
    skill_row = result.first()
    if skill_row is None:
        return {
            "status": "error",
            "message": f"Skill '{skill_name}' not found or inactive.",
        }

    # Check concurrent task limit
    active_count_result = await db.execute(
        select(func.count()).where(
            AgentTask.parent_run_id == parent_run_id,
            AgentTask.status.in_(["queued", "running"]),
        )
    )
    active_count = active_count_result.scalar_one()
    if active_count >= settings.subagent_max_concurrent:
        return {
            "status": "error",
            "message": (
                f"Concurrent task limit reached ({settings.subagent_max_concurrent}). "
                "Wait for existing tasks to complete."
            ),
        }

    # Create task row — commit immediately so the background worker can
    # read it (it uses a separate DB session).
    task = AgentTask(
        parent_run_id=parent_run_id,
        user_id=user_id,
        skill_name=skill_name,
        prompt=prompt,
    )
    db.add(task)
    await db.flush()  # Get ID
    await db.commit()  # Commit so worker can see the row

    # Enqueue for background execution
    _enqueue_agent_task(task.id, parent_run_id)

    logger.info(
        "task_spawned",
        task_id=task.id,
        skill_name=skill_name,
        parent_run_id=parent_run_id,
        user_id=user_id,
    )

    return {
        "status": "ok",
        "task_id": task.id,
        "message": f"Task spawned with skill '{skill_name}'. Use get_task_result('{task.id}') to check progress.",
    }


async def get_task_result(
    task_id: str,
    user_id: str,
    db: AsyncSession,
) -> dict[str, Any]:
    """Check the status and result of a previously spawned task.

    Returns a tool-result dict with status, result, and timing info.
    """
    result = await db.execute(select(AgentTask).where(AgentTask.id == task_id))
    task = result.scalar_one_or_none()

    if task is None:
        return {"status": "error", "message": f"Task '{task_id}' not found."}

    # Security: verify ownership
    if task.user_id != user_id:
        return {"status": "error", "message": f"Task '{task_id}' not found."}

    response: dict[str, Any] = {
        "status": task.status,
        "skill_name": task.skill_name,
    }

    if task.status == "completed":
        response["result"] = task.result
        if task.metadata_:
            response["duration_ms"] = task.metadata_.get("duration_ms")
    elif task.status == "failed":
        response["error"] = task.error
    elif task.status in ("queued", "running"):
        response["message"] = f"Task is still {task.status}. Try again shortly."

    return response


def _enqueue_agent_task(task_id: str, parent_run_id: str) -> str | None:
    """Enqueue via Celery or asyncio fallback."""
    import asyncio

    settings = get_settings()

    if settings.use_celery:
        from app.worker.tasks import enqueue_agent_task

        return enqueue_agent_task(task_id, parent_run_id)

    # Asyncio fallback for dev mode
    async def _run_async() -> None:
        from app.services.tasks.executor import execute_agent_task

        await execute_agent_task(task_id, parent_run_id)

    try:
        loop = asyncio.get_running_loop()
        loop.create_task(_run_async())
    except RuntimeError:
        pass  # No loop — skip

    return None

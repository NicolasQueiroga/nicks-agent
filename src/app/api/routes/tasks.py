"""Admin endpoints for inspecting and managing subagent tasks."""

from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select

from app.api.deps import ApiKey, DbSession
from app.core.config import get_settings
from app.db.models.agent_task import AgentTask
from app.schemas.agent_task import AgentTaskListResponse, AgentTaskResponse

router = APIRouter(tags=["Tasks"])


def _require_admin(api_key: str) -> None:
    """Raise 401 if the caller is not the admin."""
    if api_key != get_settings().api_key:
        raise HTTPException(status_code=401, detail="Admin access required.")


@router.get("", response_model=AgentTaskListResponse)
async def list_tasks(
    db: DbSession,
    api_key: ApiKey,
    status: str | None = None,
    user_id: str | None = None,
    parent_run_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> Any:
    """List agent tasks (admin only)."""
    _require_admin(api_key)

    query = select(AgentTask).order_by(AgentTask.created_at.desc())
    count_query = select(func.count()).select_from(AgentTask)

    if status:
        query = query.where(AgentTask.status == status)
        count_query = count_query.where(AgentTask.status == status)
    if user_id:
        query = query.where(AgentTask.user_id == user_id)
        count_query = count_query.where(AgentTask.user_id == user_id)
    if parent_run_id:
        query = query.where(AgentTask.parent_run_id == parent_run_id)
        count_query = count_query.where(AgentTask.parent_run_id == parent_run_id)

    total = (await db.execute(count_query)).scalar_one()
    result = await db.execute(query.offset(offset).limit(limit))
    tasks = result.scalars().all()

    return AgentTaskListResponse(
        tasks=[AgentTaskResponse.model_validate(t, from_attributes=True) for t in tasks],
        total=total,
    )


@router.get("/{task_id}", response_model=AgentTaskResponse)
async def get_task(
    task_id: str,
    db: DbSession,
    api_key: ApiKey,
) -> Any:
    """Get a single agent task by ID (admin only)."""
    _require_admin(api_key)

    result = await db.execute(select(AgentTask).where(AgentTask.id == task_id))
    task = result.scalar_one_or_none()
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found.")

    return AgentTaskResponse.model_validate(task, from_attributes=True)


@router.post("/{task_id}/cancel", status_code=200)
async def cancel_task(
    task_id: str,
    db: DbSession,
    api_key: ApiKey,
) -> dict[str, str]:
    """Cancel a queued or running task (admin only)."""
    _require_admin(api_key)

    result = await db.execute(select(AgentTask).where(AgentTask.id == task_id))
    task = result.scalar_one_or_none()
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found.")

    if task.status not in ("queued", "running"):
        raise HTTPException(
            status_code=409,
            detail=f"Cannot cancel task in '{task.status}' state.",
        )

    task.status = "cancelled"
    await db.commit()

    return {"status": "cancelled", "task_id": task_id}

"""Tests for admin task inspection endpoints."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.db.models.agent_task import AgentTask


def _make_task_row(**overrides: object) -> AgentTask:
    """Create a mock AgentTask row with sensible defaults."""
    defaults = {
        "id": "task-1",
        "parent_run_id": "run-1",
        "user_id": "user-1",
        "skill_name": "resumo",
        "status": "completed",
        "prompt": "Resuma a conversa.",
        "result": "Resumo: o usuário trabalha com IA.",
        "error": None,
        "metadata_": {"duration_ms": 1234},
        "created_at": datetime(2026, 4, 12, tzinfo=UTC),
        "started_at": datetime(2026, 4, 12, 0, 0, 1, tzinfo=UTC),
        "finished_at": datetime(2026, 4, 12, 0, 0, 5, tzinfo=UTC),
    }
    defaults.update(overrides)
    task = MagicMock(spec=AgentTask)
    for k, v in defaults.items():
        setattr(task, k, v)
    return task


# ---------------------------------------------------------------------------
# List tasks
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_tasks(mock_db, monkeypatch):
    """GET /v1/admin/tasks returns paginated task list."""
    from app.api.routes.tasks import list_tasks

    tasks = [_make_task_row(), _make_task_row(id="task-2", skill_name="organizador")]

    # First call: count, second call: results
    count_result = MagicMock()
    count_result.scalar_one.return_value = 2

    list_result = MagicMock()
    list_result.scalars.return_value.all.return_value = tasks

    mock_db.execute = AsyncMock(side_effect=[count_result, list_result])

    monkeypatch.setattr("app.api.routes.tasks.get_settings", lambda: MagicMock(api_key="admin-key"))

    result = await list_tasks(
        db=mock_db,
        api_key="admin-key",
        status=None,
        user_id=None,
        parent_run_id=None,
        limit=50,
        offset=0,
    )
    assert result.total == 2
    assert len(result.tasks) == 2


@pytest.mark.asyncio
async def test_list_tasks_non_admin_rejected(mock_db, monkeypatch):
    """Non-admin key gets 401."""
    from fastapi import HTTPException

    from app.api.routes.tasks import list_tasks

    monkeypatch.setattr("app.api.routes.tasks.get_settings", lambda: MagicMock(api_key="admin-key"))

    with pytest.raises(HTTPException) as exc:
        await list_tasks(
            db=mock_db,
            api_key="wrong-key",
            status=None,
            user_id=None,
            parent_run_id=None,
            limit=50,
            offset=0,
        )
    assert exc.value.status_code == 401


# ---------------------------------------------------------------------------
# Get task
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_task(mock_db, monkeypatch):
    """GET /v1/admin/tasks/{id} returns task detail."""
    from app.api.routes.tasks import get_task

    task = _make_task_row()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = task
    mock_db.execute = AsyncMock(return_value=mock_result)

    monkeypatch.setattr("app.api.routes.tasks.get_settings", lambda: MagicMock(api_key="admin-key"))

    result = await get_task(task_id="task-1", db=mock_db, api_key="admin-key")
    assert result.id == "task-1"
    assert result.skill_name == "resumo"


@pytest.mark.asyncio
async def test_get_task_not_found(mock_db, monkeypatch):
    """GET /v1/admin/tasks/{id} returns 404 for missing task."""
    from fastapi import HTTPException

    from app.api.routes.tasks import get_task

    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = None
    mock_db.execute = AsyncMock(return_value=mock_result)

    monkeypatch.setattr("app.api.routes.tasks.get_settings", lambda: MagicMock(api_key="admin-key"))

    with pytest.raises(HTTPException) as exc:
        await get_task(task_id="bad-id", db=mock_db, api_key="admin-key")
    assert exc.value.status_code == 404


# ---------------------------------------------------------------------------
# Cancel task
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cancel_queued_task(mock_db, monkeypatch):
    """POST /v1/admin/tasks/{id}/cancel cancels a queued task."""
    from app.api.routes.tasks import cancel_task

    task = _make_task_row(status="queued")
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = task
    mock_db.execute = AsyncMock(return_value=mock_result)
    mock_db.commit = AsyncMock()

    monkeypatch.setattr("app.api.routes.tasks.get_settings", lambda: MagicMock(api_key="admin-key"))

    result = await cancel_task(task_id="task-1", db=mock_db, api_key="admin-key")
    assert result["status"] == "cancelled"
    assert task.status == "cancelled"


@pytest.mark.asyncio
async def test_cancel_completed_task_rejected(mock_db, monkeypatch):
    """Cannot cancel a task that already completed."""
    from fastapi import HTTPException

    from app.api.routes.tasks import cancel_task

    task = _make_task_row(status="completed")
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = task
    mock_db.execute = AsyncMock(return_value=mock_result)

    monkeypatch.setattr("app.api.routes.tasks.get_settings", lambda: MagicMock(api_key="admin-key"))

    with pytest.raises(HTTPException) as exc:
        await cancel_task(task_id="task-1", db=mock_db, api_key="admin-key")
    assert exc.value.status_code == 409


# ---------------------------------------------------------------------------
# Seed tools include new subagent tools
# ---------------------------------------------------------------------------


def test_seed_tools_include_subagent_tools():
    """SYSTEM_TOOLS list includes spawn_task and get_task_result."""
    from app.services.tools.seed import SYSTEM_TOOLS

    names = [t["name"] for t in SYSTEM_TOOLS]
    assert "spawn_task" in names
    assert "get_task_result" in names
    assert len(SYSTEM_TOOLS) == 8  # 6 original + 2 new

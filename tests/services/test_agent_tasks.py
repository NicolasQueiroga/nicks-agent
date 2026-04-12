"""Tests for subagent task dispatch and execution."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.db.models.agent_task import AgentTask


def _make_task(**overrides: object) -> AgentTask:
    """Create a mock AgentTask with sensible defaults."""
    defaults = {
        "id": "task-1",
        "parent_run_id": "run-1",
        "user_id": "user-1",
        "skill_name": "resumo",
        "status": "queued",
        "prompt": "Resuma a conversa.",
        "result": None,
        "error": None,
        "metadata_": {},
        "created_at": datetime(2026, 4, 12, tzinfo=UTC),
        "started_at": None,
        "finished_at": None,
    }
    defaults.update(overrides)
    task = MagicMock(spec=AgentTask)
    for k, v in defaults.items():
        setattr(task, k, v)
    return task


# ---------------------------------------------------------------------------
# spawn_task
# ---------------------------------------------------------------------------


class TestSpawnTask:
    """Tests for task dispatch."""

    @pytest.mark.asyncio
    async def test_spawn_validates_skill_exists(self, mock_db):
        """spawn_task returns error if skill doesn't exist."""
        from app.services.tasks.dispatch import spawn_task

        # Skill not found
        mock_result = MagicMock()
        mock_result.first.return_value = None
        mock_db.execute = AsyncMock(return_value=mock_result)

        result = await spawn_task("nonexistent", "test", "user-1", "run-1", mock_db)
        assert result["status"] == "error"
        assert "not found" in result["message"]

    @pytest.mark.asyncio
    async def test_spawn_checks_concurrent_limit(self, mock_db, monkeypatch):
        """spawn_task rejects when concurrent limit reached."""
        from app.services.tasks import dispatch

        monkeypatch.setattr(
            "app.services.tasks.dispatch.get_settings",
            lambda: MagicMock(
                subagent_max_concurrent=2,
            ),
        )

        # First call: skill exists
        skill_result = MagicMock()
        skill_result.first.return_value = ("skill-id", "resumo")

        # Second call: active count = 2 (at limit)
        count_result = MagicMock()
        count_result.scalar_one.return_value = 2

        mock_db.execute = AsyncMock(side_effect=[skill_result, count_result])

        result = await dispatch.spawn_task("resumo", "test", "user-1", "run-1", mock_db)
        assert result["status"] == "error"
        assert "limit" in result["message"].lower()

    @pytest.mark.asyncio
    async def test_spawn_creates_task_and_returns_id(self, mock_db, monkeypatch):
        """spawn_task creates AgentTask and returns task_id."""
        from app.services.tasks import dispatch

        monkeypatch.setattr(
            "app.services.tasks.dispatch.get_settings",
            lambda: MagicMock(
                subagent_max_concurrent=3,
                use_celery=False,
            ),
        )

        # skill exists
        skill_result = MagicMock()
        skill_result.first.return_value = ("skill-id", "resumo")

        # count = 0
        count_result = MagicMock()
        count_result.scalar_one.return_value = 0

        mock_db.execute = AsyncMock(side_effect=[skill_result, count_result])
        mock_db.add = MagicMock()
        mock_db.flush = AsyncMock()

        # Patch _enqueue to avoid actual task dispatch
        monkeypatch.setattr(dispatch, "_enqueue_agent_task", lambda *_args: None)

        result = await dispatch.spawn_task("resumo", "test prompt", "user-1", "run-1", mock_db)
        assert result["status"] == "ok"
        assert "task_id" in result
        mock_db.add.assert_called_once()


# ---------------------------------------------------------------------------
# get_task_result
# ---------------------------------------------------------------------------


class TestGetTaskResult:
    """Tests for task result retrieval."""

    @pytest.mark.asyncio
    async def test_returns_not_found(self, mock_db):
        """get_task_result returns error for unknown task."""
        from app.services.tasks.dispatch import get_task_result

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_db.execute = AsyncMock(return_value=mock_result)

        result = await get_task_result("bad-id", "user-1", mock_db)
        assert result["status"] == "error"

    @pytest.mark.asyncio
    async def test_rejects_wrong_user(self, mock_db):
        """get_task_result returns error if user_id doesn't match."""
        from app.services.tasks.dispatch import get_task_result

        task = _make_task(user_id="user-1")
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = task
        mock_db.execute = AsyncMock(return_value=mock_result)

        result = await get_task_result("task-1", "user-2", mock_db)
        assert result["status"] == "error"

    @pytest.mark.asyncio
    async def test_returns_completed_result(self, mock_db):
        """get_task_result returns result for completed task."""
        from app.services.tasks.dispatch import get_task_result

        task = _make_task(
            status="completed",
            result="Resumo: o usuário trabalha com IA.",
            metadata_={"duration_ms": 1234},
        )
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = task
        mock_db.execute = AsyncMock(return_value=mock_result)

        result = await get_task_result("task-1", "user-1", mock_db)
        assert result["status"] == "completed"
        assert "Resumo" in result["result"]
        assert result["duration_ms"] == 1234

    @pytest.mark.asyncio
    async def test_returns_running_message(self, mock_db):
        """get_task_result returns status message for running task."""
        from app.services.tasks.dispatch import get_task_result

        task = _make_task(status="running")
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = task
        mock_db.execute = AsyncMock(return_value=mock_result)

        result = await get_task_result("task-1", "user-1", mock_db)
        assert result["status"] == "running"
        assert "still running" in result["message"]

    @pytest.mark.asyncio
    async def test_returns_failed_error(self, mock_db):
        """get_task_result returns error for failed task."""
        from app.services.tasks.dispatch import get_task_result

        task = _make_task(status="failed", error="Skill prompt not found.")
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = task
        mock_db.execute = AsyncMock(return_value=mock_result)

        result = await get_task_result("task-1", "user-1", mock_db)
        assert result["status"] == "failed"
        assert "error" in result


# ---------------------------------------------------------------------------
# Tool executor integration
# ---------------------------------------------------------------------------


TOOL_TYPE_MAP_WITH_SUBAGENT = {
    "core_memory_append": "memory",
    "recall_memory_search": "retrieval",
    "read_skill": "skill",
    "spawn_task": "subagent",
    "get_task_result": "subagent",
}


@pytest.mark.asyncio
async def test_executor_spawn_task(mock_db):
    """execute_tool dispatches spawn_task to subagent handler."""
    from app.core.json import json_dumps
    from app.services.tools.executor import execute_tool

    with patch("app.services.tools.executor._exec_subagent_tool", new_callable=AsyncMock) as mock:
        mock.return_value = {"status": "ok", "task_id": "task-1"}
        result = await execute_tool(
            "spawn_task",
            json_dumps({"skill_name": "resumo", "prompt": "test"}),
            "user-1",
            mock_db,
            TOOL_TYPE_MAP_WITH_SUBAGENT,
            parent_run_id="run-1",
        )
        assert result["status"] == "ok"
        mock.assert_called_once()


@pytest.mark.asyncio
async def test_executor_get_task_result(mock_db):
    """execute_tool dispatches get_task_result to subagent handler."""
    from app.core.json import json_dumps
    from app.services.tools.executor import execute_tool

    with patch("app.services.tools.executor._exec_subagent_tool", new_callable=AsyncMock) as mock:
        mock.return_value = {"status": "completed", "result": "Done"}
        result = await execute_tool(
            "get_task_result",
            json_dumps({"task_id": "task-1"}),
            "user-1",
            mock_db,
            TOOL_TYPE_MAP_WITH_SUBAGENT,
            parent_run_id="run-1",
        )
        assert result["status"] == "completed"


@pytest.mark.asyncio
async def test_spawn_task_missing_args(mock_db):
    """spawn_task with missing args returns error."""
    from app.services.tools.executor import _exec_subagent_tool

    result = await _exec_subagent_tool("spawn_task", {}, "user-1", mock_db, "run-1")
    assert result["status"] == "error"
    assert "required" in result["message"]


@pytest.mark.asyncio
async def test_get_task_result_missing_task_id(mock_db):
    """get_task_result with missing task_id returns error."""
    from app.services.tools.executor import _exec_subagent_tool

    result = await _exec_subagent_tool("get_task_result", {}, "user-1", mock_db, "run-1")
    assert result["status"] == "error"
    assert "required" in result["message"]


@pytest.mark.asyncio
async def test_spawn_task_no_parent_run(mock_db):
    """spawn_task without parent_run_id returns error."""
    from app.services.tools.executor import _exec_subagent_tool

    result = await _exec_subagent_tool(
        "spawn_task",
        {"skill_name": "resumo", "prompt": "test"},
        "user-1",
        mock_db,
        None,
    )
    assert result["status"] == "error"
    assert "parent run" in result["message"].lower()


# ---------------------------------------------------------------------------
# Iteration labels
# ---------------------------------------------------------------------------


def test_label_spawn_task():
    """_make_iteration_label produces correct label for spawn_task."""
    from app.services.runs.generator import _make_iteration_label

    label = _make_iteration_label([("spawn_task", '{"skill_name": "resumo", "prompt": "test"}')])
    assert "Spawning task" in label
    assert "resumo" in label


def test_label_get_task_result():
    """_make_iteration_label produces correct label for get_task_result."""
    from app.services.runs.generator import _make_iteration_label

    label = _make_iteration_label([("get_task_result", '{"task_id": "task-1"}')])
    assert "Checking task result" in label


def test_label_mixed_tools():
    """Labels combine subagent + memory tools correctly."""
    from app.services.runs.generator import _make_iteration_label

    label = _make_iteration_label(
        [
            ("recall_memory_search", '{"query": "test"}'),
            ("spawn_task", '{"skill_name": "organizador", "prompt": "organize"}'),
        ]
    )
    assert "Searching memory" in label
    assert "Spawning task" in label

"""Tests for run endpoints."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.core.config import settings


class MockRun:
    """Mock Run model for testing."""

    def __init__(
        self,
        id=None,
        thread_id=None,
        status="completed",
        started_at=None,
        finished_at=None,
    ):
        self.id = id or str(uuid4())
        self.thread_id = thread_id or str(uuid4())
        self.status = status
        self.created_at = datetime.now(UTC)
        self.started_at = started_at or datetime.now(UTC)
        self.finished_at = finished_at or datetime.now(UTC)
        self.error = None
        self.retry_count = 0
        self.max_retries = 3
        self.original_run_id = None
        self.metadata_ = {}
        self.deleted_at = None
        self.thread = None


class MockThread:
    """Mock Thread model for testing."""

    def __init__(self, id=None, user_id=None):
        self.id = id or str(uuid4())
        self.user_id = user_id or str(uuid4())


@pytest.mark.asyncio
async def test_get_run_stats_admin(mock_db):
    """Test getting run stats as admin."""
    # Mock the aggregation result
    mock_row = MagicMock()
    mock_row.total = 100
    mock_row.queued = 5
    mock_row.running = 10
    mock_row.completed = 75
    mock_row.failed = 8
    mock_row.cancelled = 2
    mock_row.avg_duration_ms = 1500.5

    mock_result = MagicMock()
    mock_result.one.return_value = mock_row
    mock_db.execute = AsyncMock(return_value=mock_result)

    from app.api.routes.runs import get_run_stats

    # Use admin key (settings.api_key) so user=None (admin mode)
    result = await get_run_stats(
        db=mock_db,
        api_key=settings.api_key,
        user=None,
    )

    assert result["total"] == 100
    assert result["by_status"]["completed"] == 75
    assert result["by_status"]["failed"] == 8
    assert result["by_status"]["running"] == 10
    assert result["avg_duration_ms"] == 1500.5


@pytest.mark.asyncio
async def test_get_run_stats_with_time_filter(mock_db):
    """Test getting run stats with time filter."""
    mock_row = MagicMock()
    mock_row.total = 50
    mock_row.queued = 2
    mock_row.running = 5
    mock_row.completed = 40
    mock_row.failed = 3
    mock_row.cancelled = 0
    mock_row.avg_duration_ms = 2000.0

    mock_result = MagicMock()
    mock_result.one.return_value = mock_row
    mock_db.execute = AsyncMock(return_value=mock_result)

    from app.api.routes.runs import get_run_stats

    result = await get_run_stats(
        db=mock_db,
        api_key=settings.api_key,
        user=None,
        created_after=datetime.now(UTC),
    )

    assert result["total"] == 50
    assert result["by_status"]["completed"] == 40


@pytest.mark.asyncio
async def test_get_run_stats_empty(mock_db):
    """Test getting run stats with no runs."""
    mock_row = MagicMock()
    mock_row.total = 0
    mock_row.queued = 0
    mock_row.running = 0
    mock_row.completed = 0
    mock_row.failed = 0
    mock_row.cancelled = 0
    mock_row.avg_duration_ms = None

    mock_result = MagicMock()
    mock_result.one.return_value = mock_row
    mock_db.execute = AsyncMock(return_value=mock_result)

    from app.api.routes.runs import get_run_stats

    result = await get_run_stats(
        db=mock_db,
        api_key=settings.api_key,
        user=None,
    )

    assert result["total"] == 0
    assert result["avg_duration_ms"] is None


@pytest.mark.asyncio
async def test_get_run_stats_non_admin_no_user(mock_db):
    """Test getting run stats as non-admin with no user returns empty."""
    from app.api.routes.runs import get_run_stats

    # Non-admin key with no user should return empty stats
    result = await get_run_stats(
        db=mock_db,
        api_key="non-admin-key",
        user=None,
    )

    assert result["total"] == 0
    assert result["by_status"]["completed"] == 0

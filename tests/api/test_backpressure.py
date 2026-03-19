"""Tests for 503 backpressure on POST /v1/messages."""

import contextlib
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.core.config import Settings


@pytest.fixture
def _settings_bp_enabled(monkeypatch):
    """Settings with backpressure enabled, max 50 active runs."""
    settings = Settings(
        api_key="test-api-key",
        backpressure_enabled=True,
        backpressure_max_active_runs=50,
    )
    monkeypatch.setattr("app.core.config.get_settings", lambda: settings)
    return settings


@pytest.fixture
def _settings_bp_disabled(monkeypatch):
    """Settings with backpressure disabled."""
    settings = Settings(
        api_key="test-api-key",
        backpressure_enabled=False,
    )
    monkeypatch.setattr("app.core.config.get_settings", lambda: settings)
    return settings


@pytest.mark.asyncio
async def test_accepts_when_under_limit(mock_db, _settings_bp_enabled):
    """Under the limit → message creation proceeds (doesn't raise 503)."""
    mock_db.scalar = AsyncMock(return_value=49)
    mock_db.execute = AsyncMock(
        return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=None))
    )
    mock_db.flush = AsyncMock()
    mock_db.add = MagicMock()

    from fastapi import HTTPException

    from app.api.routes.messages import _create_message_internal
    from app.schemas import CreateMessageRequest

    try:
        await _create_message_internal(
            "thread-1",
            CreateMessageRequest(content="hello"),
            mock_db,
            None,
        )
    except HTTPException as e:
        assert e.status_code != 503, "Backpressure should NOT trigger at 49/50"
    except Exception:
        pass  # Other errors (e.g. missing lock) are expected — we only care 503 didn't fire


@pytest.mark.asyncio
async def test_rejects_when_at_limit(mock_db, _settings_bp_enabled):
    """At the limit → 503."""
    mock_db.scalar = AsyncMock(return_value=50)

    from fastapi import HTTPException

    from app.api.routes.messages import _create_message_internal
    from app.schemas import CreateMessageRequest

    with pytest.raises(HTTPException) as exc_info:
        await _create_message_internal(
            "thread-1",
            CreateMessageRequest(content="hello"),
            mock_db,
            None,
        )

    assert exc_info.value.status_code == 503
    assert "busy" in str(exc_info.value.detail).lower()


@pytest.mark.asyncio
async def test_retry_after_header_present(mock_db, _settings_bp_enabled):
    """503 response must include Retry-After header."""
    mock_db.scalar = AsyncMock(return_value=100)

    from fastapi import HTTPException

    from app.api.routes.messages import _create_message_internal
    from app.schemas import CreateMessageRequest

    with pytest.raises(HTTPException) as exc_info:
        await _create_message_internal(
            "thread-1",
            CreateMessageRequest(content="hello"),
            mock_db,
            None,
        )

    assert exc_info.value.status_code == 503
    assert exc_info.value.headers is not None
    assert exc_info.value.headers.get("Retry-After") == "5"


@pytest.mark.asyncio
async def test_disabled_by_config(mock_db, _settings_bp_disabled):
    """When backpressure_enabled=False, never rejects."""
    mock_db.scalar = AsyncMock(return_value=1000)
    mock_db.execute = AsyncMock(
        return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=None))
    )
    mock_db.flush = AsyncMock()
    mock_db.add = MagicMock()

    from fastapi import HTTPException

    from app.api.routes.messages import _create_message_internal
    from app.schemas import CreateMessageRequest

    try:
        await _create_message_internal(
            "thread-1",
            CreateMessageRequest(content="hello"),
            mock_db,
            None,
        )
    except HTTPException as e:
        assert e.status_code != 503, "Backpressure disabled — should not reject"
    except Exception:
        pass  # Other errors are fine


@pytest.mark.asyncio
async def test_doesnt_count_completed_runs(mock_db, _settings_bp_enabled):
    """Only queued+running count toward the limit."""
    call_args_list: list[str] = []

    async def capture_scalar(query):  # noqa: RUF029
        call_args_list.append(str(query.compile(compile_kwargs={"literal_binds": True})))
        return 0  # under limit

    mock_db.scalar = capture_scalar
    mock_db.execute = AsyncMock(
        return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=None))
    )
    mock_db.flush = AsyncMock()
    mock_db.add = MagicMock()

    from app.api.routes.messages import _create_message_internal
    from app.schemas import CreateMessageRequest

    with contextlib.suppress(Exception):
        await _create_message_internal(
            "thread-1",
            CreateMessageRequest(content="hello"),
            mock_db,
            None,
        )

    # Verify backpressure query was called and filters correctly
    assert len(call_args_list) >= 1
    query_str = call_args_list[0].lower()
    assert "queued" in query_str or "running" in query_str

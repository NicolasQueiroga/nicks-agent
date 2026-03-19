"""Tests for the /health/ready readiness endpoint."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.llm.circuit_breaker import reset_all_breakers


@pytest.fixture(autouse=True)
def _clean_breakers():
    reset_all_breakers()
    yield
    reset_all_breakers()


def _make_engine_mock(*, healthy: bool = True):
    """Build a mock engine whose connect() context manager works or raises."""
    mock_conn = AsyncMock()
    mock_conn.execute = AsyncMock()

    if healthy:
        cm = AsyncMock(__aenter__=AsyncMock(return_value=mock_conn), __aexit__=AsyncMock())
    else:
        cm = AsyncMock(
            __aenter__=AsyncMock(side_effect=Exception("connection refused")),
            __aexit__=AsyncMock(),
        )

    mock_engine = MagicMock()
    mock_engine.connect = MagicMock(return_value=cm)
    return mock_engine


def _make_redis_mock(*, healthy: bool = True):
    """Build a mock Redis that pings or raises."""
    mock_redis = AsyncMock()
    if healthy:
        mock_redis.ping = AsyncMock(return_value=True)
    else:
        mock_redis.ping = AsyncMock(side_effect=Exception("connection refused"))
    return mock_redis


def _make_provider_mock(*, name: str = "local"):
    """Build a non-stub provider mock."""
    mock_provider = MagicMock()
    mock_provider.name = name
    # Make isinstance(..., StubProvider) return False
    mock_provider.__class__ = type("FakeProvider", (), {})
    return mock_provider


@pytest.mark.asyncio
async def test_ready_when_all_healthy():
    """When DB, Redis, and LLM are all healthy → 200."""
    from app.api.routes.health import readiness_check

    with (
        patch("app.api.routes.health.get_engine", return_value=_make_engine_mock()),
        patch("app.api.routes.health.get_redis", AsyncMock(return_value=_make_redis_mock())),
        patch("app.api.routes.health.get_provider", return_value=_make_provider_mock()),
    ):
        response = await readiness_check()

    assert response.status_code == 200
    assert b"ready" in response.body


@pytest.mark.asyncio
async def test_not_ready_when_db_fails():
    """When DB fails → 503."""
    from app.api.routes.health import readiness_check

    with (
        patch(
            "app.api.routes.health.get_engine",
            return_value=_make_engine_mock(healthy=False),
        ),
        patch("app.api.routes.health.get_redis", AsyncMock(return_value=_make_redis_mock())),
        patch("app.api.routes.health.get_provider", return_value=_make_provider_mock()),
    ):
        response = await readiness_check()

    assert response.status_code == 503
    assert b"not_ready" in response.body


@pytest.mark.asyncio
async def test_not_ready_when_redis_fails():
    """When Redis fails → 503."""
    from app.api.routes.health import readiness_check

    with (
        patch("app.api.routes.health.get_engine", return_value=_make_engine_mock()),
        patch(
            "app.api.routes.health.get_redis",
            AsyncMock(return_value=_make_redis_mock(healthy=False)),
        ),
        patch("app.api.routes.health.get_provider", return_value=_make_provider_mock()),
    ):
        response = await readiness_check()

    assert response.status_code == 503
    assert b"not_ready" in response.body


@pytest.mark.asyncio
async def test_ready_with_degraded_llm():
    """When all LLM circuits are open but DB+Redis ok → still 200."""
    from app.api.routes.health import readiness_check
    from app.services.llm.circuit_breaker import get_circuit_breaker

    # Open the primary circuit
    breaker = get_circuit_breaker("local")
    for _ in range(3):
        breaker.record_failure()

    with (
        patch("app.api.routes.health.get_engine", return_value=_make_engine_mock()),
        patch("app.api.routes.health.get_redis", AsyncMock(return_value=_make_redis_mock())),
        patch("app.api.routes.health.get_provider", return_value=_make_provider_mock()),
        patch("app.api.routes.health.get_fallback_provider", return_value=None),
    ):
        response = await readiness_check()

    # Still 200 — LLM degradation doesn't make instance not-ready
    assert response.status_code == 200
    assert b"circuit open" in response.body


def test_ready_skips_rate_limit():
    """/health/ready is in the rate-limit skip list."""
    from app.api.middleware import RateLimitMiddleware

    assert "/health/ready" in RateLimitMiddleware.SKIP_PATHS

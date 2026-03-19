"""Health check endpoints (liveness + readiness)."""

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app import __version__
from app.core.config import settings
from app.core.logging import get_logger
from app.db.session import get_engine
from app.schemas import HealthResponse, LLMHealthResponse
from app.services.llm import get_provider
from app.services.llm.base import CircuitOpenError, LocalModelUnavailable, OpenAIProviderError
from app.services.llm.circuit_breaker import get_circuit_breaker
from app.services.llm.providers import StubProvider
from app.services.llm.selector import get_fallback_provider, get_stub_provider
from app.services.redis.client import get_redis

logger = get_logger(__name__)

router = APIRouter()


async def check_llm_health() -> LLMHealthResponse:
    """
    Check LLM provider health by attempting a minimal request.

    Returns:
        LLMHealthResponse with provider, configured, and status
    """
    provider = get_provider()
    configured = f"{provider.name}:{provider.model}"

    # Try to make a minimal request to verify the provider works
    try:
        test_messages = [{"role": "user", "content": "hi"}]
        stream = provider.stream_chat(test_messages)

        # Try to get first token to verify connection
        try:
            await stream.__anext__()
            # Cancel the rest - we just needed to verify it works
            await stream.aclose()
        except StopAsyncIteration:
            pass

        return LLMHealthResponse(
            provider=configured,
            configured=configured,
            status="ok",
        )

    except (LocalModelUnavailable, OpenAIProviderError) as e:
        logger.warning("llm_health_check_failed", provider=provider.name, error=str(e))

        # Check if we have a fallback
        fallback = get_fallback_provider()
        stub = get_stub_provider()

        if fallback is not None:
            try:
                test_messages = [{"role": "user", "content": "hi"}]
                stream = fallback.stream_chat(test_messages)
                try:
                    await stream.__anext__()
                    await stream.aclose()
                except StopAsyncIteration:
                    pass

                return LLMHealthResponse(
                    provider=f"{fallback.name}:{fallback.model}",
                    configured=configured,
                    status="fallback",
                )
            except Exception as fallback_err:
                logger.warning(
                    "llm_health_check_fallback_failed",
                    fallback_provider=fallback.name,
                    error=str(fallback_err),
                )

        # Fall back to stub
        return LLMHealthResponse(
            provider=f"{stub.name}:{stub.model}",
            configured=configured,
            status="fallback",
        )

    except Exception as e:
        logger.error("llm_health_check_error", provider=provider.name, error=str(e))
        return LLMHealthResponse(
            provider="error",
            configured=configured,
            status="error",
        )


@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    """
    Health check endpoint.

    Returns the health status of the API and its dependencies.
    """
    # Check database
    db_status = "connected"
    try:
        engine = get_engine()
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as e:
        logger.error("health_check_db_failed", error=str(e))
        db_status = f"error: {str(e)[:50]}"

    # Check Redis
    redis_status = "connected"
    try:
        redis = await get_redis()
        await redis.ping()
    except Exception as e:
        logger.error("health_check_redis_failed", error=str(e))
        redis_status = f"error: {str(e)[:50]}"

    # Check LLM provider
    llm_health = await check_llm_health()

    return HealthResponse(
        status="ok" if db_status == "connected" and redis_status == "connected" else "degraded",
        version=__version__,
        environment=settings.env,
        database=db_status,
        redis=redis_status,
        llm=llm_health,
    )


@router.get("/health/ready")
async def readiness_check() -> JSONResponse:
    """Readiness probe for load balancers and k8s.

    Returns **200** only when DB and Redis are both reachable.
    LLM degradation is reported but does *not* make the instance
    not-ready (the stub fallback can still serve).

    Use ``GET /health`` for liveness (always 200 if process is up).
    Use ``GET /health/ready`` for readiness (strict pass/fail).
    """
    checks: dict[str, str] = {}

    # DB: must be connected
    try:
        engine = get_engine()
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as e:
        logger.error("readiness_db_failed", error=str(e))
        checks["database"] = f"error: {str(e)[:80]}"

    # Redis: must be connected
    try:
        redis = await get_redis()
        await redis.ping()
        checks["redis"] = "ok"
    except Exception as e:
        logger.error("readiness_redis_failed", error=str(e))
        checks["redis"] = f"error: {str(e)[:80]}"

    # LLM: informational (not a readiness gate)
    provider = get_provider()
    if isinstance(provider, StubProvider):
        checks["llm"] = "degraded: no real LLM configured"
    else:
        breaker = get_circuit_breaker(provider.name)
        try:
            breaker.is_available()
            checks["llm"] = "ok"
        except CircuitOpenError:
            # Check fallback
            fallback = get_fallback_provider()
            if fallback is not None:
                fb_breaker = get_circuit_breaker(fallback.name)
                try:
                    fb_breaker.is_available()
                    checks["llm"] = "degraded: primary circuit open, fallback available"
                except CircuitOpenError:
                    checks["llm"] = "error: all provider circuits open"
            else:
                checks["llm"] = "error: primary circuit open, no fallback configured"

    # Critical = DB + Redis. LLM degraded is acceptable.
    critical_ok = checks["database"] == "ok" and checks["redis"] == "ok"
    status_code = 200 if critical_ok else 503

    return JSONResponse(
        content={
            "status": "ready" if critical_ok else "not_ready",
            "version": __version__,
            "checks": checks,
        },
        status_code=status_code,
    )

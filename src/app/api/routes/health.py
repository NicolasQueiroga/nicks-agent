"""Health check endpoint."""

from fastapi import APIRouter
from sqlalchemy import text

from app import __version__
from app.core.config import settings
from app.core.logging import get_logger
from app.db.session import get_engine
from app.schemas import HealthResponse, LLMHealthResponse
from app.services.llm import get_provider
from app.services.llm.base import LocalModelUnavailable, OpenAIProviderError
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

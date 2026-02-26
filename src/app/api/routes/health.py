"""Health check endpoint."""

from fastapi import APIRouter
from sqlalchemy import text

from app import __version__
from app.core.config import settings
from app.core.logging import get_logger
from app.db.session import get_engine
from app.schemas import HealthResponse
from app.services.llm import get_provider
from app.services.redis_client import get_redis

logger = get_logger(__name__)

router = APIRouter()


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

    # Get LLM provider info
    provider = get_provider()
    llm_info = f"{provider.name}:{provider.model}"

    return HealthResponse(
        status="ok" if db_status == "connected" and redis_status == "connected" else "degraded",
        version=__version__,
        environment=settings.env,
        database=db_status,
        redis=redis_status,
        llm_provider=llm_info,
    )

"""FastAPI application entrypoint."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api import router
from app.api.middleware import LoggingMiddleware, RateLimitMiddleware, RequestIdMiddleware
from app.core.config import settings
from app.core.logging import get_logger, setup_logging
from app.db.session import close_db, init_db
from app.services.embedding.selector import close_embedding_provider, initialize_embedding_provider
from app.services.llm import close_providers, initialize_provider
from app.services.redis.client import close_redis, init_redis
from app.services.runs.cleanup import (
    cleanup_stale_runs,
    start_periodic_cleanup,
    stop_periodic_cleanup,
)

# Initialize logging
setup_logging()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    """
    Application lifespan manager.

    Handles startup and shutdown of all dependencies.
    """
    logger.info(
        "application_starting",
        version=__version__,
        environment=settings.env,
    )

    # Startup
    try:
        # Initialize database
        await init_db()

        # Initialize Redis
        await init_redis()

        # Clean up runs left in incomplete state from previous shutdown
        await cleanup_stale_runs()

        # Seed system tools
        from app.db.session import get_db_context
        from app.services.tools.seed import seed_system_tools
        from app.services.tools.skills import seed_system_skills

        async with get_db_context() as seed_db:
            await seed_system_tools(seed_db)
            await seed_system_skills(seed_db)

        # Initialize LLM provider
        initialize_provider()

        # Initialize embedding provider
        initialize_embedding_provider()

        # Start periodic stale-run cleanup
        start_periodic_cleanup()

        logger.info("application_started", version=__version__)
        yield

    except Exception as e:
        logger.error("application_startup_failed", error=str(e))
        raise

    finally:
        # Shutdown
        logger.info("application_shutting_down")

        # Stop background tasks
        await stop_periodic_cleanup()

        # Close connections in reverse order
        await close_embedding_provider()
        await close_providers()
        await close_redis()
        await close_db()

        logger.info("application_stopped")


def create_app() -> FastAPI:
    """
    Create and configure the FastAPI application.

    Returns:
        Configured FastAPI application instance
    """
    app = FastAPI(
        title="Nick's API",
        description="Local-first, production-grade chat backend",
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs" if settings.is_development else None,
        redoc_url="/redoc" if settings.is_development else None,
    )

    # Add middleware (order matters - first added = outermost)
    app.add_middleware(LoggingMiddleware)
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(RequestIdMiddleware)

    # CORS middleware for frontend dashboard
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Include routes
    app.include_router(router)

    # Exception handlers
    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        """Handle validation errors with better formatting."""
        errors = []
        for error in exc.errors():
            loc = " -> ".join(str(loc_part) for loc_part in error["loc"])
            errors.append(f"{loc}: {error['msg']}")

        return JSONResponse(
            status_code=422,
            content={
                "error": "Validation Error",
                "detail": errors,
            },
        )

    @app.exception_handler(Exception)
    async def general_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
        """Handle unexpected errors."""
        logger.exception("unhandled_exception", error=str(exc))

        detail = str(exc) if settings.is_development else "An internal error occurred"

        return JSONResponse(
            status_code=500,
            content={
                "error": "Internal Server Error",
                "detail": detail,
            },
        )

    return app


# Create the app instance
app = create_app()


# For running directly with uvicorn
if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.is_development,
        log_level=settings.log_level.lower(),
    )

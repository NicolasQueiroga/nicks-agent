"""API routes."""

from fastapi import APIRouter

from app.api.routes import health, messages, runs, threads

router = APIRouter()

# Include all route modules
router.include_router(health.router, tags=["Health"])
router.include_router(threads.router, prefix="/v1/threads", tags=["Threads"])
router.include_router(messages.router, prefix="/v1/threads", tags=["Messages"])
router.include_router(runs.router, prefix="/v1/runs", tags=["Runs"])

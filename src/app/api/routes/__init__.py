"""API routes."""

from fastapi import APIRouter

from app.api.routes import admin, health, messages, runs, threads, users

router = APIRouter()

# Include all route modules
router.include_router(health.router, tags=["Health"])
router.include_router(users.router, prefix="/v1/users", tags=["Users"])
router.include_router(threads.router, prefix="/v1/threads", tags=["Threads"])
router.include_router(messages.router, prefix="/v1/threads", tags=["Messages"])
router.include_router(messages.simple_router, prefix="/v1/messages", tags=["Messages"])
router.include_router(runs.router, prefix="/v1/runs", tags=["Runs"])
router.include_router(admin.router, prefix="/v1/admin", tags=["Admin"])

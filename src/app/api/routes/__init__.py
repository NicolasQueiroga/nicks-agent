"""API routes."""

from fastapi import APIRouter

from app.api.routes import (
    admin,
    core_memory,
    health,
    memory_blocks,
    messages,
    runs,
    skills,
    tasks,
    threads,
    tools,
    users,
)

router = APIRouter()

# Include all route modules
router.include_router(health.router, tags=["Health"])
router.include_router(users.router, prefix="/v1/users", tags=["Users"])
router.include_router(core_memory.router, prefix="/v1/users", tags=["Core Memory"])
router.include_router(memory_blocks.router, prefix="/v1/users", tags=["Memory Blocks"])
router.include_router(threads.router, prefix="/v1/threads", tags=["Threads"])
router.include_router(messages.router, prefix="/v1/threads", tags=["Messages"])
router.include_router(messages.simple_router, prefix="/v1/messages", tags=["Messages"])
router.include_router(runs.router, prefix="/v1/runs", tags=["Runs"])
router.include_router(tools.router, prefix="/v1/admin/tools", tags=["Tools"])
router.include_router(skills.router, prefix="/v1/admin/skills", tags=["Skills"])
router.include_router(tasks.router, prefix="/v1/admin/tasks", tags=["Tasks"])
router.include_router(admin.router, prefix="/v1/admin", tags=["Admin"])

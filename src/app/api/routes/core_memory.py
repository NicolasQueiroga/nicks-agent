"""Core memory endpoints — always-in-context user facts."""

from fastapi import APIRouter, HTTPException

from app.api.deps import ApiKey, DbSession, RequiredUser
from app.core.logging import get_logger
from app.core.security import is_admin_key
from app.db.models import User
from app.schemas import (
    CoreMemoryEntry,
    CoreMemoryListResponse,
    DeleteCoreMemoryResponse,
    UpsertCoreMemoryRequest,
)
from app.services.memory.core import (
    CoreMemoryLimitError,
    delete_core_memory,
    get_core_memory,
    upsert_core_memory,
)

logger = get_logger(__name__)

router = APIRouter()


# ---------------------------------------------------------------------------
# Helper: resolve user_id (admin can access any user, users access own)
# ---------------------------------------------------------------------------


async def _resolve_user_id(
    user_id: str,
    api_key: str,
    db: DbSession,
) -> str:
    """Validate admin access and check user exists."""
    if not is_admin_key(api_key):
        raise HTTPException(status_code=403, detail="Admin access required.")

    from sqlalchemy import select

    result = await db.execute(select(User.id).where(User.id == user_id))
    if result.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="User not found.")
    return user_id


# ---------------------------------------------------------------------------
# Self-access endpoints: /v1/users/me/core-memory
# IMPORTANT: These must be registered BEFORE /{user_id}/ routes so FastAPI
# doesn't match "me" as a user_id path parameter.
# ---------------------------------------------------------------------------


@router.get("/me/core-memory", response_model=CoreMemoryListResponse)
async def list_my_core_memory(
    user: RequiredUser,
    db: DbSession,
) -> dict[str, object]:
    """List your own core memory entries."""
    entries = await get_core_memory(user.id, db)
    return {
        "entries": [CoreMemoryEntry(**e) for e in entries],
        "count": len(entries),
    }


@router.put("/me/core-memory", response_model=CoreMemoryEntry)
async def upsert_my_core_memory(
    request: UpsertCoreMemoryRequest,
    user: RequiredUser,
    db: DbSession,
) -> dict[str, object]:
    """Create or update your own core memory entry."""
    try:
        entry = await upsert_core_memory(user.id, request.key, request.value, db)
    except CoreMemoryLimitError as e:
        raise HTTPException(status_code=409, detail=str(e))
    return {
        "key": entry.key,
        "value": entry.value,
        "updated_at": entry.updated_at,
    }


@router.delete("/me/core-memory/{key}", response_model=DeleteCoreMemoryResponse)
async def delete_my_core_memory(
    key: str,
    user: RequiredUser,
    db: DbSession,
) -> dict[str, object]:
    """Delete one of your own core memory entries."""
    deleted = await delete_core_memory(user.id, key, db)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Core memory entry '{key}' not found.")
    return {"key": key, "deleted": True}


# ---------------------------------------------------------------------------
# Admin endpoints: /v1/users/{user_id}/core-memory
# ---------------------------------------------------------------------------


@router.get("/{user_id}/core-memory", response_model=CoreMemoryListResponse)
async def list_user_core_memory(
    user_id: str,
    api_key: ApiKey,
    db: DbSession,
) -> dict[str, object]:
    """List all core memory entries for a user (admin only)."""
    resolved_id = await _resolve_user_id(user_id, api_key, db)
    entries = await get_core_memory(resolved_id, db)
    return {
        "entries": [CoreMemoryEntry(**e) for e in entries],
        "count": len(entries),
    }


@router.put("/{user_id}/core-memory", response_model=CoreMemoryEntry)
async def upsert_user_core_memory(
    user_id: str,
    request: UpsertCoreMemoryRequest,
    api_key: ApiKey,
    db: DbSession,
) -> dict[str, object]:
    """Create or update a core memory entry for a user (admin only)."""
    resolved_id = await _resolve_user_id(user_id, api_key, db)
    try:
        entry = await upsert_core_memory(resolved_id, request.key, request.value, db)
    except CoreMemoryLimitError as e:
        raise HTTPException(status_code=409, detail=str(e))
    return {
        "key": entry.key,
        "value": entry.value,
        "updated_at": entry.updated_at,
    }


@router.delete("/{user_id}/core-memory/{key}", response_model=DeleteCoreMemoryResponse)
async def delete_user_core_memory(
    user_id: str,
    key: str,
    api_key: ApiKey,
    db: DbSession,
) -> dict[str, object]:
    """Delete a core memory entry for a user (admin only)."""
    resolved_id = await _resolve_user_id(user_id, api_key, db)
    deleted = await delete_core_memory(resolved_id, key, db)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Core memory entry '{key}' not found.")
    return {"key": key, "deleted": True}

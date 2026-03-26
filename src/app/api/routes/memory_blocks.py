"""Memory block endpoints — structured always-in-context memory."""

from fastapi import APIRouter, HTTPException

from app.api.deps import ApiKey, DbSession, RequiredUser
from app.core.logging import get_logger
from app.core.security import is_admin_key
from app.db.models import User
from app.schemas.memory_block import MemoryBlockListResponse, MemoryBlockResponse
from app.services.memory.blocks import get_memory_blocks

logger = get_logger(__name__)

router = APIRouter()


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------


async def _resolve_user_id(user_id: str, api_key: str, db: DbSession) -> str:
    """Validate admin access and check user exists."""
    if not is_admin_key(api_key):
        raise HTTPException(status_code=403, detail="Admin access required.")
    from sqlalchemy import select

    result = await db.execute(select(User.id).where(User.id == user_id))
    if result.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="User not found.")
    return user_id


# ---------------------------------------------------------------------------
# Self-access: /v1/users/me/memory-blocks
# ---------------------------------------------------------------------------


@router.get("/me/memory-blocks", response_model=MemoryBlockListResponse)
async def list_my_memory_blocks(
    user: RequiredUser,
    db: DbSession,
) -> dict[str, object]:
    """List your own memory blocks."""
    blocks = await get_memory_blocks(user.id, db)
    return {
        "blocks": [MemoryBlockResponse(**b) for b in blocks],
        "count": len(blocks),
    }


# ---------------------------------------------------------------------------
# Admin: /v1/users/{user_id}/memory-blocks
# ---------------------------------------------------------------------------


@router.get("/{user_id}/memory-blocks", response_model=MemoryBlockListResponse)
async def list_user_memory_blocks(
    user_id: str,
    api_key: ApiKey,
    db: DbSession,
) -> dict[str, object]:
    """List all memory blocks for a user (admin only)."""
    resolved_id = await _resolve_user_id(user_id, api_key, db)
    blocks = await get_memory_blocks(resolved_id, db)
    return {
        "blocks": [MemoryBlockResponse(**b) for b in blocks],
        "count": len(blocks),
    }

"""Admin-only endpoints."""

from typing import Any

from fastapi import APIRouter, HTTPException

from app.api.deps import ApiKey
from app.core.json import json_loads
from app.core.logging import get_logger
from app.core.security import is_admin_key
from app.schemas import DeadLetterAckResponse, DeadLetterClearResponse, DeadLetterListResponse
from app.services.redis.client import get_redis
from app.worker.tasks import DEAD_LETTER_KEY

logger = get_logger(__name__)

router = APIRouter()

# Lua script: atomically remove all list entries where JSON field "run_id" matches.
# Returns the number of entries removed.
_LUA_REMOVE_BY_RUN_ID = """
local key = KEYS[1]
local target_run_id = ARGV[1]
local entries = redis.call('LRANGE', key, 0, -1)
local removed = 0
for _, entry in ipairs(entries) do
    local ok, parsed = pcall(cjson.decode, entry)
    if ok and parsed['run_id'] == target_run_id then
        redis.call('LREM', key, 0, entry)
        removed = removed + 1
    end
end
return removed
"""


def _require_admin(api_key: str) -> None:
    """Raise 403 if caller is not using the admin key."""
    if not is_admin_key(api_key):
        raise HTTPException(status_code=403, detail="Admin access required.")


# ---------------------------------------------------------------------------
# Dead-letter inspection
# ---------------------------------------------------------------------------


@router.get("/dead-letters", response_model=DeadLetterListResponse)
async def list_dead_letters(api_key: ApiKey) -> dict[str, Any]:
    """
    List all permanently-failed Celery tasks (dead letters).

    Dead letters are Celery tasks that exhausted all retries. The run will
    already be in 'failed' state in Postgres; this list lets an admin
    review and acknowledge them.
    """
    _require_admin(api_key)

    redis = await get_redis()
    raw_entries = await redis.lrange(DEAD_LETTER_KEY, 0, -1)

    dead_letters = []
    for raw in raw_entries:
        try:
            dead_letters.append(json_loads(raw))
        except Exception:
            dead_letters.append({"raw": str(raw)})

    logger.info("dead_letters_listed", count=len(dead_letters))

    return {"dead_letters": dead_letters, "count": len(dead_letters)}


@router.delete("/dead-letters/{run_id}", response_model=DeadLetterAckResponse)
async def acknowledge_dead_letter(run_id: str, api_key: ApiKey) -> dict[str, Any]:
    """
    Acknowledge (remove) a dead-lettered run by run_id.

    Uses an atomic Lua script to remove all matching entries in a single
    round-trip instead of O(n) LREM calls.
    """
    _require_admin(api_key)

    redis = await get_redis()
    removed = await redis.eval(_LUA_REMOVE_BY_RUN_ID, 1, DEAD_LETTER_KEY, run_id)

    if removed == 0:
        raise HTTPException(
            status_code=404,
            detail=f"No dead-letter entry found for run_id={run_id}",
        )

    logger.info("dead_letter_acknowledged", run_id=run_id, removed=removed)

    return {"run_id": run_id, "removed": removed}


@router.delete("/dead-letters", response_model=DeadLetterClearResponse)
async def clear_dead_letters(api_key: ApiKey) -> dict[str, Any]:
    """
    Clear ALL dead-letter entries (bulk acknowledge).
    """
    _require_admin(api_key)

    redis = await get_redis()
    count = await redis.llen(DEAD_LETTER_KEY)
    await redis.delete(DEAD_LETTER_KEY)

    logger.info("dead_letters_cleared", count=count)

    return {"cleared": count}

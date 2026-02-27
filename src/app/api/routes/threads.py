"""Thread management endpoints."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import ApiKey, DbSession
from app.core.logging import get_logger
from app.db.models import Thread
from app.schemas import CreateThreadRequest, ThreadResponse

logger = get_logger(__name__)

router = APIRouter()


@router.post("", response_model=ThreadResponse, status_code=201)
async def create_thread(
    request: CreateThreadRequest,
    db: DbSession,
    _api_key: ApiKey,
) -> ThreadResponse:
    """
    Create a new conversation thread.

    Args:
        request: Thread creation request
        db: Database session
        _api_key: Verified API key (for auth)

    Returns:
        The created thread
    """
    thread = Thread(title=request.title)
    db.add(thread)
    await db.flush()
    await db.commit()
    await db.refresh(thread)

    logger.info("thread_created", thread_id=thread.id, title=thread.title)

    return ThreadResponse(
        id=thread.id,
        title=thread.title,
        created_at=thread.created_at,
        updated_at=thread.updated_at,
    )


@router.get("/{thread_id}", response_model=ThreadResponse)
async def get_thread(
    thread_id: str,
    db: DbSession,
    _api_key: ApiKey,
) -> ThreadResponse:
    """
    Get a thread by ID.

    Args:
        thread_id: The thread identifier
        db: Database session
        _api_key: Verified API key (for auth)

    Returns:
        The thread

    Raises:
        HTTPException: If thread not found
    """
    result = await db.execute(select(Thread).where(Thread.id == thread_id))
    thread = result.scalar_one_or_none()

    if thread is None:
        raise HTTPException(status_code=404, detail=f"Thread {thread_id} not found")

    return ThreadResponse(
        id=thread.id,
        title=thread.title,
        created_at=thread.created_at,
        updated_at=thread.updated_at,
    )

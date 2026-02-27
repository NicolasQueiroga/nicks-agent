"""Thread management endpoints."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import ApiKey, CurrentUser, DbSession, RequiredUser
from app.core.logging import get_logger
from app.core.security import is_admin_key
from app.db.models import Thread
from app.schemas import CreateThreadRequest, ThreadResponse
from app.services.user_auth import get_user_main_thread

logger = get_logger(__name__)

router = APIRouter()


@router.post("", response_model=ThreadResponse, status_code=201)
async def create_thread(
    request: CreateThreadRequest,
    db: DbSession,
    _api_key: ApiKey,  # Required for auth, user context from CurrentUser
    user: CurrentUser,
) -> ThreadResponse:
    """
    Create a new conversation thread.

    For users, the thread is associated with their account.
    For admin, creates a standalone thread (no user association).

    Note: Users automatically get a "main" thread on account creation.
    This endpoint creates additional project-specific threads.

    Args:
        request: Thread creation request
        db: Database session
        api_key: API key
        user: The current user (or None for admin)

    Returns:
        The created thread
    """
    thread = Thread(
        user_id=user.id if user else None,
        title=request.title,
        is_main=False,  # Main thread is created on user signup
    )
    db.add(thread)
    await db.flush()
    await db.commit()
    await db.refresh(thread)

    logger.info(
        "thread_created",
        thread_id=thread.id,
        user_id=user.id if user else None,
        title=thread.title,
    )

    return ThreadResponse(
        id=thread.id,
        user_id=thread.user_id,
        title=thread.title,
        is_main=thread.is_main,
        created_at=thread.created_at,
        updated_at=thread.updated_at,
    )


@router.get("/main", response_model=ThreadResponse)
async def get_main_thread(
    db: DbSession,
    user: RequiredUser,
) -> ThreadResponse:
    """
    Get the current user's main (eternal) thread.

    This is the default thread where conversations happen.
    Requires a user API key.

    Args:
        db: Database session
        user: The authenticated user

    Returns:
        The user's main thread

    Raises:
        HTTPException: If main thread not found (shouldn't happen)
    """
    thread = await get_user_main_thread(db, user.id)

    if thread is None:
        # This shouldn't happen - main thread is created on user signup
        logger.error("main_thread_missing", user_id=user.id)
        raise HTTPException(
            status_code=500,
            detail="Main thread not found - please contact support",
        )

    return ThreadResponse(
        id=thread.id,
        user_id=thread.user_id,
        title=thread.title,
        is_main=thread.is_main,
        created_at=thread.created_at,
        updated_at=thread.updated_at,
    )


@router.get("/count")
async def count_threads(
    db: DbSession,
    api_key: ApiKey,
    user: CurrentUser,
    user_id: str | None = None,
) -> dict[str, int]:
    """Count total threads."""
    from sqlalchemy import func

    query = select(func.count(Thread.id))

    if not is_admin_key(api_key) and user:
        query = query.where(Thread.user_id == user.id)
    elif user_id:
        query = query.where(Thread.user_id == user_id)

    result = await db.execute(query)
    count = result.scalar() or 0

    return {"count": count}


@router.get("", response_model=list[ThreadResponse])
async def list_threads(
    db: DbSession,
    api_key: ApiKey,
    user: CurrentUser,
    user_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[ThreadResponse]:
    """
    List threads.

    For users, lists their own threads.
    For admin, lists all threads (or filter by user_id).

    Args:
        db: Database session
        api_key: API key
        user: The current user (or None for admin)
        user_id: Filter by user ID (admin only)
        limit: Maximum number of threads to return
        offset: Number of threads to skip

    Returns:
        List of threads
    """
    query = select(Thread).order_by(Thread.created_at.desc()).offset(offset).limit(limit)

    if not is_admin_key(api_key) and user:
        # Regular user can only see their own threads
        query = query.where(Thread.user_id == user.id)
    elif user_id:
        # Admin filtering by user_id
        query = query.where(Thread.user_id == user_id)

    result = await db.execute(query)
    threads = result.scalars().all()

    return [
        ThreadResponse(
            id=t.id,
            user_id=t.user_id,
            title=t.title,
            is_main=t.is_main,
            created_at=t.created_at,
            updated_at=t.updated_at,
        )
        for t in threads
    ]


@router.get("/{thread_id}", response_model=ThreadResponse)
async def get_thread(
    thread_id: str,
    db: DbSession,
    api_key: ApiKey,
    user: CurrentUser,
) -> ThreadResponse:
    """
    Get a thread by ID.

    Users can only access their own threads.
    Admin can access any thread.

    Args:
        thread_id: The thread identifier
        db: Database session
        api_key: API key
        user: The current user (or None for admin)

    Returns:
        The thread

    Raises:
        HTTPException: If thread not found or unauthorized
    """
    result = await db.execute(select(Thread).where(Thread.id == thread_id))
    thread = result.scalar_one_or_none()

    if thread is None:
        raise HTTPException(status_code=404, detail=f"Thread {thread_id} not found")

    # Check authorization
    if not is_admin_key(api_key) and (user is None or thread.user_id != user.id):
        raise HTTPException(status_code=404, detail=f"Thread {thread_id} not found")

    return ThreadResponse(
        id=thread.id,
        user_id=thread.user_id,
        title=thread.title,
        is_main=thread.is_main,
        created_at=thread.created_at,
        updated_at=thread.updated_at,
    )


@router.delete("/{thread_id}", status_code=204)
async def delete_thread(
    thread_id: str,
    db: DbSession,
    api_key: ApiKey,
    user: CurrentUser,
) -> None:
    """
    Delete a thread.

    Users can only delete their own non-main threads.
    Admin can delete any thread.
    Main threads cannot be deleted.

    Args:
        thread_id: The thread identifier
        db: Database session
        api_key: API key
        user: The current user (or None for admin)

    Raises:
        HTTPException: If thread not found, unauthorized, or is main thread
    """
    result = await db.execute(select(Thread).where(Thread.id == thread_id))
    thread = result.scalar_one_or_none()

    if thread is None:
        raise HTTPException(status_code=404, detail=f"Thread {thread_id} not found")

    # Check authorization
    if not is_admin_key(api_key) and (user is None or thread.user_id != user.id):
        raise HTTPException(status_code=404, detail=f"Thread {thread_id} not found")

    # Cannot delete main thread
    if thread.is_main:
        raise HTTPException(
            status_code=400,
            detail="Cannot delete main thread",
        )

    await db.delete(thread)
    await db.commit()

    logger.info("thread_deleted", thread_id=thread_id, user_id=thread.user_id)

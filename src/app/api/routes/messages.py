"""Message endpoints with generation trigger."""

from uuid import uuid7

from fastapi import APIRouter, Header, HTTPException, Request
from sqlalchemy import func, select

from app.api.deps import ApiKey, CurrentUser, DbSession
from app.api.routes.runs import stream_run_events
from app.core.logging import get_logger
from app.core.security import is_admin_key
from app.db.models import Message, Run, Thread
from app.schemas import CreateMessageRequest, CreateMessageResponse, MessageResponse, RunResponse
from app.services.auth import get_user_main_thread
from app.services.redis.memory import sync_message_to_memory
from app.services.runs.generator import start_generation_task
from app.services.runs.lock import (
    acquire_run_lock,
    check_idempotency,
    force_release_lock,
    get_lock_holder,
    request_cancellation,
    store_idempotency,
)

logger = get_logger(__name__)

router = APIRouter()
simple_router = APIRouter()


async def _verify_thread_access(
    db: DbSession,
    thread_id: str,
    api_key: str,
    user: CurrentUser,
) -> Thread:
    """
    Verify the thread exists and the user has access.

    Args:
        db: Database session
        thread_id: The thread ID
        api_key: The API key
        user: The current user

    Returns:
        The Thread if accessible

    Raises:
        HTTPException: If thread not found or unauthorized
    """
    result = await db.execute(select(Thread).where(Thread.id == thread_id))
    thread = result.scalar_one_or_none()

    if thread is None:
        raise HTTPException(status_code=404, detail=f"Thread {thread_id} not found")

    # Check authorization (admin can access any, users only their own)
    if not is_admin_key(api_key) and (user is None or thread.user_id != user.id):
        raise HTTPException(status_code=404, detail=f"Thread {thread_id} not found")

    return thread


async def _resolve_thread_for_simple_request(
    db: DbSession,
    api_key: str,
    user: CurrentUser,
    thread_id: str | None,
) -> Thread:
    """
    Resolve which thread to use for the simple /v1/messages endpoints.

    If thread_id is provided, validates access to that thread.
    Otherwise, uses the user's main (eternal) thread.

    Args:
        db: Database session
        api_key: API key
        user: The current user (or None for admin)
        thread_id: Optional thread ID

    Returns:
        The resolved Thread

    Raises:
        HTTPException: If thread not found or access denied
    """
    if thread_id:
        return await _verify_thread_access(db, thread_id, api_key, user)

    if user is None:
        raise HTTPException(
            status_code=400,
            detail="thread_id is required when using admin API key",
        )

    thread = await get_user_main_thread(db, user.id)
    if thread is None:
        logger.error("main_thread_missing", user_id=user.id)
        raise HTTPException(
            status_code=500,
            detail="Main thread not found - please contact support",
        )

    return thread


async def _create_message_internal(
    thread_id: str,
    request: CreateMessageRequest,
    db: DbSession,
    user: CurrentUser,
    idempotency_key: str | None = None,
) -> CreateMessageResponse:
    """
    Internal message creation logic with idempotency and run locking.

    Args:
        thread_id: The thread identifier
        request: Message creation request
        db: Database session
        user: The current user (or None for admin)
        idempotency_key: Optional idempotency key

    Returns:
        The created message and run info

    Raises:
        HTTPException: On conflict or error
    """
    # Backpressure: reject if too many runs are already active
    from app.core.config import get_settings

    bp_settings = get_settings()
    if bp_settings.backpressure_enabled:
        active_count = await db.scalar(
            select(func.count(Run.id))
            .where(Run.status.in_(["queued", "running"]))
            .where(Run.deleted_at.is_(None))
        )
        if active_count is not None and active_count >= bp_settings.backpressure_max_active_runs:
            logger.warning(
                "backpressure_rejected",
                active_runs=active_count,
                max_active=bp_settings.backpressure_max_active_runs,
                thread_id=thread_id,
            )
            raise HTTPException(
                status_code=503,
                detail="Server is busy — too many active runs. Retry shortly.",
                headers={"Retry-After": "5"},
            )

    # Check idempotency first
    if idempotency_key:
        is_duplicate, cached_msg_id, cached_run_id = await check_idempotency(idempotency_key)
        if is_duplicate and cached_msg_id and cached_run_id:
            logger.info(
                "idempotency_hit",
                idempotency_key=idempotency_key[:16] + "...",
                message_id=cached_msg_id,
                run_id=cached_run_id,
            )
            # Fetch the existing message and run
            msg_result = await db.execute(select(Message).where(Message.id == cached_msg_id))
            message = msg_result.scalar_one_or_none()
            run_result = await db.execute(select(Run).where(Run.id == cached_run_id))
            run = run_result.scalar_one_or_none()

            if message and run:
                return CreateMessageResponse(
                    message=MessageResponse(
                        id=message.id,
                        thread_id=message.thread_id,
                        role=message.role,
                        content=message.content,
                        status=message.status,
                        created_at=message.created_at,
                        metadata=message.metadata_,
                    ),
                    run=RunResponse(
                        id=run.id,
                        thread_id=run.thread_id,
                        status=run.status,
                        created_at=run.created_at,
                        started_at=run.started_at,
                        finished_at=run.finished_at,
                        error=run.error,
                        metadata=run.metadata_,
                    ),
                )

    # Create user message first (we need the ID for the run)
    message = Message(
        thread_id=thread_id,
        role=request.role,
        content=request.content,
    )
    db.add(message)
    await db.flush()  # need message.id for run metadata

    # Create run record — set id explicitly to avoid a second flush()
    # (SQLAlchemy column defaults fire on flush, but we need run.id for the lock)
    run = Run(
        id=str(uuid7()),
        thread_id=thread_id,
        status="queued",
        metadata_={"trigger_message_id": message.id},
    )
    db.add(run)

    # Try to acquire run lock
    lock_acquired = await acquire_run_lock(thread_id, run.id)
    if not lock_acquired:
        # Another run is in progress - cancel it and take over
        holder = await get_lock_holder(thread_id)
        logger.info(
            "cancelling_previous_run",
            thread_id=thread_id,
            new_run_id=run.id,
            cancelled_run_id=holder,
        )

        # Request cancellation of the previous run
        if holder:
            await request_cancellation(holder)

        # Force-release the lock and acquire it for ourselves
        await force_release_lock(thread_id)
        lock_acquired = await acquire_run_lock(thread_id, run.id)

        if not lock_acquired:
            # This shouldn't happen, but handle it gracefully
            logger.error(
                "lock_acquisition_failed_after_force_release",
                thread_id=thread_id,
                run_id=run.id,
            )
            await db.rollback()
            raise HTTPException(
                status_code=500,
                detail="Failed to acquire run lock - please retry",
            )

    # Commit both. Refresh run to hydrate server-set fields (created_at).
    # Message was flushed earlier so its attributes survive in the identity map.
    await db.commit()
    await db.refresh(run)

    # Sync to Redis short-term memory
    await sync_message_to_memory(thread_id, message.id, message.role, message.content)

    # Store idempotency key
    if idempotency_key:
        await store_idempotency(idempotency_key, message.id, run.id)

    logger.info(
        "message_created",
        thread_id=thread_id,
        message_id=message.id,
        run_id=run.id,
        role=message.role,
        user_id=user.id if user else None,
        idempotent=bool(idempotency_key),
    )

    # Start generation task (fire-and-forget)
    start_generation_task(run.id, thread_id)

    return CreateMessageResponse(
        message=MessageResponse(
            id=message.id,
            thread_id=message.thread_id,
            role=message.role,
            content=message.content,
            status=message.status,
            created_at=message.created_at,
            metadata=message.metadata_,
        ),
        run=RunResponse(
            id=run.id,
            thread_id=run.thread_id,
            status=run.status,
            created_at=run.created_at,
            started_at=run.started_at,
            finished_at=run.finished_at,
            error=run.error,
            metadata=run.metadata_,
        ),
    )


@simple_router.post("", response_model=CreateMessageResponse, status_code=201)
async def create_message_simple(
    payload: CreateMessageRequest,
    db: DbSession,
    api_key: ApiKey,
    user: CurrentUser,
    http_request: Request,
    thread_id: str | None = None,
    stream: bool | None = None,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
) -> CreateMessageResponse:
    """
    Create a new message using the user's main thread by default.

    This is the simplified "Chat Completions" style endpoint.
    If thread_id is provided, uses that thread instead of main.

    To stream the response in the same request, either:
    - Set `stream=true` query param, or
    - Set `Accept: text/event-stream` header

    Supports idempotency via `Idempotency-Key` header - if provided,
    duplicate requests with the same key return the cached response.

    Args:
        payload: Message creation request
        db: Database session
        api_key: API key
        user: The current user (or None for admin)
        http_request: The incoming request (for Accept header)
        thread_id: Optional thread ID override
        stream: Optional stream override
        idempotency_key: Optional idempotency key header

    Returns:
        CreateMessageResponse or SSE stream (if stream enabled)
    """
    thread = await _resolve_thread_for_simple_request(db, api_key, user, thread_id)

    response = await _create_message_internal(thread.id, payload, db, user, idempotency_key)

    if stream is None:
        accept = http_request.headers.get("accept", "")
        stream = "text/event-stream" in accept

    if stream:
        return await stream_run_events(response.run.id, http_request, db, api_key, user)

    return response


@router.post(
    "/{thread_id}/messages",
    response_model=CreateMessageResponse,
    status_code=201,
)
async def create_message(
    thread_id: str,
    request: CreateMessageRequest,
    db: DbSession,
    api_key: ApiKey,
    user: CurrentUser,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
) -> CreateMessageResponse:
    """
    Create a new message and start assistant generation.

    This endpoint:
    1. Verifies the thread exists and user has access
    2. Checks for concurrent runs (rejects if one is active)
    3. Creates and persists the user message
    4. Creates a run record
    5. Starts background generation task
    6. Returns immediately with message and run info

    Use GET /v1/runs/{run_id}/events to stream the assistant response.

    Supports idempotency via `Idempotency-Key` header.

    Args:
        thread_id: The thread identifier
        request: Message creation request
        db: Database session
        api_key: API key
        user: The current user (or None for admin)
        idempotency_key: Optional idempotency key header

    Returns:
        The created message and run info

    Raises:
        HTTPException: If thread not found, unauthorized, or concurrent run
    """
    # Verify thread exists and user has access
    await _verify_thread_access(db, thread_id, api_key, user)

    return await _create_message_internal(thread_id, request, db, user, idempotency_key)


@router.get("/{thread_id}/messages", response_model=list[MessageResponse])
async def list_messages(
    thread_id: str,
    db: DbSession,
    api_key: ApiKey,
    user: CurrentUser,
    limit: int = 50,
    offset: int = 0,
) -> list[MessageResponse]:
    """
    List messages in a thread.

    Users can only access their own threads.
    Admin can access any thread.

    Args:
        thread_id: The thread identifier
        db: Database session
        api_key: API key
        user: The current user (or None for admin)
        limit: Maximum number of messages to return
        offset: Number of messages to skip

    Returns:
        List of messages, oldest first
    """
    # Verify thread exists and user has access
    await _verify_thread_access(db, thread_id, api_key, user)

    result = await db.execute(
        select(Message)
        .where(Message.thread_id == thread_id)
        .order_by(Message.id)  # UUIDv7 is time-ordered, so this gives correct order
        .offset(offset)
        .limit(limit)
    )
    messages = result.scalars().all()

    return [
        MessageResponse(
            id=m.id,
            thread_id=m.thread_id,
            role=m.role,
            content=m.content,
            status=m.status,
            created_at=m.created_at,
            metadata=m.metadata_,
        )
        for m in messages
    ]


@simple_router.get("", response_model=list[MessageResponse])
async def list_messages_simple(
    db: DbSession,
    api_key: ApiKey,
    user: CurrentUser,
    thread_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[MessageResponse]:
    """
    List messages for the user's main thread by default.

    If thread_id is provided, lists messages for that thread instead.

    Args:
        db: Database session
        api_key: API key
        user: The current user (or None for admin)
        thread_id: Optional thread ID override
        limit: Maximum number of messages to return
        offset: Number of messages to skip

    Returns:
        List of messages, oldest first
    """
    thread = await _resolve_thread_for_simple_request(db, api_key, user, thread_id)
    return await list_messages(thread.id, db, api_key, user, limit, offset)

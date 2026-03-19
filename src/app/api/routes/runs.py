"""Run endpoints with SSE streaming."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any
from uuid import uuid7

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.api.deps import ApiKey, CurrentUser, DbSession
from app.core.json import json_dumps
from app.core.logging import get_logger
from app.core.security import is_admin_key
from app.db.models import Message, Run, RunEvent
from app.schemas import (
    MessageResponse,
    RunDetailResponse,
    RunEventResponse,
    RunResponse,
    UserResponse,
)
from app.services.redis.events import get_events_from_db, stream_events, stream_exists
from app.services.runs.generator import start_generation_task
from app.services.runs.lock import request_cancellation

logger = get_logger(__name__)

router = APIRouter()


async def _verify_run_access(
    db: DbSession,
    run_id: str,
    api_key: str,
    user: CurrentUser,
    load_thread_user: bool = False,
) -> Run:
    """
    Verify the run exists and the user has access.

    Args:
        db: Database session
        run_id: The run ID
        api_key: The API key
        user: The current user
        load_thread_user: If True, also eager-load Thread.user (avoids N+1)

    Returns:
        The Run if accessible

    Raises:
        HTTPException: If run not found or unauthorized
    """
    from app.db.models import Thread

    thread_load = joinedload(Run.thread)
    if load_thread_user:
        thread_load = thread_load.joinedload(Thread.user)

    result = await db.execute(
        select(Run).options(thread_load).where(Run.id == run_id).where(Run.deleted_at.is_(None))
    )
    run = result.scalar_one_or_none()

    if run is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")

    # Check authorization via thread ownership
    if not is_admin_key(api_key) and (
        user is None or (run.thread and run.thread.user_id != user.id)
    ):
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")

    return run


def _build_run_response(run: Run, user_id: str | None = None) -> RunResponse:
    """Build a RunResponse from a Run model."""
    # Get user_id from thread if available and not provided
    if user_id is None and run.thread is not None:
        user_id = run.thread.user_id

    return RunResponse(
        id=run.id,
        thread_id=run.thread_id,
        user_id=user_id,
        status=run.status,
        created_at=run.created_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
        error=run.error,
        retry_count=run.retry_count,
        max_retries=run.max_retries,
        original_run_id=run.original_run_id,
        metadata=run.metadata_,
    )


@router.get("/stats", response_model=dict[str, Any])
async def get_run_stats(
    db: DbSession,
    api_key: ApiKey,
    user: CurrentUser,
    user_id: str | None = None,
    created_after: datetime | None = None,
    created_before: datetime | None = None,
) -> dict[str, Any]:
    """
    Get run statistics with counts by status.

    Efficient single query for dashboard stats.

    Args:
        db: Database session
        api_key: API key
        user: The current user (or None for admin)
        user_id: Filter by user ID (admin only)
        created_after: Only count runs created after this time
        created_before: Only count runs created before this time

    Returns:
        Statistics with total count and breakdown by status
    """
    from sqlalchemy import case, func

    from app.db.models import Thread

    # Base query with conditional counts per status
    query = select(
        func.count(Run.id).label("total"),
        func.count(case((Run.status == "queued", 1))).label("queued"),
        func.count(case((Run.status == "running", 1))).label("running"),
        func.count(case((Run.status == "completed", 1))).label("completed"),
        func.count(case((Run.status == "failed", 1))).label("failed"),
        func.count(case((Run.status == "cancelled", 1))).label("cancelled"),
        func.avg(
            case(
                (
                    Run.started_at.is_not(None) & Run.finished_at.is_not(None),
                    func.extract("epoch", Run.finished_at - Run.started_at) * 1000,
                )
            )
        ).label("avg_duration_ms"),
    ).where(Run.deleted_at.is_(None))

    # Time filters
    if created_after:
        query = query.where(Run.created_at >= created_after)
    if created_before:
        query = query.where(Run.created_at <= created_before)

    # User filtering
    needs_join = user_id or not is_admin_key(api_key)
    if needs_join:
        query = query.join(Thread, Run.thread_id == Thread.id)
        if user_id:
            query = query.where(Thread.user_id == user_id)
        elif not is_admin_key(api_key):
            if user is None:
                return {
                    "total": 0,
                    "by_status": {
                        "queued": 0,
                        "running": 0,
                        "completed": 0,
                        "failed": 0,
                        "cancelled": 0,
                    },
                    "avg_duration_ms": None,
                }
            query = query.where(Thread.user_id == user.id)

    result = await db.execute(query)
    row = result.one()

    return {
        "total": row.total or 0,
        "by_status": {
            "queued": row.queued or 0,
            "running": row.running or 0,
            "completed": row.completed or 0,
            "failed": row.failed or 0,
            "cancelled": row.cancelled or 0,
        },
        "avg_duration_ms": round(row.avg_duration_ms, 2) if row.avg_duration_ms else None,
    }


@router.get("/count")
async def count_runs(
    db: DbSession,
    api_key: ApiKey,
    user: CurrentUser,
    status: str | None = None,
    thread_id: str | None = None,
    user_id: str | None = None,
    created_after: datetime | None = None,
    created_before: datetime | None = None,
) -> dict[str, int]:
    """Count total runs with optional filters."""
    from sqlalchemy import func

    from app.db.models import Thread

    query = select(func.count(Run.id)).where(Run.deleted_at.is_(None))

    if status:
        query = query.where(Run.status == status)
    if thread_id:
        query = query.where(Run.thread_id == thread_id)
    if created_after:
        query = query.where(Run.created_at >= created_after)
    if created_before:
        query = query.where(Run.created_at <= created_before)

    # Join Thread for user filtering
    needs_join = user_id or not is_admin_key(api_key)
    if needs_join:
        query = query.join(Thread)
        if user_id:
            query = query.where(Thread.user_id == user_id)
        elif not is_admin_key(api_key):
            if user is None:
                return {"count": 0}
            query = query.where(Thread.user_id == user.id)

    result = await db.execute(query)
    count = result.scalar() or 0

    return {"count": count}


@router.get("", response_model=list[RunResponse])
async def list_runs(
    db: DbSession,
    api_key: ApiKey,
    user: CurrentUser,
    status: str | None = None,
    thread_id: str | None = None,
    user_id: str | None = None,
    created_after: datetime | None = None,
    created_before: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[RunResponse]:
    """
    List runs with optional filters.

    Admin can see all runs. Users can only see runs from their own threads.

    Args:
        db: Database session
        api_key: API key
        user: The current user (or None for admin)
        status: Filter by status (queued, running, completed, failed, cancelled)
        thread_id: Filter by thread ID
        user_id: Filter by user ID (admin only)
        created_after: Only return runs created after this time
        created_before: Only return runs created before this time
        limit: Max results (default 50, max 100)
        offset: Pagination offset

    Returns:
        List of runs
    """
    from sqlalchemy import select
    from sqlalchemy.orm import contains_eager, joinedload

    from app.core.security import is_admin_key
    from app.db.models import Run, Thread

    # Cap limit
    limit = min(limit, 100)

    # User filtering requires a JOIN - determine this first
    needs_join = user_id or not is_admin_key(api_key)

    # Build query with appropriate loading strategy
    if needs_join:
        # When joining for filtering, use contains_eager() to load the relationship
        # from the existing join instead of creating a second join
        query = (
            select(Run)
            .join(Thread, Run.thread_id == Thread.id)
            .options(contains_eager(Run.thread))
            .where(Run.deleted_at.is_(None))
            .order_by(Run.created_at.desc())
        )
        if user_id:
            query = query.where(Thread.user_id == user_id)
        elif user is None:
            return []
        else:
            query = query.where(Thread.user_id == user.id)
    else:
        # Admin without user filter - use joinedload for eager loading
        query = (
            select(Run)
            .options(joinedload(Run.thread))
            .where(Run.deleted_at.is_(None))
            .order_by(Run.created_at.desc())
        )

    # Apply other filters
    if status:
        query = query.where(Run.status == status)
    if thread_id:
        query = query.where(Run.thread_id == thread_id)
    if created_after:
        query = query.where(Run.created_at >= created_after)
    if created_before:
        query = query.where(Run.created_at <= created_before)

    # Pagination
    query = query.offset(offset).limit(limit)

    result = await db.execute(query)
    runs = result.scalars().unique().all()

    return [_build_run_response(run) for run in runs]


@router.get("/{run_id}", response_model=RunResponse)
async def get_run(
    run_id: str,
    db: DbSession,
    api_key: ApiKey,
    user: CurrentUser,
) -> RunResponse:
    """
    Get a run by ID.

    Users can only access runs from their own threads.
    Admin can access any run.

    Args:
        run_id: The run identifier
        db: Database session
        api_key: API key
        user: The current user (or None for admin)

    Returns:
        The run

    Raises:
        HTTPException: If run not found or unauthorized
    """
    run = await _verify_run_access(db, run_id, api_key, user)
    return _build_run_response(run)


@router.get("/{run_id}/details", response_model=RunDetailResponse)
async def get_run_details(
    run_id: str,
    db: DbSession,
    api_key: ApiKey,
    user: CurrentUser,
) -> RunDetailResponse:
    """
    Get detailed run information including user, messages, and events.

    This endpoint returns everything needed to display a run card:
    - Run metadata (status, timing, etc.)
    - User who owns the thread
    - Input message (the trigger message)
    - Output message (the assistant's response)
    - Events (without tokens for performance)

    Args:
        run_id: The run identifier
        db: Database session
        api_key: API key
        user: The current user (or None for admin)

    Returns:
        Run with full context

    Raises:
        HTTPException: If run not found or unauthorized
    """
    # Verify access and get run with thread + user in one query
    run = await _verify_run_access(db, run_id, api_key, user, load_thread_user=True)

    thread_user = run.thread.user if run.thread else None

    # Get input message (trigger_message_id from run metadata)
    input_message = None
    trigger_id = run.metadata_.get("trigger_message_id") if run.metadata_ else None
    if trigger_id:
        result = await db.execute(select(Message).where(Message.id == trigger_id))
        input_message = result.scalar_one_or_none()

    # Get output message (assistant message with run_id in metadata)
    output_message = None
    result = await db.execute(
        select(Message)
        .where(Message.thread_id == run.thread_id)
        .where(Message.role == "assistant")
        .where(Message.metadata_["run_id"].astext == run_id)
    )
    output_message = result.scalar_one_or_none()

    # Get events (without tokens)
    events_result = await db.execute(
        select(RunEvent)
        .where(RunEvent.run_id == run_id)
        .where(RunEvent.type != "assistant.token")
        .order_by(RunEvent.seq)
    )
    events = events_result.scalars().all()

    # Build user response with null guard
    user_response = None
    if thread_user is not None:
        user_response = UserResponse(
            id=thread_user.id,
            phone_number=thread_user.phone_number,
            email=thread_user.email,
            display_name=thread_user.display_name,
            timezone=thread_user.timezone,
            is_active=thread_user.is_active,
            is_admin=thread_user.is_admin,
            created_at=thread_user.created_at,
            updated_at=thread_user.updated_at,
            last_seen_at=thread_user.last_seen_at,
        )

    # Build message responses with null guards
    input_msg_response = None
    if input_message is not None:
        input_msg_response = MessageResponse(
            id=input_message.id,
            thread_id=input_message.thread_id,
            role=input_message.role,
            content=input_message.content,
            status=input_message.status,
            created_at=input_message.created_at,
            metadata=input_message.metadata_,
        )

    output_msg_response = None
    if output_message is not None:
        output_msg_response = MessageResponse(
            id=output_message.id,
            thread_id=output_message.thread_id,
            role=output_message.role,
            content=output_message.content,
            status=output_message.status,
            created_at=output_message.created_at,
            metadata=output_message.metadata_,
        )

    return RunDetailResponse(
        id=run.id,
        thread_id=run.thread_id,
        status=run.status,
        created_at=run.created_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
        error=run.error,
        retry_count=run.retry_count,
        max_retries=run.max_retries,
        original_run_id=run.original_run_id,
        metadata=run.metadata_,
        user=user_response,
        input_message=input_msg_response,
        output_message=output_msg_response,
        events=[
            RunEventResponse(
                id=event.id,
                seq=event.seq,
                type=event.type,
                data=event.data,
                created_at=event.created_at,
            )
            for event in events
        ],
    )


@router.post("/{run_id}/cancel", response_model=RunResponse)
async def cancel_run(
    run_id: str,
    db: DbSession,
    api_key: ApiKey,
    user: CurrentUser,
) -> RunResponse:
    """
    Request cancellation of a running run.

    This sets a cancellation flag that the generation task checks.
    The run will be cancelled at the next opportunity (between tokens).

    Note: Cancellation is best-effort. If the run is already completed
    or failed, this has no effect.

    Args:
        run_id: The run identifier
        db: Database session
        api_key: API key
        user: The current user (or None for admin)

    Returns:
        The run (status may still be 'running' until cancellation completes)

    Raises:
        HTTPException: If run not found or unauthorized
    """
    run = await _verify_run_access(db, run_id, api_key, user)

    # Can only cancel runs that are in progress
    if run.status in ("completed", "failed", "cancelled"):
        logger.info(
            "cancel_ignored_terminal_state",
            run_id=run_id,
            status=run.status,
        )
        return _build_run_response(run)

    # Request cancellation
    await request_cancellation(run_id)

    logger.info("run_cancel_requested", run_id=run_id, user_id=user.id if user else None)

    return _build_run_response(run)


@router.post("/{run_id}/retry", response_model=RunResponse)
async def retry_run(
    run_id: str,
    db: DbSession,
    api_key: ApiKey,
    user: CurrentUser,
) -> RunResponse:
    """
    Retry a failed run.

    Creates a new run that retries the failed generation.
    The new run will reference the original run and track retry count.

    Only failed runs can be retried. Retries respect max_retries limit.

    Args:
        run_id: The run identifier to retry
        db: Database session
        api_key: API key
        user: The current user (or None for admin)

    Returns:
        The new retry run

    Raises:
        HTTPException: If run not found, unauthorized, or cannot be retried
    """
    run = await _verify_run_access(db, run_id, api_key, user)

    # Can only retry failed runs
    if run.status != "failed":
        raise HTTPException(
            status_code=400,
            detail=f"Cannot retry run with status '{run.status}'. Only failed runs can be retried.",
        )

    # Check retry limit
    # If this is already a retry, use the original run's ID to track the chain
    original_id = run.original_run_id or run.id
    current_retry_count = run.retry_count

    if current_retry_count >= run.max_retries:
        raise HTTPException(
            status_code=400,
            detail=f"Max retries ({run.max_retries}) exceeded for this run.",
        )

    # Get the last user message from the thread to retry
    result = await db.execute(
        select(Message)
        .where(Message.thread_id == run.thread_id)
        .where(Message.role == "user")
        .order_by(Message.created_at.desc())
        .limit(1)
    )
    last_user_message = result.scalar_one_or_none()

    if last_user_message is None:
        raise HTTPException(
            status_code=400,
            detail="No user message found to retry.",
        )

    logger.info(
        "run_retry_scheduled",
        original_run_id=original_id,
        failed_run_id=run_id,
        retry_count=current_retry_count + 1,
    )

    # Create new retry run (backoff is handled by the worker, not the API handler)
    new_run = Run(
        id=str(uuid7()),
        thread_id=run.thread_id,
        status="queued",
        retry_count=current_retry_count + 1,
        max_retries=run.max_retries,
        original_run_id=original_id,
        created_at=datetime.now(UTC),
    )
    db.add(new_run)
    await db.commit()
    await db.refresh(new_run)

    # Start generation in background
    start_generation_task(
        run_id=new_run.id,
        thread_id=run.thread_id,
    )

    logger.info(
        "run_retry_started",
        new_run_id=new_run.id,
        original_run_id=original_id,
        retry_count=new_run.retry_count,
    )

    return _build_run_response(new_run)


@router.get("/{run_id}/events/list", response_model=list[RunEventResponse])
async def list_run_events(
    run_id: str,
    db: DbSession,
    api_key: ApiKey,
    user: CurrentUser,
    include_tokens: bool = False,
) -> list[RunEventResponse]:
    """
    Get all events for a run as JSON (for dashboard visualization).

    By default, excludes assistant.token events for performance.
    Set include_tokens=true to include all events.

    Args:
        run_id: The run identifier
        db: Database session
        api_key: API key
        user: The current user (or None for admin)
        include_tokens: Whether to include assistant.token events

    Returns:
        List of run events
    """
    # Verify access
    await _verify_run_access(db, run_id, api_key, user)

    # Build query
    query = select(RunEvent).where(RunEvent.run_id == run_id)

    # Filter out tokens by default (too many events)
    if not include_tokens:
        query = query.where(RunEvent.type != "assistant.token")

    query = query.order_by(RunEvent.seq)

    result = await db.execute(query)
    events = result.scalars().all()

    return [
        RunEventResponse(
            id=event.id,
            seq=event.seq,
            type=event.type,
            data=event.data,
            created_at=event.created_at,
        )
        for event in events
    ]


@router.get("/{run_id}/events")
async def stream_run_events(
    run_id: str,
    request: Request,
    db: DbSession,
    api_key: ApiKey,
    user: CurrentUser,
) -> StreamingResponse:
    """
    Stream events for a run via Server-Sent Events.

    Connect to this endpoint to receive real-time events as the
    assistant generates a response.

    Users can only stream events from their own threads.
    Admin can access any run.

    Event types:
    - run.created: Run has started
    - run.cache_hit: Response was served from cache
    - message.created: Assistant message started
    - assistant.token: Individual token from the assistant
    - assistant.completed: Assistant message completed
    - run.completed: Run finished successfully
    - run.failed: Run failed with error
    - error: An error occurred

    Supports reconnection via Last-Event-ID header or `last_id` query param.

    Args:
        run_id: The run identifier
        request: The incoming request
        db: Database session
        api_key: API key
        user: The current user (or None for admin)

    Returns:
        SSE stream of events
    """
    # Verify access before streaming
    await _verify_run_access(db, run_id, api_key, user)

    # Get last event ID for reconnection
    last_id = request.headers.get("Last-Event-ID")
    if not last_id:
        last_id = request.query_params.get("last_id", "0-0")

    logger.info("sse_stream_started", run_id=run_id, last_id=last_id)

    async def event_generator() -> AsyncIterator[str]:
        """Generate SSE events from Redis stream with DB fallback."""
        try:
            # If Redis stream is missing, fall back to DB replay
            if not await stream_exists(run_id):
                logger.info("sse_stream_fallback_db", run_id=run_id)

                # Parse last_id to extract sequence number for DB replay
                last_seq = 0
                if last_id and last_id.startswith("db-"):
                    try:
                        db_event_id = int(last_id.replace("db-", ""))
                        result = await db.execute(
                            select(RunEvent.seq).where(
                                RunEvent.id == db_event_id, RunEvent.run_id == run_id
                            )
                        )
                        last_seq = result.scalar() or 0
                    except Exception:
                        last_seq = 0

                db_events = await get_events_from_db(db, run_id, after_seq=last_seq)
                for event in db_events:
                    event_type = event.get("type", "message")
                    event_data = json_dumps(event.get("data", {}))
                    entry_id = event.get("id", "db-0")
                    yield f"id: {entry_id}\n"
                    yield f"event: {event_type}\n"
                    yield f"data: {event_data}\n\n"

                    if await request.is_disconnected():
                        logger.info("sse_client_disconnected", run_id=run_id)
                        return

            # Stream from Redis for real-time events (with heartbeat support)
            async for entry_id, event in stream_events(
                run_id,
                last_id=last_id,
                block_ms=5000,
                timeout_seconds=300,
            ):
                # Heartbeat sentinel — emit SSE comment to keep connection alive
                if entry_id is None:
                    yield ": keepalive\n\n"
                    continue

                # Format as SSE
                event_type = event.get("type", "message")
                event_data = json_dumps(event.get("data", {}))

                # SSE format: id, event, data (each on separate lines)
                yield f"id: {entry_id}\n"
                yield f"event: {event_type}\n"
                yield f"data: {event_data}\n\n"

                # Check if client disconnected
                if await request.is_disconnected():
                    logger.info("sse_client_disconnected", run_id=run_id)
                    break

        except Exception as e:
            logger.error("sse_stream_error", run_id=run_id, error=str(e))
            # Send error event
            error_data = json_dumps({"error": str(e)})
            yield "event: error\n"
            yield f"data: {error_data}\n\n"

        logger.info("sse_stream_ended", run_id=run_id)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # Disable nginx buffering
        },
    )

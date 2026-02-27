"""Run endpoints with SSE streaming."""

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.api.deps import ApiKey, CurrentUser, DbSession
from app.core.json import json_dumps
from app.core.logging import get_logger
from app.core.security import is_admin_key
from app.db.models import Run
from app.schemas import RunResponse
from app.services.redis_events import stream_events
from app.services.run_lock import request_cancellation

logger = get_logger(__name__)

router = APIRouter()


async def _verify_run_access(
    db: DbSession,
    run_id: str,
    api_key: str,
    user: CurrentUser,
) -> Run:
    """
    Verify the run exists and the user has access.

    Args:
        db: Database session
        run_id: The run ID
        api_key: The API key
        user: The current user

    Returns:
        The Run if accessible

    Raises:
        HTTPException: If run not found or unauthorized
    """
    result = await db.execute(select(Run).options(joinedload(Run.thread)).where(Run.id == run_id))
    run = result.scalar_one_or_none()

    if run is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")

    # Check authorization via thread ownership
    if not is_admin_key(api_key) and (
        user is None or (run.thread and run.thread.user_id != user.id)
    ):
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")

    return run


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

    return RunResponse(
        id=run.id,
        thread_id=run.thread_id,
        status=run.status,
        created_at=run.created_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
        error=run.error,
        metadata=run.metadata_,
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
        # Return current state without error
        return RunResponse(
            id=run.id,
            thread_id=run.thread_id,
            status=run.status,
            created_at=run.created_at,
            started_at=run.started_at,
            finished_at=run.finished_at,
            error=run.error,
            metadata=run.metadata_,
        )

    # Request cancellation
    await request_cancellation(run_id)

    logger.info("run_cancel_requested", run_id=run_id, user_id=user.id if user else None)

    return RunResponse(
        id=run.id,
        thread_id=run.thread_id,
        status=run.status,  # Will be updated by the generation task
        created_at=run.created_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
        error=run.error,
        metadata=run.metadata_,
    )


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

    async def event_generator():
        """Generate SSE events from Redis stream."""
        try:
            async for entry_id, event in stream_events(
                run_id,
                last_id=last_id,
                block_ms=5000,
                timeout_seconds=300,
            ):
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

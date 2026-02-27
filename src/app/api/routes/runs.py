"""Run endpoints with SSE streaming."""

from fastapi import APIRouter, HTTPException, Request

from app.core.json import json_dumps
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.api.deps import ApiKey, DbSession
from app.core.logging import get_logger
from app.db.models import Run
from app.schemas import RunResponse
from app.services.redis_events import stream_events

logger = get_logger(__name__)

router = APIRouter()


@router.get("/{run_id}", response_model=RunResponse)
async def get_run(
    run_id: str,
    db: DbSession,
    _api_key: ApiKey,
) -> RunResponse:
    """
    Get a run by ID.

    Args:
        run_id: The run identifier
        db: Database session
        _api_key: Verified API key (for auth)

    Returns:
        The run

    Raises:
        HTTPException: If run not found
    """
    result = await db.execute(select(Run).where(Run.id == run_id))
    run = result.scalar_one_or_none()

    if run is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")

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


@router.get("/{run_id}/events")
async def stream_run_events(
    run_id: str,
    request: Request,
    _api_key: ApiKey,
) -> StreamingResponse:
    """
    Stream events for a run via Server-Sent Events.

    Connect to this endpoint to receive real-time events as the
    assistant generates a response.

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
        _api_key: Verified API key (for auth)

    Returns:
        SSE stream of events
    """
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

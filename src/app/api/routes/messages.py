"""Message endpoints with generation trigger."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import ApiKey, DbSession
from app.core.logging import get_logger
from app.db.models import Message, Run, Thread
from app.schemas import CreateMessageRequest, CreateMessageResponse, MessageResponse, RunResponse
from app.services.chat_runner import start_generation_task
from app.services.redis_memory import sync_message_to_memory

logger = get_logger(__name__)

router = APIRouter()


@router.post(
    "/{thread_id}/messages",
    response_model=CreateMessageResponse,
    status_code=201,
)
async def create_message(
    thread_id: str,
    request: CreateMessageRequest,
    db: DbSession,
    _api_key: ApiKey,
) -> CreateMessageResponse:
    """
    Create a new message and start assistant generation.

    This endpoint:
    1. Verifies the thread exists
    2. Creates and persists the user message
    3. Creates a run record
    4. Starts background generation task
    5. Returns immediately with message and run info

    Use GET /v1/runs/{run_id}/events to stream the assistant response.

    Args:
        thread_id: The thread identifier
        request: Message creation request
        db: Database session
        _api_key: Verified API key (for auth)

    Returns:
        The created message and run info

    Raises:
        HTTPException: If thread not found
    """
    # Verify thread exists
    result = await db.execute(select(Thread).where(Thread.id == thread_id))
    thread = result.scalar_one_or_none()

    if thread is None:
        raise HTTPException(status_code=404, detail=f"Thread {thread_id} not found")

    # Create user message
    message = Message(
        thread_id=thread_id,
        role=request.role,
        content=request.content,
    )
    db.add(message)
    await db.flush()

    # Sync to Redis short-term memory
    await sync_message_to_memory(thread_id, message.id, message.role, message.content)

    # Create run record
    run = Run(
        thread_id=thread_id,
        status="queued",
        metadata_={"trigger_message_id": message.id},
    )
    db.add(run)
    await db.flush()
    await db.refresh(run)

    # Commit before starting background task
    await db.commit()
    await db.refresh(message)

    logger.info(
        "message_created",
        thread_id=thread_id,
        message_id=message.id,
        run_id=run.id,
        role=message.role,
    )

    # Start generation task (fire-and-forget)
    start_generation_task(run.id, thread_id)

    return CreateMessageResponse(
        message=MessageResponse(
            id=message.id,
            thread_id=message.thread_id,
            role=message.role,
            content=message.content,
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


@router.get("/{thread_id}/messages", response_model=list[MessageResponse])
async def list_messages(
    thread_id: str,
    db: DbSession,
    _api_key: ApiKey,
    limit: int = 50,
    offset: int = 0,
) -> list[MessageResponse]:
    """
    List messages in a thread.

    Args:
        thread_id: The thread identifier
        db: Database session
        _api_key: Verified API key (for auth)
        limit: Maximum number of messages to return
        offset: Number of messages to skip

    Returns:
        List of messages, oldest first
    """
    # Verify thread exists
    result = await db.execute(select(Thread.id).where(Thread.id == thread_id))
    if result.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail=f"Thread {thread_id} not found")

    result = await db.execute(
        select(Message)
        .where(Message.thread_id == thread_id)
        .order_by(Message.created_at)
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
            created_at=m.created_at,
            metadata=m.metadata_,
        )
        for m in messages
    ]

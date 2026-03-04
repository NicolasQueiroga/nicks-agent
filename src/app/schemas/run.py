"""Run and RunEvent schemas."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from pydantic import Field

from app.schemas.common import BaseSchema

if TYPE_CHECKING:
    from app.schemas.message import MessageResponse
    from app.schemas.user import UserResponse


class RunResponse(BaseSchema):
    """Run response."""

    id: str
    thread_id: str
    user_id: str | None = None  # Added for efficient navigation
    status: str
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error: str | None = None
    retry_count: int = 0
    max_retries: int = 3
    original_run_id: str | None = None
    metadata: dict[str, Any] | None = Field(default=None, validation_alias="metadata_")


class RunEventResponse(BaseSchema):
    """Run event response for timeline visualization."""

    id: int
    seq: int
    type: str = Field(description="Event type (e.g., run.created, assistant.token)")
    data: dict[str, Any] | None = None
    created_at: datetime


class RunDetailResponse(RunResponse):
    """Run response with full context (user, messages, events)."""

    user: UserResponse | None = None
    input_message: MessageResponse | None = None
    output_message: MessageResponse | None = None
    events: list[RunEventResponse] = Field(default_factory=list)


class RunStatsResponse(BaseSchema):
    """Run statistics response."""

    total: int = 0
    by_status: dict[str, int] = Field(default_factory=dict)
    avg_duration_ms: float | None = None


class RunCancelResponse(BaseSchema):
    """Response after cancelling a run."""

    run_id: str
    status: str


class RunRetryResponse(BaseSchema):
    """Response after retrying a run."""

    original_run_id: str
    new_run: RunResponse

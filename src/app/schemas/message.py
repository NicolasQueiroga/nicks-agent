"""Message schemas."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from pydantic import Field

from app.schemas.common import BaseSchema

if TYPE_CHECKING:
    from app.schemas.run import RunResponse


class CreateMessageRequest(BaseSchema):
    """Request to create a new message and trigger generation."""

    content: str = Field(..., min_length=1, max_length=100000)
    role: str = Field(default="user", pattern="^(user|system)$")


class MessageResponse(BaseSchema):
    """Message response."""

    id: str
    thread_id: str
    role: str
    content: str
    status: str = "completed"  # 'completed' or 'partial'
    created_at: datetime
    metadata: dict[str, Any] | None = Field(default=None, validation_alias="metadata_")


class CreateMessageResponse(BaseSchema):
    """Response after creating a message (includes run info)."""

    message: MessageResponse
    run: RunResponse

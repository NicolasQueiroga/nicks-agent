"""Pydantic schemas for API requests and responses."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


# Base configuration for all schemas
class BaseSchema(BaseModel):
    """Base schema with common configuration."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
    )


# Health
class HealthResponse(BaseSchema):
    """Health check response."""

    status: str = "ok"
    version: str
    environment: str
    database: str = "connected"
    redis: str = "connected"
    llm_provider: str


# Error
class ErrorResponse(BaseSchema):
    """Error response."""

    error: str
    detail: str | None = None
    request_id: str | None = None


# Thread schemas
class CreateThreadRequest(BaseSchema):
    """Request to create a new thread."""

    title: str | None = Field(default=None, max_length=255)


class ThreadResponse(BaseSchema):
    """Thread response."""

    id: str
    title: str | None
    created_at: datetime
    updated_at: datetime


# Message schemas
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
    created_at: datetime
    metadata: dict[str, Any] | None = Field(default=None, alias="metadata_")


# Run schemas
class RunResponse(BaseSchema):
    """Run response."""

    id: str
    thread_id: str
    status: str
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error: str | None = None
    metadata: dict[str, Any] | None = Field(default=None, alias="metadata_")


class CreateMessageResponse(BaseSchema):
    """Response after creating a message (includes run info)."""

    message: MessageResponse
    run: RunResponse


# SSE Event schemas
class SSEEvent(BaseSchema):
    """Server-Sent Event format."""

    id: str
    event: str
    data: dict[str, Any]

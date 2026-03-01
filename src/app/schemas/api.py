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
class LLMHealthResponse(BaseSchema):
    """LLM provider health status."""

    provider: str = Field(description="Currently active provider (what's actually working)")
    configured: str = Field(description="What's configured in settings")
    status: str = Field(description="ok, fallback, or error")


class HealthResponse(BaseSchema):
    """Health check response."""

    status: str = "ok"
    version: str
    environment: str
    database: str = "connected"
    redis: str = "connected"
    llm: LLMHealthResponse


# Error
class ErrorResponse(BaseSchema):
    """Error response."""

    error: str
    detail: str | None = None
    request_id: str | None = None


# User schemas
class CreateUserRequest(BaseSchema):
    """Request to create a new user."""

    phone_number: str | None = Field(
        default=None,
        pattern=r"^\+[1-9]\d{6,14}$",
        description="E.164 format phone number (e.g., +5511999999999)",
    )
    email: str | None = Field(
        default=None,
        max_length=255,
        description="Email address",
    )
    display_name: str | None = Field(default=None, max_length=100)
    timezone: str = Field(default="UTC", max_length=50)
    preferences: dict[str, Any] | None = None


class UserResponse(BaseSchema):
    """User response (public info)."""

    id: str
    phone_number: str | None = None
    email: str | None = None
    display_name: str | None = None
    timezone: str
    is_active: bool
    is_admin: bool
    created_at: datetime
    updated_at: datetime
    last_seen_at: datetime | None = None


class UserWithKeyResponse(BaseSchema):
    """User response including the API key (only returned on creation)."""

    user: UserResponse
    api_key: str = Field(description="Store this securely - it cannot be retrieved again")


class RegenerateKeyResponse(BaseSchema):
    """Response after regenerating API key."""

    api_key: str = Field(description="Store this securely - it cannot be retrieved again")


# Thread schemas
class CreateThreadRequest(BaseSchema):
    """Request to create a new thread."""

    title: str | None = Field(default=None, max_length=255)


class ThreadResponse(BaseSchema):
    """Thread response."""

    id: str
    user_id: str | None = None
    title: str | None
    is_main: bool = False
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
    status: str = "completed"  # 'completed' or 'partial'
    created_at: datetime
    metadata: dict[str, Any] | None = Field(default=None, alias="metadata_")


# Run schemas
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
    metadata: dict[str, Any] | None = Field(default=None, alias="metadata_")


class CreateMessageResponse(BaseSchema):
    """Response after creating a message (includes run info)."""

    message: MessageResponse
    run: RunResponse


class RunDetailResponse(BaseSchema):
    """Run response with full context (user, messages, events)."""

    # Run fields
    id: str
    thread_id: str
    status: str
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error: str | None = None
    retry_count: int = 0
    max_retries: int = 3
    original_run_id: str | None = None
    metadata: dict[str, Any] | None = Field(default=None, alias="metadata_")

    # Context fields
    user: UserResponse | None = None
    input_message: MessageResponse | None = None
    output_message: MessageResponse | None = None
    events: list["RunEventResponse"] = Field(default_factory=list)


# Run Event schemas
class RunEventResponse(BaseSchema):
    """Run event response for timeline visualization."""

    id: int
    seq: int
    type: str = Field(description="Event type (e.g., run.created, assistant.token)")
    data: dict[str, Any] | None = None
    created_at: datetime


# SSE Event schemas
class SSEEvent(BaseSchema):
    """Server-Sent Event format."""

    id: str
    event: str
    data: dict[str, Any]

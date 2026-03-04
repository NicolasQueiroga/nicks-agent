"""Common schema base and shared types."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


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


# SSE Event
class SSEEvent(BaseSchema):
    """Server-Sent Event format."""

    id: str
    event: str
    data: dict[str, Any]

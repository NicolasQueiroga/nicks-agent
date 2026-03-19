"""Tool schemas — request/response models for tool CRUD."""

from datetime import datetime
from typing import Any

from pydantic import Field

from app.schemas.common import BaseSchema


class ToolResponse(BaseSchema):
    """Tool detail returned by the API."""

    id: str
    name: str
    display_name: str
    description: str
    parameters_schema: dict[str, Any]
    tool_type: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class CreateToolRequest(BaseSchema):
    """Create a new tool."""

    name: str = Field(max_length=100, description="Unique snake_case function name")
    display_name: str = Field(max_length=200, description="Human-friendly name")
    description: str = Field(description="Description shown to the agent")
    parameters_schema: dict[str, Any] = Field(description="JSON Schema for parameters")
    tool_type: str = Field(max_length=50, description="memory | retrieval | archival")
    is_active: bool = True


class UpdateToolRequest(BaseSchema):
    """Update an existing tool (partial — only provided fields are updated)."""

    display_name: str | None = None
    description: str | None = None
    parameters_schema: dict[str, Any] | None = None
    tool_type: str | None = None
    is_active: bool | None = None

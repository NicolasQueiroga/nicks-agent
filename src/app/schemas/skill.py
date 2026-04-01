"""Skill schemas — request/response models for skill CRUD."""

from datetime import datetime

from pydantic import Field

from app.schemas.common import BaseSchema


class SkillResponse(BaseSchema):
    """Skill detail returned by the API."""

    id: str
    name: str
    display_name: str
    description: str
    prompt: str
    category: str | None
    tools_required: list[str]
    is_active: bool
    is_system: bool
    created_at: datetime
    updated_at: datetime


class CreateSkillRequest(BaseSchema):
    """Create a new skill."""

    name: str = Field(max_length=100, description="Unique snake_case identifier")
    display_name: str = Field(max_length=200, description="Human-friendly name")
    description: str = Field(description="One-line summary shown in skill catalog")
    prompt: str = Field(description="Full markdown instructions loaded on demand")
    category: str | None = Field(default=None, max_length=50, description="Grouping category")
    tools_required: list[str] = Field(
        default_factory=list, description="Tool names this skill needs"
    )
    is_active: bool = True


class UpdateSkillRequest(BaseSchema):
    """Update an existing skill (partial — only provided fields are updated)."""

    display_name: str | None = None
    description: str | None = None
    prompt: str | None = None
    category: str | None = None
    tools_required: list[str] | None = None
    is_active: bool | None = None

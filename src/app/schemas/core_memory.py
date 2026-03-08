"""Core memory schemas."""

from datetime import datetime

from pydantic import Field

from app.schemas.common import BaseSchema


class CoreMemoryEntry(BaseSchema):
    """A single core memory key-value pair."""

    key: str
    value: str
    updated_at: datetime


class CoreMemoryListResponse(BaseSchema):
    """List of core memory entries for a user."""

    entries: list[CoreMemoryEntry]
    count: int


class UpsertCoreMemoryRequest(BaseSchema):
    """Request to create or update a core memory entry."""

    key: str = Field(
        min_length=1, max_length=100, description="Memory key (e.g., 'name', 'timezone')"
    )
    value: str = Field(min_length=1, max_length=5000, description="Memory value")


class DeleteCoreMemoryResponse(BaseSchema):
    """Response after deleting a core memory entry."""

    key: str
    deleted: bool

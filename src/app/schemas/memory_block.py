"""Memory block request/response schemas."""

from datetime import datetime

from app.schemas.common import BaseSchema


class MemoryBlockResponse(BaseSchema):
    """A single memory block in a response."""

    id: str
    label: str
    description: str
    value: str
    char_limit: int
    is_read_only: bool
    updated_at: datetime


class MemoryBlockListResponse(BaseSchema):
    """List of memory blocks for a user."""

    blocks: list[MemoryBlockResponse]
    count: int

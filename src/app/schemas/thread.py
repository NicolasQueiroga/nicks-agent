"""Thread schemas."""

from datetime import datetime

from pydantic import Field

from app.schemas.common import BaseSchema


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

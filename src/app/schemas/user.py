"""User schemas."""

from datetime import datetime
from typing import Any

from pydantic import Field

from app.schemas.common import BaseSchema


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

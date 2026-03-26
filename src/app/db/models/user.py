"""User model."""

from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import uuid7

from sqlalchemy import Boolean, DateTime, Index, String, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models.base import Base

if TYPE_CHECKING:
    from app.db.models.core_memory import UserCoreMemory
    from app.db.models.memory_block import MemoryBlock
    from app.db.models.thread import Thread


class User(Base):
    """
    User account.

    Users can authenticate via phone number (WhatsApp/Telegram) or email,
    and have a unique API key for programmatic access.
    """

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid7()),
    )
    # Identity - at least one should be set
    phone_number: Mapped[str | None] = mapped_column(
        String(20), nullable=True
    )  # E.164 format: +5511999999999
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Profile
    display_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    timezone: Mapped[str] = mapped_column(String(50), server_default="UTC", nullable=False)
    preferences: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}", nullable=False)

    # Security
    api_key_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Status
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true", nullable=False)
    is_admin: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    threads: Mapped[list["Thread"]] = relationship(
        "Thread",
        back_populates="user",
        cascade="all, delete-orphan",
        order_by="Thread.created_at",
    )
    core_memory: Mapped[list["UserCoreMemory"]] = relationship(
        "UserCoreMemory",
        back_populates="user",
        cascade="all, delete-orphan",
        order_by="UserCoreMemory.key",
    )
    memory_blocks: Mapped[list["MemoryBlock"]] = relationship(
        "MemoryBlock",
        back_populates="user",
        cascade="all, delete-orphan",
        order_by="MemoryBlock.label",
    )

    __table_args__ = (
        Index(
            "ix_users_phone_number",
            "phone_number",
            unique=True,
            postgresql_where=text("phone_number IS NOT NULL"),
        ),
        Index(
            "ix_users_email",
            "email",
            unique=True,
            postgresql_where=text("email IS NOT NULL"),
        ),
        Index(
            "ix_users_api_key_hash",
            "api_key_hash",
            unique=True,
            postgresql_where=text("api_key_hash IS NOT NULL"),
        ),
        Index("ix_users_created_at", "created_at"),
        Index("ix_users_is_active", "is_active"),
    )

"""Thread model."""

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import uuid7

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models.base import Base

if TYPE_CHECKING:
    from app.db.models.message import Message
    from app.db.models.run import Run
    from app.db.models.user import User


class Thread(Base):
    """
    Conversation thread.

    A thread represents a single conversation session containing multiple messages.
    Each user has one "main" thread (eternal conversation) and can have additional
    project-specific threads.
    """

    __tablename__ = "threads"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid7()),
    )
    user_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,  # Nullable for migration, should be NOT NULL in production
    )
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_main: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)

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

    # Relationships
    user: Mapped["User | None"] = relationship("User", back_populates="threads")
    messages: Mapped[list["Message"]] = relationship(
        "Message",
        back_populates="thread",
        cascade="all, delete-orphan",
        order_by="Message.created_at",
    )
    runs: Mapped[list["Run"]] = relationship(
        "Run",
        back_populates="thread",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_threads_created_at", "created_at"),
        Index("ix_threads_user_id", "user_id"),
        Index(
            "ix_threads_user_main",
            "user_id",
            unique=True,
            postgresql_where=text("is_main = true"),
        ),
    )

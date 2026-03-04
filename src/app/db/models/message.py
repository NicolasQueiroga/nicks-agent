"""Message model."""

from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import uuid7

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models.base import Base

if TYPE_CHECKING:
    from app.db.models.thread import Thread


class Message(Base):
    """
    Chat message within a thread.

    Messages can be from user, assistant, or system roles.
    """

    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid7()),
    )
    thread_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("threads.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )  # 'user', 'assistant', 'system'
    content: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        server_default="completed",
        nullable=False,
    )  # 'completed', 'partial' (cancelled/interrupted)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    metadata_: Mapped[dict[str, Any] | None] = mapped_column(
        "metadata",
        JSONB,
        nullable=True,
    )

    # Relationships
    thread: Mapped["Thread"] = relationship("Thread", back_populates="messages")

    __table_args__ = (
        Index("ix_messages_thread_id", "thread_id"),
        Index("ix_messages_thread_id_created_at", "thread_id", "created_at"),
    )

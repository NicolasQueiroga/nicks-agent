"""User core memory model — always-in-context structured facts."""

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import uuid7

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models.base import Base

if TYPE_CHECKING:
    from app.db.models.user import User


class UserCoreMemory(Base):
    """
    Core memory entry — a key-value fact about a user.

    Core memory is always injected into the LLM context as a system message.
    This gives the agent persistent knowledge about the user without retrieval.

    Examples:
        - name: Nicolas
        - timezone: America/Sao_Paulo
        - preferred_language: Portuguese
        - current_project: nicks-agent
    """

    __tablename__ = "user_core_memory"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid7()),
    )
    user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    key: Mapped[str] = mapped_column(String(100), nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False)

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
    user: Mapped["User"] = relationship("User", back_populates="core_memory")

    __table_args__ = (
        UniqueConstraint("user_id", "key", name="uq_user_core_memory_user_key"),
        Index("ix_user_core_memory_user_id", "user_id"),
    )

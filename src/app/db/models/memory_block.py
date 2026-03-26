"""Memory block model — structured, labeled memory with metadata (Phase 7.2).

Replaces the flat key-value ``user_core_memory`` table with rich blocks that
carry a description (tells the agent *how* to use the block), a per-block
character limit, and a read-only flag.  Default blocks (``human``, ``persona``)
are auto-created for each user on first access.
"""

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import uuid7

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models.base import Base

if TYPE_CHECKING:
    from app.db.models.user import User


class MemoryBlock(Base):
    """A labeled memory block with description, value, and constraints.

    Blocks are always injected into the LLM context as a system message,
    rendered with their description so the agent understands each block's
    purpose.

    Default blocks:
        - ``human``   — facts the agent has learned about the user
        - ``persona`` — the agent's identity and behavior rules (read-only)
    """

    __tablename__ = "memory_blocks"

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
    label: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    value: Mapped[str] = mapped_column(Text, nullable=False, default="")
    char_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=100000)
    is_read_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_template: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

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
    user: Mapped["User"] = relationship("User", back_populates="memory_blocks")

    __table_args__ = (
        UniqueConstraint("user_id", "label", name="uq_memory_blocks_user_label"),
        Index("ix_memory_blocks_user_id", "user_id"),
    )

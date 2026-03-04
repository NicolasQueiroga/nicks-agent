"""Memory item model (placeholder for Phase 6 pgvector)."""

from datetime import datetime
from typing import Any
from uuid import uuid7

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models.base import Base


class MemoryItem(Base):
    """
    Memory item for vector storage.

    Placeholder for future RAG/memory features using pgvector.
    """

    __tablename__ = "memory_items"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid7()),
    )
    thread_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("threads.id", ondelete="SET NULL"),
        nullable=True,
    )
    type: Mapped[str] = mapped_column(String(50), nullable=False)  # 'message', 'document', etc.
    text: Mapped[str] = mapped_column(Text, nullable=False)
    # Vector embedding - 1536 dimensions (OpenAI ada-002 compatible)
    embedding: Mapped[Any | None] = mapped_column(Vector(1536), nullable=True)
    metadata_: Mapped[dict[str, Any] | None] = mapped_column(
        "metadata",
        JSONB,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_memory_items_thread_id", "thread_id"),
        Index("ix_memory_items_type", "type"),
        Index("ix_memory_items_created_at", "created_at"),
    )

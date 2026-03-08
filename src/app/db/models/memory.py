"""Memory item model for vector-based semantic memory (Phase 6)."""

from datetime import datetime
from typing import Any
from uuid import uuid7

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models.base import Base


class MemoryItem(Base):
    """
    Memory item for vector storage and semantic retrieval.

    Stores embedded text content (messages, documents, archival facts) with
    pgvector embeddings for similarity search. Each item tracks its source
    and the embedding model used for safe re-embedding on model changes.

    Types:
    - 'message': Embedded from a conversation message
    - 'archival': Explicit long-term fact stored by the agent
    - 'document': Ingested from external file/text
    """

    __tablename__ = "memory_items"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid7()),
    )
    user_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    thread_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("threads.id", ondelete="SET NULL"),
        nullable=True,
    )
    source_message_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("messages.id", ondelete="SET NULL"),
        nullable=True,
    )
    type: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # 'message', 'archival', 'document'
    text: Mapped[str] = mapped_column(Text, nullable=False)

    # Vector embedding — 768 dimensions (nomic-embed-text via Ollama)
    embedding: Mapped[Any | None] = mapped_column(Vector(768), nullable=True)

    # Tracks which model produced this embedding (for safe re-embedding on model change)
    embedding_model: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # SHA-256 hash of text content — used for dedup and embedding cache
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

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
        Index("ix_memory_items_user_id", "user_id"),
        Index("ix_memory_items_thread_id", "thread_id"),
        Index("ix_memory_items_type", "type"),
        Index("ix_memory_items_created_at", "created_at"),
        Index(
            "ix_memory_items_content_hash",
            "content_hash",
            postgresql_where=sa.text("content_hash IS NOT NULL"),
        ),
        Index(
            "ix_memory_items_source_message_id",
            "source_message_id",
            postgresql_where=sa.text("source_message_id IS NOT NULL"),
        ),
        Index(
            "ix_memory_items_embedding_model",
            "embedding_model",
            postgresql_where=sa.text("embedding_model IS NOT NULL"),
        ),
        # HNSW index for fast approximate nearest neighbor search
        Index(
            "ix_memory_items_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

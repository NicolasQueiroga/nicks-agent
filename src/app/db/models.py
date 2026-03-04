"""SQLAlchemy database models."""

from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import uuid7

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

if TYPE_CHECKING:
    pass


class Base(DeclarativeBase):
    """Base class for all database models."""

    type_annotation_map = {
        dict[str, Any]: JSONB,
    }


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
    api_key_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)  # Argon2 hash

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


class Run(Base):
    """
    Execution run for assistant generation.

    A run tracks the lifecycle of generating an assistant response,
    including status, timing, and any errors.
    """

    __tablename__ = "runs"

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
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="queued",
    )  # 'queued', 'running', 'completed', 'failed', 'cancelled'
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Retry tracking
    retry_count: Mapped[int] = mapped_column(
        nullable=False,
        server_default="0",
    )
    max_retries: Mapped[int] = mapped_column(
        nullable=False,
        server_default="3",
    )
    original_run_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("runs.id", ondelete="SET NULL"),
        nullable=True,
    )  # Points to the original run if this is a retry

    metadata_: Mapped[dict[str, Any] | None] = mapped_column(
        "metadata",
        JSONB,
        nullable=True,
    )

    # Soft delete
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        index=True,
    )

    # Relationships
    thread: Mapped["Thread"] = relationship("Thread", back_populates="runs")
    events: Mapped[list["RunEvent"]] = relationship(
        "RunEvent",
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="RunEvent.seq",
    )

    __table_args__ = (
        Index("ix_runs_thread_id", "thread_id"),
        Index("ix_runs_status", "status"),
        Index("ix_runs_created_at", "created_at"),
    )


class RunEvent(Base):
    """
    Event record for a run.

    Stores important events during run execution for audit and replay.
    """

    __tablename__ = "run_events"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    seq: Mapped[int] = mapped_column(nullable=False)  # Sequence number within run
    type: Mapped[str] = mapped_column(String(50), nullable=False)  # Event type
    data: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Relationships
    run: Mapped["Run"] = relationship("Run", back_populates="events")

    __table_args__ = (
        Index("ix_run_events_run_id", "run_id"),
        Index("ix_run_events_run_id_seq", "run_id", "seq"),
    )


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
        # Vector index - commented out, enable when using vector search
        # Index(
        #     "ix_memory_items_embedding",
        #     "embedding",
        #     postgresql_using="ivfflat",
        #     postgresql_with={"lists": 100},
        #     postgresql_ops={"embedding": "vector_cosine_ops"},
        # ),
    )

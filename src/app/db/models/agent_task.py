"""AgentTask model — background subagent tasks spawned by the main agent (Phase 7.4).

The main agent can delegate work to skill-driven subagents via ``spawn_task``.
Each task runs on a separate Celery queue (``subagents``) with read-only tool
access (``recall_memory_search``, ``read_skill``).  Results are retrieved via
``get_task_result`` (async polling).
"""

from datetime import datetime
from uuid import uuid7

from sqlalchemy import DateTime, ForeignKeyConstraint, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models.base import Base


class AgentTask(Base):
    """A background subagent task spawned from a parent run.

    Attributes:
        parent_run_id: The run that spawned this task.
        user_id: Owner — same user as the parent run.
        skill_name: The skill whose prompt drives the subagent.
        status: queued → running → completed / failed / cancelled.
        prompt: The specific instruction for the subagent.
        result: The subagent's text response (NULL until completed).
        error: Error message if the task failed.
        metadata_: Provider, model, duration_ms, iteration count, etc.
    """

    __tablename__ = "agent_tasks"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid7()),
    )
    parent_run_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        nullable=False,
    )
    user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        nullable=False,
    )
    skill_name: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="queued",
        server_default="queued",
    )
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    result: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
        server_default="{}",
    )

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

    # Relationships
    parent_run: Mapped["Run"] = relationship(  # type: ignore[name-defined]  # noqa: F821
        "Run",
        foreign_keys=[parent_run_id],
        lazy="selectin",
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["parent_run_id"],
            ["runs.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            ondelete="CASCADE",
        ),
        Index("ix_agent_tasks_parent_run_id", "parent_run_id"),
        Index("ix_agent_tasks_user_id", "user_id"),
        Index("ix_agent_tasks_status", "status"),
    )

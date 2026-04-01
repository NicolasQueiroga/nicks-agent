"""Skill model — on-demand instruction sets the agent can load (Phase 7.3).

Skills are NOT always in context.  The agent sees a lightweight catalog
(name + description) in the system prompt and calls ``read_skill(name)``
to load the full markdown prompt when it determines a skill is relevant.

Inspired by OpenClaw's SKILL.md pattern, but stored in Postgres for
API-manageable, user-scoped, production-grade operation.
"""

from datetime import datetime
from uuid import uuid7

from sqlalchemy import Boolean, DateTime, Index, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models.base import Base


class Skill(Base):
    """A named skill the agent can load on demand.

    Attributes:
        name: Unique snake_case identifier (used in ``read_skill(name)``).
        display_name: Human-friendly label for the admin UI.
        description: One-line summary shown in the ``<available_skills>`` catalog.
        prompt: Full markdown instructions loaded when the agent calls read_skill.
        category: Grouping for the UI (memory, search, analysis, etc.).
        tools_required: List of tool names this skill depends on.
        is_active: Whether the skill is available to the agent.
        is_system: System-seeded skills cannot be hard-deleted via the API.
    """

    __tablename__ = "skills"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid7()),
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str | None] = mapped_column(String(50), nullable=True)
    tools_required: Mapped[list[str]] = mapped_column(JSONB, server_default="[]", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true", nullable=False)
    is_system: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)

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

    __table_args__ = (
        UniqueConstraint("name", name="uq_skills_name"),
        Index("ix_skills_is_active", "is_active"),
        Index("ix_skills_category", "category"),
    )

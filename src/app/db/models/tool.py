"""Tool model — registered tools available to the agent."""

from datetime import datetime
from typing import Any
from uuid import uuid7

from sqlalchemy import Boolean, DateTime, Index, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models.base import Base


class Tool(Base):
    """
    Registered tool available to the LLM agent.

    Tools are loaded from the database at run time and passed to the LLM
    in OpenAI function calling format.  The ``tool_type`` field routes
    execution to the correct handler (memory, retrieval, archival, etc.).

    All tools are currently system-level (no user_id FK).  Per-user custom
    tools can be added in a future phase.

    Types:
    - 'memory': Core memory CRUD (save/remove)
    - 'retrieval': Semantic memory search
    - 'archival': Long-term archival memory insert
    """

    __tablename__ = "tools"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid7()),
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)  # snake_case function name
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    parameters_schema: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False
    )  # JSON Schema for tool parameters
    tool_type: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # memory | retrieval | archival
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true", nullable=False)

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
        UniqueConstraint("name", name="uq_tools_name"),
        Index("ix_tools_is_active", "is_active"),
        Index("ix_tools_tool_type", "tool_type"),
    )

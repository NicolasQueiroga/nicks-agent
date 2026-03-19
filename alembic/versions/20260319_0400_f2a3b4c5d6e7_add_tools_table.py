"""Add tools table.

Revision ID: f2a3b4c5d6e7
Revises: e1f2a3b4c5d6
Create Date: 2026-03-19 04:00:00.000000

Changes:
- Create tools table for dynamic tool registry
- Unique constraint on name
- Indexes on is_active and tool_type
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f2a3b4c5d6e7"
down_revision: Union[str, None] = "e1f2a3b4c5d6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "tools",
        sa.Column("id", sa.UUID(as_uuid=False), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("display_name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "parameters_schema",
            sa.dialects.postgresql.JSONB(),
            nullable=False,
        ),
        sa.Column("tool_type", sa.String(50), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default="true",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("name", name="uq_tools_name"),
    )

    op.create_index("ix_tools_is_active", "tools", ["is_active"])
    op.create_index("ix_tools_tool_type", "tools", ["tool_type"])


def downgrade() -> None:
    op.drop_index("ix_tools_tool_type", table_name="tools")
    op.drop_index("ix_tools_is_active", table_name="tools")
    op.drop_table("tools")

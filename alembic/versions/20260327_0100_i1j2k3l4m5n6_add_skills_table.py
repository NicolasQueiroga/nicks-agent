"""Add skills table for on-demand agent instruction loading.

Revision ID: i1j2k3l4m5n6
Revises: c3d4e5f6g7h8
Create Date: 2026-03-27 01:00:00.000000

Changes:
- Create ``skills`` table: name, description, prompt, category, tools_required
- Unique constraint on name, indexes on is_active and category
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "i1j2k3l4m5n6"
down_revision: Union[str, None] = "c3d4e5f6g7h8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "skills",
        sa.Column("id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("display_name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("category", sa.String(50), nullable=True),
        sa.Column(
            "tools_required",
            postgresql.JSONB(),
            server_default="[]",
            nullable=False,
        ),
        sa.Column(
            "is_active", sa.Boolean(), server_default="true", nullable=False
        ),
        sa.Column(
            "is_system", sa.Boolean(), server_default="false", nullable=False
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
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", name="uq_skills_name"),
    )
    op.create_index("ix_skills_is_active", "skills", ["is_active"])
    op.create_index("ix_skills_category", "skills", ["category"])


def downgrade() -> None:
    op.drop_index("ix_skills_category", table_name="skills")
    op.drop_index("ix_skills_is_active", table_name="skills")
    op.drop_table("skills")

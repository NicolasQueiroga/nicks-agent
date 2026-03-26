"""Add memory_blocks table and migrate data from user_core_memory.

Revision ID: a1b2c3d4e5f6
Revises: f2a3b4c5d6e7
Create Date: 2026-03-26 01:00:00.000000

Changes:
- Create memory_blocks table (replaces flat user_core_memory KV store)
- Unique constraint on (user_id, label)
- Index on user_id
- Data migration: aggregate existing core memory rows into 'human' block
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, None] = "f2a3b4c5d6e7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "memory_blocks",
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("user_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("label", sa.String(100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("value", sa.Text(), nullable=False, server_default=""),
        sa.Column("char_limit", sa.Integer(), nullable=False, server_default="100000"),
        sa.Column("is_read_only", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("is_template", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "label", name="uq_memory_blocks_user_label"),
    )
    op.create_index("ix_memory_blocks_user_id", "memory_blocks", ["user_id"])

    # --- Data migration: aggregate user_core_memory rows → 'human' block ---
    # Each user's KV entries are joined into "- key: value\n" lines.
    op.execute(sa.text("""
        INSERT INTO memory_blocks (id, user_id, label, description, value, char_limit, is_read_only, is_template)
        SELECT
            gen_random_uuid(),
            ucm.user_id,
            'human',
            'What I''ve learned about the person I''m working with.',
            string_agg('- ' || ucm.key || ': ' || ucm.value, E'\n' ORDER BY ucm.key),
            100000,
            false,
            false
        FROM user_core_memory ucm
        GROUP BY ucm.user_id
    """))


def downgrade() -> None:
    op.drop_index("ix_memory_blocks_user_id", table_name="memory_blocks")
    op.drop_table("memory_blocks")

"""Add users table and update threads.

Revision ID: 002
Revises: 001
Create Date: 2026-02-27

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create users table
    op.create_table(
        "users",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("phone_number", sa.String(20), nullable=True),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("display_name", sa.String(100), nullable=True),
        sa.Column("timezone", sa.String(50), server_default="UTC", nullable=False),
        sa.Column(
            "preferences",
            sa.dialects.postgresql.JSONB(),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("api_key_hash", sa.String(255), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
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
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )

    # Unique indexes for identity columns (partial - only where not null)
    op.create_index(
        "ix_users_phone_number",
        "users",
        ["phone_number"],
        unique=True,
        postgresql_where=sa.text("phone_number IS NOT NULL"),
    )
    op.create_index(
        "ix_users_email",
        "users",
        ["email"],
        unique=True,
        postgresql_where=sa.text("email IS NOT NULL"),
    )
    op.create_index("ix_users_created_at", "users", ["created_at"])
    op.create_index("ix_users_is_active", "users", ["is_active"])

    # Add user_id to threads (nullable initially for migration)
    op.add_column("threads", sa.Column("user_id", sa.UUID(), nullable=True))
    op.add_column(
        "threads",
        sa.Column("is_main", sa.Boolean(), server_default="false", nullable=False),
    )

    # Create foreign key
    op.create_foreign_key(
        "fk_threads_user_id",
        "threads",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )

    # Index for user's threads
    op.create_index("ix_threads_user_id", "threads", ["user_id"])

    # Unique partial index: only one main thread per user
    op.create_index(
        "ix_threads_user_main",
        "threads",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("is_main = true"),
    )


def downgrade() -> None:
    # Drop indexes and column from threads
    op.drop_index("ix_threads_user_main", table_name="threads")
    op.drop_index("ix_threads_user_id", table_name="threads")
    op.drop_constraint("fk_threads_user_id", "threads", type_="foreignkey")
    op.drop_column("threads", "is_main")
    op.drop_column("threads", "user_id")

    # Drop users table
    op.drop_index("ix_users_is_active", table_name="users")
    op.drop_index("ix_users_created_at", table_name="users")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_index("ix_users_phone_number", table_name="users")
    op.drop_table("users")

"""add unique index on users.api_key_hash

Revision ID: c7a8b9d0e1f2
Revises: b9f1e2d3c4a5
Create Date: 2026-03-04 05:40:00.000000

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c7a8b9d0e1f2"
down_revision: Union[str, None] = "b9f1e2d3c4a5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "ix_users_api_key_hash",
        "users",
        ["api_key_hash"],
        unique=True,
        postgresql_where="api_key_hash IS NOT NULL",
    )


def downgrade() -> None:
    op.drop_index("ix_users_api_key_hash", table_name="users")

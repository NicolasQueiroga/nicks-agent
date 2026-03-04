"""drop thread summary fields (summarization replaced by semantic retrieval)

Revision ID: b9f1e2d3c4a5
Revises: a1b2c3d4e5f6
Create Date: 2026-03-03 23:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b9f1e2d3c4a5"
down_revision: Union[str, None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_column("threads", "summary_updated_at")
    op.drop_column("threads", "summary")


def downgrade() -> None:
    op.add_column("threads", sa.Column("summary", sa.Text(), nullable=True))
    op.add_column(
        "threads",
        sa.Column("summary_updated_at", sa.DateTime(timezone=True), nullable=True),
    )

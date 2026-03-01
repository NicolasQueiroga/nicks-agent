"""backfill message_id for cancelled runs

Revision ID: a1b2c3d4e5f6
Revises: 64a1c2fc07b8
Create Date: 2026-03-01 07:25:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, None] = '64a1c2fc07b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """
    Backfill message_id in run metadata for cancelled runs.
    
    For each cancelled run that has an associated assistant message
    (found via message.metadata->>'run_id' = run.id), add message_id
    to the run's metadata.
    """
    op.execute("""
        UPDATE runs r
        SET metadata = COALESCE(r.metadata, '{}'::jsonb) || jsonb_build_object('message_id', m.id)
        FROM messages m
        WHERE r.status = 'cancelled'
          AND r.metadata IS NOT NULL
          AND NOT (r.metadata ? 'message_id')
          AND m.metadata->>'run_id' = r.id::text
          AND m.role = 'assistant'
    """)


def downgrade() -> None:
    """
    Remove message_id from cancelled runs metadata.
    We only remove it from cancelled runs to avoid affecting completed runs.
    """
    op.execute("""
        UPDATE runs
        SET metadata = metadata - 'message_id'
        WHERE status = 'cancelled'
          AND metadata ? 'message_id'
    """)

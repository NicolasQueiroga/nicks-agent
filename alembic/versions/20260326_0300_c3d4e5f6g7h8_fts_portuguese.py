"""Switch FTS language from English to Portuguese.

Revision ID: c3d4e5f6g7h8
Revises: b2c3d4e5f6a7
Create Date: 2026-03-26 03:00:00.000000

Changes:
- Drop and re-create fts_vector as GENERATED ALWAYS with 'portuguese'
  (ALTER SET GENERATED not supported for stored columns)
- Recreate GIN index
- All existing rows auto-populated by the new generated clause
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c3d4e5f6g7h8"
down_revision: Union[str, None] = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(sa.text("DROP INDEX IF EXISTS ix_memory_items_fts"))
    op.execute(sa.text("ALTER TABLE memory_items DROP COLUMN IF EXISTS fts_vector"))
    op.execute(sa.text("""
        ALTER TABLE memory_items
        ADD COLUMN fts_vector tsvector
        GENERATED ALWAYS AS (to_tsvector('portuguese', text)) STORED
    """))
    op.execute(sa.text("""
        CREATE INDEX ix_memory_items_fts
        ON memory_items USING GIN(fts_vector)
    """))


def downgrade() -> None:
    op.execute(sa.text("DROP INDEX IF EXISTS ix_memory_items_fts"))
    op.execute(sa.text("ALTER TABLE memory_items DROP COLUMN IF EXISTS fts_vector"))
    op.execute(sa.text("""
        ALTER TABLE memory_items
        ADD COLUMN fts_vector tsvector
        GENERATED ALWAYS AS (to_tsvector('english', text)) STORED
    """))
    op.execute(sa.text("""
        CREATE INDEX ix_memory_items_fts
        ON memory_items USING GIN(fts_vector)
    """))

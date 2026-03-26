"""Add FTS column and composite indexes to memory_items.

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-03-26 02:00:00.000000

Changes:
- Add generated tsvector column for full-text search
- Add GIN index on fts_vector
- Add composite index on (user_id) WHERE embedding IS NOT NULL
  (resolves tech debt: missing index for pgvector queries)
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Generated tsvector column — Postgres maintains it automatically on write.
    # Existing rows are populated immediately by the GENERATED ALWAYS clause.
    op.execute(sa.text("""
        ALTER TABLE memory_items
        ADD COLUMN fts_vector tsvector
        GENERATED ALWAYS AS (to_tsvector('english', text)) STORED
    """))

    # GIN index for full-text search (BM25-style ranking via ts_rank)
    op.execute(sa.text("""
        CREATE INDEX ix_memory_items_fts
        ON memory_items USING GIN(fts_vector)
    """))

    # Composite index for pgvector queries filtered by user_id.
    # The retrieval query is: WHERE user_id = :uid AND embedding IS NOT NULL
    # ORDER BY embedding <=> :vec.  This index lets Postgres narrow by user_id
    # before the HNSW scan.
    op.execute(sa.text("""
        CREATE INDEX ix_memory_items_user_embedding
        ON memory_items(user_id)
        WHERE embedding IS NOT NULL
    """))


def downgrade() -> None:
    op.execute(sa.text("DROP INDEX IF EXISTS ix_memory_items_user_embedding"))
    op.execute(sa.text("DROP INDEX IF EXISTS ix_memory_items_fts"))
    op.execute(sa.text("ALTER TABLE memory_items DROP COLUMN IF EXISTS fts_vector"))

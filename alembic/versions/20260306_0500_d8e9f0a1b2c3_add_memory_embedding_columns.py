"""add embedding pipeline columns to memory_items

Revision ID: d8e9f0a1b2c3
Revises: c7a8b9d0e1f2
Create Date: 2026-03-06 05:00:00.000000

Changes:
- Alter embedding dimension from 1536 to 768 (nomic-embed-text)
- Add user_id FK column
- Add source_message_id FK column
- Add embedding_model column
- Add content_hash column
- Add HNSW index on embedding for fast similarity search
- Add supporting indexes
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

# revision identifiers, used by Alembic.
revision: str = "d8e9f0a1b2c3"
down_revision: Union[str, None] = "c7a8b9d0e1f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- Add new columns ---
    op.add_column(
        "memory_items",
        sa.Column(
            "user_id",
            sa.UUID(as_uuid=False),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "memory_items",
        sa.Column(
            "source_message_id",
            sa.UUID(as_uuid=False),
            sa.ForeignKey("messages.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "memory_items",
        sa.Column("embedding_model", sa.String(100), nullable=True),
    )
    op.add_column(
        "memory_items",
        sa.Column("content_hash", sa.String(64), nullable=True),
    )

    # --- Change embedding dimension from 1536 to 768 ---
    # memory_items is currently a placeholder with no real data,
    # so a direct ALTER is safe. For production data, you'd need a
    # multi-step migration (add new column, backfill, swap, drop old).
    op.alter_column(
        "memory_items",
        "embedding",
        type_=Vector(768),
        postgresql_using="embedding::vector(768)",
    )

    # --- Create indexes ---
    op.create_index("ix_memory_items_user_id", "memory_items", ["user_id"])
    op.create_index(
        "ix_memory_items_content_hash",
        "memory_items",
        ["content_hash"],
        postgresql_where=sa.text("content_hash IS NOT NULL"),
    )
    op.create_index(
        "ix_memory_items_source_message_id",
        "memory_items",
        ["source_message_id"],
        postgresql_where=sa.text("source_message_id IS NOT NULL"),
    )
    op.create_index(
        "ix_memory_items_embedding_model",
        "memory_items",
        ["embedding_model"],
        postgresql_where=sa.text("embedding_model IS NOT NULL"),
    )

    # HNSW index for fast approximate nearest neighbor search
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_memory_items_embedding_hnsw
        ON memory_items USING hnsw (embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
    """)


def downgrade() -> None:
    # Drop indexes
    op.execute("DROP INDEX IF EXISTS ix_memory_items_embedding_hnsw")
    op.drop_index("ix_memory_items_embedding_model", table_name="memory_items")
    op.drop_index("ix_memory_items_source_message_id", table_name="memory_items")
    op.drop_index("ix_memory_items_content_hash", table_name="memory_items")
    op.drop_index("ix_memory_items_user_id", table_name="memory_items")

    # Revert embedding dimension
    op.alter_column(
        "memory_items",
        "embedding",
        type_=Vector(1536),
        postgresql_using="embedding::vector(1536)",
    )

    # Drop columns
    op.drop_column("memory_items", "content_hash")
    op.drop_column("memory_items", "embedding_model")
    op.drop_column("memory_items", "source_message_id")
    op.drop_column("memory_items", "user_id")

"""add retry fields to runs

Revision ID: 1db5af393089
Revises: 002
Create Date: 2026-02-27 13:43:50.397203

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '1db5af393089'
down_revision: Union[str, None] = '002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('runs', sa.Column('retry_count', sa.Integer(), server_default='0', nullable=False))
    op.add_column('runs', sa.Column('max_retries', sa.Integer(), server_default='3', nullable=False))
    op.add_column('runs', sa.Column('original_run_id', sa.UUID(as_uuid=False), nullable=True))
    op.create_foreign_key('fk_runs_original_run_id', 'runs', 'runs', ['original_run_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    op.drop_constraint('fk_runs_original_run_id', 'runs', type_='foreignkey')
    op.drop_column('runs', 'original_run_id')
    op.drop_column('runs', 'max_retries')
    op.drop_column('runs', 'retry_count')

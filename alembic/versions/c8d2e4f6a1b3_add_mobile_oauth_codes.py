"""add mobile_oauth_codes table

Revision ID: c8d2e4f6a1b3
Revises: b7f3c1d9e2a4
Create Date: 2026-12-17 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c8d2e4f6a1b3'
down_revision: Union[str, Sequence[str], None] = 'b7f3c1d9e2a4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """One-time codes that hand a Google login over to the mobile app."""
    op.create_table(
        'mobile_oauth_codes',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('code_hash', sa.String(length=64), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('challenge', sa.String(length=43), nullable=False),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=True,
        ),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_mobile_oauth_codes_code_hash'),
        'mobile_oauth_codes',
        ['code_hash'],
        unique=True,
    )
    op.create_index(
        op.f('ix_mobile_oauth_codes_user_id'),
        'mobile_oauth_codes',
        ['user_id'],
        unique=False,
    )


def downgrade() -> None:
    """Drop the mobile_oauth_codes table."""
    op.drop_index(op.f('ix_mobile_oauth_codes_user_id'), table_name='mobile_oauth_codes')
    op.drop_index(op.f('ix_mobile_oauth_codes_code_hash'), table_name='mobile_oauth_codes')
    op.drop_table('mobile_oauth_codes')

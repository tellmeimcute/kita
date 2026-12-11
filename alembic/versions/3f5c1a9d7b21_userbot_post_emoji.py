"""Userbot post emoji

Revision ID: 3f5c1a9d7b21
Revises: eff6209bb8a4
Create Date: 2026-09-14 12:10:44.512331

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3f5c1a9d7b21'
down_revision: Union[str, Sequence[str], None] = 'eff6209bb8a4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'userbot',
        sa.Column('post_emoji', sa.String(length=96), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('userbot', 'post_emoji')

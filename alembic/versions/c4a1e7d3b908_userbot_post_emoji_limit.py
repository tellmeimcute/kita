"""Userbot post emoji limit

Revision ID: c4a1e7d3b908
Revises: 3f5c1a9d7b21
Create Date: 2026-09-14 13:40:11.221904

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c4a1e7d3b908'
down_revision: Union[str, Sequence[str], None] = '3f5c1a9d7b21'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("UPDATE userbot SET post_emoji = NULL WHERE char_length(post_emoji) > 32")
    op.alter_column(
        'userbot',
        'post_emoji',
        type_=sa.String(length=32),
        existing_type=sa.String(length=96),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.alter_column(
        'userbot',
        'post_emoji',
        type_=sa.String(length=96),
        existing_type=sa.String(length=32),
    )

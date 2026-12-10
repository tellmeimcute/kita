# add broadcast and broadcast_recipient
# Revision ID: eff6209bb8a4
# Revises: 882f6195acd9
# Create Date: 2026-12-09 00:00:00.000000
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'eff6209bb8a4'
down_revision: Union[str, Sequence[str], None] = '882f6195acd9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

BROADCAST_STATUS_VALUES = (
    'PENDING', 'RUNNING', 'CANCELLING', 'CANCELLED',
    'COMPLETED', 'COMPLETED_WITH_ERRORS', 'FAILED',
)
RECIPIENT_STATUS_VALUES = (
    'PENDING', 'SENDING', 'SENT', 'BLOCKED', 'DEAD', 'SKIPPED',
)


def upgrade() -> None:
    op.execute(
        "CREATE TYPE broadcast_status AS ENUM ("
        + ", ".join(f"'{value}'" for value in BROADCAST_STATUS_VALUES)
        + ")"
    )
    op.execute(
        "CREATE TYPE broadcast_recipient_status AS ENUM ("
        + ", ".join(f"'{value}'" for value in RECIPIENT_STATUS_VALUES)
        + ")"
    )

    op.create_table(
        'broadcast',
        sa.Column('created_by', sa.BigInteger(), nullable=False),
        sa.Column('idempotency_key', sa.String(length=64), nullable=False),
        sa.Column('source_chat_id', sa.BigInteger(), nullable=False),
        sa.Column('source_message_ids', sa.ARRAY(sa.BigInteger()), nullable=False),
        sa.Column('is_forwarded', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        sa.Column(
            'status',
            postgresql.ENUM(*BROADCAST_STATUS_VALUES, name='broadcast_status', create_type=False),
            server_default='PENDING',
            nullable=False,
        ),
        sa.Column('total_recipients', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('delivered', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('failed', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('blocked', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('worker_id', sa.String(length=128), nullable=True),
        sa.Column('owned_since', sa.DateTime(timezone=True), nullable=True),
        sa.Column('heartbeat_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('snapshot_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_error', sa.Text(), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            server_default=sa.text("timezone('UTC', now())"),
            nullable=False,
        ),
        sa.Column(
            'updated_at',
            sa.DateTime(timezone=True),
            server_default=sa.text("timezone('UTC', now())"),
            nullable=False,
        ),
        sa.Column('bot_id', sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(['created_by'], ['users.user_id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('bot_id', 'idempotency_key', name='uq_broadcast_idempotency'),
    )
    op.create_index(
        'uq_broadcast_single_active',
        'broadcast',
        ['bot_id'],
        unique=True,
        postgresql_where=sa.text("status IN ('PENDING', 'RUNNING', 'CANCELLING')"),
    )
    op.create_index('ix_broadcast_bot_created', 'broadcast', ['bot_id', 'created_at'])
    op.create_index(
        'ix_broadcast_recovery',
        'broadcast',
        ['heartbeat_at', 'created_at'],
        postgresql_where=sa.text("status IN ('PENDING', 'RUNNING', 'CANCELLING')"),
    )
    op.create_index(op.f('ix_broadcast_created_by'), 'broadcast', ['created_by'])

    op.create_table(
        'broadcast_recipient',
        sa.Column('broadcast_id', sa.BigInteger(), nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column(
            'status',
            postgresql.ENUM(
                *RECIPIENT_STATUS_VALUES,
                name='broadcast_recipient_status',
                create_type=False,
            ),
            server_default='PENDING',
            nullable=False,
        ),
        sa.Column('attempts', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column(
            'next_attempt_at',
            sa.DateTime(timezone=True),
            server_default=sa.text("timezone('UTC', now())"),
            nullable=False,
        ),
        sa.Column('claimed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('message_ids', sa.ARRAY(sa.BigInteger()), nullable=True),
        sa.Column('error_code', sa.String(length=64), nullable=True),
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            server_default=sa.text("timezone('UTC', now())"),
            nullable=False,
        ),
        sa.Column(
            'updated_at',
            sa.DateTime(timezone=True),
            server_default=sa.text("timezone('UTC', now())"),
            nullable=False,
        ),
        sa.Column('bot_id', sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(['broadcast_id'], ['broadcast.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.user_id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('broadcast_id', 'user_id', name='uq_broadcast_recipient'),
    )
    op.create_index(
        op.f('ix_broadcast_recipient_broadcast_id'), 'broadcast_recipient', ['broadcast_id']
    )
    op.create_index(
        'ix_broadcast_recipient_claim',
        'broadcast_recipient',
        ['broadcast_id', 'next_attempt_at', 'id'],
        postgresql_where=sa.text("status = 'PENDING'"),
    )
    op.create_index(
        'ix_broadcast_recipient_takeover',
        'broadcast_recipient',
        ['broadcast_id', 'claimed_at'],
        postgresql_where=sa.text("status = 'SENDING'"),
    )


def downgrade() -> None:
    op.drop_index('ix_broadcast_recipient_takeover', table_name='broadcast_recipient')
    op.drop_index('ix_broadcast_recipient_claim', table_name='broadcast_recipient')
    op.drop_index(op.f('ix_broadcast_recipient_broadcast_id'), table_name='broadcast_recipient')
    op.drop_table('broadcast_recipient')
    op.drop_index(op.f('ix_broadcast_created_by'), table_name='broadcast')
    op.drop_index('ix_broadcast_recovery', table_name='broadcast')
    op.drop_index('ix_broadcast_bot_created', table_name='broadcast')
    op.drop_index('uq_broadcast_single_active', table_name='broadcast')
    op.drop_table('broadcast')
    op.execute('DROP TYPE broadcast_recipient_status')
    op.execute('DROP TYPE broadcast_status')

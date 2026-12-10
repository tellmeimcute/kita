from datetime import datetime

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.enums import BroadcastRecipientStatus, BroadcastStatus

from .abstract_model import AbstractModel
from .tenant import UserbotMixin
from .timestamp import NOW_FUNC, TimestampMixin


class Broadcast(AbstractModel, TimestampMixin, UserbotMixin):
    __tablename__ = "broadcast"
    __table_args__ = (
        # Idempotent start: the same key always resolves to the same broadcast.
        UniqueConstraint("bot_id", "idempotency_key", name="uq_broadcast_idempotency"),
        # One active broadcast per tenant, enforced by the database itself --
        # no Redis lock, no check-then-insert race between instances.
        Index(
            "uq_broadcast_single_active",
            "bot_id",
            unique=True,
            postgresql_where=text("status IN ('PENDING', 'RUNNING', 'CANCELLING')"),
        ),
        Index("ix_broadcast_bot_created", "bot_id", "created_at"),
        Index(
            "ix_broadcast_recovery",
            "heartbeat_at",
            "created_at",
            postgresql_where=text("status IN ('PENDING', 'RUNNING', 'CANCELLING')"),
        ),
    )

    created_by: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.user_id"), nullable=False, index=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)

    source_chat_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_message_ids: Mapped[list[int]] = mapped_column(ARRAY(BigInteger), nullable=False)
    is_forwarded: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )

    status: Mapped[BroadcastStatus] = mapped_column(
        Enum(
            BroadcastStatus,
            name="broadcast_status",
            create_constraint=True,
            validate_strings=True,
        ),
        default=BroadcastStatus.PENDING,
        server_default=BroadcastStatus.PENDING.value,
        nullable=False,
    )

    # Counters are a snapshot written at finalize time from the recipient
    # ledger; live progress is always aggregated from the recipients.
    total_recipients: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), nullable=False
    )
    delivered: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), nullable=False
    )
    failed: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), nullable=False
    )
    blocked: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), nullable=False
    )

    worker_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    owned_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    snapshot_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    recipients: Mapped[list["BroadcastRecipient"]] = relationship(
        back_populates="broadcast", cascade="all, delete-orphan", passive_deletes=True
    )


class BroadcastRecipient(AbstractModel, TimestampMixin, UserbotMixin):
    __tablename__ = "broadcast_recipient"
    __table_args__ = (
        UniqueConstraint("broadcast_id", "user_id", name="uq_broadcast_recipient"),
        Index(
            "ix_broadcast_recipient_claim",
            "broadcast_id",
            "next_attempt_at",
            "id",
            postgresql_where=text("status = 'PENDING'"),
        ),
        Index(
            "ix_broadcast_recipient_takeover",
            "broadcast_id",
            "claimed_at",
            postgresql_where=text("status = 'SENDING'"),
        ),
    )

    broadcast_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("broadcast.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.user_id"), nullable=False)

    status: Mapped[BroadcastRecipientStatus] = mapped_column(
        Enum(
            BroadcastRecipientStatus,
            name="broadcast_recipient_status",
            create_constraint=True,
            validate_strings=True,
        ),
        default=BroadcastRecipientStatus.PENDING,
        server_default=BroadcastRecipientStatus.PENDING.value,
        nullable=False,
    )

    attempts: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), nullable=False
    )
    # When a PENDING row becomes claimable; rescheduled rows carry a future
    # timestamp instead of a separate retry state.
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=NOW_FUNC,
        server_default=NOW_FUNC,
        nullable=False,
    )
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    message_ids: Mapped[list[int] | None] = mapped_column(ARRAY(BigInteger), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)

    broadcast: Mapped["Broadcast"] = relationship(back_populates="recipients")

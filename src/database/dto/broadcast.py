from dataclasses import dataclass, field
from datetime import datetime

from database.enums import BroadcastRecipientStatus, BroadcastStatus, FinalizeOutcome

from .base import BaseDTO


@dataclass(frozen=True, slots=True)
class FinalizeResult:
    outcome: FinalizeOutcome
    broadcast: "BroadcastDTO | None" = None

    @property
    def finalized(self) -> bool:
        return self.outcome == FinalizeOutcome.FINALIZED

    @property
    def lost(self) -> bool:
        return self.outcome == FinalizeOutcome.LOST


class BroadcastDTO(BaseDTO):
    id: int
    bot_id: int
    created_by: int
    idempotency_key: str

    source_chat_id: int
    source_message_ids: list[int]
    is_forwarded: bool

    status: BroadcastStatus

    total_recipients: int
    delivered: int
    failed: int
    blocked: int

    worker_id: str | None
    owned_since: datetime | None
    heartbeat_at: datetime | None
    snapshot_at: datetime | None
    last_error: str | None

    started_at: datetime | None
    finished_at: datetime | None

    created_at: datetime
    updated_at: datetime

    @property
    def is_active(self) -> bool:
        return self.status.is_active

    @property
    def is_terminal(self) -> bool:
        return self.status.is_terminal


class BroadcastRecipientDTO(BaseDTO):
    id: int
    broadcast_id: int
    bot_id: int
    user_id: int

    status: BroadcastRecipientStatus
    attempts: int
    next_attempt_at: datetime
    claimed_at: datetime | None
    sent_at: datetime | None

    message_ids: list[int] | None
    error_code: str | None

    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class BroadcastProgress:
    broadcast_id: int
    total: int
    delivered: int
    failed: int
    blocked: int
    remaining: int
    next_wakeup_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class SendResult:
    broadcast_id: int
    recipient_id: int
    user_id: int
    attempts: int
    status: BroadcastRecipientStatus
    message_ids: tuple[int, ...] = field(default_factory=tuple)
    error_code: str | None = None
    reschedule_delay_seconds: float | None = None

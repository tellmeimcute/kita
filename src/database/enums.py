from enum import auto

from core.enums import UpperStrEnum


class UserRole(UpperStrEnum):
    USER = auto()
    ADMIN = auto()
    BANNED = auto()


class SuggestionStatus(UpperStrEnum):
    PENDING = auto()
    ACCEPTED = auto()
    DECLINED = auto()


class BroadcastStatus(UpperStrEnum):
    PENDING = auto()
    RUNNING = auto()
    CANCELLING = auto()
    CANCELLED = auto()
    COMPLETED = auto()
    COMPLETED_WITH_ERRORS = auto()
    FAILED = auto()

    @property
    def is_terminal(self) -> bool:
        return self in {self.CANCELLED, self.COMPLETED, self.COMPLETED_WITH_ERRORS, self.FAILED}

    @property
    def is_active(self) -> bool:
        return self in {self.PENDING, self.RUNNING, self.CANCELLING}


class BroadcastRecipientStatus(UpperStrEnum):
    PENDING = auto()
    SENDING = auto()
    SENT = auto()
    BLOCKED = auto()
    DEAD = auto()
    SKIPPED = auto()

    @property
    def is_terminal(self) -> bool:
        return self in {self.SENT, self.BLOCKED, self.DEAD, self.SKIPPED}


class FinalizeOutcome(UpperStrEnum):
    FINALIZED = auto()
    NOT_READY = auto()
    LOST = auto()

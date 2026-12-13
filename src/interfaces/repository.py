from collections.abc import Sequence
from datetime import timedelta
from typing import Any, Protocol

from core.schemas.objects import UserStats
from database.dto import (
    BroadcastDTO,
    BroadcastProgress,
    BroadcastRecipientDTO,
    Created,
    DeclinedSuggestion,
    FinalizeResult,
    SendResult,
    SuggestionBaseDTO,
    SuggestionFullDTO,
    TopAuthor,
    UserBotDTO,
    UserBotStats,
    UserDTO,
    UserProfileDTO,
)
from database.enums import SuggestionStatus, UserRole


class UserRepositoryProtocol(Protocol):
    async def get_by_id(self, user_id: int) -> UserDTO | None: ...

    async def update(self, user_id: int, **data) -> None: ...

    async def save(self, dto: UserDTO) -> None: ...

    async def get_or_create(self, prep_user_dto: UserDTO) -> Created[UserDTO]: ...

    async def create(self, dto: UserDTO) -> UserDTO: ...

    async def count(self) -> int: ...


class UserProfileRepositoryProtocol(Protocol):
    async def get_by_id(self, user_id: int) -> UserProfileDTO | None: ...

    async def get_many(
        self,
        limit: int = 10,
        offset: int = 0,
        order_desc: bool = False,
        role: UserRole | None = None,
        bot_blocked: bool | None = None,
    ) -> Sequence[UserProfileDTO]: ...

    async def get_or_create(self, user_id: int) -> Created[UserProfileDTO]: ...

    async def create(self, user_id: int) -> UserProfileDTO: ...

    async def update(self, user_id: int, **data) -> None: ...

    async def save(self, dto: UserProfileDTO) -> None: ...

    async def mark_bot_blocked(self, user_ids: Sequence[int]) -> None: ...

    async def get_active(self) -> Sequence[UserProfileDTO]: ...

    async def get_admins(self) -> Sequence[UserProfileDTO]: ...

    async def demote_admins(self) -> Sequence[int]: ...

    async def get_banned(self) -> Sequence[UserProfileDTO]: ...

    async def count(self) -> int: ...

    async def admins_count(self) -> int: ...

    async def banned_count(self) -> int: ...

    async def bot_user_stats(self) -> Any: ...

    async def active_count(self) -> int: ...

    async def get_active_ids(self, after_id: int | None, limit: int) -> Sequence[int]: ...


class SuggestionRepositoryProtocol(Protocol):
    async def get_by_id(self, suggestion_id: int) -> SuggestionFullDTO | None: ...

    async def update(self, suggestion_id: int, **data: Any) -> None: ...

    async def save(self, dto: SuggestionBaseDTO) -> None: ...

    async def apply_verdict(self, suggestion_id: int, verdict: SuggestionStatus) -> int | None:
        """Returns the author id of the moderated suggestion, None → verdict already exists."""
        ...

    async def create(
        self,
        author_id: int,
        anonymous: bool,
        mediainfo: list[Any],
        caption: str | None,
        media_group_id: str | None,
        forwarded_from: str | None,
    ) -> SuggestionFullDTO: ...

    async def get_active_ids(self, limit: int = 10, offset: int = 0) -> Sequence[int]: ...

    async def get_active_by_id(self, suggestion_id: int) -> SuggestionFullDTO | None:
        """Returns the suggestion only while it is pending, None → missing or verdict exists."""
        ...

    async def decline_pending_by_author(self, author_id: int) -> Sequence[int]:
        """Decline every pending suggestion of the author.

        Returns the ids of the declined suggestions.
        """
        ...

    async def decline_all_pending(self) -> Sequence[DeclinedSuggestion]: ...

    async def get_page_by_status(
        self,
        status: SuggestionStatus | None,
        limit: int = 50,
        offset: int = 0,
    ) -> Sequence[SuggestionFullDTO]: ...

    async def user_stats(self, user_id: int) -> UserStats | None: ...

    async def count(self) -> int: ...

    async def count_by_status(self, status: SuggestionStatus) -> int: ...

    async def top_authors(self, limit: int = 10) -> Sequence[TopAuthor]: ...


class MediaRepositoryProtocol(Protocol):
    async def count(self) -> int: ...


class UserBotStatsRepositoryProtocol(Protocol):
    async def get(self) -> UserBotStats: ...


class UserBotRepositoryProtocol(Protocol):
    async def get(self, bot_id: int) -> UserBotDTO | None: ...

    async def get_active(self) -> Sequence[UserBotDTO]: ...

    async def get_by_owner_id(self, owner_id: int) -> Sequence[UserBotDTO]: ...

    async def count_by_owner_id(self, owner_id: int) -> int: ...

    async def create(
        self,
        token: str,
        bot_id: int,
        username: str,
        owner_id: int,
        channel_id: int,
        channel_name: str,
        *,
        max_per_owner: int | None = None,
    ) -> UserBotDTO | None: ...

    async def update(self, bot_id: int, **data: Any) -> None: ...

    async def save(self, dto: UserBotDTO) -> None: ...

    async def deactivate(self, bot_id: int) -> UserBotDTO | None: ...

    async def activate(self, bot_id: int) -> UserBotDTO | None: ...


class BroadcastRepositoryProtocol(Protocol):
    async def create(
        self,
        created_by: int,
        idempotency_key: str,
        source_chat_id: int,
        source_message_ids: Sequence[int],
        is_forwarded: bool,
    ) -> BroadcastDTO | None: ...

    async def get(self, broadcast_id: int) -> BroadcastDTO | None: ...

    async def get_by_idempotency_key(self, idempotency_key: str) -> BroadcastDTO | None: ...

    async def get_active(self) -> BroadcastDTO | None: ...

    async def cas_start(
        self,
        broadcast_id: int,
        worker_id: str,
        takeover_lease: timedelta,
    ) -> BroadcastDTO | None: ...

    async def heartbeat(self, broadcast_id: int, worker_id: str) -> bool: ...

    async def begin_snapshot(self, broadcast_id: int, worker_id: str) -> bool: ...

    async def set_total_recipients(self, broadcast_id: int, total: int) -> None: ...

    async def request_cancel(self, broadcast_id: int) -> BroadcastDTO | None: ...

    async def cancel_before_start(self, broadcast_id: int) -> BroadcastDTO | None: ...

    async def cas_finalize(
        self,
        broadcast_id: int,
        worker_id: str,
        takeover_lease: timedelta,
    ) -> FinalizeResult: ...

    async def abort(self, broadcast_id: int, worker_id: str, error: str) -> FinalizeResult: ...

    async def get_abandoned(
        self,
        *,
        pending_grace: timedelta,
        takeover_lease: timedelta,
        limit: int,
    ) -> Sequence[BroadcastDTO]: ...


class BroadcastRecipientRepositoryProtocol(Protocol):
    async def snapshot(self, broadcast_id: int) -> int: ...

    async def claim_batch(
        self,
        broadcast_id: int,
        *,
        worker_id: str,
        limit: int,
        max_claims: int,
    ) -> list[BroadcastRecipientDTO]: ...

    async def apply_results(self, results: Sequence[SendResult]) -> int: ...

    async def get_progress(self, broadcast_id: int) -> BroadcastProgress | None: ...

from collections.abc import Sequence
from typing import Any, Protocol

from aiogram import Bot
from aiogram.types import Message, WebhookInfo
from aiogram_dialog import DialogManager

from core.schemas.objects import UserStats
from database.dto import (
    BroadcastDTO,
    BroadcastProgress,
    BroadcastRecipientDTO,
    Created,
    FinalizeResult,
    SendResult,
    SuggestionBaseDTO,
    SuggestionFullDTO,
    TopAuthor,
    UserBotDTO,
    UserDTO,
    UserProfileDTO,
)
from database.enums import SuggestionStatus, UserRole


class UserServiceProtocol(Protocol):
    async def get(self, user_id: int) -> UserDTO | None: ...

    async def create(self, prep_user_dto: UserDTO) -> UserDTO: ...

    async def get_or_create(self, prep_user_dto: UserDTO) -> Created[UserDTO]: ...

    async def update(self, user_id: int, **data: Any) -> None: ...

    async def save(self, user_dto: UserDTO) -> None: ...


class UserProfileServiceProtocol(Protocol):
    async def get_or_create(self, user_id: int) -> Created[UserProfileDTO]: ...

    async def create(self, user_id: int) -> UserProfileDTO: ...

    async def get(self, user_id: int) -> UserProfileDTO | None: ...

    async def get_many(
        self,
        limit: int = 10,
        offset: int = 0,
        order_desc: bool = False,
        role: UserRole | None = None,
        bot_blocked: bool | None = None,
    ): ...

    async def update(self, user_id: int, **data: Any) -> None: ...

    async def save(self, profile_dto: UserProfileDTO) -> None: ...

    async def get_active(self) -> Sequence[UserProfileDTO]: ...

    async def get_admins(self) -> Sequence[UserProfileDTO]: ...

    async def demote_admins(self) -> int: ...

    async def active_count(self) -> int: ...


class SuggestionServiceProtocol(Protocol):
    async def get(self, suggestion_id: int) -> SuggestionFullDTO | None: ...

    async def get_active_ids(self, limit: int = 10, offset: int = 0) -> Sequence[int]: ...

    async def get_active_by_id(self, suggestion_id: int) -> SuggestionFullDTO | None:
        """Returns the suggestion only while it is pending, None → missing or verdict exists."""
        ...

    async def create(
        self, author_dto: UserDTO, album: Sequence[Message], anonymous: bool = False
    ) -> SuggestionFullDTO: ...

    async def update(self, suggestion_dto: SuggestionBaseDTO) -> None: ...

    async def update_by_id(self, suggestion_id: int, **data: Any) -> None: ...

    async def apply_verdict(self, suggestion_id: int, verdict: SuggestionStatus) -> bool:
        """Apply the verdict to a pending suggestion. False → verdict already exists."""
        ...

    async def decline_pending_by_author(self, author_id: int) -> Sequence[int]: ...

    async def get_user_stats(self, user_dto: UserDTO) -> UserStats: ...

    async def get_top_authors(self, limit: int = 10) -> Sequence[TopAuthor]: ...


class SuggestionQueueProtocol(Protocol):
    async def seed_queue(self, ids: Sequence[int]) -> list[int]: ...

    async def next_suggestion(self) -> SuggestionFullDTO | None: ...


class SuggestionViewerProtocol(Protocol):
    async def advance(self, user_dto: UserDTO) -> bool: ...

    async def get_current(self) -> SuggestionFullDTO | None: ...

    async def return_to_menu(self, manager: DialogManager, user_dto: UserDTO): ...


class UserBotServiceProtocol(Protocol):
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
    ) -> UserBotDTO | None: ...

    async def update(self, bot_id: int, **data: Any) -> None: ...

    async def save(self, userbot_dto: UserBotDTO) -> None: ...

    async def deactivate(self, bot_id: int) -> UserBotDTO | None: ...

    async def activate(self, bot_id: int) -> UserBotDTO | None: ...


class BroadcastServiceProtocol(Protocol):
    async def create(
        self,
        created_by: int,
        idempotency_key: str,
        source_chat_id: int,
        source_message_ids: Sequence[int],
        is_forwarded: bool,
    ) -> Created[BroadcastDTO]: ...

    async def get(self, broadcast_id: int) -> BroadcastDTO | None: ...

    async def get_by_idempotency_key(self, idempotency_key: str) -> BroadcastDTO | None: ...

    async def get_active(self) -> BroadcastDTO | None: ...

    async def start(self, broadcast_id: int, worker_id: str) -> BroadcastDTO | None: ...

    async def heartbeat(self, broadcast_id: int, worker_id: str) -> bool: ...

    async def begin_snapshot(self, broadcast_id: int, worker_id: str) -> bool: ...

    async def set_total_recipients(self, broadcast_id: int, total: int) -> None: ...

    async def request_cancel(self, broadcast_id: int) -> BroadcastDTO | None: ...

    async def cancel_before_start(self, broadcast_id: int) -> BroadcastDTO | None: ...

    async def finalize(self, broadcast_id: int, worker_id: str) -> FinalizeResult: ...

    async def abort(self, broadcast_id: int, worker_id: str, error: str) -> FinalizeResult: ...

    async def get_abandoned(self) -> Sequence[BroadcastDTO]: ...


class BroadcastRecipientServiceProtocol(Protocol):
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


class WebhookServiceProtocol(Protocol):
    async def set_webhook(
        self,
        bot: Bot,
        *,
        allowed_updates: Sequence[str],
        url: str | None = None,
        force_update: bool = False,
    ) -> WebhookInfo: ...

    async def remove_webhook(self, bot: Bot) -> None: ...

from collections.abc import Sequence
from typing import Protocol

from aiogram import Bot
from aiogram.types import WebhookInfo
from aiogram_dialog import DialogManager

from database.dto import (
    BroadcastDTO,
    Created,
    FinalizeResult,
    SuggestionFullDTO,
    UserDTO,
)


class SuggestionQueueProtocol(Protocol):
    async def seed_queue(self, ids: Sequence[int]) -> list[int]: ...

    async def next_suggestion(self) -> SuggestionFullDTO | None: ...


class SuggestionViewerProtocol(Protocol):
    async def advance(self, user_dto: UserDTO) -> bool: ...

    async def get_current(self) -> SuggestionFullDTO | None: ...

    async def return_to_menu(self, manager: DialogManager, user_dto: UserDTO) -> None: ...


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

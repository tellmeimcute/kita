from collections.abc import Sequence

from aiogram.types import Message, MessageOriginChannel
from loguru import logger

from core.exceptions import BroadcastSourceUnavailable
from core.schemas.broadcast import BroadcastData
from database.dto import BroadcastDTO, Created
from events import BroadcastStarted
from interfaces import (
    BotContextProtocol,
    BroadcastRecipientServiceProtocol,
    BroadcastServiceProtocol,
    EventBusProtocol,
    UnitOfWorkProtocol,
)

from .base import BroadcastUseCaseBase


class StartBroadcastUseCase(BroadcastUseCaseBase):
    __slots__ = ("_events",)

    def __init__(
        self,
        bot_context: BotContextProtocol,
        uow: UnitOfWorkProtocol,
        broadcast_service: BroadcastServiceProtocol,
        broadcast_recipient_service: BroadcastRecipientServiceProtocol,
        events: EventBusProtocol,
    ):
        super().__init__(bot_context, uow, broadcast_service, broadcast_recipient_service)
        self._events = events

    @staticmethod
    def prepare(message: Message, album: Sequence[Message]) -> BroadcastData:
        if not album:
            raise BroadcastSourceUnavailable()

        return BroadcastData(
            is_forwarded=isinstance(message.forward_origin, MessageOriginChannel),
            source_chat_id=message.chat.id,
            source_message_ids=[m.message_id for m in album],
        )

    async def execute(
        self,
        caller_id: int,
        payload: BroadcastData,
        idempotency_key: str,
    ) -> Created[BroadcastDTO]:
        if payload.source_chat_id is None or not payload.source_message_ids:
            raise BroadcastSourceUnavailable()

        async with self._uow.transaction():
            created = await self._broadcasts.create(
                created_by=caller_id,
                idempotency_key=idempotency_key,
                source_chat_id=payload.source_chat_id,
                source_message_ids=payload.source_message_ids,
                is_forwarded=payload.is_forwarded,
            )

            if created.created:
                await self._events.publish(
                    BroadcastStarted(
                        bot_id=self.bot.id,
                        broadcast_id=created.dto.id,
                        created_by=caller_id,
                    )
                )

        if created.created:
            logger.info(
                "Broadcast {} queued by {} for bot {}",
                created.dto.id,
                caller_id,
                self.bot.id,
            )
        return created

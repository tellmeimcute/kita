from loguru import logger

from events import BroadcastStarted
from interfaces import (
    BotContextProtocol,
    BroadcastRecipientServiceProtocol,
    BroadcastServiceProtocol,
    EventBusProtocol,
    UnitOfWorkProtocol,
)

from .base import BroadcastUseCaseBase


class RecoverStaleBroadcastsUseCase(BroadcastUseCaseBase):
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

    async def execute(self) -> list[int]:
        async with self._uow.transaction():
            abandoned = await self._broadcasts.get_abandoned()

        dispatched: list[int] = []
        for broadcast in abandoned:
            await self._events.publish(
                BroadcastStarted(
                    bot_id=broadcast.bot_id,
                    broadcast_id=broadcast.id,
                    created_by=broadcast.created_by,
                )
            )
            dispatched.append(broadcast.id)

        if dispatched:
            logger.warning("Re-dispatched {} abandoned broadcast(s)", len(dispatched))
        return dispatched

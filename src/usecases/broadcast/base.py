from interfaces import (
    BotContextProtocol,
    BroadcastRecipientServiceProtocol,
    BroadcastServiceProtocol,
    UnitOfWorkProtocol,
)
from interfaces.mixins import BotMixin


class BroadcastUseCaseBase(BotMixin):
    __slots__ = ("_uow", "_broadcasts", "_recipients")

    def __init__(
        self,
        bot_context: BotContextProtocol,
        uow: UnitOfWorkProtocol,
        broadcast_service: BroadcastServiceProtocol,
        broadcast_recipient_service: BroadcastRecipientServiceProtocol,
    ):
        super().__init__(bot_context)
        self._uow = uow
        self._broadcasts = broadcast_service
        self._recipients = broadcast_recipient_service

from loguru import logger

from core.exceptions import BroadcastCancelNotAllowed, BroadcastNotFound
from database.dto import BroadcastDTO
from database.enums import BroadcastStatus

from .base import BroadcastUseCaseBase


class CancelBroadcastUseCase(BroadcastUseCaseBase):
    __slots__ = ()

    async def execute(self, broadcast_id: int) -> BroadcastDTO:
        async with self._uow.transaction():
            closed = await self._broadcasts.cancel_before_start(broadcast_id)

            cancelling = None
            existing = None
            if closed is None:
                cancelling = await self._broadcasts.request_cancel(broadcast_id)
            if closed is None and cancelling is None:
                existing = await self._broadcasts.get(broadcast_id)

        if closed is not None:
            logger.info("Broadcast {} cancelled before start", broadcast_id)
            return closed
        if cancelling is not None:
            return cancelling
        if existing is None:
            raise BroadcastNotFound()
        if existing.status == BroadcastStatus.CANCELLING:
            return existing
        raise BroadcastCancelNotAllowed()

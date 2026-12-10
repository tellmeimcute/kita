from collections.abc import Sequence

from loguru import logger

from database.dto import BroadcastProgress, BroadcastRecipientDTO, SendResult
from interfaces import BotContextProtocol, BroadcastRecipientRepositoryProtocol

from .base import BaseService


class BroadcastRecipientService(BaseService):
    __slots__ = ("repo",)

    def __init__(
        self,
        repo: BroadcastRecipientRepositoryProtocol,
        bot_context: BotContextProtocol,
    ):
        super().__init__(bot_context)
        self.repo = repo

    async def snapshot(self, broadcast_id: int) -> int:
        count = await self.repo.snapshot(broadcast_id)
        logger.info("Snapshot {} recipients for broadcast {}", count, broadcast_id)
        return count

    async def claim_batch(
        self,
        broadcast_id: int,
        *,
        worker_id: str,
        limit: int,
        max_claims: int,
    ) -> list[BroadcastRecipientDTO]:
        return await self.repo.claim_batch(
            broadcast_id,
            worker_id=worker_id,
            limit=limit,
            max_claims=max_claims,
        )

    async def apply_results(self, results: Sequence[SendResult]) -> int:
        applied = await self.repo.apply_results(results)
        if applied != len(results):
            logger.warning("Applied {} of {} delivery results", applied, len(results))
        return applied

    async def get_progress(self, broadcast_id: int) -> BroadcastProgress | None:
        return await self.repo.get_progress(broadcast_id)

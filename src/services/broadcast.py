from collections.abc import Sequence
from datetime import timedelta

from loguru import logger
from sqlalchemy.exc import IntegrityError

from core.config import Config
from core.exceptions import BroadcastAlreadyRunning
from database.dto import BroadcastDTO, Created, FinalizeResult
from interfaces import BotContextProtocol, BroadcastRepositoryProtocol

from .base import BaseService

SINGLE_ACTIVE_CONSTRAINT = "uq_broadcast_single_active"


class BroadcastService(BaseService):
    __slots__ = ("repo", "_config")

    def __init__(
        self,
        repo: BroadcastRepositoryProtocol,
        bot_context: BotContextProtocol,
        config: Config,
    ):
        super().__init__(bot_context)
        self.repo = repo
        self._config = config

    async def create(
        self,
        created_by: int,
        idempotency_key: str,
        source_chat_id: int,
        source_message_ids: Sequence[int],
        is_forwarded: bool,
    ) -> Created[BroadcastDTO]:
        try:
            broadcast = await self.repo.create(
                created_by=created_by,
                idempotency_key=idempotency_key,
                source_chat_id=source_chat_id,
                source_message_ids=source_message_ids,
                is_forwarded=is_forwarded,
            )
        except IntegrityError as exc:
            # asyncpg keeps the constraint name only in the server message.
            if SINGLE_ACTIVE_CONSTRAINT not in str(exc.orig):
                raise
            raise BroadcastAlreadyRunning() from None

        if broadcast is None:
            existing = await self.repo.get_by_idempotency_key(idempotency_key)
            if existing is None:
                raise BroadcastAlreadyRunning() from None
            return Created(existing, created=False)

        logger.info(
            "Create broadcast {} for bot {} ({} source messages)",
            broadcast.id,
            self.bot.id,
            len(source_message_ids),
        )
        return Created(broadcast, created=True)

    async def get(self, broadcast_id: int) -> BroadcastDTO | None:
        return await self.repo.get(broadcast_id)

    async def get_by_idempotency_key(self, idempotency_key: str) -> BroadcastDTO | None:
        return await self.repo.get_by_idempotency_key(idempotency_key)

    async def get_active(self) -> BroadcastDTO | None:
        return await self.repo.get_active()

    async def start(self, broadcast_id: int, worker_id: str) -> BroadcastDTO | None:
        started = await self.repo.cas_start(
            broadcast_id,
            worker_id,
            timedelta(seconds=self._config.broadcast.takeover_lease_seconds),
        )
        if started is not None:
            logger.info(
                "Broadcast {} is owned by worker {} (status={})",
                broadcast_id,
                worker_id,
                started.status,
            )
        return started

    async def heartbeat(self, broadcast_id: int, worker_id: str) -> bool:
        return await self.repo.heartbeat(broadcast_id, worker_id)

    async def begin_snapshot(self, broadcast_id: int, worker_id: str) -> bool:
        return await self.repo.begin_snapshot(broadcast_id, worker_id)

    async def set_total_recipients(self, broadcast_id: int, total: int) -> None:
        await self.repo.set_total_recipients(broadcast_id, total)

    async def request_cancel(self, broadcast_id: int) -> BroadcastDTO | None:
        cancelling = await self.repo.request_cancel(broadcast_id)
        if cancelling is not None:
            logger.info("Cancel requested for broadcast {}", broadcast_id)
        return cancelling

    async def cancel_before_start(self, broadcast_id: int) -> BroadcastDTO | None:
        cancelled = await self.repo.cancel_before_start(broadcast_id)
        if cancelled is not None:
            logger.info("Broadcast {} cancelled before it started", broadcast_id)
        return cancelled

    async def finalize(self, broadcast_id: int, worker_id: str) -> FinalizeResult:
        result = await self.repo.cas_finalize(
            broadcast_id,
            worker_id,
            timedelta(seconds=self._config.broadcast.takeover_lease_seconds),
        )
        if result.finalized and result.broadcast is not None:
            logger.info(
                "Broadcast {} finished: status={} total={} delivered={} failed={} blocked={}",
                broadcast_id,
                result.broadcast.status,
                result.broadcast.total_recipients,
                result.broadcast.delivered,
                result.broadcast.failed,
                result.broadcast.blocked,
            )
        return result

    async def abort(self, broadcast_id: int, worker_id: str, error: str) -> FinalizeResult:
        result = await self.repo.abort(broadcast_id, worker_id, error)
        if result.finalized:
            logger.error("Broadcast {} aborted: {}", broadcast_id, error)
        return result

    async def get_abandoned(self) -> Sequence[BroadcastDTO]:
        cfg = self._config.broadcast
        return await self.repo.get_abandoned(
            pending_grace=timedelta(seconds=cfg.pending_grace_seconds),
            takeover_lease=timedelta(seconds=cfg.takeover_lease_seconds),
            limit=cfg.recovery_batch_size,
        )

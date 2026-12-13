import asyncio
import os
import uuid
from collections import Counter
from collections.abc import Sequence
from contextlib import suppress
from datetime import UTC, datetime

from loguru import logger

from core.config import Config
from core.consts import FLOOD_CONTROL_ERROR_CODE
from database.dto import BroadcastDTO, BroadcastRecipientDTO, SendResult
from database.enums import BroadcastRecipientStatus
from events import BroadcastFinished
from interfaces import (
    BotContextProtocol,
    BroadcastRecipientRepositoryProtocol,
    BroadcastServiceProtocol,
    EventBusProtocol,
    UnitOfWorkProtocol,
    UserProfileRepositoryProtocol,
)

from .base import BroadcastUseCaseBase
from .deliver import SYSTEMIC_ERROR_CODES, DeliverBroadcastBatchUseCase


class RunBroadcastUseCase(BroadcastUseCaseBase):
    __slots__ = ("_config", "_deliver", "_events", "_profiles")

    def __init__(
        self,
        bot_context: BotContextProtocol,
        uow: UnitOfWorkProtocol,
        broadcast_service: BroadcastServiceProtocol,
        broadcast_recipient_repo: BroadcastRecipientRepositoryProtocol,
        user_profile_repo: UserProfileRepositoryProtocol,
        config: Config,
        deliver: DeliverBroadcastBatchUseCase,
        events: EventBusProtocol,
    ):
        super().__init__(bot_context, uow, broadcast_service, broadcast_recipient_repo)
        self._config = config
        self._deliver = deliver
        self._events = events
        self._profiles = user_profile_repo

    async def execute(self, broadcast_id: int) -> BroadcastDTO | None:
        worker_id = f"{os.uname().nodename}:{os.getpid()}:{uuid.uuid4().hex[:8]}"

        async with self._uow.transaction():
            broadcast = await self._broadcasts.start(broadcast_id, worker_id)

        if broadcast is None:
            logger.info("Broadcast {} is not available for worker {}", broadcast_id, worker_id)
            return None

        async with self._uow.transaction():
            if await self._broadcasts.begin_snapshot(broadcast.id, worker_id):
                total = await self._recipients.snapshot(broadcast.id)
                await self._broadcasts.set_total_recipients(broadcast.id, total)
                logger.info("Broadcast {} snapshotted {} recipients", broadcast.id, total)

        logger.info("Run broadcast {} on worker {}", broadcast_id, worker_id)
        return await self._drive(broadcast, worker_id)

    async def _drive(self, broadcast: BroadcastDTO, worker_id: str) -> BroadcastDTO | None:
        cfg = self._config.broadcast
        finished: BroadcastDTO | None = None
        stalled = 0

        while True:
            async with self._uow.transaction():
                claims = await self._recipients.claim_batch(
                    broadcast.id,
                    worker_id=worker_id,
                    limit=cfg.batch_size,
                    max_claims=cfg.max_claims,
                )

            if not claims:
                finished, owned = await self._idle_step(broadcast.id, worker_id)
                if not owned:
                    break
                if finished is not None:
                    return finished
                continue

            results = await self._deliver_keeping_lease(broadcast, claims, worker_id)

            async with self._uow.transaction():
                # Lock order: the broadcast row first, then the ledger.
                owned = await self._broadcasts.heartbeat(broadcast.id, worker_id)
                await self._apply_results(results)
            if not owned:
                break

            stop_code = self._abort_code(results)
            retry_code = self._retry_code(results)
            stalled = stalled + 1 if retry_code is not None else 0

            if stalled >= cfg.max_transient_rounds:
                stop_code = retry_code
            if stop_code is not None:
                finished = await self._finish_with_error(broadcast.id, worker_id, stop_code)
                break

            if stalled:
                delay = min(cfg.retry_backoff_seconds * stalled, cfg.max_transient_pause_seconds)
                await asyncio.sleep(delay)

        if finished is None:
            logger.warning("Broadcast {} is no longer owned by {}", broadcast.id, worker_id)
        return finished

    async def _apply_results(self, results: Sequence[SendResult]) -> None:
        applied = await self._recipients.apply_results(results)
        if applied != len(results):
            logger.warning("Applied {} of {} delivery results", applied, len(results))

        blocked = [
            item.user_id for item in results if item.status == BroadcastRecipientStatus.BLOCKED
        ]
        if blocked:
            await self._profiles.mark_bot_blocked(blocked)

    async def _idle_step(
        self,
        broadcast_id: int,
        worker_id: str,
    ) -> tuple[BroadcastDTO | None, bool]:
        cfg = self._config.broadcast

        async with self._uow.transaction():
            finalized = await self._broadcasts.finalize(broadcast_id, worker_id)

            if finalized.finalized:
                await self._publish_finished(finalized.broadcast)
                return finalized.broadcast, True

            if finalized.lost:
                return None, False

            if not await self._broadcasts.heartbeat(broadcast_id, worker_id):
                return None, False

            progress = await self._recipients.get_progress(broadcast_id)

        if progress is None:
            return None, False

        if progress.next_wakeup_at is None:
            await asyncio.sleep(cfg.max_idle_seconds)
            return None, True

        delay = (progress.next_wakeup_at - datetime.now(UTC)).total_seconds()
        await asyncio.sleep(min(max(delay, cfg.poll_interval_seconds), cfg.max_idle_seconds))
        return None, True

    async def _deliver_keeping_lease(
        self,
        broadcast: BroadcastDTO,
        claims: list[BroadcastRecipientDTO],
        worker_id: str,
    ) -> list[SendResult]:
        keeper = asyncio.create_task(self._keep_lease(broadcast.id, worker_id))
        try:
            return await self._deliver.execute(broadcast, claims)
        finally:
            keeper.cancel()
            with suppress(asyncio.CancelledError):
                await keeper

    async def _keep_lease(self, broadcast_id: int, worker_id: str) -> None:
        interval = self._config.broadcast.heartbeat_interval_seconds
        while True:
            await asyncio.sleep(interval)
            async with self._uow.transaction():
                if not await self._broadcasts.heartbeat(broadcast_id, worker_id):
                    return

    async def _finish_with_error(
        self,
        broadcast_id: int,
        worker_id: str,
        error: str,
    ) -> BroadcastDTO | None:
        async with self._uow.transaction():
            aborted = await self._broadcasts.abort(broadcast_id, worker_id, error)

            if not aborted.finalized:
                return None

            await self._publish_finished(aborted.broadcast)
            return aborted.broadcast

    async def _publish_finished(self, broadcast: BroadcastDTO | None) -> None:
        if broadcast is None:
            return

        await self._events.publish(
            BroadcastFinished(
                bot_id=self.bot.id,
                broadcast_id=broadcast.id,
                created_by=broadcast.created_by,
                status=broadcast.status,
                total=broadcast.total_recipients,
                delivered=broadcast.delivered,
                failure=broadcast.failed + broadcast.blocked,
                error=broadcast.last_error,
            )
        )

    def _abort_code(self, results: Sequence[SendResult]) -> str | None:
        failures = Counter(
            item.error_code for item in results if item.error_code in SYSTEMIC_ERROR_CODES
        )
        if not failures:
            return None

        error_code, count = failures.most_common(1)[0]
        return error_code if count >= self._config.broadcast.abort_min_samples else None

    def _retry_code(self, results: Sequence[SendResult]) -> str | None:
        retries = Counter(
            item.error_code
            for item in results
            if item.status is BroadcastRecipientStatus.PENDING
            and item.error_code is not None
            and item.error_code != FLOOD_CONTROL_ERROR_CODE
        )
        if not retries:
            return None

        error_code, count = retries.most_common(1)[0]
        return error_code if count >= self._config.broadcast.abort_min_samples else None

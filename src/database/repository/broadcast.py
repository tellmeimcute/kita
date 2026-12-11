from collections.abc import Sequence
from datetime import timedelta
from typing import cast

from sqlalchemy import CursorResult, and_, case, exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from database.dto import BroadcastDTO, FinalizeResult
from database.enums import (
    BroadcastRecipientStatus,
    BroadcastStatus,
    FinalizeOutcome,
)
from database.models import Broadcast, BroadcastRecipient, UserBot

from .base import BaseRepository

ACTIVE_STATUSES = (
    BroadcastStatus.PENDING,
    BroadcastStatus.RUNNING,
    BroadcastStatus.CANCELLING,
)
OWNER_STATUSES = (BroadcastStatus.RUNNING, BroadcastStatus.CANCELLING)
UNFINISHED_STATUSES = (
    BroadcastRecipientStatus.PENDING,
    BroadcastRecipientStatus.SENDING,
)


class BroadcastRepository(BaseRepository):
    __slots__ = ()

    async def create(
        self,
        created_by: int,
        idempotency_key: str,
        source_chat_id: int,
        source_message_ids: Sequence[int],
        is_forwarded: bool,
    ) -> BroadcastDTO | None:
        stmt = (
            insert(Broadcast)
            .values(
                bot_id=self.bot.id,
                created_by=created_by,
                idempotency_key=idempotency_key,
                source_chat_id=source_chat_id,
                source_message_ids=list(source_message_ids),
                is_forwarded=is_forwarded,
            )
            .on_conflict_do_nothing(index_elements=["bot_id", "idempotency_key"])
            .returning(Broadcast)
        )

        result = await self._session.execute(stmt)
        orm_model = result.scalar_one_or_none()
        if not orm_model:
            return None
        return BroadcastDTO.model_validate(orm_model)

    async def get(self, broadcast_id: int) -> BroadcastDTO | None:
        stmt = select(Broadcast).where(
            Broadcast.id == broadcast_id,
            Broadcast.bot_id == self.bot.id,
        )
        result = await self._session.execute(stmt)
        orm_model = result.scalar_one_or_none()
        if not orm_model:
            return None
        return BroadcastDTO.model_validate(orm_model)

    async def get_by_idempotency_key(self, idempotency_key: str) -> BroadcastDTO | None:
        stmt = select(Broadcast).where(
            Broadcast.bot_id == self.bot.id,
            Broadcast.idempotency_key == idempotency_key,
        )
        result = await self._session.execute(stmt)
        orm_model = result.scalar_one_or_none()
        if not orm_model:
            return None
        return BroadcastDTO.model_validate(orm_model)

    async def get_active(self) -> BroadcastDTO | None:
        stmt = (
            select(Broadcast)
            .where(
                Broadcast.bot_id == self.bot.id,
                Broadcast.status.in_(ACTIVE_STATUSES),
            )
            .order_by(Broadcast.created_at.desc())
            .limit(1)
        )
        result = await self._session.execute(stmt)
        orm_model = result.scalar_one_or_none()
        if not orm_model:
            return None
        return BroadcastDTO.model_validate(orm_model)

    async def cas_start(
        self,
        broadcast_id: int,
        worker_id: str,
        takeover_lease: timedelta,
    ) -> BroadcastDTO | None:
        stale_before = func.now() - takeover_lease
        takeover = and_(
            Broadcast.status.in_(OWNER_STATUSES),
            or_(
                Broadcast.heartbeat_at.is_(None),
                Broadcast.heartbeat_at < stale_before,
            ),
        )

        stmt = (
            update(Broadcast)
            .where(
                Broadcast.id == broadcast_id,
                Broadcast.bot_id == self.bot.id,
                or_(Broadcast.status == BroadcastStatus.PENDING, takeover),
            )
            .values(
                status=case(
                    (Broadcast.status == BroadcastStatus.PENDING, BroadcastStatus.RUNNING),
                    else_=Broadcast.status,
                ),
                worker_id=worker_id,
                owned_since=func.now(),
                heartbeat_at=func.now(),
                started_at=func.coalesce(Broadcast.started_at, func.now()),
            )
            .returning(Broadcast)
        )

        result = await self._session.execute(stmt)
        orm_model = result.scalar_one_or_none()
        if not orm_model:
            return None
        return BroadcastDTO.model_validate(orm_model)

    async def heartbeat(self, broadcast_id: int, worker_id: str) -> bool:
        stmt = (
            update(Broadcast)
            .where(
                Broadcast.id == broadcast_id,
                Broadcast.bot_id == self.bot.id,
                Broadcast.worker_id == worker_id,
                Broadcast.status.in_(OWNER_STATUSES),
            )
            .values(heartbeat_at=func.now())
        )
        result = await self._session.execute(stmt)
        return bool(cast(CursorResult, result).rowcount)

    async def begin_snapshot(self, broadcast_id: int, worker_id: str) -> bool:
        stmt = (
            update(Broadcast)
            .where(
                Broadcast.id == broadcast_id,
                Broadcast.bot_id == self.bot.id,
                Broadcast.worker_id == worker_id,
                Broadcast.snapshot_at.is_(None),
            )
            .values(snapshot_at=func.now())
        )
        result = await self._session.execute(stmt)
        return bool(cast(CursorResult, result).rowcount)

    async def set_total_recipients(self, broadcast_id: int, total: int) -> None:
        stmt = (
            update(Broadcast)
            .where(
                Broadcast.id == broadcast_id,
                Broadcast.bot_id == self.bot.id,
            )
            .values(total_recipients=total)
        )
        await self._session.execute(stmt)

    async def request_cancel(self, broadcast_id: int) -> BroadcastDTO | None:
        stmt = (
            update(Broadcast)
            .where(
                Broadcast.id == broadcast_id,
                Broadcast.bot_id == self.bot.id,
                Broadcast.status == BroadcastStatus.RUNNING,
            )
            .values(status=BroadcastStatus.CANCELLING)
            .returning(Broadcast)
        )
        result = await self._session.execute(stmt)
        orm_model = result.scalar_one_or_none()
        if not orm_model:
            return None
        return BroadcastDTO.model_validate(orm_model)

    async def cancel_before_start(self, broadcast_id: int) -> BroadcastDTO | None:
        stmt = (
            select(Broadcast)
            .where(
                Broadcast.id == broadcast_id,
                Broadcast.bot_id == self.bot.id,
                Broadcast.status == BroadcastStatus.PENDING,
            )
            .with_for_update()
        )
        broadcast = (await self._session.execute(stmt)).scalar_one_or_none()
        if broadcast is None:
            return None

        await self._skip_unfinished(broadcast, error_code="cancelled")
        return await self._close(broadcast, BroadcastStatus.CANCELLED)

    async def cas_finalize(
        self,
        broadcast_id: int,
        worker_id: str,
        takeover_lease: timedelta,
    ) -> FinalizeResult:
        broadcast = await self._lock_owned(broadcast_id, worker_id)
        if broadcast is None:
            return FinalizeResult(FinalizeOutcome.LOST)

        in_flight = [
            BroadcastRecipient.status == BroadcastRecipientStatus.SENDING,
            or_(
                BroadcastRecipient.claimed_at.is_(None),
                BroadcastRecipient.claimed_at >= func.now() - takeover_lease,
            ),
        ]
        if broadcast.owned_since is not None:
            in_flight.append(BroadcastRecipient.claimed_at >= broadcast.owned_since)

        still_sending = exists(
            select(BroadcastRecipient.id).where(
                BroadcastRecipient.broadcast_id == broadcast_id,
                *in_flight,
            )
        )
        if await self._session.scalar(select(still_sending)):
            return FinalizeResult(FinalizeOutcome.NOT_READY)

        cancelling = broadcast.status == BroadcastStatus.CANCELLING
        pending = exists(
            select(BroadcastRecipient.id).where(
                BroadcastRecipient.broadcast_id == broadcast_id,
                BroadcastRecipient.status == BroadcastRecipientStatus.PENDING,
            )
        )
        if not cancelling and await self._session.scalar(select(pending)):
            return FinalizeResult(FinalizeOutcome.NOT_READY)

        # A delivery older than the takeover lease will never be resolved: no
        # worker may reclaim it, so it must not keep the broadcast open forever.
        await self._skip_unfinished(
            broadcast,
            error_code="cancelled" if cancelling else "delivery_abandoned",
        )

        if cancelling:
            return FinalizeResult(
                FinalizeOutcome.FINALIZED,
                await self._close(broadcast, BroadcastStatus.CANCELLED),
            )

        counters = await self._counters(broadcast_id)
        if counters.delivered == counters.total:
            status = BroadcastStatus.COMPLETED
        elif counters.delivered == 0:
            status = BroadcastStatus.FAILED
        else:
            status = BroadcastStatus.COMPLETED_WITH_ERRORS

        return FinalizeResult(
            FinalizeOutcome.FINALIZED,
            await self._close(broadcast, status, counters),
        )

    async def abort(self, broadcast_id: int, worker_id: str, error: str) -> FinalizeResult:
        broadcast = await self._lock_owned(broadcast_id, worker_id)
        if broadcast is None:
            return FinalizeResult(FinalizeOutcome.LOST)

        await self._skip_unfinished(broadcast, error_code=error)
        broadcast.last_error = error
        return FinalizeResult(
            FinalizeOutcome.FINALIZED,
            await self._close(broadcast, BroadcastStatus.FAILED),
        )

    async def get_abandoned(
        self,
        *,
        pending_grace: timedelta,
        takeover_lease: timedelta,
        limit: int,
    ) -> Sequence[BroadcastDTO]:
        abandoned_pending = and_(
            Broadcast.status == BroadcastStatus.PENDING,
            Broadcast.created_at < func.now() - pending_grace,
        )
        abandoned_owner = and_(
            Broadcast.status.in_(OWNER_STATUSES),
            or_(
                Broadcast.heartbeat_at.is_(None),
                Broadcast.heartbeat_at < func.now() - takeover_lease,
            ),
        )

        stmt = (
            select(Broadcast)
            .join(UserBot, UserBot.bot_id == Broadcast.bot_id)
            .where(
                UserBot.active.is_(True),
                UserBot.banned.is_not(True),
                or_(abandoned_pending, abandoned_owner),
            )
            .order_by(Broadcast.created_at)
            .limit(limit)
        )
        result = await self._session.execute(stmt)
        return BroadcastDTO.from_model_list(result.scalars().all())

    async def _lock_owned(self, broadcast_id: int, worker_id: str) -> Broadcast | None:
        stmt = (
            select(Broadcast)
            .where(
                Broadcast.id == broadcast_id,
                Broadcast.bot_id == self.bot.id,
            )
            .with_for_update()
        )
        broadcast = (await self._session.execute(stmt)).scalar_one_or_none()
        if broadcast is None or broadcast.status.is_terminal:
            return None
        if broadcast.worker_id != worker_id:
            return None
        return broadcast

    async def _skip_unfinished(self, broadcast: Broadcast, *, error_code: str) -> None:
        stmt = (
            update(BroadcastRecipient)
            .where(
                BroadcastRecipient.broadcast_id == broadcast.id,
                BroadcastRecipient.status.in_(UNFINISHED_STATUSES),
            )
            .values(
                status=BroadcastRecipientStatus.SKIPPED,
                error_code=error_code,
            )
        )
        await self._session.execute(stmt)

    async def _counters(self, broadcast_id: int):
        stmt = select(
            func.count(BroadcastRecipient.id).label("total"),
            func.count(BroadcastRecipient.id)
            .filter(BroadcastRecipient.status == BroadcastRecipientStatus.SENT)
            .label("delivered"),
            func.count(BroadcastRecipient.id)
            .filter(BroadcastRecipient.status == BroadcastRecipientStatus.BLOCKED)
            .label("blocked"),
            func.count(BroadcastRecipient.id)
            .filter(
                BroadcastRecipient.status.in_(
                    (BroadcastRecipientStatus.DEAD, BroadcastRecipientStatus.SKIPPED)
                )
            )
            .label("failed"),
        ).where(BroadcastRecipient.broadcast_id == broadcast_id)
        return (await self._session.execute(stmt)).one()

    async def _close(
        self,
        broadcast: Broadcast,
        status: BroadcastStatus,
        counters=None,
    ) -> BroadcastDTO:
        counters = counters or await self._counters(broadcast.id)
        broadcast.status = status
        broadcast.total_recipients = counters.total
        broadcast.delivered = counters.delivered
        broadcast.failed = counters.failed
        broadcast.blocked = counters.blocked
        broadcast.finished_at = func.now()

        await self._session.flush()
        await self._session.refresh(broadcast)
        return BroadcastDTO.model_validate(broadcast)

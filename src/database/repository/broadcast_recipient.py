from collections.abc import Sequence
from datetime import timedelta

from sqlalchemy import (
    BigInteger,
    Integer,
    String,
    and_,
    cast,
    column,
    exists,
    func,
    literal,
    or_,
    select,
    update,
    values,
)
from sqlalchemy.dialects.postgresql import ARRAY, INTERVAL, insert

from core.consts import FLOOD_CONTROL_ERROR_CODE
from database.dto import BroadcastProgress, BroadcastRecipientDTO, SendResult
from database.enums import BroadcastRecipientStatus, BroadcastStatus, UserRole
from database.models import Broadcast, BroadcastRecipient, UserProfile

from .base import BaseRepository

NON_TERMINAL_STATUSES = (
    BroadcastRecipientStatus.PENDING,
    BroadcastRecipientStatus.SENDING,
)
CLAIMABLE_STATUSES = (BroadcastStatus.PENDING, BroadcastStatus.RUNNING)


class BroadcastRecipientRepository(BaseRepository):
    __slots__ = ()

    async def snapshot(self, broadcast_id: int) -> int:
        broadcast_exists = exists(
            select(Broadcast.id).where(
                Broadcast.id == broadcast_id,
                Broadcast.bot_id == self.bot.id,
            )
        )
        source = select(
            UserProfile.bot_id,
            literal(broadcast_id, type_=BigInteger),
            UserProfile.user_id,
        ).where(
            UserProfile.bot_id == self.bot.id,
            UserProfile.role != UserRole.BANNED,
            UserProfile.is_bot_blocked.is_not(True),
            broadcast_exists,
        )

        stmt = (
            insert(BroadcastRecipient)
            .from_select(["bot_id", "broadcast_id", "user_id"], source)
            .on_conflict_do_nothing(constraint="uq_broadcast_recipient")
            .returning(BroadcastRecipient.user_id)
        )

        result = await self._session.execute(stmt)
        return len(result.scalars().all())

    async def claim_batch(
        self,
        broadcast_id: int,
        *,
        worker_id: str,
        limit: int,
        max_claims: int,
    ) -> list[BroadcastRecipientDTO]:
        owner_stmt = (
            select(Broadcast.status, Broadcast.worker_id, Broadcast.owned_since)
            .where(
                Broadcast.id == broadcast_id,
                Broadcast.bot_id == self.bot.id,
            )
            .with_for_update(of=Broadcast)
        )
        owner = (await self._session.execute(owner_stmt)).one_or_none()
        if owner is None or owner.worker_id != worker_id:
            return []
        if owner.status not in CLAIMABLE_STATUSES:
            return []

        claimable = BroadcastRecipient.status == BroadcastRecipientStatus.PENDING
        claimable = and_(claimable, BroadcastRecipient.next_attempt_at <= func.now())
        if owner.owned_since is not None:
            claimable = or_(
                claimable,
                and_(
                    BroadcastRecipient.status == BroadcastRecipientStatus.SENDING,
                    BroadcastRecipient.claimed_at < owner.owned_since,
                ),
            )
        stmt = (
            select(
                BroadcastRecipient.id,
                BroadcastRecipient.user_id,
                BroadcastRecipient.attempts,
                BroadcastRecipient.status,
            )
            .where(
                BroadcastRecipient.broadcast_id == broadcast_id,
                BroadcastRecipient.bot_id == self.bot.id,
                claimable,
            )
            .order_by(BroadcastRecipient.next_attempt_at, BroadcastRecipient.id)
            .limit(limit)
            .with_for_update(skip_locked=True, of=BroadcastRecipient)
        )
        rows = (await self._session.execute(stmt)).all()
        if not rows:
            return []

        profile_stmt = select(
            UserProfile.user_id, UserProfile.role, UserProfile.is_bot_blocked
        ).where(
            UserProfile.bot_id == self.bot.id,
            UserProfile.user_id.in_([row.user_id for row in rows]),
        )
        profile_result = await self._session.execute(profile_stmt)
        profiles = {row.user_id: row for row in profile_result.all()}

        sendable: list[int] = []
        skipped: list[int] = []
        exhausted: list[int] = []
        for row in rows:
            profile = profiles.get(row.user_id)
            if profile is None or profile.role == UserRole.BANNED or profile.is_bot_blocked:
                skipped.append(row.id)
            elif row.attempts >= max_claims:
                exhausted.append(row.id)
            else:
                sendable.append(row.id)

        await self._transfer(
            broadcast_id,
            skipped,
            BroadcastRecipientStatus.SKIPPED,
            "profile_inactive",
        )
        await self._transfer(
            broadcast_id,
            exhausted,
            BroadcastRecipientStatus.DEAD,
            "attempts_exhausted",
        )

        if not sendable:
            return []

        claim_stmt = (
            update(BroadcastRecipient)
            .where(
                BroadcastRecipient.id.in_(sendable),
                BroadcastRecipient.broadcast_id == broadcast_id,
                BroadcastRecipient.bot_id == self.bot.id,
                BroadcastRecipient.status.in_(NON_TERMINAL_STATUSES),
            )
            .values(
                status=BroadcastRecipientStatus.SENDING,
                attempts=BroadcastRecipient.attempts + 1,
                claimed_at=func.now(),
                error_code=None,
            )
            .returning(BroadcastRecipient)
        )
        claimed = (await self._session.execute(claim_stmt)).scalars().all()
        return sorted(
            BroadcastRecipientDTO.from_model_list(claimed),
            key=lambda claim: claim.id,
        )

    async def _transfer(
        self,
        broadcast_id: int,
        recipient_ids: Sequence[int],
        status: BroadcastRecipientStatus,
        error_code: str,
    ) -> None:
        if not recipient_ids:
            return

        stmt = (
            update(BroadcastRecipient)
            .where(
                BroadcastRecipient.id.in_(recipient_ids),
                BroadcastRecipient.broadcast_id == broadcast_id,
                BroadcastRecipient.bot_id == self.bot.id,
                BroadcastRecipient.status.in_(NON_TERMINAL_STATUSES),
            )
            .values(status=status, error_code=error_code)
        )
        await self._session.execute(stmt)

    async def apply_results(self, results: Sequence[SendResult]) -> int:
        sent = [item for item in results if item.status == BroadcastRecipientStatus.SENT]
        failed = [
            item
            for item in results
            if item.status.is_terminal and item.status != BroadcastRecipientStatus.SENT
        ]
        deferred = [item for item in results if item.status == BroadcastRecipientStatus.PENDING]

        applied = await self._apply_sent(sent)
        applied |= await self._apply_failed(failed)
        applied |= await self._apply_deferred(deferred)

        blocked_users = [
            item.user_id
            for item in failed
            if item.status == BroadcastRecipientStatus.BLOCKED and item.recipient_id in applied
        ]
        if blocked_users:
            stmt = (
                update(UserProfile)
                .where(
                    UserProfile.bot_id == self.bot.id,
                    UserProfile.user_id.in_(blocked_users),
                )
                .values(is_bot_blocked=True)
            )
            await self._session.execute(stmt)

        return len(applied)

    async def _apply_sent(self, results: Sequence[SendResult]) -> set[int]:
        if not results:
            return set()

        batch = values(
            column("id", BigInteger),
            column("broadcast_id", BigInteger),
            column("attempts", Integer),
            column("message_ids", ARRAY(BigInteger)),
            name="batch",
        ).data(
            [
                (item.recipient_id, item.broadcast_id, item.attempts, list(item.message_ids))
                for item in results
            ]
        )
        stmt = (
            update(BroadcastRecipient)
            .where(
                BroadcastRecipient.id == batch.c.id,
                BroadcastRecipient.broadcast_id == batch.c.broadcast_id,
                BroadcastRecipient.bot_id == self.bot.id,
                BroadcastRecipient.status == BroadcastRecipientStatus.SENDING,
                BroadcastRecipient.attempts == batch.c.attempts,
            )
            .values(
                status=BroadcastRecipientStatus.SENT,
                error_code=None,
                sent_at=func.now(),
                message_ids=batch.c.message_ids,
            )
            .returning(BroadcastRecipient.id)
        )
        return set((await self._session.execute(stmt)).scalars().all())

    async def _apply_failed(self, results: Sequence[SendResult]) -> set[int]:
        if not results:
            return set()

        batch = values(
            column("id", BigInteger),
            column("broadcast_id", BigInteger),
            column("attempts", Integer),
            column("status", String(32)),
            column("error_code", String(64)),
            name="batch",
        ).data(
            [
                (
                    item.recipient_id,
                    item.broadcast_id,
                    item.attempts,
                    item.status.value,
                    item.error_code,
                )
                for item in results
            ]
        )
        stmt = (
            update(BroadcastRecipient)
            .where(
                BroadcastRecipient.id == batch.c.id,
                BroadcastRecipient.broadcast_id == batch.c.broadcast_id,
                BroadcastRecipient.bot_id == self.bot.id,
                BroadcastRecipient.status == BroadcastRecipientStatus.SENDING,
                BroadcastRecipient.attempts == batch.c.attempts,
            )
            .values(
                status=cast(batch.c.status, BroadcastRecipient.status.type),
                error_code=batch.c.error_code,
            )
            .returning(BroadcastRecipient.id)
        )
        return set((await self._session.execute(stmt)).scalars().all())

    async def _apply_deferred(self, results: Sequence[SendResult]) -> set[int]:
        if not results:
            return set()

        batch = values(
            column("id", BigInteger),
            column("broadcast_id", BigInteger),
            column("attempts", Integer),
            column("next_attempts", Integer),
            column("error_code", String(64)),
            column("retry_delay", INTERVAL),
            name="batch",
        ).data(
            [
                (
                    item.recipient_id,
                    item.broadcast_id,
                    item.attempts,
                    item.attempts
                    if item.error_code == FLOOD_CONTROL_ERROR_CODE
                    else item.attempts - 1,
                    item.error_code,
                    timedelta(seconds=item.reschedule_delay_seconds or 0),
                )
                for item in results
            ]
        )
        stmt = (
            update(BroadcastRecipient)
            .where(
                BroadcastRecipient.id == batch.c.id,
                BroadcastRecipient.broadcast_id == batch.c.broadcast_id,
                BroadcastRecipient.bot_id == self.bot.id,
                BroadcastRecipient.status == BroadcastRecipientStatus.SENDING,
                BroadcastRecipient.attempts == batch.c.attempts,
            )
            .values(
                status=BroadcastRecipientStatus.PENDING,
                error_code=batch.c.error_code,
                attempts=batch.c.next_attempts,
                next_attempt_at=func.now() + batch.c.retry_delay,
                claimed_at=None,
            )
            .returning(BroadcastRecipient.id)
        )
        return set((await self._session.execute(stmt)).scalars().all())

    async def get_progress(self, broadcast_id: int) -> BroadcastProgress | None:
        exists_stmt = select(Broadcast.id).where(
            Broadcast.id == broadcast_id,
            Broadcast.bot_id == self.bot.id,
        )
        if await self._session.scalar(exists_stmt) is None:
            return None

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
            func.count(BroadcastRecipient.id)
            .filter(BroadcastRecipient.status.in_(NON_TERMINAL_STATUSES))
            .label("remaining"),
            func.min(BroadcastRecipient.next_attempt_at)
            .filter(BroadcastRecipient.status == BroadcastRecipientStatus.PENDING)
            .label("pending_at"),
        ).where(BroadcastRecipient.broadcast_id == broadcast_id)

        row = (await self._session.execute(stmt)).one()

        return BroadcastProgress(
            broadcast_id=broadcast_id,
            total=row.total,
            delivered=row.delivered,
            failed=row.failed,
            blocked=row.blocked,
            remaining=row.remaining,
            next_wakeup_at=row.pending_at,
        )

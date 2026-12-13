import asyncio
from datetime import UTC, datetime, timedelta

from dishka import AsyncContainer
from sqlalchemy.exc import IntegrityError

from database.dto import SendResult
from database.enums import BroadcastRecipientStatus, BroadcastStatus, FinalizeOutcome, UserRole
from database.repository import BroadcastRecipientRepository, BroadcastRepository
from interfaces import BotContextProtocol

from .conftest import RepositoryContext, age_row
from .test_broadcast_repository import create_broadcast
from .test_user_profile_repository import create_profile

LEASE = timedelta(seconds=120)
WORKER = "worker-1"


async def setup_broadcast(ctx: RepositoryContext, *, recipients: int = 0, key: str = "k"):
    user_ids = []
    for offset in range(1, recipients + 1):
        user_ids.append(await create_profile(ctx, offset=100 + offset))  # noqa: PERF401

    broadcast = await create_broadcast(ctx, key=key)

    async with ctx.uow.transaction():
        started = await ctx.broadcast_repo.cas_start(broadcast.id, WORKER, LEASE)
        assert started is not None
        await ctx.broadcast_repo.begin_snapshot(broadcast.id, WORKER)
        total = await ctx.broadcast_recipient_repo.snapshot(broadcast.id)
        await ctx.broadcast_repo.set_total_recipients(broadcast.id, total)

    return broadcast, user_ids


async def claim(ctx: RepositoryContext, broadcast_id: int, limit: int = 20, worker: str = WORKER):
    async with ctx.uow.transaction():
        return await ctx.broadcast_recipient_repo.claim_batch(
            broadcast_id,
            worker_id=worker,
            limit=limit,
            max_claims=3,
        )


async def test_snapshot_copies_only_active_profiles(repository_context: RepositoryContext):
    ctx = repository_context
    active_id = await create_profile(ctx, offset=201)
    await create_profile(ctx, offset=202, role=UserRole.BANNED)
    await create_profile(ctx, offset=203, is_bot_blocked=True)
    broadcast = await create_broadcast(ctx)

    async with ctx.uow.transaction():
        await ctx.broadcast_repo.cas_start(broadcast.id, WORKER, LEASE)
        total = await ctx.broadcast_recipient_repo.snapshot(broadcast.id)
        repeated = await ctx.broadcast_recipient_repo.snapshot(broadcast.id)
        await ctx.broadcast_repo.set_total_recipients(broadcast.id, total)

    assert total == 1
    assert repeated == 0

    claims = await claim(ctx, broadcast.id)
    assert [c.user_id for c in claims] == [active_id]


async def test_claim_marks_sending_and_increments_attempts(
    repository_context: RepositoryContext,
):
    ctx = repository_context
    broadcast, user_ids = await setup_broadcast(ctx, recipients=2)

    claims = await claim(ctx, broadcast.id, limit=1)
    second_claims = await claim(ctx, broadcast.id, limit=1)

    assert len(claims) == 1
    assert claims[0].status is BroadcastRecipientStatus.SENDING
    assert claims[0].attempts == 1
    assert claims[0].claimed_at is not None
    assert len(second_claims) == 1
    assert second_claims[0].user_id != claims[0].user_id

    assert await claim(ctx, broadcast.id) == []
    assert set(user_ids) == {claims[0].user_id, second_claims[0].user_id}


async def test_claim_is_refused_for_a_foreign_worker(repository_context: RepositoryContext):
    ctx = repository_context
    broadcast, _ = await setup_broadcast(ctx, recipients=2)

    assert await claim(ctx, broadcast.id, worker="worker-stranger") == []


async def test_claim_skips_profile_banned_after_snapshot(
    repository_context: RepositoryContext,
):
    ctx = repository_context
    broadcast, user_ids = await setup_broadcast(ctx, recipients=1)

    async with ctx.uow.transaction():
        await ctx.profile_repo.update(user_ids[0], role=UserRole.BANNED)

    claims = await claim(ctx, broadcast.id)

    async with ctx.uow.transaction():
        progress = await ctx.broadcast_recipient_repo.get_progress(broadcast.id)

    assert claims == []
    assert progress is not None
    assert progress.total == 1
    assert progress.failed == 1
    assert progress.remaining == 0


async def test_apply_results_sent(repository_context: RepositoryContext):
    ctx = repository_context
    broadcast, _ = await setup_broadcast(ctx, recipients=1)
    claims = await claim(ctx, broadcast.id)
    claim_row = claims[0]

    async with ctx.uow.transaction():
        updated = await ctx.broadcast_recipient_repo.apply_results(
            [
                SendResult(
                    broadcast_id=broadcast.id,
                    recipient_id=claim_row.id,
                    user_id=claim_row.user_id,
                    attempts=claim_row.attempts,
                    status=BroadcastRecipientStatus.SENT,
                    message_ids=(41, 42),
                )
            ]
        )
        progress = await ctx.broadcast_recipient_repo.get_progress(broadcast.id)

    assert updated == 1
    assert progress is not None
    assert progress.delivered == 1
    assert progress.remaining == 0


async def test_apply_results_is_fenced_by_attempts(repository_context: RepositoryContext):
    ctx = repository_context
    broadcast, _ = await setup_broadcast(ctx, recipients=1)
    claims = await claim(ctx, broadcast.id)
    claim_row = claims[0]

    stale = SendResult(
        broadcast_id=broadcast.id,
        recipient_id=claim_row.id,
        user_id=claim_row.user_id,
        attempts=claim_row.attempts + 99,
        status=BroadcastRecipientStatus.SENT,
        message_ids=(1,),
    )
    fresh = SendResult(
        broadcast_id=broadcast.id,
        recipient_id=claim_row.id,
        user_id=claim_row.user_id,
        attempts=claim_row.attempts,
        status=BroadcastRecipientStatus.SENT,
        message_ids=(1,),
    )

    async with ctx.uow.transaction():
        stale_updated = await ctx.broadcast_recipient_repo.apply_results([stale])
    async with ctx.uow.transaction():
        fresh_updated = await ctx.broadcast_recipient_repo.apply_results([fresh])

    assert stale_updated == 0
    assert fresh_updated == 1


async def test_previous_owner_is_fenced_out_after_a_takeover(
    repository_context: RepositoryContext,
):
    ctx = repository_context
    broadcast, _ = await setup_broadcast(ctx, recipients=2)

    assert len(await claim(ctx, broadcast.id, limit=1)) == 1

    await age_row(ctx, "broadcast", "heartbeat_at")
    async with ctx.uow.transaction():
        assert await ctx.broadcast_repo.cas_start(broadcast.id, "worker-2", LEASE) is not None

    # The old owner may still be alive and sending, but it is no longer the owner
    # of the ledger: only the new one may claim (and take back the in-flight row).
    assert await claim(ctx, broadcast.id, worker=WORKER) == []
    assert len(await claim(ctx, broadcast.id, worker="worker-2")) == 2


async def test_takeover_reclaims_inflight_rows(repository_context: RepositoryContext):
    ctx = repository_context
    broadcast, _ = await setup_broadcast(ctx, recipients=1)
    claims = await claim(ctx, broadcast.id)
    claim_row = claims[0]

    await age_row(ctx, "broadcast", "heartbeat_at")

    async with ctx.uow.transaction():
        takeover = await ctx.broadcast_repo.cas_start(broadcast.id, "worker-2", LEASE)

    assert takeover is not None

    reclaimed = await claim(ctx, broadcast.id, worker="worker-2")

    assert len(reclaimed) == 1
    assert reclaimed[0].id == claim_row.id
    assert reclaimed[0].attempts == claim_row.attempts + 1


def sent(claim) -> SendResult:
    return SendResult(
        broadcast_id=claim.broadcast_id,
        recipient_id=claim.id,
        user_id=claim.user_id,
        attempts=claim.attempts,
        status=BroadcastRecipientStatus.SENT,
        message_ids=(1,),
    )


async def test_finalize_waits_for_a_delivery_in_flight(
    repository_context: RepositoryContext,
):
    ctx = repository_context
    broadcast, _ = await setup_broadcast(ctx, recipients=2)
    assert len(await claim(ctx, broadcast.id, limit=1)) == 1

    async with ctx.uow.transaction():
        finalized = await ctx.broadcast_repo.cas_finalize(broadcast.id, WORKER, LEASE)

    assert finalized.outcome is FinalizeOutcome.NOT_READY


async def test_finalize_closes_a_delivery_that_went_stale(
    repository_context: RepositoryContext,
):
    ctx = repository_context
    broadcast, _ = await setup_broadcast(ctx, recipients=2)
    delivered = await claim(ctx, broadcast.id, limit=1)
    async with ctx.uow.transaction():
        await ctx.broadcast_recipient_repo.apply_results([sent(delivered[0])])

    stuck = await claim(ctx, broadcast.id, limit=1)
    assert len(stuck) == 1

    await age_row(ctx, "broadcast_recipient", "claimed_at", hours=1)

    async with ctx.uow.transaction():
        finalized = await ctx.broadcast_repo.cas_finalize(broadcast.id, WORKER, LEASE)

    assert finalized.outcome is FinalizeOutcome.FINALIZED
    closed = finalized.broadcast
    assert closed.status is BroadcastStatus.COMPLETED_WITH_ERRORS
    assert closed.delivered == 1
    assert closed.delivered + closed.failed + closed.blocked == closed.total_recipients


async def test_abort_counts_every_unfinished_row(repository_context: RepositoryContext):
    ctx = repository_context
    broadcast, _ = await setup_broadcast(ctx, recipients=2)
    claims = await claim(ctx, broadcast.id)

    async with ctx.uow.transaction():
        await ctx.broadcast_recipient_repo.apply_results([sent(claims[0])])
        aborted = await ctx.broadcast_repo.abort(broadcast.id, WORKER, "unauthorized")

    closed = aborted.broadcast
    assert closed.status is BroadcastStatus.FAILED
    assert closed.delivered == 1
    assert closed.delivered + closed.failed + closed.blocked == closed.total_recipients


async def test_apply_results_blocked_flags_profile(repository_context: RepositoryContext):
    ctx = repository_context
    broadcast, _ = await setup_broadcast(ctx, recipients=1)
    claims = await claim(ctx, broadcast.id)
    claim_row = claims[0]

    async with ctx.uow.transaction():
        updated = await ctx.broadcast_recipient_repo.apply_results(
            [
                SendResult(
                    broadcast_id=broadcast.id,
                    recipient_id=claim_row.id,
                    user_id=claim_row.user_id,
                    attempts=claim_row.attempts,
                    status=BroadcastRecipientStatus.BLOCKED,
                    error_code="user_blocked_bot",
                )
            ]
        )

    async with ctx.uow.transaction():
        profile = await ctx.profile_repo.get_by_id(claim_row.user_id)

    assert updated == 1
    assert profile is not None
    assert profile.is_bot_blocked is True


async def test_apply_results_reschedule_defers_claim(
    repository_context: RepositoryContext,
):
    ctx = repository_context
    broadcast, _ = await setup_broadcast(ctx, recipients=1)
    claims = await claim(ctx, broadcast.id)
    claim_row = claims[0]

    async with ctx.uow.transaction():
        updated = await ctx.broadcast_recipient_repo.apply_results(
            [
                SendResult(
                    broadcast_id=broadcast.id,
                    recipient_id=claim_row.id,
                    user_id=claim_row.user_id,
                    attempts=claim_row.attempts,
                    status=BroadcastRecipientStatus.PENDING,
                    error_code="retry_after",
                    reschedule_delay_seconds=600,
                )
            ]
        )

    assert updated == 1
    assert await claim(ctx, broadcast.id) == []

    async with ctx.uow.transaction():
        progress = await ctx.broadcast_recipient_repo.get_progress(broadcast.id)

    assert progress is not None
    assert progress.remaining == 1
    assert progress.next_wakeup_at is not None
    assert progress.next_wakeup_at > datetime.now(UTC) + timedelta(seconds=300)


async def test_apply_results_batches_mixed_statuses(
    repository_context: RepositoryContext,
):
    ctx = repository_context
    broadcast, _ = await setup_broadcast(ctx, recipients=4)
    claims = await claim(ctx, broadcast.id)
    assert len(claims) == 4

    delivered, blocked, dead, deferred = claims

    async with ctx.uow.transaction():
        updated = await ctx.broadcast_recipient_repo.apply_results(
            [
                sent(delivered),
                SendResult(
                    broadcast_id=broadcast.id,
                    recipient_id=blocked.id,
                    user_id=blocked.user_id,
                    attempts=blocked.attempts,
                    status=BroadcastRecipientStatus.BLOCKED,
                    error_code="user_blocked_bot",
                ),
                SendResult(
                    broadcast_id=broadcast.id,
                    recipient_id=dead.id,
                    user_id=dead.user_id,
                    attempts=dead.attempts,
                    status=BroadcastRecipientStatus.DEAD,
                    error_code="bad_request",
                ),
                SendResult(
                    broadcast_id=broadcast.id,
                    recipient_id=deferred.id,
                    user_id=deferred.user_id,
                    attempts=deferred.attempts,
                    status=BroadcastRecipientStatus.PENDING,
                    error_code="retry_after",
                    reschedule_delay_seconds=600,
                ),
            ]
        )
        progress = await ctx.broadcast_recipient_repo.get_progress(broadcast.id)

    async with ctx.uow.transaction():
        profile = await ctx.profile_repo.get_by_id(blocked.user_id)

    assert updated == 4
    assert progress is not None
    assert progress.delivered == 1
    assert progress.blocked == 1
    assert progress.failed == 1
    assert progress.remaining == 1
    assert progress.next_wakeup_at is not None
    assert progress.next_wakeup_at > datetime.now(UTC) + timedelta(seconds=300)
    assert profile is not None
    assert profile.is_bot_blocked is True

    assert await claim(ctx, broadcast.id) == []


async def test_apply_results_fences_a_stale_row_inside_a_batch(
    repository_context: RepositoryContext,
):
    ctx = repository_context
    broadcast, _ = await setup_broadcast(ctx, recipients=2)
    fresh, stale = await claim(ctx, broadcast.id)

    async with ctx.uow.transaction():
        updated = await ctx.broadcast_recipient_repo.apply_results(
            [
                sent(fresh),
                SendResult(
                    broadcast_id=broadcast.id,
                    recipient_id=stale.id,
                    user_id=stale.user_id,
                    attempts=stale.attempts + 99,
                    status=BroadcastRecipientStatus.SENT,
                    message_ids=(1,),
                ),
            ]
        )
        progress = await ctx.broadcast_recipient_repo.get_progress(broadcast.id)

    assert updated == 1
    assert progress is not None
    assert progress.delivered == 1
    assert progress.remaining == 1


async def test_infrastructure_failure_hands_the_attempt_back(
    repository_context: RepositoryContext,
):
    ctx = repository_context
    broadcast, _ = await setup_broadcast(ctx, recipients=1)
    claim_row = (await claim(ctx, broadcast.id))[0]

    async with ctx.uow.transaction():
        assert (
            await ctx.broadcast_recipient_repo.apply_results(
                [
                    SendResult(
                        broadcast_id=broadcast.id,
                        recipient_id=claim_row.id,
                        user_id=claim_row.user_id,
                        attempts=claim_row.attempts,
                        status=BroadcastRecipientStatus.PENDING,
                        error_code="telegramnetworkerror",
                        reschedule_delay_seconds=0,
                    )
                ]
            )
            == 1
        )

    reclaimed = await claim(ctx, broadcast.id)

    assert len(reclaimed) == 1
    assert reclaimed[0].attempts == claim_row.attempts


async def test_flood_control_keeps_the_attempt(repository_context: RepositoryContext):
    ctx = repository_context
    broadcast, _ = await setup_broadcast(ctx, recipients=1)
    claim_row = (await claim(ctx, broadcast.id))[0]

    async with ctx.uow.transaction():
        assert (
            await ctx.broadcast_recipient_repo.apply_results(
                [
                    SendResult(
                        broadcast_id=broadcast.id,
                        recipient_id=claim_row.id,
                        user_id=claim_row.user_id,
                        attempts=claim_row.attempts,
                        status=BroadcastRecipientStatus.PENDING,
                        error_code="retry_after",
                        reschedule_delay_seconds=0,
                    )
                ]
            )
            == 1
        )

    reclaimed = await claim(ctx, broadcast.id)

    assert len(reclaimed) == 1
    assert reclaimed[0].attempts == claim_row.attempts + 1


async def test_claim_cap_marks_exhausted_recipient_dead(
    repository_context: RepositoryContext,
):
    ctx = repository_context
    broadcast, _ = await setup_broadcast(ctx, recipients=1)

    async with ctx.uow.transaction():
        claims = await ctx.broadcast_recipient_repo.claim_batch(
            broadcast.id,
            worker_id=WORKER,
            limit=20,
            max_claims=1,
        )
    claim_row = claims[0]

    await age_row(ctx, "broadcast", "heartbeat_at")
    async with ctx.uow.transaction():
        assert await ctx.broadcast_repo.cas_start(broadcast.id, "worker-2", LEASE) is not None

    async with ctx.uow.transaction():
        reclaimed = await ctx.broadcast_recipient_repo.claim_batch(
            broadcast.id,
            worker_id="worker-2",
            limit=20,
            max_claims=1,
        )
        progress = await ctx.broadcast_recipient_repo.get_progress(broadcast.id)

    assert reclaimed == []
    assert claim_row.attempts == 1
    assert progress is not None
    assert progress.failed == 1
    assert progress.remaining == 0


async def test_parallel_claims_are_disjoint(
    repository_context: RepositoryContext,
    request_container: AsyncContainer,
):
    ctx = repository_context
    broadcast, user_ids = await setup_broadcast(ctx, recipients=6)
    bot_context = await request_container.get(BotContextProtocol)

    async def claim_with(own_session):
        repo = BroadcastRecipientRepository(own_session, bot_context)
        async with own_session.begin():
            claimed = await repo.claim_batch(
                broadcast.id,
                worker_id=WORKER,
                limit=3,
                max_claims=3,
            )
        return {row.user_id for row in claimed}

    first_session = ctx.session_maker()
    second_session = ctx.session_maker()
    try:
        first_claimed, second_claimed = await asyncio.gather(
            claim_with(first_session),
            claim_with(second_session),
        )
    finally:
        await first_session.close()
        await second_session.close()

    assert first_claimed.isdisjoint(second_claimed)
    assert first_claimed | second_claimed == set(user_ids)


async def test_parallel_create_allows_only_one_active_broadcast(
    repository_context: RepositoryContext,
    request_container: AsyncContainer,
):
    ctx = repository_context
    bot_context = await request_container.get(BotContextProtocol)

    async def create_with(own_session, key: str):
        repo = BroadcastRepository(own_session, bot_context)
        async with own_session.begin():
            return await repo.create(
                created_by=ctx.owner_id,
                idempotency_key=key,
                source_chat_id=1,
                source_message_ids=[1],
                is_forwarded=False,
            )

    first_session = ctx.session_maker()
    second_session = ctx.session_maker()
    try:
        results = await asyncio.gather(
            create_with(first_session, "race-1"),
            create_with(second_session, "race-2"),
            return_exceptions=True,
        )
    finally:
        await first_session.close()
        await second_session.close()

    created = [result for result in results if not isinstance(result, IntegrityError)]
    rejected = [result for result in results if isinstance(result, IntegrityError)]

    assert len(created) == 1
    assert len(rejected) == 1

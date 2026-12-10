from core.schemas.broadcast import BroadcastData
from database.dto import SendResult
from database.enums import BroadcastRecipientStatus, BroadcastStatus

from .conftest import BroadcastTestContext, seed_recipient

WORKER = "worker-owner"


def payload() -> BroadcastData:
    return BroadcastData(is_forwarded=False, source_chat_id=4242, source_message_ids=[10])


async def start_with_recipients(ctx: BroadcastTestContext, count: int) -> int:
    for offset in range(count):
        await seed_recipient(ctx, ctx.owner_id + 300 + offset)

    created = await ctx.start.execute(ctx.owner_id, payload(), f"cancel-key-{count}")
    return created.dto.id


async def owned_and_claimed(
    ctx: BroadcastTestContext,
    count: int = 1,
) -> tuple[int, list]:
    broadcast_id = await start_with_recipients(ctx, count)

    async with ctx.uow.transaction():
        assert await ctx.broadcasts.start(broadcast_id, WORKER) is not None
        assert await ctx.broadcasts.begin_snapshot(broadcast_id, WORKER) is True
        await ctx.recipients.snapshot(broadcast_id)
        claims = await ctx.recipients.claim_batch(
            broadcast_id,
            worker_id=WORKER,
            limit=10,
            max_claims=3,
        )

    return broadcast_id, claims


async def test_cancel_does_not_discard_an_inflight_delivery(
    broadcast_context: BroadcastTestContext,
):
    ctx = broadcast_context
    broadcast_id, claims = await owned_and_claimed(ctx)

    assert len(claims) == 1
    claim = claims[0]

    # A slow send (flood wait) keeps the row in flight: the owner is alive and
    # heartbeating, so nothing decides the outcome for it.
    await ctx.cancel.execute(broadcast_id)

    async with ctx.uow.transaction():
        premature = await ctx.broadcasts.finalize(broadcast_id, worker_id=WORKER)

    assert premature.broadcast is None

    async with ctx.uow.transaction():
        updated = await ctx.recipients.apply_results(
            [
                SendResult(
                    broadcast_id=broadcast_id,
                    recipient_id=claim.id,
                    user_id=claim.user_id,
                    attempts=claim.attempts,
                    status=BroadcastRecipientStatus.SENT,
                    message_ids=(41,),
                )
            ]
        )

    assert updated == 1

    async with ctx.uow.transaction():
        finalized = await ctx.broadcasts.finalize(broadcast_id, worker_id=WORKER)

    assert finalized.broadcast is not None
    assert finalized.broadcast.status is BroadcastStatus.CANCELLED
    assert finalized.broadcast.delivered == 1
    assert finalized.broadcast.failed == 0


async def test_cancel_before_start_finalizes_immediately(
    broadcast_context: BroadcastTestContext,
):
    ctx = broadcast_context
    broadcast_id = await start_with_recipients(ctx, 3)

    cancelled = await ctx.cancel.execute(broadcast_id)

    assert cancelled.status is BroadcastStatus.CANCELLED
    assert cancelled.total_recipients == 0
    assert cancelled.finished_at is not None

    async with ctx.uow.transaction():
        assert await ctx.broadcasts.get_active() is None


async def test_cancel_of_running_broadcast_still_needs_the_worker(
    broadcast_context: BroadcastTestContext,
):
    ctx = broadcast_context
    broadcast_id = await start_with_recipients(ctx, 2)

    async with ctx.uow.transaction():
        assert await ctx.broadcasts.start(broadcast_id, WORKER) is not None

    cancelling = await ctx.cancel.execute(broadcast_id)

    assert cancelling.status is BroadcastStatus.CANCELLING

    async with ctx.uow.transaction():
        finalized = await ctx.broadcasts.finalize(broadcast_id, worker_id=WORKER)

    assert finalized.broadcast is not None
    assert finalized.broadcast.status is BroadcastStatus.CANCELLED


async def test_foreign_owner_cannot_finalize_an_inflight_delivery(
    broadcast_context: BroadcastTestContext,
):
    ctx = broadcast_context
    broadcast_id, claims = await owned_and_claimed(ctx)

    assert len(claims) == 1

    async with ctx.uow.transaction():
        stolen = await ctx.broadcasts.finalize(broadcast_id, worker_id="worker-stranger")

    assert stolen.broadcast is None

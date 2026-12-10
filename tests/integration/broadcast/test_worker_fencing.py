import asyncio
from unittest.mock import AsyncMock

from aiogram.types import MessageId
from dishka import AsyncContainer
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from core.schemas.broadcast import BroadcastData
from database.enums import BroadcastStatus

from ..scaffold import BotStack
from .conftest import BroadcastTestContext, seed_recipient, spawn_worker

TIMEOUT = 10.0


def payload() -> BroadcastData:
    return BroadcastData(is_forwarded=False, source_chat_id=4242, source_message_ids=[10])


async def start_with_recipients(ctx: BroadcastTestContext, count: int) -> int:
    for offset in range(count):
        await seed_recipient(ctx, ctx.owner_id + 100 + offset)

    created = await ctx.start.execute(ctx.owner_id, payload(), f"fencing-key-{count}")
    return created.dto.id


async def age_heartbeat(container: AsyncContainer, seconds: float) -> None:
    session = await container.get(AsyncSession)
    await session.execute(
        text(
            "UPDATE broadcast "
            "SET heartbeat_at = timezone('UTC', now()) - make_interval(secs => :s)"
        ),
        {"s": seconds},
    )
    await session.commit()


async def test_worker_that_lost_cas_start_delivers_nothing(
    broadcast_context: BroadcastTestContext,
    dishka_container: AsyncContainer,
    bots: BotStack,
    tg_bot,
):
    ctx = broadcast_context
    broadcast_id = await start_with_recipients(ctx, 2)
    tg_bot.copy_messages = AsyncMock(return_value=[MessageId(message_id=77)])

    async with ctx.uow.transaction():
        assert await ctx.broadcasts.start(broadcast_id, "worker-owner") is not None
        await ctx.broadcasts.heartbeat(broadcast_id, "worker-owner")

    async with spawn_worker(dishka_container, bots) as worker:
        stolen = await asyncio.wait_for(worker.run.execute(broadcast_id), timeout=TIMEOUT)

    assert stolen is None
    tg_bot.copy_messages.assert_not_awaited()

    async with ctx.uow.transaction():
        stored = await ctx.broadcasts.get(broadcast_id)

    assert stored is not None
    assert stored.status is BroadcastStatus.RUNNING


async def test_duplicate_worker_terminates(
    broadcast_context: BroadcastTestContext,
    dishka_container: AsyncContainer,
    bots: BotStack,
    tg_bot,
):
    ctx = broadcast_context
    broadcast_id = await start_with_recipients(ctx, 3)

    sending = asyncio.Event()
    release = asyncio.Event()

    async def copy(chat_id, from_chat_id, message_ids):
        sending.set()
        await release.wait()
        return [MessageId(message_id=77)]

    tg_bot.copy_messages = AsyncMock(side_effect=copy)

    async with (
        spawn_worker(dishka_container, bots) as first,
        spawn_worker(dishka_container, bots) as second,
    ):
        owner = asyncio.create_task(first.run.execute(broadcast_id))
        await asyncio.wait_for(sending.wait(), timeout=TIMEOUT)

        duplicate = asyncio.create_task(second.run.execute(broadcast_id))
        await asyncio.sleep(0.2)

        release.set()

        outcomes = await asyncio.gather(
            asyncio.wait_for(owner, timeout=TIMEOUT),
            asyncio.wait_for(duplicate, timeout=TIMEOUT),
            return_exceptions=True,
        )

    assert not [outcome for outcome in outcomes if isinstance(outcome, BaseException)], outcomes
    assert tg_bot.copy_messages.await_count == 3


async def test_heartbeat_from_foreign_worker_is_rejected(
    broadcast_context: BroadcastTestContext,
):
    ctx = broadcast_context
    broadcast_id = await start_with_recipients(ctx, 1)

    async with ctx.uow.transaction():
        assert await ctx.broadcasts.start(broadcast_id, "worker-owner") is not None

    async with ctx.uow.transaction():
        assert await ctx.broadcasts.heartbeat(broadcast_id, "worker-owner") is True
        assert await ctx.broadcasts.heartbeat(broadcast_id, "worker-stranger") is False


async def test_stale_owner_is_taken_over(
    broadcast_context: BroadcastTestContext,
    request_container: AsyncContainer,
    dishka_container: AsyncContainer,
    bots: BotStack,
    tg_bot,
):
    ctx = broadcast_context
    broadcast_id = await start_with_recipients(ctx, 2)
    tg_bot.copy_messages = AsyncMock(return_value=[MessageId(message_id=77)])

    async with ctx.uow.transaction():
        assert await ctx.broadcasts.start(broadcast_id, "worker-dead") is not None

    await age_heartbeat(request_container, seconds=3600)

    async with spawn_worker(dishka_container, bots) as worker:
        finalized = await asyncio.wait_for(worker.run.execute(broadcast_id), timeout=TIMEOUT)

    assert finalized is not None
    assert finalized.status is BroadcastStatus.COMPLETED
    assert finalized.delivered == 2
    assert tg_bot.copy_messages.await_count == 2


async def test_takeover_does_not_happen_while_owner_is_alive(
    broadcast_context: BroadcastTestContext,
    dishka_container: AsyncContainer,
    bots: BotStack,
):
    ctx = broadcast_context
    broadcast_id = await start_with_recipients(ctx, 1)

    async with ctx.uow.transaction():
        assert await ctx.broadcasts.start(broadcast_id, "worker-owner") is not None
        await ctx.broadcasts.heartbeat(broadcast_id, "worker-owner")

    async with spawn_worker(dishka_container, bots) as worker:
        start = await worker.broadcasts.start(broadcast_id, "worker-intruder")

    assert start is None


async def test_finalize_requires_ownership(
    broadcast_context: BroadcastTestContext,
):
    ctx = broadcast_context
    broadcast_id = await start_with_recipients(ctx, 0)

    async with ctx.uow.transaction():
        assert await ctx.broadcasts.start(broadcast_id, "worker-owner") is not None

    async with ctx.uow.transaction():
        finalized = await ctx.broadcasts.finalize(broadcast_id, worker_id="worker-stranger")

    assert finalized.broadcast is None

    async with ctx.uow.transaction():
        owned = await ctx.broadcasts.finalize(broadcast_id, worker_id="worker-owner")

    assert owned.broadcast is not None

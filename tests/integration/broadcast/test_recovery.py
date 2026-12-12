from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from unittest.mock import MagicMock

from aiogram import Bot
from dishka import AsyncContainer
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from core.schemas.broadcast import BroadcastData
from database.enums import BroadcastStatus
from events import BroadcastStarted
from interfaces import BotContextProtocol, UserBotRepositoryProtocol
from task_queue.sweeper import sweep_stale_broadcasts
from usecases.broadcast import RecoverStaleBroadcastsUseCase

from ..scaffold import BOT_ID, seed_userbot
from .conftest import BroadcastTestContext, seed_recipient

WORKER = "worker-owner"
OTHER_BOT_ID = BOT_ID + 1


def payload() -> BroadcastData:
    return BroadcastData(is_forwarded=False, source_chat_id=4242, source_message_ids=[10])


async def start_with_recipients(ctx: BroadcastTestContext, count: int = 1) -> int:
    for offset in range(count):
        await seed_recipient(ctx, ctx.owner_id + 400 + offset)

    created = await ctx.start.execute(ctx.owner_id, payload(), f"recover-key-{count}")
    return created.dto.id


async def age_created_at(container: AsyncContainer, seconds: float) -> None:
    await _age(container, "broadcast", "created_at", seconds)


async def age_heartbeat(container: AsyncContainer, seconds: float) -> None:
    await _age(container, "broadcast", "heartbeat_at", seconds)


async def _age(container: AsyncContainer, table: str, column: str, seconds: float) -> None:
    session = await container.get(AsyncSession)
    await session.execute(
        text(
            f"UPDATE {table} SET {column} = timezone('UTC', now()) - make_interval(secs => :s)"  # noqa: S608
        ),
        {"s": seconds},
    )
    await session.commit()


async def test_stale_pending_broadcast_is_redispatched(
    broadcast_context: BroadcastTestContext,
    request_container: AsyncContainer,
    event_recorder,
):
    ctx = broadcast_context
    broadcast_id = await start_with_recipients(ctx)
    event_recorder.reset()

    await age_created_at(request_container, seconds=3600)

    recover = await request_container.get(RecoverStaleBroadcastsUseCase)
    redispatched = await recover.execute()

    assert list(redispatched) == [broadcast_id]
    assert [
        event.broadcast_id
        for event in event_recorder.events
        if isinstance(event, BroadcastStarted)
    ] == [broadcast_id]


async def test_stale_running_broadcast_is_redispatched(
    broadcast_context: BroadcastTestContext,
    request_container: AsyncContainer,
):
    ctx = broadcast_context
    broadcast_id = await start_with_recipients(ctx, 2)

    async with ctx.uow.transaction():
        assert await ctx.broadcasts.start(broadcast_id, WORKER) is not None

    await age_heartbeat(request_container, seconds=3600)

    recover = await request_container.get(RecoverStaleBroadcastsUseCase)
    redispatched = await recover.execute()

    assert list(redispatched) == [broadcast_id]

    async with ctx.uow.transaction():
        stored = await ctx.broadcasts.get(broadcast_id)

    assert stored is not None
    assert stored.status is BroadcastStatus.RUNNING


async def test_stale_cancelling_broadcast_is_redispatched(
    broadcast_context: BroadcastTestContext,
    request_container: AsyncContainer,
):
    ctx = broadcast_context
    broadcast_id = await start_with_recipients(ctx, 2)

    async with ctx.uow.transaction():
        assert await ctx.broadcasts.start(broadcast_id, WORKER) is not None

    await ctx.cancel.execute(broadcast_id)
    await age_heartbeat(request_container, seconds=3600)

    recover = await request_container.get(RecoverStaleBroadcastsUseCase)
    redispatched = await recover.execute()

    assert list(redispatched) == [broadcast_id]


async def test_live_broadcast_is_not_redispatched(
    broadcast_context: BroadcastTestContext,
    request_container: AsyncContainer,
):
    ctx = broadcast_context
    await start_with_recipients(ctx, 1)

    recover = await request_container.get(RecoverStaleBroadcastsUseCase)
    redispatched = await recover.execute()

    assert redispatched == []


async def test_live_running_broadcast_is_not_redispatched(
    broadcast_context: BroadcastTestContext,
    request_container: AsyncContainer,
):
    ctx = broadcast_context
    broadcast_id = await start_with_recipients(ctx, 1)

    async with ctx.uow.transaction():
        assert await ctx.broadcasts.start(broadcast_id, WORKER) is not None
        await ctx.broadcasts.heartbeat(broadcast_id, WORKER)

    recover = await request_container.get(RecoverStaleBroadcastsUseCase)
    redispatched = await recover.execute()

    assert redispatched == []


async def test_terminal_broadcast_is_not_redispatched(
    broadcast_context: BroadcastTestContext,
    request_container: AsyncContainer,
):
    ctx = broadcast_context
    broadcast_id = await start_with_recipients(ctx, 0)

    async with ctx.uow.transaction():
        assert await ctx.broadcasts.start(broadcast_id, WORKER) is not None
        finalized = await ctx.broadcasts.finalize(broadcast_id, worker_id=WORKER)
        assert finalized.broadcast is not None

    await age_heartbeat(request_container, seconds=3600)

    recover = await request_container.get(RecoverStaleBroadcastsUseCase)
    assert await recover.execute() == []


async def test_sweeper_finds_abandoned_broadcasts(
    broadcast_context: BroadcastTestContext,
    request_container: AsyncContainer,
    dishka_container: AsyncContainer,
):
    ctx = broadcast_context
    broadcast_id = await start_with_recipients(ctx)
    await age_created_at(request_container, seconds=3600)

    swept = await sweep_stale_broadcasts(dishka_container)

    assert list(swept) == [broadcast_id]


async def test_sweep_of_a_healthy_system_is_cheap(
    broadcast_context: BroadcastTestContext,
    request_container: AsyncContainer,
    dishka_container: AsyncContainer,
):
    ctx = broadcast_context
    await start_with_recipients(ctx, 2)

    # One query, no bot context switching, no per-bot transactions.
    assert await sweep_stale_broadcasts(dishka_container) == []


@asynccontextmanager
async def other_bot(request_container: AsyncContainer) -> AsyncGenerator[None]:
    context = await request_container.get(BotContextProtocol)
    fake = MagicMock(spec=Bot)
    fake.id = OTHER_BOT_ID
    token = context.set_current(fake)
    try:
        yield
    finally:
        context.reset_current(token)


async def seed_other_bot_broadcast(
    ctx: BroadcastTestContext,
    request_container: AsyncContainer,
) -> int:
    userbots = await request_container.get(UserBotRepositoryProtocol)
    await seed_userbot(ctx.uow, userbots, owner_id=ctx.owner_id, bot_id=OTHER_BOT_ID)

    async with other_bot(request_container), ctx.uow.transaction():
        created = await ctx.broadcasts.create(
            created_by=ctx.owner_id,
            idempotency_key="other-bot-key",
            source_chat_id=4242,
            source_message_ids=[10],
            is_forwarded=False,
        )

    return created.dto.id


async def test_recovery_is_not_limited_to_the_current_bot(
    broadcast_context: BroadcastTestContext,
    request_container: AsyncContainer,
):
    ctx = broadcast_context
    other_id = await seed_other_bot_broadcast(ctx, request_container)
    await age_created_at(request_container, seconds=3600)

    # The current bot context is the fixture's bot, yet another bot's abandoned
    # broadcast still has to be found: recovery looks at the whole table.
    recover = await request_container.get(RecoverStaleBroadcastsUseCase)
    redispatched = await recover.execute()

    assert other_id in redispatched


async def test_recovery_skips_an_inactive_bot(
    broadcast_context: BroadcastTestContext,
    request_container: AsyncContainer,
):
    ctx = broadcast_context
    other_id = await seed_other_bot_broadcast(ctx, request_container)
    await age_created_at(request_container, seconds=3600)

    await _set_userbot_active(request_container, OTHER_BOT_ID, active=False)

    recover = await request_container.get(RecoverStaleBroadcastsUseCase)
    redispatched = await recover.execute()

    assert other_id not in redispatched


async def _set_userbot_active(
    container: AsyncContainer,
    bot_id: int,
    *,
    active: bool,
) -> None:
    session = await container.get(AsyncSession)
    await session.execute(
        text("UPDATE userbot SET active = :active WHERE bot_id = :bot_id"),
        {"active": active, "bot_id": bot_id},
    )
    await session.commit()

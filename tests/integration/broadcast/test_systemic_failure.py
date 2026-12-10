import asyncio
from unittest.mock import AsyncMock, MagicMock

from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramNetworkError,
    TelegramUnauthorizedError,
)

from core.schemas.broadcast import BroadcastData
from database.enums import BroadcastStatus

from .conftest import BroadcastTestContext, seed_recipient

METHOD = MagicMock()


def payload() -> BroadcastData:
    return BroadcastData(is_forwarded=False, source_chat_id=4242, source_message_ids=[10])


async def start_with_recipients(ctx: BroadcastTestContext, count: int) -> int:
    for offset in range(count):
        await seed_recipient(ctx, ctx.owner_id + 200 + offset)

    created = await ctx.start.execute(ctx.owner_id, payload(), f"abort-key-{count}")
    return created.dto.id


async def test_revoked_token_aborts_the_broadcast(
    broadcast_context: BroadcastTestContext,
    tg_bot,
):
    ctx = broadcast_context
    broadcast_id = await start_with_recipients(ctx, 25)
    tg_bot.copy_messages = AsyncMock(side_effect=TelegramUnauthorizedError(METHOD, "Unauthorized"))

    finalized = await asyncio.wait_for(ctx.run.execute(broadcast_id), timeout=20)

    assert finalized is not None
    assert finalized.status is BroadcastStatus.FAILED
    assert finalized.last_error == "unauthorized"
    assert finalized.delivered == 0
    assert finalized.failed == 25
    assert tg_bot.copy_messages.await_count < 25

    async with ctx.uow.transaction():
        progress = await ctx.recipients.get_progress(broadcast_id)

    assert progress is not None
    assert progress.remaining == 0


async def test_an_outage_pauses_the_broadcast_then_aborts_it(
    broadcast_context: BroadcastTestContext,
    tg_bot,
    monkeypatch,
):
    ctx = broadcast_context
    broadcast_id = await start_with_recipients(ctx, 5)
    tg_bot.copy_messages = AsyncMock(
        side_effect=TelegramNetworkError(METHOD, "Connection reset by peer")
    )
    monkeypatch.setattr(ctx.run._config.broadcast, "max_transient_rounds", 2)
    monkeypatch.setattr(ctx.run._config.broadcast, "retry_backoff_seconds", 0)

    finalized = await asyncio.wait_for(ctx.run.execute(broadcast_id), timeout=30)

    assert finalized is not None
    assert finalized.status is BroadcastStatus.FAILED
    assert finalized.last_error == "telegramnetworkerror"
    # Nobody was retired for an infrastructure hiccup: the whole batch was
    # rescheduled twice before the broadcast gave up.
    assert tg_bot.copy_messages.await_count >= 10


async def test_deleted_source_message_aborts_the_broadcast(
    broadcast_context: BroadcastTestContext,
    tg_bot,
):
    ctx = broadcast_context
    broadcast_id = await start_with_recipients(ctx, 25)
    tg_bot.copy_messages = AsyncMock(
        side_effect=TelegramBadRequest(METHOD, "Bad Request: message to copy not found")
    )

    finalized = await asyncio.wait_for(ctx.run.execute(broadcast_id), timeout=20)

    assert finalized is not None
    assert finalized.status is BroadcastStatus.FAILED
    assert finalized.last_error == "source_message_unavailable"
    assert tg_bot.copy_messages.await_count < 25


async def test_per_recipient_failures_do_not_abort(
    broadcast_context: BroadcastTestContext,
    tg_bot,
):
    ctx = broadcast_context
    broadcast_id = await start_with_recipients(ctx, 6)

    async def copy(chat_id, from_chat_id, message_ids):
        raise TelegramBadRequest(METHOD, "Bad Request: PEER_ID_INVALID")

    tg_bot.copy_messages = AsyncMock(side_effect=copy)

    finalized = await asyncio.wait_for(ctx.run.execute(broadcast_id), timeout=20)

    assert finalized is not None
    assert finalized.status is BroadcastStatus.FAILED
    assert finalized.last_error is None
    assert finalized.failed == 6


async def test_source_message_unavailable_below_threshold_does_not_abort(
    broadcast_context: BroadcastTestContext,
    tg_bot,
):
    ctx = broadcast_context
    broadcast_id = await start_with_recipients(ctx, 2)
    tg_bot.copy_messages = AsyncMock(
        side_effect=TelegramBadRequest(METHOD, "Bad Request: message to copy not found")
    )

    finalized = await asyncio.wait_for(ctx.run.execute(broadcast_id), timeout=20)

    assert finalized is not None
    assert finalized.last_error is None
    async with ctx.uow.transaction():
        claims = await ctx.recipients.get_progress(broadcast_id)

    assert claims is not None
    assert claims.total == 2


async def test_aborted_recipients_are_marked(
    broadcast_context: BroadcastTestContext,
    tg_bot,
):
    ctx = broadcast_context
    broadcast_id = await start_with_recipients(ctx, 25)
    tg_bot.copy_messages = AsyncMock(side_effect=TelegramUnauthorizedError(METHOD, "Unauthorized"))

    await asyncio.wait_for(ctx.run.execute(broadcast_id), timeout=20)

    async with ctx.uow.transaction():
        remaining = await ctx.recipients.get_progress(broadcast_id)

    assert remaining is not None
    assert remaining.remaining == 0
    assert remaining.failed == 25
    assert remaining.delivered == 0

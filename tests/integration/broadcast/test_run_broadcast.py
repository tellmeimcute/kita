from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
)
from aiogram.types import MessageId
from dishka import AsyncContainer
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions import BroadcastCancelNotAllowed, BroadcastNotFound
from core.schemas.broadcast import BroadcastData
from database.enums import BroadcastStatus, UserRole

from .conftest import BroadcastTestContext, seed_recipient

METHOD = MagicMock()


def payload() -> BroadcastData:
    return BroadcastData(
        is_forwarded=False,
        source_chat_id=4242,
        source_message_ids=[10],
    )


async def start_with_recipients(ctx: BroadcastTestContext, count: int) -> tuple[int, list[int]]:
    user_ids = [ctx.owner_id + 100 + index for index in range(count)]
    for user_id in user_ids:
        await seed_recipient(ctx, user_id)

    created = await ctx.start.execute(ctx.owner_id, payload(), f"run-key-{count}")
    return created.dto.id, user_ids


async def test_run_delivers_to_every_recipient(
    broadcast_context: BroadcastTestContext,
    tg_bot: MagicMock,
):
    ctx = broadcast_context
    broadcast_id, user_ids = await start_with_recipients(ctx, 3)
    tg_bot.copy_messages = AsyncMock(return_value=[MessageId(message_id=77)])

    finalized = await ctx.run.execute(broadcast_id)

    assert finalized is not None
    assert finalized.status is BroadcastStatus.COMPLETED
    assert finalized.total_recipients == 3
    assert finalized.delivered == 3
    assert finalized.failed == 0
    assert finalized.blocked == 0
    assert tg_bot.copy_messages.await_count == 3

    called_chat_ids = {call.kwargs["chat_id"] for call in tg_bot.copy_messages.await_args_list}
    assert called_chat_ids == set(user_ids)


async def test_run_snapshots_only_active_profiles(
    broadcast_context: BroadcastTestContext,
    tg_bot: MagicMock,
):
    ctx = broadcast_context
    await seed_recipient(ctx, ctx.owner_id + 201)
    await seed_recipient(ctx, ctx.owner_id + 202)
    await seed_recipient(ctx, ctx.owner_id + 203, role=UserRole.BANNED)
    await seed_recipient(ctx, ctx.owner_id + 204, is_bot_blocked=True)
    tg_bot.copy_messages = AsyncMock(return_value=[MessageId(message_id=77)])

    created = await ctx.start.execute(ctx.owner_id, payload(), "snapshot-key")
    finalized = await ctx.run.execute(created.dto.id)

    assert finalized is not None
    assert finalized.total_recipients == 2
    assert finalized.delivered == 2
    assert tg_bot.copy_messages.await_count == 2


async def test_run_records_blocked_recipient_and_flags_profile(
    broadcast_context: BroadcastTestContext,
    tg_bot: MagicMock,
):
    ctx = broadcast_context
    broadcast_id, user_ids = await start_with_recipients(ctx, 3)
    blocked_id = user_ids[1]

    async def copy(chat_id, from_chat_id, message_ids):
        if chat_id == blocked_id:
            raise TelegramForbiddenError(METHOD, "Forbidden: bot was blocked by the user")
        return [MessageId(message_id=77)]

    tg_bot.copy_messages = AsyncMock(side_effect=copy)

    finalized = await ctx.run.execute(broadcast_id)

    assert finalized is not None
    assert finalized.status is BroadcastStatus.COMPLETED_WITH_ERRORS
    assert finalized.delivered == 2
    assert finalized.blocked == 1
    assert finalized.failed == 0

    async with ctx.uow.transaction():
        profile = await ctx.profiles.get_by_id(blocked_id)

    assert profile is not None
    assert profile.is_bot_blocked is True


async def test_run_does_not_flag_a_deactivated_user_as_blocking(
    broadcast_context: BroadcastTestContext,
    tg_bot: MagicMock,
):
    ctx = broadcast_context
    broadcast_id, user_ids = await start_with_recipients(ctx, 1)
    tg_bot.copy_messages = AsyncMock(
        side_effect=TelegramForbiddenError(METHOD, "Forbidden: user is deactivated")
    )

    finalized = await ctx.run.execute(broadcast_id)

    assert finalized is not None
    assert finalized.status is BroadcastStatus.FAILED
    assert finalized.failed == 1
    assert finalized.blocked == 0

    async with ctx.uow.transaction():
        profile = await ctx.profiles.get_by_id(user_ids[0])

    assert profile is not None
    assert profile.is_bot_blocked is False


async def test_run_fails_when_every_delivery_fails(
    broadcast_context: BroadcastTestContext,
    tg_bot: MagicMock,
):
    ctx = broadcast_context
    broadcast_id, _ = await start_with_recipients(ctx, 2)
    tg_bot.copy_messages = AsyncMock(
        side_effect=TelegramBadRequest(METHOD, "Bad Request: PEER_ID_INVALID")
    )

    finalized = await ctx.run.execute(broadcast_id)

    assert finalized is not None
    assert finalized.status is BroadcastStatus.FAILED
    assert finalized.delivered == 0
    assert finalized.failed == 2
    assert finalized.last_error is None


async def test_run_with_zero_recipients_completes(
    broadcast_context: BroadcastTestContext,
    tg_bot: MagicMock,
):
    ctx = broadcast_context
    tg_bot.copy_messages = AsyncMock(return_value=[MessageId(message_id=77)])

    created = await ctx.start.execute(ctx.owner_id, payload(), "empty-key")
    finalized = await ctx.run.execute(created.dto.id)

    assert finalized is not None
    assert finalized.status is BroadcastStatus.COMPLETED
    assert finalized.total_recipients == 0
    tg_bot.copy_messages.assert_not_awaited()


async def test_run_reschedules_after_flood_and_delivers(
    broadcast_context: BroadcastTestContext,
    tg_bot: MagicMock,
):
    # The fake bot bypasses RetryFloodControl, so a 429 reaching the
    # broadcast layer stands in for the middleware having given up;
    # the row is rescheduled at Telegram's requested time and retried.
    ctx = broadcast_context
    broadcast_id, _ = await start_with_recipients(ctx, 1)
    tg_bot.copy_messages = AsyncMock(
        side_effect=[
            TelegramRetryAfter(METHOD, "too many requests", retry_after=0),
            [MessageId(message_id=78)],
        ]
    )

    finalized = await ctx.run.execute(broadcast_id)

    assert finalized is not None
    assert finalized.status is BroadcastStatus.COMPLETED
    assert finalized.delivered == 1
    assert finalized.failed == 0
    assert tg_bot.copy_messages.await_count == 2


async def test_run_retries_a_transient_network_error(
    broadcast_context: BroadcastTestContext,
    tg_bot: MagicMock,
):
    ctx = broadcast_context
    broadcast_id, _ = await start_with_recipients(ctx, 1)
    tg_bot.copy_messages = AsyncMock(
        side_effect=[
            TelegramNetworkError(METHOD, "Connection reset by peer"),
            [MessageId(message_id=79)],
        ]
    )

    finalized = await ctx.run.execute(broadcast_id)

    assert finalized is not None
    assert finalized.status is BroadcastStatus.COMPLETED
    assert finalized.delivered == 1
    assert tg_bot.copy_messages.await_count == 2


async def test_run_keeps_delivered_rows_when_it_loses_the_lease(
    broadcast_context: BroadcastTestContext,
    request_container: AsyncContainer,
    tg_bot: MagicMock,
):
    ctx = broadcast_context
    broadcast_id, _ = await start_with_recipients(ctx, 1)

    async def take_over_while_the_batch_is_in_flight(*args, **kwargs):
        session = await request_container.get(AsyncSession)
        await session.execute(
            text(
                "UPDATE broadcast SET heartbeat_at = timezone('UTC', now()) "
                "- make_interval(secs => 3600) WHERE id = :id"
            ),
            {"id": broadcast_id},
        )
        await session.commit()
        async with ctx.uow.transaction():
            assert await ctx.broadcasts.start(broadcast_id, "worker-2") is not None
        return [MessageId(message_id=77)]

    tg_bot.copy_messages = AsyncMock(side_effect=take_over_while_the_batch_is_in_flight)

    finalized = await ctx.run.execute(broadcast_id)

    assert finalized is None

    async with ctx.uow.transaction():
        progress = await ctx.recipients.get_progress(broadcast_id)

    assert progress is not None
    assert progress.delivered == 1


async def test_run_twice_second_run_is_noop(
    broadcast_context: BroadcastTestContext,
    tg_bot: MagicMock,
):
    ctx = broadcast_context
    broadcast_id, _ = await start_with_recipients(ctx, 1)
    tg_bot.copy_messages = AsyncMock(return_value=[MessageId(message_id=77)])

    first = await ctx.run.execute(broadcast_id)
    second = await ctx.run.execute(broadcast_id)

    assert first is not None
    assert second is None
    assert tg_bot.copy_messages.await_count == 1


async def test_cancel_before_run_closes_the_broadcast(
    broadcast_context: BroadcastTestContext,
    tg_bot: MagicMock,
):
    ctx = broadcast_context
    broadcast_id, _ = await start_with_recipients(ctx, 2)
    tg_bot.copy_messages = AsyncMock(return_value=[MessageId(message_id=77)])

    cancelled = await ctx.cancel.execute(broadcast_id)

    assert cancelled.status is BroadcastStatus.CANCELLED
    assert cancelled.delivered == 0
    assert cancelled.finished_at is not None
    tg_bot.copy_messages.assert_not_awaited()

    assert await ctx.run.execute(broadcast_id) is None

    async with ctx.uow.transaction():
        assert await ctx.broadcasts.get_active() is None


async def test_cancel_terminal_broadcast_is_rejected(
    broadcast_context: BroadcastTestContext,
    tg_bot: MagicMock,
):
    ctx = broadcast_context
    broadcast_id, _ = await start_with_recipients(ctx, 1)
    tg_bot.copy_messages = AsyncMock(return_value=[MessageId(message_id=77)])
    await ctx.run.execute(broadcast_id)

    with pytest.raises(BroadcastCancelNotAllowed):
        await ctx.cancel.execute(broadcast_id)


async def test_cancel_missing_broadcast(broadcast_context: BroadcastTestContext):
    ctx = broadcast_context

    with pytest.raises(BroadcastNotFound):
        await ctx.cancel.execute(987654321)


async def test_run_missing_broadcast_is_noop(broadcast_context: BroadcastTestContext):
    ctx = broadcast_context

    assert await ctx.run.execute(987654321) is None

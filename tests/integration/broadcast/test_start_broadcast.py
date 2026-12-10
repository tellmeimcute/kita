import pytest

from core.exceptions import BroadcastAlreadyRunning, BroadcastSourceUnavailable
from core.schemas.broadcast import BroadcastData
from database.enums import BroadcastStatus, UserRole
from events import BroadcastStarted

from .conftest import BroadcastTestContext, seed_recipient


def payload(**kwargs) -> BroadcastData:
    defaults = {
        "is_forwarded": False,
        "source_chat_id": 4242,
        "source_message_ids": [10, 11],
    }
    defaults.update(kwargs)
    return BroadcastData(**defaults)


async def test_start_leaves_the_ledger_to_the_worker(
    broadcast_context: BroadcastTestContext,
    event_recorder,
):
    ctx = broadcast_context
    await seed_recipient(ctx, ctx.owner_id + 1)
    await seed_recipient(ctx, ctx.owner_id + 2)
    await seed_recipient(ctx, ctx.owner_id + 3, role=UserRole.BANNED)
    await seed_recipient(ctx, ctx.owner_id + 4, is_bot_blocked=True)

    created = await ctx.start.execute(ctx.owner_id, payload(), "start-key-1")

    assert created.created is True
    assert created.dto.status is BroadcastStatus.PENDING
    assert created.dto.total_recipients == 0
    assert created.dto.snapshot_at is None
    assert created.dto.created_by == ctx.owner_id

    assert any(isinstance(e, BroadcastStarted) for e in event_recorder.events)

    async with ctx.uow.transaction():
        progress = await ctx.recipients.get_progress(created.dto.id)

    assert progress is not None
    assert progress.total == 0


async def test_start_is_idempotent_for_same_key(broadcast_context: BroadcastTestContext):
    ctx = broadcast_context
    await seed_recipient(ctx, ctx.owner_id + 1)

    first = await ctx.start.execute(ctx.owner_id, payload(), "same-key")
    second = await ctx.start.execute(ctx.owner_id, payload(), "same-key")

    assert first.created is True
    assert second.created is False
    assert second.dto.id == first.dto.id

    async with ctx.uow.transaction():
        active = await ctx.broadcasts.get_active()

    assert active is not None
    assert active.id == first.dto.id


async def test_start_second_active_broadcast_is_rejected(
    broadcast_context: BroadcastTestContext,
):
    ctx = broadcast_context
    await ctx.start.execute(ctx.owner_id, payload(), "key-1")

    with pytest.raises(BroadcastAlreadyRunning):
        await ctx.start.execute(ctx.owner_id, payload(), "key-2")


async def test_start_rejects_empty_payload(broadcast_context: BroadcastTestContext):
    ctx = broadcast_context

    with pytest.raises(BroadcastSourceUnavailable):
        await ctx.start.execute(ctx.owner_id, payload(source_message_ids=[]), "key-1")

    with pytest.raises(BroadcastSourceUnavailable):
        await ctx.start.execute(ctx.owner_id, payload(source_chat_id=None), "key-2")


async def test_prepare_reads_album_from_message(
    broadcast_context: BroadcastTestContext,
    make_tg_album,
):
    ctx = broadcast_context
    album = make_tg_album(media_count=3)
    first = album[0]

    data = ctx.start.prepare(first, album)

    assert data.source_chat_id == first.chat.id
    assert data.source_message_ids == [m.message_id for m in album]
    assert data.is_forwarded is False


async def test_prepare_detects_channel_forward(
    broadcast_context: BroadcastTestContext,
    make_tg_message,
):
    ctx = broadcast_context
    message = make_tg_message(text="hi", forwarded_from="SomeChannel")

    data = ctx.start.prepare(message, (message,))

    assert data.is_forwarded is True
    assert data.source_message_ids == [message.message_id]

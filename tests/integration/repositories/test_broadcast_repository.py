from datetime import timedelta
from unittest.mock import MagicMock

import pytest
from sqlalchemy.exc import IntegrityError

from database.enums import BroadcastStatus, FinalizeOutcome

from ..scaffold import BOT_ID, BotStack
from .conftest import RepositoryContext, age_row

LEASE = timedelta(seconds=120)
WORKER = "worker-1"


async def create_broadcast(ctx: RepositoryContext, key: str = "broadcast-key-1"):
    async with ctx.uow.transaction():
        created = await ctx.broadcast_repo.create(
            created_by=ctx.owner_id,
            idempotency_key=key,
            source_chat_id=4242,
            source_message_ids=[10, 11],
            is_forwarded=False,
        )

    assert created is not None
    return created


async def test_create_persists_pending_broadcast(repository_context: RepositoryContext):
    ctx = repository_context

    created = await create_broadcast(ctx)

    assert created.bot_id == BOT_ID
    assert created.status is BroadcastStatus.PENDING
    assert created.source_message_ids == [10, 11]
    assert created.total_recipients == 0
    assert created.snapshot_at is None
    assert created.worker_id is None

    stored = await ctx.broadcast_repo.get(created.id)
    assert stored is not None
    assert stored.idempotency_key == "broadcast-key-1"


async def test_create_with_same_idempotency_key_is_swallowed(
    repository_context: RepositoryContext,
):
    ctx = repository_context
    first = await create_broadcast(ctx)

    async with ctx.uow.transaction():
        duplicate = await ctx.broadcast_repo.create(
            created_by=ctx.owner_id,
            idempotency_key="broadcast-key-1",
            source_chat_id=4242,
            source_message_ids=[10],
            is_forwarded=True,
        )
        existing = await ctx.broadcast_repo.get_by_idempotency_key("broadcast-key-1")

    assert duplicate is None
    assert existing is not None
    assert existing.id == first.id


async def test_only_one_active_broadcast_per_bot(repository_context: RepositoryContext):
    ctx = repository_context
    first = await create_broadcast(ctx, key="first")

    with pytest.raises(IntegrityError):
        await create_broadcast(ctx, key="second")

    async with ctx.uow.transaction():
        active = await ctx.broadcast_repo.get_active()

    assert active is not None
    assert active.id == first.id
    assert active.status.is_active


async def test_new_broadcast_allowed_after_previous_finished(
    repository_context: RepositoryContext,
):
    ctx = repository_context
    first = await create_broadcast(ctx, key="first")

    async with ctx.uow.transaction():
        await ctx.broadcast_repo.cas_start(first.id, WORKER, LEASE)
    async with ctx.uow.transaction():
        finished = await ctx.broadcast_repo.cas_finalize(first.id, WORKER, LEASE)

    assert finished.finalized
    assert finished.broadcast is not None
    assert finished.broadcast.status is BroadcastStatus.COMPLETED

    second = await create_broadcast(ctx, key="second")
    assert second.id != first.id


async def test_cas_start_only_first_worker_wins(repository_context: RepositoryContext):
    ctx = repository_context
    created = await create_broadcast(ctx)

    async with ctx.uow.transaction():
        first_start = await ctx.broadcast_repo.cas_start(created.id, WORKER, LEASE)
    async with ctx.uow.transaction():
        second_start = await ctx.broadcast_repo.cas_start(created.id, "worker-2", LEASE)

    assert first_start is not None
    assert first_start.status is BroadcastStatus.RUNNING
    assert first_start.started_at is not None
    assert first_start.owned_since is not None
    assert second_start is None


async def test_cas_start_takes_over_an_abandoned_broadcast(
    repository_context: RepositoryContext,
):
    ctx = repository_context
    created = await create_broadcast(ctx)

    async with ctx.uow.transaction():
        started = await ctx.broadcast_repo.cas_start(created.id, "worker-dead", LEASE)
    assert started is not None
    assert started.owned_since is not None

    await age_row(ctx, "broadcast", "heartbeat_at")

    async with ctx.uow.transaction():
        takeover = await ctx.broadcast_repo.cas_start(created.id, "worker-new", LEASE)

    assert takeover is not None
    assert takeover.worker_id == "worker-new"
    assert takeover.status is BroadcastStatus.RUNNING


async def test_cas_finalize_completes_empty_broadcast_once(
    repository_context: RepositoryContext,
):
    ctx = repository_context
    created = await create_broadcast(ctx)

    async with ctx.uow.transaction():
        await ctx.broadcast_repo.cas_start(created.id, WORKER, LEASE)
    async with ctx.uow.transaction():
        finalized = await ctx.broadcast_repo.cas_finalize(created.id, WORKER, LEASE)
    async with ctx.uow.transaction():
        again = await ctx.broadcast_repo.cas_finalize(created.id, WORKER, LEASE)

    assert finalized.finalized
    assert finalized.broadcast is not None
    assert finalized.broadcast.status is BroadcastStatus.COMPLETED
    assert finalized.broadcast.finished_at is not None
    assert again.outcome is FinalizeOutcome.LOST


async def test_cas_finalize_rejects_a_foreign_worker(repository_context: RepositoryContext):
    ctx = repository_context
    created = await create_broadcast(ctx)

    async with ctx.uow.transaction():
        await ctx.broadcast_repo.cas_start(created.id, WORKER, LEASE)
    async with ctx.uow.transaction():
        stolen = await ctx.broadcast_repo.cas_finalize(created.id, "worker-stranger", LEASE)

    assert stolen.outcome is FinalizeOutcome.LOST
    assert stolen.broadcast is None


async def test_heartbeat_is_fenced_by_worker_id(repository_context: RepositoryContext):
    ctx = repository_context
    created = await create_broadcast(ctx)

    async with ctx.uow.transaction():
        await ctx.broadcast_repo.cas_start(created.id, WORKER, LEASE)

    async with ctx.uow.transaction():
        assert await ctx.broadcast_repo.heartbeat(created.id, WORKER) is True
        assert await ctx.broadcast_repo.heartbeat(created.id, "worker-stranger") is False


async def test_request_cancel_moves_running_to_cancelling(
    repository_context: RepositoryContext,
):
    ctx = repository_context
    created = await create_broadcast(ctx)

    async with ctx.uow.transaction():
        await ctx.broadcast_repo.cas_start(created.id, WORKER, LEASE)
    async with ctx.uow.transaction():
        cancelling = await ctx.broadcast_repo.request_cancel(created.id)
    async with ctx.uow.transaction():
        repeated = await ctx.broadcast_repo.request_cancel(created.id)
        finalized = await ctx.broadcast_repo.cas_finalize(created.id, WORKER, LEASE)

    assert cancelling is not None
    assert cancelling.status is BroadcastStatus.CANCELLING
    assert repeated is None
    assert finalized.finalized
    assert finalized.broadcast is not None
    assert finalized.broadcast.status is BroadcastStatus.CANCELLED


async def test_cancel_before_start_finalizes_the_broadcast(
    repository_context: RepositoryContext,
):
    ctx = repository_context
    created = await create_broadcast(ctx)

    async with ctx.uow.transaction():
        cancelled = await ctx.broadcast_repo.cancel_before_start(created.id)

    assert cancelled is not None
    assert cancelled.status is BroadcastStatus.CANCELLED
    assert cancelled.finished_at is not None


async def test_cancel_before_start_ignores_a_running_broadcast(
    repository_context: RepositoryContext,
):
    ctx = repository_context
    created = await create_broadcast(ctx)

    async with ctx.uow.transaction():
        await ctx.broadcast_repo.cas_start(created.id, WORKER, LEASE)
    async with ctx.uow.transaction():
        cancelled = await ctx.broadcast_repo.cancel_before_start(created.id)

    assert cancelled is None


async def test_request_cancel_of_terminal_broadcast(
    repository_context: RepositoryContext,
):
    ctx = repository_context
    created = await create_broadcast(ctx)

    async with ctx.uow.transaction():
        await ctx.broadcast_repo.cas_start(created.id, WORKER, LEASE)
    async with ctx.uow.transaction():
        await ctx.broadcast_repo.cas_finalize(created.id, WORKER, LEASE)
    async with ctx.uow.transaction():
        cancelled = await ctx.broadcast_repo.request_cancel(created.id)

    assert cancelled is None


async def test_get_abandoned_returns_abandoned_broadcasts(
    repository_context: RepositoryContext,
):
    ctx = repository_context
    created = await create_broadcast(ctx)

    async with ctx.uow.transaction():
        fresh = await ctx.broadcast_repo.get_abandoned(
            pending_grace=timedelta(seconds=3600),
            takeover_lease=timedelta(seconds=3600),
            limit=10,
        )

    assert fresh == []

    await age_row(ctx, "broadcast", "created_at")

    async with ctx.uow.transaction():
        stale = await ctx.broadcast_repo.get_abandoned(
            pending_grace=timedelta(seconds=60),
            takeover_lease=timedelta(seconds=60),
            limit=10,
        )

    assert [broadcast.id for broadcast in stale] == [created.id]


async def test_get_ignores_foreign_bot(
    repository_context: RepositoryContext,
    bots: BotStack,
    foreign_bot: MagicMock,
):
    ctx = repository_context
    created = await create_broadcast(ctx)

    async with bots.resolver.with_bot(foreign_bot.id), ctx.uow.transaction():
        fetched = await ctx.broadcast_repo.get(created.id)
        by_key = await ctx.broadcast_repo.get_by_idempotency_key("broadcast-key-1")

    assert fetched is None
    assert by_key is None

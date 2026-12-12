from collections.abc import Callable

from aiogram.types import Message

from core.schemas import UserStats
from database.dto import SuggestionFullDTO
from database.enums import SuggestionStatus

from ..conftest import SuggestionTestContext
from ..readers import load_suggestion


async def create_suggestion(
    ctx: SuggestionTestContext,
    *messages,
    anonymous: bool = False,
) -> SuggestionFullDTO:
    return await ctx.submit.execute(ctx.author, list(messages), anonymous=anonymous)


async def test_get_returns_created_suggestion(
    suggestion_context: SuggestionTestContext,
    make_tg_message: Callable[..., Message],
):
    ctx = suggestion_context
    created = await create_suggestion(ctx, make_tg_message(text="read me"))

    async with ctx.uow.transaction():
        found = await ctx.suggestion_service.get(created.id)

    assert found.id == created.id
    assert found.caption == "read me"
    assert found.author.user_id == ctx.author.user_id


async def test_get_active_ids_excludes_moderated(
    suggestion_context: SuggestionTestContext,
    make_tg_message: Callable[..., Message],
):
    ctx = suggestion_context

    pending = await create_suggestion(ctx, make_tg_message(text="pending"))
    accepted = await create_suggestion(ctx, make_tg_message(text="accepted"))

    async with ctx.uow.transaction():
        await ctx.suggestion_service.update_by_id(accepted.id, status=SuggestionStatus.ACCEPTED)

    async with ctx.uow.transaction():
        active_ids = await ctx.suggestion_service.get_active_ids()

    assert list(active_ids) == [pending.id]


async def test_get_active_by_id_returns_none_after_verdict(
    suggestion_context: SuggestionTestContext,
    make_tg_message: Callable[..., Message],
):
    ctx = suggestion_context

    created = await create_suggestion(ctx, make_tg_message(text="moderate me"))

    async with ctx.uow.transaction():
        found = await ctx.suggestion_service.get_active_by_id(created.id)

    assert found is not None
    assert found.id == created.id

    async with ctx.uow.transaction():
        await ctx.suggestion_service.apply_verdict(created.id, SuggestionStatus.DECLINED)

    async with ctx.uow.transaction():
        assert await ctx.suggestion_service.get_active_by_id(created.id) is None


async def test_update_persists_status_change(
    suggestion_context: SuggestionTestContext,
    make_tg_message: Callable[..., Message],
):
    ctx = suggestion_context
    created = await create_suggestion(ctx, make_tg_message(text="moderate me"))

    async with ctx.uow.transaction():
        created.status = SuggestionStatus.ACCEPTED
        await ctx.suggestion_service.update(created)

    row = await load_suggestion(ctx, created.id)

    assert row.status is SuggestionStatus.ACCEPTED


async def test_apply_verdict_moderates_pending_suggestion(
    suggestion_context: SuggestionTestContext,
    make_tg_message: Callable[..., Message],
):
    ctx = suggestion_context
    created = await create_suggestion(ctx, make_tg_message(text="moderate me"))

    async with ctx.uow.transaction():
        applied = await ctx.suggestion_service.apply_verdict(created.id, SuggestionStatus.ACCEPTED)

    assert applied is True
    assert (await load_suggestion(ctx, created.id)).status is SuggestionStatus.ACCEPTED


async def test_apply_verdict_returns_false_for_moderated_suggestion(
    suggestion_context: SuggestionTestContext,
    make_tg_message: Callable[..., Message],
):
    ctx = suggestion_context
    created = await create_suggestion(ctx, make_tg_message(text="moderate me"))

    async with ctx.uow.transaction():
        await ctx.suggestion_service.apply_verdict(created.id, SuggestionStatus.DECLINED)

    async with ctx.uow.transaction():
        applied = await ctx.suggestion_service.apply_verdict(created.id, SuggestionStatus.ACCEPTED)

    assert applied is False
    assert (await load_suggestion(ctx, created.id)).status is SuggestionStatus.DECLINED


async def test_user_stats_are_zero_without_suggestions(
    suggestion_context: SuggestionTestContext,
):
    ctx = suggestion_context

    async with ctx.uow.transaction():
        stats = await ctx.suggestion_service.get_user_stats(ctx.author)

    assert stats == UserStats(total=0, accepted=0, declined=0)


async def test_user_stats_counts_by_status(
    suggestion_context: SuggestionTestContext,
    make_tg_message: Callable[..., Message],
):
    ctx = suggestion_context

    accepted = await create_suggestion(ctx, make_tg_message(text="accepted"))
    declined = await create_suggestion(ctx, make_tg_message(text="declined"))
    await create_suggestion(ctx, make_tg_message(text="pending"))

    async with ctx.uow.transaction():
        await ctx.suggestion_service.update_by_id(accepted.id, status=SuggestionStatus.ACCEPTED)
        await ctx.suggestion_service.update_by_id(declined.id, status=SuggestionStatus.DECLINED)

    async with ctx.uow.transaction():
        stats = await ctx.suggestion_service.get_user_stats(ctx.author)

    assert (stats.total, stats.accepted, stats.declined) == (3, 1, 1)


async def test_user_stats_cached_after_commit(suggestion_context: SuggestionTestContext):
    ctx = suggestion_context

    async with ctx.uow.transaction():
        await ctx.suggestion_service.get_user_stats(ctx.author)

    assert await ctx.stats_redis.get(ctx.stats_key) == UserStats(total=0, accepted=0, declined=0)


async def test_user_stats_not_cached_when_transaction_rolled_back(
    suggestion_context: SuggestionTestContext,
):
    ctx = suggestion_context

    async with ctx.uow.transaction():
        await ctx.suggestion_service.get_user_stats(ctx.author)
        await ctx.uow.rollback()

    assert await ctx.stats_redis.get(ctx.stats_key) is None


async def test_user_stats_cache_invalidated_on_create(
    suggestion_context: SuggestionTestContext,
    make_tg_message: Callable[..., Message],
):
    ctx = suggestion_context

    async with ctx.uow.transaction():
        await ctx.suggestion_service.get_user_stats(ctx.author)

    assert await ctx.stats_redis.get(ctx.stats_key) is not None

    await create_suggestion(ctx, make_tg_message(text="new suggestion"))

    assert await ctx.stats_redis.get(ctx.stats_key) is None

    async with ctx.uow.transaction():
        stats = await ctx.suggestion_service.get_user_stats(ctx.author)

    assert stats.total == 1


async def test_user_stats_cache_invalidated_on_verdict(
    suggestion_context: SuggestionTestContext,
    make_tg_message: Callable[..., Message],
):
    ctx = suggestion_context
    created = await create_suggestion(ctx, make_tg_message(text="moderate me"))

    async with ctx.uow.transaction():
        await ctx.suggestion_service.get_user_stats(ctx.author)

    assert await ctx.stats_redis.get(ctx.stats_key) is not None

    async with ctx.uow.transaction():
        await ctx.suggestion_service.apply_verdict(created.id, SuggestionStatus.ACCEPTED)

    assert await ctx.stats_redis.get(ctx.stats_key) is None

    async with ctx.uow.transaction():
        stats = await ctx.suggestion_service.get_user_stats(ctx.author)

    assert (stats.total, stats.accepted, stats.declined) == (1, 1, 0)


async def test_top_authors_not_cached_when_empty(suggestion_context: SuggestionTestContext):
    ctx = suggestion_context

    async with ctx.uow.transaction():
        assert await ctx.suggestion_service.get_top_authors() == []

    assert await ctx.top_authors_redis.get(ctx.top_authors_key) is None


async def test_top_authors_cached_after_commit(
    suggestion_context: SuggestionTestContext,
    make_tg_message: Callable[..., Message],
):
    ctx = suggestion_context
    created = await create_suggestion(ctx, make_tg_message(text="accepted"))

    async with ctx.uow.transaction():
        await ctx.suggestion_service.apply_verdict(created.id, SuggestionStatus.ACCEPTED)

    async with ctx.uow.transaction():
        expected = await ctx.suggestion_service.get_top_authors()

    assert [item.author.user_id for item in expected] == [ctx.author.user_id]
    assert await ctx.top_authors_redis.get(ctx.top_authors_key) == list(expected)


async def test_top_authors_cache_is_not_invalidated_by_new_verdict(
    suggestion_context: SuggestionTestContext,
    make_tg_message: Callable[..., Message],
):
    ctx = suggestion_context
    first = await create_suggestion(ctx, make_tg_message(text="first"))
    second = await create_suggestion(ctx, make_tg_message(text="second"))

    async with ctx.uow.transaction():
        await ctx.suggestion_service.apply_verdict(first.id, SuggestionStatus.ACCEPTED)

    async with ctx.uow.transaction():
        cached = await ctx.suggestion_service.get_top_authors()

    async with ctx.uow.transaction():
        await ctx.suggestion_service.apply_verdict(second.id, SuggestionStatus.ACCEPTED)

    async with ctx.uow.transaction():
        served_from_cache = await ctx.suggestion_service.get_top_authors()

    assert cached[0].stats.accepted == 1
    assert served_from_cache[0].stats.accepted == 1

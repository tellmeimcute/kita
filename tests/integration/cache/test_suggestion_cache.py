from core.schemas import UserStats
from database.enums import SuggestionStatus

from ..conftest import SuggestionTestContext


async def test_user_stats_cached_after_commit(suggestion_context: SuggestionTestContext):
    ctx = suggestion_context

    async with ctx.uow.transaction():
        await ctx.suggestion_repo.user_stats(ctx.author.user_id)

    assert await ctx.stats_redis.get(ctx.stats_key) == UserStats(total=0, accepted=0, declined=0)


async def test_user_stats_not_cached_when_transaction_rolled_back(
    suggestion_context: SuggestionTestContext,
):
    ctx = suggestion_context

    async with ctx.uow.transaction():
        await ctx.suggestion_repo.user_stats(ctx.author.user_id)
        await ctx.uow.rollback()

    assert await ctx.stats_redis.get(ctx.stats_key) is None


async def test_user_stats_cache_invalidated_on_create(
    suggestion_context: SuggestionTestContext,
    make_tg_message,
):
    ctx = suggestion_context

    async with ctx.uow.transaction():
        await ctx.suggestion_repo.user_stats(ctx.author.user_id)

    assert await ctx.stats_redis.get(ctx.stats_key) is not None

    await ctx.submit.execute(ctx.author, [make_tg_message(text="new suggestion")])

    assert await ctx.stats_redis.get(ctx.stats_key) is None

    async with ctx.uow.transaction():
        stats = await ctx.suggestion_repo.user_stats(ctx.author.user_id)

    assert stats.total == 1


async def test_user_stats_cache_invalidated_on_verdict(
    suggestion_context: SuggestionTestContext,
    make_tg_message,
):
    ctx = suggestion_context
    created = await ctx.submit.execute(ctx.author, [make_tg_message(text="moderate me")])

    async with ctx.uow.transaction():
        await ctx.suggestion_repo.user_stats(ctx.author.user_id)

    assert await ctx.stats_redis.get(ctx.stats_key) is not None

    async with ctx.uow.transaction():
        await ctx.suggestion_repo.apply_verdict(created.id, SuggestionStatus.ACCEPTED)

    assert await ctx.stats_redis.get(ctx.stats_key) is None

    async with ctx.uow.transaction():
        stats = await ctx.suggestion_repo.user_stats(ctx.author.user_id)

    assert (stats.total, stats.accepted, stats.declined) == (1, 1, 0)


async def test_top_authors_not_cached_when_empty(suggestion_context: SuggestionTestContext):
    ctx = suggestion_context

    async with ctx.uow.transaction():
        assert await ctx.suggestion_repo.top_authors() == []

    assert await ctx.top_authors_redis.get(ctx.top_authors_key) is None


async def test_top_authors_cached_after_commit(
    suggestion_context: SuggestionTestContext,
    make_tg_message,
):
    ctx = suggestion_context
    created = await ctx.submit.execute(ctx.author, [make_tg_message(text="accepted")])

    async with ctx.uow.transaction():
        await ctx.suggestion_repo.apply_verdict(created.id, SuggestionStatus.ACCEPTED)

    async with ctx.uow.transaction():
        expected = await ctx.suggestion_repo.top_authors()

    assert [item.author.user_id for item in expected] == [ctx.author.user_id]
    assert await ctx.top_authors_redis.get(ctx.top_authors_key) == list(expected)


async def test_top_authors_cache_is_not_invalidated_by_new_verdict(
    suggestion_context: SuggestionTestContext,
    make_tg_message,
):
    ctx = suggestion_context
    first = await ctx.submit.execute(ctx.author, [make_tg_message(text="first")])
    second = await ctx.submit.execute(ctx.author, [make_tg_message(text="second")])

    async with ctx.uow.transaction():
        await ctx.suggestion_repo.apply_verdict(first.id, SuggestionStatus.ACCEPTED)

    async with ctx.uow.transaction():
        cached = await ctx.suggestion_repo.top_authors()

    async with ctx.uow.transaction():
        await ctx.suggestion_repo.apply_verdict(second.id, SuggestionStatus.ACCEPTED)

    async with ctx.uow.transaction():
        served_from_cache = await ctx.suggestion_repo.top_authors()

    assert cached[0].stats.accepted == 1
    assert served_from_cache[0].stats.accepted == 1

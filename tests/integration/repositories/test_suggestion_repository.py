from unittest.mock import MagicMock

from core.enums import RenderType
from core.schemas import MediaInfo
from database.dto import SuggestionFullDTO
from database.enums import SuggestionStatus

from ..readers import count_media, load_suggestion
from ..scaffold import BOT_ID, BotStack
from .conftest import RepositoryContext


async def create_suggestion(
    ctx: RepositoryContext,
    *,
    media: list[MediaInfo] | None = None,
    caption: str | None = "caption",
    anonymous: bool = False,
    media_group_id: str | None = None,
    forwarded_from: str | None = None,
) -> SuggestionFullDTO:
    async with ctx.uow.transaction():
        return await ctx.suggestion_repo.create(
            author_id=ctx.test_user_dto.user_id,
            anonymous=anonymous,
            mediainfo=[MediaInfo("photo", "photo-1")] if media is None else media,
            caption=caption,
            media_group_id=media_group_id,
            forwarded_from=forwarded_from,
        )


async def test_create_persists_suggestion_with_media(repository_context: RepositoryContext):
    ctx = repository_context

    created = await create_suggestion(
        ctx,
        media=[MediaInfo("photo", "photo-1"), MediaInfo("video", "video-1")],
        caption="hello",
        media_group_id="album-1",
        forwarded_from="Source Channel",
    )

    assert created.caption == "hello"
    assert created.author_id == ctx.test_user_dto.user_id
    assert created.status is SuggestionStatus.PENDING
    assert created.media_group_id == "album-1"
    assert created.forwarded_from == "Source Channel"
    assert created.render_type is RenderType.MEDIAGROUP
    assert [(media.filetype, media.telegram_file_id) for media in created.media] == [
        ("photo", "photo-1"),
        ("video", "video-1"),
    ]

    row = await load_suggestion(ctx, created.id)

    assert row.bot_id == BOT_ID
    assert await count_media(ctx, created.id) == len(created.media)


async def test_get_by_id_returns_author_and_media(repository_context: RepositoryContext):
    ctx = repository_context

    created = await create_suggestion(ctx, caption="hello")

    async with ctx.uow.transaction():
        found = await ctx.suggestion_repo.get_by_id(created.id)

    assert isinstance(found, SuggestionFullDTO)
    assert found.id == created.id
    assert found.caption == "hello"
    assert found.author.user_id == ctx.test_user_dto.user_id
    assert found.author.username == ctx.test_user_dto.username
    assert [media.filetype for media in found.media] == ["photo"]


async def test_get_by_id_returns_none_for_unknown_id(repository_context: RepositoryContext):
    ctx = repository_context

    async with ctx.uow.transaction():
        assert await ctx.suggestion_repo.get_by_id(999_999) is None


async def test_get_by_id_ignores_foreign_bot(
    repository_context: RepositoryContext,
    bots: BotStack,
    foreign_bot: MagicMock,
):
    ctx = repository_context

    created = await create_suggestion(ctx)

    async with bots.resolver.with_bot(foreign_bot.id), ctx.uow.transaction():
        assert await ctx.suggestion_repo.get_by_id(created.id) is None


async def test_update_persists_changes(repository_context: RepositoryContext):
    ctx = repository_context

    created = await create_suggestion(ctx)

    async with ctx.uow.transaction():
        await ctx.suggestion_repo.update(
            created.id,
            status=SuggestionStatus.ACCEPTED,
            caption="edited",
        )

    row = await load_suggestion(ctx, created.id)

    assert row.status is SuggestionStatus.ACCEPTED
    assert row.caption == "edited"


async def test_update_ignores_foreign_bot(
    repository_context: RepositoryContext,
    bots: BotStack,
    foreign_bot: MagicMock,
):
    ctx = repository_context

    created = await create_suggestion(ctx, caption="intact")

    async with bots.resolver.with_bot(foreign_bot.id), ctx.uow.transaction():
        await ctx.suggestion_repo.update(created.id, caption="hacked")

    row = await load_suggestion(ctx, created.id)

    assert row.caption == "intact"


async def test_save_applies_changed_fields(repository_context: RepositoryContext):
    ctx = repository_context

    created = await create_suggestion(ctx)

    async with ctx.uow.transaction():
        dto = await ctx.suggestion_repo.get_by_id(created.id)
        assert dto is not None
        dto.status = SuggestionStatus.DECLINED
        dto.caption = "changed"
        await ctx.suggestion_repo.save(dto)

    row = await load_suggestion(ctx, created.id)

    assert row.status is SuggestionStatus.DECLINED
    assert row.caption == "changed"


async def test_save_of_untouched_dto_keeps_row_as_is(repository_context: RepositoryContext):
    ctx = repository_context

    created = await create_suggestion(ctx, caption="original")

    async with ctx.uow.transaction():
        dto = await ctx.suggestion_repo.get_by_id(created.id)
        assert dto is not None
        await ctx.suggestion_repo.save(dto)

    row = await load_suggestion(ctx, created.id)

    assert row.caption == "original"
    assert row.status is SuggestionStatus.PENDING


async def test_apply_verdict_moderates_pending_suggestion(repository_context: RepositoryContext):
    ctx = repository_context

    created = await create_suggestion(ctx)

    async with ctx.uow.transaction():
        author_id = await ctx.suggestion_repo.apply_verdict(created.id, SuggestionStatus.ACCEPTED)

    assert author_id == ctx.test_user_dto.user_id
    assert (await load_suggestion(ctx, created.id)).status is SuggestionStatus.ACCEPTED


async def test_apply_verdict_returns_none_when_verdict_exists(
    repository_context: RepositoryContext,
):
    ctx = repository_context

    created = await create_suggestion(ctx)

    async with ctx.uow.transaction():
        await ctx.suggestion_repo.apply_verdict(created.id, SuggestionStatus.ACCEPTED)

    async with ctx.uow.transaction():
        author_id = await ctx.suggestion_repo.apply_verdict(created.id, SuggestionStatus.DECLINED)

    assert author_id is None
    assert (await load_suggestion(ctx, created.id)).status is SuggestionStatus.ACCEPTED


async def test_apply_verdict_returns_none_for_unknown_id(repository_context: RepositoryContext):
    ctx = repository_context

    async with ctx.uow.transaction():
        assert await ctx.suggestion_repo.apply_verdict(999_999, SuggestionStatus.ACCEPTED) is None


async def test_apply_verdict_ignores_foreign_bot(
    repository_context: RepositoryContext,
    bots: BotStack,
    foreign_bot: MagicMock,
):
    ctx = repository_context

    created = await create_suggestion(ctx)

    async with bots.resolver.with_bot(foreign_bot.id), ctx.uow.transaction():
        await ctx.suggestion_repo.apply_verdict(created.id, SuggestionStatus.DECLINED)

    assert (await load_suggestion(ctx, created.id)).status is SuggestionStatus.PENDING


async def test_get_active_ids_returns_only_pending_in_id_order(
    repository_context: RepositoryContext,
):
    ctx = repository_context

    first = await create_suggestion(ctx, caption="first")
    second = await create_suggestion(ctx, caption="second")
    third = await create_suggestion(ctx, caption="third")

    async with ctx.uow.transaction():
        await ctx.suggestion_repo.update(second.id, status=SuggestionStatus.ACCEPTED)

    async with ctx.uow.transaction():
        active_ids = await ctx.suggestion_repo.get_active_ids()

    assert list(active_ids) == [first.id, third.id]


async def test_get_active_ids_respects_limit_and_offset(repository_context: RepositoryContext):
    ctx = repository_context

    suggestions = [await create_suggestion(ctx, caption=f"s{index}") for index in range(3)]

    async with ctx.uow.transaction():
        page = await ctx.suggestion_repo.get_active_ids(limit=1, offset=1)

    assert list(page) == [suggestions[1].id]


async def test_get_active_ids_ignores_foreign_bot(
    repository_context: RepositoryContext,
    bots: BotStack,
    foreign_bot: MagicMock,
):
    ctx = repository_context

    await create_suggestion(ctx)

    async with bots.resolver.with_bot(foreign_bot.id), ctx.uow.transaction():
        assert await ctx.suggestion_repo.get_active_ids() == []


async def test_get_active_by_id_returns_pending_with_author_and_media(
    repository_context: RepositoryContext,
):
    ctx = repository_context

    created = await create_suggestion(ctx, caption="hello")

    async with ctx.uow.transaction():
        found = await ctx.suggestion_repo.get_active_by_id(created.id)

    assert isinstance(found, SuggestionFullDTO)
    assert found.id == created.id
    assert found.caption == "hello"
    assert found.author.user_id == ctx.test_user_dto.user_id
    assert [media.filetype for media in found.media] == ["photo"]


async def test_get_active_by_id_returns_none_when_verdict_exists(
    repository_context: RepositoryContext,
):
    ctx = repository_context

    created = await create_suggestion(ctx)

    async with ctx.uow.transaction():
        await ctx.suggestion_repo.apply_verdict(created.id, SuggestionStatus.ACCEPTED)

    async with ctx.uow.transaction():
        assert await ctx.suggestion_repo.get_active_by_id(created.id) is None


async def test_get_active_by_id_returns_none_for_unknown_id(repository_context: RepositoryContext):
    ctx = repository_context

    async with ctx.uow.transaction():
        assert await ctx.suggestion_repo.get_active_by_id(999_999) is None


async def test_get_active_by_id_ignores_foreign_bot(
    repository_context: RepositoryContext,
    bots: BotStack,
    foreign_bot: MagicMock,
):
    ctx = repository_context

    created = await create_suggestion(ctx)

    async with bots.resolver.with_bot(foreign_bot.id), ctx.uow.transaction():
        assert await ctx.suggestion_repo.get_active_by_id(created.id) is None


async def test_user_stats_counts_by_status(repository_context: RepositoryContext):
    ctx = repository_context

    accepted = await create_suggestion(ctx, caption="accepted")
    declined = await create_suggestion(ctx, caption="declined")
    await create_suggestion(ctx, caption="pending")

    async with ctx.uow.transaction():
        await ctx.suggestion_repo.update(accepted.id, status=SuggestionStatus.ACCEPTED)
        await ctx.suggestion_repo.update(declined.id, status=SuggestionStatus.DECLINED)

    async with ctx.uow.transaction():
        stats = await ctx.suggestion_repo.user_stats(ctx.test_user_dto.user_id)

    assert (stats.total, stats.accepted, stats.declined) == (3, 1, 1)


async def test_user_stats_are_zero_for_user_without_suggestions(
    repository_context: RepositoryContext,
):
    ctx = repository_context

    async with ctx.uow.transaction():
        stats = await ctx.suggestion_repo.user_stats(999_999)

    assert (stats.total, stats.accepted, stats.declined) == (0, 0, 0)


async def test_count_counts_only_current_bot(
    repository_context: RepositoryContext,
    bots: BotStack,
    foreign_bot: MagicMock,
):
    ctx = repository_context

    created = [await create_suggestion(ctx) for _ in range(2)]

    async with ctx.uow.transaction():
        assert await ctx.suggestion_repo.count() == len(created)

    async with bots.resolver.with_bot(foreign_bot.id), ctx.uow.transaction():
        assert await ctx.suggestion_repo.count() == 0


async def test_decline_pending_by_author_declines_only_the_pending_ones(
    repository_context: RepositoryContext,
):
    ctx = repository_context

    first = await create_suggestion(ctx)
    second = await create_suggestion(ctx)
    accepted = await create_suggestion(ctx)

    async with ctx.uow.transaction():
        await ctx.suggestion_repo.apply_verdict(accepted.id, SuggestionStatus.ACCEPTED)
        declined = await ctx.suggestion_repo.decline_pending_by_author(ctx.test_user_dto.user_id)

    assert set(declined) == {first.id, second.id}
    assert (await load_suggestion(ctx, first.id)).status is SuggestionStatus.DECLINED
    assert (await load_suggestion(ctx, second.id)).status is SuggestionStatus.DECLINED
    assert (await load_suggestion(ctx, accepted.id)).status is SuggestionStatus.ACCEPTED


async def test_decline_pending_by_author_returns_nothing_without_pending(
    repository_context: RepositoryContext,
):
    ctx = repository_context

    async with ctx.uow.transaction():
        declined = await ctx.suggestion_repo.decline_pending_by_author(ctx.test_user_dto.user_id)

    assert declined == []


async def test_decline_pending_by_author_ignores_foreign_bot(
    repository_context: RepositoryContext,
    bots: BotStack,
    foreign_bot: MagicMock,
):
    ctx = repository_context
    suggestion = await create_suggestion(ctx)

    async with bots.resolver.with_bot(foreign_bot.id), ctx.uow.transaction():
        declined = await ctx.suggestion_repo.decline_pending_by_author(ctx.test_user_dto.user_id)

    assert declined == []
    assert (await load_suggestion(ctx, suggestion.id)).status is SuggestionStatus.PENDING


async def create_suggestion_for(
    ctx: RepositoryContext,
    author_id: int,
    status: SuggestionStatus = SuggestionStatus.PENDING,
) -> SuggestionFullDTO:
    async with ctx.uow.transaction():
        created = await ctx.suggestion_repo.create(
            author_id=author_id,
            anonymous=False,
            mediainfo=[MediaInfo("photo", "photo-1")],
            caption="caption",
            media_group_id=None,
            forwarded_from=None,
        )

    if status is not SuggestionStatus.PENDING:
        async with ctx.uow.transaction():
            await ctx.suggestion_repo.apply_verdict(created.id, status)

    return created


async def test_top_authors_ranks_by_accepted_then_total(
    repository_context: RepositoryContext,
    user_dto_factory,
):
    ctx = repository_context
    runner_up = user_dto_factory()
    outsider = user_dto_factory()

    async with ctx.uow.transaction():
        await ctx.user_repo.create(runner_up)
        await ctx.user_repo.create(outsider)

    for _ in range(2):
        await create_suggestion_for(ctx, ctx.test_user_dto.user_id, SuggestionStatus.ACCEPTED)
    await create_suggestion_for(ctx, ctx.test_user_dto.user_id, SuggestionStatus.DECLINED)

    await create_suggestion_for(ctx, runner_up.user_id, SuggestionStatus.ACCEPTED)
    await create_suggestion_for(ctx, runner_up.user_id, SuggestionStatus.PENDING)
    await create_suggestion_for(ctx, runner_up.user_id, SuggestionStatus.DECLINED)

    for _ in range(4):
        await create_suggestion_for(ctx, outsider.user_id, SuggestionStatus.PENDING)

    async with ctx.uow.transaction():
        top = await ctx.suggestion_repo.top_authors(limit=10)

    assert [item.author.user_id for item in top] == [
        ctx.test_user_dto.user_id,
        runner_up.user_id,
    ]
    assert [item.stats.model_dump() for item in top] == [
        {"total": 3, "accepted": 2, "declined": 1},
        {"total": 3, "accepted": 1, "declined": 1},
    ]
    assert top[0].author.name == ctx.test_user_dto.name


async def test_top_authors_skips_authors_without_accepted_posts(
    repository_context: RepositoryContext,
    user_dto_factory,
):
    ctx = repository_context
    failed_author = user_dto_factory()

    async with ctx.uow.transaction():
        await ctx.user_repo.create(failed_author)

    await create_suggestion_for(ctx, failed_author.user_id, SuggestionStatus.DECLINED)
    await create_suggestion_for(ctx, failed_author.user_id, SuggestionStatus.PENDING)

    async with ctx.uow.transaction():
        top = await ctx.suggestion_repo.top_authors()

    assert top == []


async def test_top_authors_respects_limit(repository_context: RepositoryContext):
    ctx = repository_context

    await create_suggestion_for(ctx, ctx.test_user_dto.user_id, SuggestionStatus.ACCEPTED)

    async with ctx.uow.transaction():
        top = await ctx.suggestion_repo.top_authors(limit=1)

    assert [item.author.user_id for item in top] == [ctx.test_user_dto.user_id]


async def test_top_authors_ignores_foreign_bot(
    repository_context: RepositoryContext,
    bots: BotStack,
    foreign_bot: MagicMock,
):
    ctx = repository_context

    await create_suggestion_for(ctx, ctx.test_user_dto.user_id, SuggestionStatus.ACCEPTED)

    async with bots.resolver.with_bot(foreign_bot.id), ctx.uow.transaction():
        top = await ctx.suggestion_repo.top_authors()

    assert top == []

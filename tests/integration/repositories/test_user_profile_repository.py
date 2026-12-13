from unittest.mock import MagicMock

from sqlalchemy import delete

from database.enums import UserRole
from database.models import UserBot

from ..readers import load_profile
from ..scaffold import BOT_ID, BotStack
from .conftest import RepositoryContext


async def create_user(ctx: RepositoryContext, *, offset: int = 1) -> int:
    user_id = ctx.test_user_dto.user_id + offset
    user_dto = ctx.test_user_dto.model_copy(
        update={"user_id": user_id, "username": f"profile_user_{offset}"}
    )

    async with ctx.uow.transaction():
        await ctx.user_repo.create(user_dto)

    return user_id


async def create_profile(
    ctx: RepositoryContext,
    *,
    offset: int = 1,
    role: UserRole = UserRole.USER,
    is_bot_blocked: bool = False,
) -> int:
    """Create user with profile."""
    user_id = await create_user(ctx, offset=offset)

    async with ctx.uow.transaction():
        await ctx.profile_repo.create(user_id)

        if role is not UserRole.USER or is_bot_blocked:
            await ctx.profile_repo.update(user_id, role=role, is_bot_blocked=is_bot_blocked)

    return user_id


async def test_create_returns_profile_with_user(repository_context: RepositoryContext):
    ctx = repository_context

    async with ctx.uow.transaction():
        created = await ctx.profile_repo.create(ctx.test_user_dto.user_id)

    assert created.user_id == ctx.test_user_dto.user_id
    assert created.bot_id == BOT_ID
    assert created.role is UserRole.USER
    assert created.is_bot_blocked is False
    assert created.user is not None
    assert created.user.name == ctx.test_user_dto.name

    row = await load_profile(ctx, created.user_id)

    assert row is not None
    assert row.bot_id == BOT_ID


async def test_get_by_id_returns_profile_with_user(repository_context: RepositoryContext):
    ctx = repository_context
    user_id = await create_profile(ctx)

    profile = await ctx.profile_repo.get_by_id(user_id)

    assert profile is not None
    assert profile.user_id == user_id
    assert profile.user is not None
    assert profile.user.username == "profile_user_1"


async def test_get_by_id_returns_none_for_user_without_profile(
    repository_context: RepositoryContext,
):
    ctx = repository_context

    profile = await ctx.profile_repo.get_by_id(ctx.test_user_dto.user_id)

    assert profile is None


async def test_get_by_id_ignores_foreign_bot(
    repository_context: RepositoryContext,
    bots: BotStack,
    foreign_bot: MagicMock,
):
    ctx = repository_context
    user_id = await create_profile(ctx)

    async with bots.resolver.with_bot(foreign_bot.id):
        assert await ctx.profile_repo.get_by_id(user_id) is None
        assert await ctx.profile_repo.count() == 0


async def test_get_or_create_creates_profile_once(repository_context: RepositoryContext):
    ctx = repository_context
    user_id = await create_user(ctx)

    async with ctx.uow.transaction():
        first = await ctx.profile_repo.get_or_create(user_id)

    async with ctx.uow.transaction():
        second = await ctx.profile_repo.get_or_create(user_id)

    assert first.created is True
    assert second.created is False
    assert first.dto.user_id == second.dto.user_id
    assert first.dto.created_at == second.dto.created_at
    assert await ctx.profile_repo.count() == 1


async def test_get_or_create_returns_created_profile(repository_context: RepositoryContext):
    ctx = repository_context
    user_id = await create_user(ctx)

    async with ctx.uow.transaction():
        created = await ctx.profile_repo.get_or_create(user_id)

    assert created.created is True
    assert created.dto.user_id == user_id
    assert created.dto.role is UserRole.USER
    assert created.dto.user is not None


async def test_update_persists_changes(repository_context: RepositoryContext):
    ctx = repository_context
    user_id = await create_profile(ctx)

    async with ctx.uow.transaction():
        await ctx.profile_repo.update(
            user_id,
            role=UserRole.ADMIN,
            is_bot_blocked=True,
            prefer_anonymous=True,
        )

    row = await load_profile(ctx, user_id)

    assert row.role is UserRole.ADMIN
    assert row.is_bot_blocked is True
    assert row.prefer_anonymous is True


async def test_save_persists_the_changed_fields(repository_context: RepositoryContext):
    ctx = repository_context
    user_id = await create_profile(ctx)
    profile = await ctx.profile_repo.get_by_id(user_id)

    if profile is None:  # pragma: no cover - the profile was created just above
        raise AssertionError(f"profile {user_id} is missing")

    async with ctx.uow.transaction():
        profile.role = UserRole.ADMIN
        profile.prefer_anonymous = True
        await ctx.profile_repo.save(profile)

    row = await load_profile(ctx, user_id)

    assert row.role is UserRole.ADMIN
    assert row.prefer_anonymous is True


async def test_save_without_changes_does_not_touch_the_row(
    repository_context: RepositoryContext,
):
    ctx = repository_context
    user_id = await create_profile(ctx)
    profile = await ctx.profile_repo.get_by_id(user_id)

    if profile is None:  # pragma: no cover - the profile was created just above
        raise AssertionError(f"profile {user_id} is missing")

    async with ctx.uow.transaction():
        await ctx.profile_repo.save(profile)

    row = await load_profile(ctx, user_id)

    # any UPDATE would move updated_at: a clean DTO must not issue one
    assert row.updated_at == profile.updated_at


async def test_update_ignores_foreign_bot(
    repository_context: RepositoryContext,
    bots: BotStack,
    foreign_bot: MagicMock,
):
    ctx = repository_context
    user_id = await create_profile(ctx)

    async with bots.resolver.with_bot(foreign_bot.id), ctx.uow.transaction():
        await ctx.profile_repo.update(user_id, role=UserRole.BANNED)

    row = await load_profile(ctx, user_id)

    assert row.role is UserRole.USER


async def test_mark_bot_blocked_flags_only_the_given_users(
    repository_context: RepositoryContext,
):
    ctx = repository_context
    blocked_id = await create_profile(ctx, offset=1)
    untouched_id = await create_profile(ctx, offset=2)

    async with ctx.uow.transaction():
        await ctx.profile_repo.mark_bot_blocked([blocked_id])

    blocked = await load_profile(ctx, blocked_id)
    untouched = await load_profile(ctx, untouched_id)

    assert blocked.is_bot_blocked is True
    assert untouched.is_bot_blocked is False


async def test_mark_bot_blocked_without_users_keeps_the_rows(
    repository_context: RepositoryContext,
):
    ctx = repository_context
    user_id = await create_profile(ctx)

    async with ctx.uow.transaction():
        await ctx.profile_repo.mark_bot_blocked([])

    row = await load_profile(ctx, user_id)

    assert row.is_bot_blocked is False


async def test_mark_bot_blocked_ignores_foreign_bot(
    repository_context: RepositoryContext,
    bots: BotStack,
    foreign_bot: MagicMock,
):
    ctx = repository_context
    user_id = await create_profile(ctx)

    async with bots.resolver.with_bot(foreign_bot.id), ctx.uow.transaction():
        await ctx.profile_repo.mark_bot_blocked([user_id])

    row = await load_profile(ctx, user_id)

    assert row.is_bot_blocked is False


async def test_get_many_pages_and_orders(repository_context: RepositoryContext):
    ctx = repository_context
    user_ids = [await create_profile(ctx, offset=offset) for offset in (1, 2, 3)]

    first_page = await ctx.profile_repo.get_many(limit=2)
    second_page = await ctx.profile_repo.get_many(limit=2, offset=2)
    reversed_page = await ctx.profile_repo.get_many(order_desc=True)

    assert [profile.user_id for profile in first_page] == user_ids[:2]
    assert [profile.user_id for profile in second_page] == user_ids[2:]
    assert [profile.user_id for profile in reversed_page] == user_ids[::-1]


async def test_get_many_filters_by_role(repository_context: RepositoryContext):
    ctx = repository_context
    admin_id = await create_profile(ctx, offset=1, role=UserRole.ADMIN)
    await create_profile(ctx, offset=2)

    admins = await ctx.profile_repo.get_many(role=UserRole.ADMIN)

    assert [profile.user_id for profile in admins] == [admin_id]


async def test_get_many_filters_by_bot_blocked(repository_context: RepositoryContext):
    ctx = repository_context
    blocked_id = await create_profile(ctx, offset=1, is_bot_blocked=True)
    await create_profile(ctx, offset=2)

    blocked = await ctx.profile_repo.get_many(bot_blocked=True)

    assert [profile.user_id for profile in blocked] == [blocked_id]


async def test_get_active_skips_banned_and_blocked(repository_context: RepositoryContext):
    ctx = repository_context
    active_id = await create_profile(ctx, offset=1)
    await create_profile(ctx, offset=2, role=UserRole.BANNED)
    await create_profile(ctx, offset=3, is_bot_blocked=True)

    active = await ctx.profile_repo.get_active()

    assert [profile.user_id for profile in active] == [active_id]


async def test_get_admins(repository_context: RepositoryContext):
    ctx = repository_context
    admin_id = await create_profile(ctx, offset=1, role=UserRole.ADMIN)
    await create_profile(ctx, offset=2)

    admins = await ctx.profile_repo.get_admins()

    assert [profile.user_id for profile in admins] == [admin_id]
    assert admins[0].user is not None
    assert admins[0].user.user_id == admin_id


async def test_get_banned(repository_context: RepositoryContext):
    ctx = repository_context
    banned_id = await create_profile(ctx, offset=1, role=UserRole.BANNED)
    await create_profile(ctx, offset=2)

    banned = await ctx.profile_repo.get_banned()

    assert [profile.user_id for profile in banned] == [banned_id]


async def test_demote_admins_keeps_owner(repository_context: RepositoryContext):
    ctx = repository_context

    async with ctx.uow.transaction():
        await ctx.profile_repo.create(ctx.owner_id)
        await ctx.profile_repo.update(ctx.owner_id, role=UserRole.ADMIN)

    admin_id = await create_profile(ctx, offset=1, role=UserRole.ADMIN)
    user_id = await create_profile(ctx, offset=2)

    async with ctx.uow.transaction():
        demoted = await ctx.profile_repo.demote_admins()

    assert list(demoted) == [admin_id]
    assert (await load_profile(ctx, ctx.owner_id)).role is UserRole.ADMIN
    assert (await load_profile(ctx, admin_id)).role is UserRole.USER
    assert (await load_profile(ctx, user_id)).role is UserRole.USER


async def test_demote_admins_without_userbot_row_demotes_nobody(
    repository_context: RepositoryContext,
):
    ctx = repository_context
    admin_id = await create_profile(ctx, offset=1, role=UserRole.ADMIN)

    async with ctx.session_maker() as session:
        await session.execute(delete(UserBot))
        await session.commit()

    async with ctx.uow.transaction():
        demoted = await ctx.profile_repo.demote_admins()

    assert list(demoted) == []
    assert (await load_profile(ctx, admin_id)).role is UserRole.ADMIN


async def test_counts_report_only_current_bot(repository_context: RepositoryContext):
    ctx = repository_context
    active_ids = [await create_profile(ctx, offset=1), await create_profile(ctx, offset=2)]
    admin_ids = [await create_profile(ctx, offset=3, role=UserRole.ADMIN)]
    banned_ids = [await create_profile(ctx, offset=4, role=UserRole.BANNED)]
    blocked_ids = [await create_profile(ctx, offset=5, is_bot_blocked=True)]

    assert await ctx.profile_repo.count() == len(active_ids + admin_ids + banned_ids + blocked_ids)
    assert await ctx.profile_repo.active_count() == len(active_ids + admin_ids)
    assert await ctx.profile_repo.admins_count() == len(admin_ids)
    assert await ctx.profile_repo.banned_count() == len(banned_ids)


async def test_get_active_ids_paginates(repository_context: RepositoryContext):
    ctx = repository_context
    user_ids = [await create_profile(ctx, offset=offset) for offset in (1, 2, 3)]
    await create_profile(ctx, offset=4, role=UserRole.BANNED)
    await create_profile(ctx, offset=5, is_bot_blocked=True)

    first_page = await ctx.profile_repo.get_active_ids(after_id=None, limit=2)
    second_page = await ctx.profile_repo.get_active_ids(after_id=user_ids[1], limit=2)

    assert first_page == user_ids[:2]
    assert second_page == [user_ids[2]]


async def test_bot_user_stats_counts_by_role(repository_context: RepositoryContext):
    ctx = repository_context
    plain_ids = [await create_profile(ctx, offset=1), await create_profile(ctx, offset=2)]
    admin_ids = [await create_profile(ctx, offset=3, role=UserRole.ADMIN)]
    banned_ids = [await create_profile(ctx, offset=4, role=UserRole.BANNED)]
    blocked_ids = [await create_profile(ctx, offset=5, is_bot_blocked=True)]

    stats = await ctx.profile_repo.bot_user_stats()

    assert stats.users_total == len(plain_ids + admin_ids + banned_ids + blocked_ids)
    assert stats.users == len(plain_ids + blocked_ids)
    assert stats.admins == len(admin_ids)
    assert stats.banned == len(banned_ids)
    assert stats.bot_blocked == len(blocked_ids)

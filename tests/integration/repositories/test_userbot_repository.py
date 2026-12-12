from database.dto import UserBotDTO

from ..scaffold import BOT_ID, BOT_TOKEN, BOT_USERNAME, CHANNEL_ID, CHANNEL_NAME
from .conftest import RepositoryContext

NEW_BOT_ID = BOT_ID + 5


async def test_create_persists_the_userbot(repository_context: RepositoryContext):
    ctx = repository_context

    async with ctx.uow.transaction():
        created = await ctx.userbot_repo.create(
            token=BOT_TOKEN,
            bot_id=NEW_BOT_ID,
            username=BOT_USERNAME,
            owner_id=ctx.owner_id,
            channel_id=CHANNEL_ID,
            channel_name=CHANNEL_NAME,
        )

    assert isinstance(created, UserBotDTO)
    assert created.bot_id == NEW_BOT_ID
    assert created.owner_id == ctx.owner_id
    assert created.token.get_secret_value() == BOT_TOKEN


async def test_create_is_idempotent_by_bot_id(repository_context: RepositoryContext):
    ctx = repository_context

    async with ctx.uow.transaction():
        await ctx.userbot_repo.create(
            token=BOT_TOKEN,
            bot_id=NEW_BOT_ID,
            username=BOT_USERNAME,
            owner_id=ctx.owner_id,
            channel_id=CHANNEL_ID,
            channel_name=CHANNEL_NAME,
        )

    async with ctx.uow.transaction():
        duplicate = await ctx.userbot_repo.create(
            token=f"{BOT_TOKEN}0",
            bot_id=NEW_BOT_ID,
            username="another_username",
            owner_id=ctx.owner_id,
            channel_id=CHANNEL_ID,
            channel_name=CHANNEL_NAME,
        )

    assert duplicate is None


async def test_deactivate_switches_the_flag_off(repository_context: RepositoryContext):
    ctx = repository_context

    deactivated = await ctx.userbot_repo.deactivate(BOT_ID)

    assert deactivated is not None
    assert deactivated.active is False
    assert (await ctx.userbot_repo.get(BOT_ID)).active is False


async def test_deactivate_leaves_inactive_bot_untouched(repository_context: RepositoryContext):
    ctx = repository_context
    async with ctx.uow.transaction():
        await ctx.userbot_repo.update(BOT_ID, active=False)

    assert await ctx.userbot_repo.deactivate(BOT_ID) is None
    assert (await ctx.userbot_repo.get(BOT_ID)).active is False


async def test_deactivate_of_missing_bot(repository_context: RepositoryContext):
    ctx = repository_context

    assert await ctx.userbot_repo.deactivate(BOT_ID + 1) is None


async def test_activate_switches_the_flag_on(repository_context: RepositoryContext):
    ctx = repository_context
    async with ctx.uow.transaction():
        await ctx.userbot_repo.update(BOT_ID, active=False)

    activated = await ctx.userbot_repo.activate(BOT_ID)

    assert activated is not None
    assert activated.active is True
    assert (await ctx.userbot_repo.get(BOT_ID)).active is True


async def test_activate_leaves_active_bot_untouched(repository_context: RepositoryContext):
    ctx = repository_context

    assert await ctx.userbot_repo.activate(BOT_ID) is None
    assert (await ctx.userbot_repo.get(BOT_ID)).active is True


async def test_activate_leaves_banned_bot_untouched(repository_context: RepositoryContext):
    ctx = repository_context
    async with ctx.uow.transaction():
        await ctx.userbot_repo.update(BOT_ID, active=False, banned=True)

    assert await ctx.userbot_repo.activate(BOT_ID) is None
    assert (await ctx.userbot_repo.get(BOT_ID)).active is False


async def test_activate_of_missing_bot(repository_context: RepositoryContext):
    ctx = repository_context

    assert await ctx.userbot_repo.activate(BOT_ID + 1) is None

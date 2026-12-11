from unittest.mock import MagicMock

import pytest
from sqlalchemy import select

from core.exceptions import InvalidPostEmojiError, UserbotBanned, UserbotNotFoundError
from database.models import UserBot

from ..scaffold import BOT_ID
from .conftest import ManagementContext

EMOJI = "🔥"
CUSTOM_EMOJI = '<tg-emoji emoji-id="5368324170671202286">🔥</tg-emoji>'


async def stored_emoji(ctx: ManagementContext) -> str | None:
    async with ctx.session_maker() as session:
        row = await session.scalar(select(UserBot).where(UserBot.bot_id == BOT_ID))
    return row.post_emoji


async def test_stores_emoji(
    management_context: ManagementContext,
    tg_bot: MagicMock,
):
    ctx = management_context

    result = await ctx.update_emoji.execute(ctx.owner, BOT_ID, EMOJI)

    assert result.post_emoji == EMOJI
    stored = await ctx.userbot_service.get(BOT_ID)
    assert stored.post_emoji == EMOJI
    assert await stored_emoji(ctx) == EMOJI

    tg_bot.send_message.assert_not_called()


async def test_reset_to_default(management_context: ManagementContext):
    ctx = management_context
    await ctx.update_emoji.execute(ctx.owner, BOT_ID, EMOJI)

    result = await ctx.update_emoji.execute(ctx.owner, BOT_ID, None)

    assert result.post_emoji is None
    assert await stored_emoji(ctx) is None


@pytest.mark.parametrize(
    "raw_emoji",
    [CUSTOM_EMOJI, "<b>🔥</b>", "🔥 & 💬", '<tg-emoji emoji-id="123">🔥</b>'],
)
async def test_unsupported_input_is_rejected(
    management_context: ManagementContext,
    raw_emoji: str,
):
    ctx = management_context

    with pytest.raises(InvalidPostEmojiError):
        await ctx.update_emoji.execute(ctx.owner, BOT_ID, raw_emoji)

    assert await stored_emoji(ctx) is None


async def test_userbot_not_found(management_context: ManagementContext):
    ctx = management_context

    with pytest.raises(UserbotNotFoundError):
        await ctx.update_emoji.execute(ctx.owner, BOT_ID + 1, EMOJI)


async def test_banned_userbot(management_context: ManagementContext):
    ctx = management_context
    async with ctx.uow.transaction():
        await ctx.userbot_service.update(BOT_ID, banned=True)

    with pytest.raises(UserbotBanned):
        await ctx.update_emoji.execute(ctx.owner, BOT_ID, EMOJI)

    assert await stored_emoji(ctx) is None


async def test_rejects_foreign_user(management_context: ManagementContext):
    ctx = management_context

    with pytest.raises(UserbotNotFoundError):
        await ctx.update_emoji.execute(ctx.stranger, BOT_ID, EMOJI)

    assert await stored_emoji(ctx) is None

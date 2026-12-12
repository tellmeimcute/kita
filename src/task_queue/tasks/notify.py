import asyncio

from aiogram.types import Message
from aiogram.utils.i18n import I18n
from dishka.integrations.taskiq import FromDishka, inject
from loguru import logger

from database.dto import UserBotDTO
from interfaces import (
    MessageNotifierProtocol,
    SuggestionNotifierProtocol,
    SuggestionRepositoryProtocol,
    UserProfileRepositoryProtocol,
    UserRepositoryProtocol,
)
from task_queue.broker import get_broker
from utils.suggestion_utils import SuggestionUtils

broker = get_broker()


@broker.task
@inject(patch_module=True)
async def admin_notify_new_suggestion(
    bot_id: int,
    suggestion_id: int,
    profile_repo: FromDishka[UserProfileRepositoryProtocol],
    notifier: FromDishka[MessageNotifierProtocol],
    suggestion_utils: FromDishka[SuggestionUtils],
    suggestion_repo: FromDishka[SuggestionRepositoryProtocol],
    i18n: FromDishka[I18n],
):
    admin_profiles = await profile_repo.get_admins()
    suggestion = await suggestion_repo.get_by_id(suggestion_id)
    if suggestion is None:
        logger.warning("Suggestion {} is gone, nothing to notify admins about", suggestion_id)
        return

    with i18n.context():
        for profile in admin_profiles:
            if profile.user is None:
                logger.warning("Admin profile {} has no user, skipping", profile.user_id)
                continue

            with i18n.use_locale(profile.user.language_code):
                i18n_kwargs = suggestion_utils.get_i18n_kwargs(suggestion)
                await notifier.send_text(profile.user, "suggestion_notify_admin_new", i18n_kwargs)
                await asyncio.sleep(0.1)


@broker.task
@inject(patch_module=True)
async def suggestion_accepted(
    bot_id: int,
    suggestion_id: int,
    userbot: FromDishka[UserBotDTO],
    notifier: FromDishka[MessageNotifierProtocol],
    suggestion_notifier: FromDishka[SuggestionNotifierProtocol],
    suggestion_repo: FromDishka[SuggestionRepositoryProtocol],
    i18n: FromDishka[I18n],
):
    suggestion = await suggestion_repo.get_by_id(suggestion_id)
    if suggestion is None or userbot.channel_id is None:
        logger.warning("Suggestion {} or the channel of the userbot is gone", suggestion_id)
        return

    post_url = None

    with i18n.context():
        channel_post = await suggestion_notifier.send_suggestion(userbot.channel_id, suggestion)

        if isinstance(channel_post, list):
            channel_post = channel_post[0]
        if isinstance(channel_post, Message):
            post_url = channel_post.get_url()

        with i18n.use_locale(suggestion.author.language_code):
            await notifier.send_text(
                suggestion.author,
                "notify_author_suggestion_posted",
                i18n_kwargs={"post_url": post_url or userbot.bot_url},
            )


@broker.task
@inject(patch_module=True)
async def admin_notify_new_user(
    bot_id: int,
    new_user_id: int,
    userbot: FromDishka[UserBotDTO],
    notifier: FromDishka[MessageNotifierProtocol],
    user_repo: FromDishka[UserRepositoryProtocol],
    i18n: FromDishka[I18n],
):
    admin = await user_repo.get_by_id(userbot.owner_id)
    new_user = await user_repo.get_by_id(new_user_id)
    if admin is None or new_user is None:
        logger.warning("Cannot notify admins about {}: owner or user is gone", new_user_id)
        return

    with i18n.context(), i18n.use_locale(admin.language_code):
        i18n_kwargs = dict(new_user_dto=new_user.to_i18n_kwargs())
        await notifier.send_text(admin, "new_user_registered", i18n_kwargs=i18n_kwargs)

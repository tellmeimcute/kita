from aiogram.types import CallbackQuery, Message
from aiogram_dialog import DialogManager
from aiogram_dialog.widgets.input import MessageInput
from aiogram_dialog.widgets.kbd import Button, Select
from dishka import FromDishka
from dishka.integrations.aiogram_dialog import inject
from loguru import logger

from core.consts import DEFAULT_POST_EMOJI
from core.exceptions import UserbotBanned, UserbotError, UserbotNotFoundError
from core.i18n_translator import Translator
from database.dto import UserDTO
from interfaces import MessageNotifierProtocol
from ui.state_groups import UserBotSelectSG
from usecases import (
    UserbotActivateUseCase,
    UserbotDeactivateUseCase,
    UserbotDemoteAdminsUseCase,
    UserbotSelectUseCase,
    UserbotUpdateChannelUseCase,
    UserbotUpdateEmojiUseCase,
    UserbotUpdateTokenUseCase,
)
from utils.post_emoji import has_custom_emoji, sanitize_post_emoji


@inject
async def on_bot_selected(
    callback: CallbackQuery,
    widget: Select,
    manager: DialogManager,
    item_id: str,
    tl: FromDishka[Translator],
    select_userbot: FromDishka[UserbotSelectUseCase],
):
    user_dto: UserDTO = manager.middleware_data["user_dto"]
    bot_id = int(item_id)

    try:
        await select_userbot.execute(user_dto, bot_id)
    except UserbotError as e:
        return await callback.answer(tl.translate(e.error_key))

    manager.dialog_data.update(selected_bot_id=bot_id)
    return await manager.switch_to(UserBotSelectSG.moderation)


@inject
async def userbot_set_active(
    callback: CallbackQuery,
    widget: Button,
    manager: DialogManager,
    tl: FromDishka[Translator],
    activate: FromDishka[UserbotActivateUseCase],
):
    user_dto: UserDTO = manager.middleware_data["user_dto"]
    bot_id = manager.dialog_data["selected_bot_id"]

    try:
        await activate.execute(user_dto, int(bot_id))
    except UserbotError as e:
        await callback.answer(tl.translate(e.error_key))

    return await manager.switch_to(UserBotSelectSG.moderation)


@inject
async def userbot_set_inactive(
    callback: CallbackQuery,
    widget: Button,
    manager: DialogManager,
    tl: FromDishka[Translator],
    deactivate: FromDishka[UserbotDeactivateUseCase],
):
    user_dto: UserDTO = manager.middleware_data["user_dto"]
    bot_id = manager.dialog_data["selected_bot_id"]

    try:
        await deactivate.execute(user_dto, int(bot_id))
    except UserbotError as e:
        await callback.answer(tl.translate(e.error_key))

    return await manager.switch_to(UserBotSelectSG.moderation)


@inject
async def userbot_update_token(
    message: Message,
    message_input: MessageInput,
    manager: DialogManager,
    update_token: FromDishka[UserbotUpdateTokenUseCase],
    notifier: FromDishka[MessageNotifierProtocol],
):
    try:
        await message.delete()
    except Exception:
        logger.exception("Token message delete failed")

    user_dto: UserDTO = manager.middleware_data["user_dto"]
    bot_id = manager.dialog_data["selected_bot_id"]

    try:
        await update_token.execute(user_dto, int(bot_id), message.text)
    except (UserbotNotFoundError, UserbotBanned) as e:
        return await notifier.send_text(user_dto, e.error_key)
    except UserbotError as e:
        manager.dialog_data["something_wrong"] = e.error_key
        return None

    await notifier.send_text(user_dto, "userbot_token_updated")

    await manager.switch_to(UserBotSelectSG.moderation)


@inject
async def userbot_update_channel(
    message: Message,
    message_input: MessageInput,
    manager: DialogManager,
    update_channel: FromDishka[UserbotUpdateChannelUseCase],
    notifier: FromDishka[MessageNotifierProtocol],
):
    user_dto: UserDTO = manager.middleware_data["user_dto"]
    bot_id = manager.dialog_data["selected_bot_id"]

    try:
        await update_channel.execute(user_dto, int(bot_id), message.text)
    except (UserbotNotFoundError, UserbotBanned) as e:
        return await notifier.send_text(user_dto, e.error_key)
    except UserbotError as e:
        manager.dialog_data["something_wrong"] = e.error_key
        return None

    await notifier.send_text(user_dto, "userbot_channel_updated")

    await manager.switch_to(UserBotSelectSG.moderation)


@inject
async def userbot_update_emoji(
    message: Message,
    message_input: MessageInput,
    manager: DialogManager,
    update_emoji: FromDishka[UserbotUpdateEmojiUseCase],
    notifier: FromDishka[MessageNotifierProtocol],
):
    try:
        await message.delete()
    except Exception:
        logger.exception("Signature message delete failed")

    user_dto: UserDTO = manager.middleware_data["user_dto"]
    bot_id = manager.dialog_data["selected_bot_id"]

    raw_emoji = message.text
    if not raw_emoji or not raw_emoji.strip() or raw_emoji.startswith("/"):
        manager.dialog_data["something_wrong"] = "userbot_emoji_invalid"
        return None

    try:
        userbot = await update_emoji.execute(user_dto, int(bot_id), raw_emoji)
    except (UserbotNotFoundError, UserbotBanned) as e:
        return await notifier.send_text(user_dto, e.error_key)
    except UserbotError as e:
        manager.dialog_data["something_wrong"] = e.error_key
        return None

    emoji = sanitize_post_emoji(userbot.post_emoji)
    if has_custom_emoji(message):
        await notifier.send_text(user_dto, "userbot_emoji_premium_ignored", {"emoji": emoji})
    else:
        await notifier.send_text(user_dto, "userbot_emoji_updated", {"emoji": emoji})

    await manager.switch_to(UserBotSelectSG.moderation)


@inject
async def userbot_reset_emoji(
    callback: CallbackQuery,
    widget: Button,
    manager: DialogManager,
    update_emoji: FromDishka[UserbotUpdateEmojiUseCase],
    notifier: FromDishka[MessageNotifierProtocol],
    tl: FromDishka[Translator],
):
    user_dto: UserDTO = manager.middleware_data["user_dto"]
    bot_id = manager.dialog_data["selected_bot_id"]

    try:
        await update_emoji.execute(user_dto, int(bot_id), None)
    except (UserbotNotFoundError, UserbotBanned) as e:
        return await notifier.send_text(user_dto, e.error_key)
    except UserbotError as e:
        return await callback.answer(tl.translate(e.error_key))

    await notifier.send_text(user_dto, "userbot_emoji_reset", {"emoji": DEFAULT_POST_EMOJI})

    await manager.switch_to(UserBotSelectSG.moderation)


@inject
async def userbot_demote_admins(
    callback: CallbackQuery,
    widget: Button,
    manager: DialogManager,
    demote_admins: FromDishka[UserbotDemoteAdminsUseCase],
    tl: FromDishka[Translator],
):
    user_dto: UserDTO = manager.middleware_data["user_dto"]
    bot_id = manager.dialog_data["selected_bot_id"]

    try:
        await demote_admins.execute(user_dto, int(bot_id))
    except UserbotError as e:
        await callback.answer(tl.translate(e.error_key))
    else:
        await callback.answer(tl.translate("userbot_admins_demoted"))

    return await manager.switch_to(UserBotSelectSG.moderation)

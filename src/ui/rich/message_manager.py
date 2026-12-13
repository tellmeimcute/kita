from typing import TypeGuard, cast

from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    UNSET_PARSE_MODE,
    InlineKeyboardMarkup,
    InputRichBlockCollage,
    InputRichBlockSlideshow,
    InputRichBlockUnion,
    InputRichMessage,
    Message,
)
from aiogram_dialog.api.entities import MarkupVariant, NewMessage, OldMessage
from aiogram_dialog.manager.message_manager import MessageManager
from loguru import logger

from .buttons import build_button_blocks
from .entities import RichNewMessage
from .html_blocks import html_to_blocks

_HTML_PARSE_MODES = (UNSET_PARSE_MODE, ParseMode.HTML)
_MEDIA_BLOCK_TYPES = frozenset({"animation", "audio", "document", "photo", "video", "voice_note"})
_CONTAINER_BLOCK_TYPES = frozenset({"collage", "slideshow"})
_CONTAINER_MIN_BLOCKS = 2


def _media_file_id(block: InputRichBlockUnion) -> str:
    media = getattr(block, block.type.value)
    return cast(str, media.media)


def _drop_media_blocks(
    blocks: list[InputRichBlockUnion],
) -> tuple[list[InputRichBlockUnion], list[str]]:
    kept: list[InputRichBlockUnion] = []
    file_ids: list[str] = []
    for block in blocks:
        block_type: str = block.type.value
        if block_type in _MEDIA_BLOCK_TYPES:
            file_ids.append(_media_file_id(block))
            continue
        if block_type in _CONTAINER_BLOCK_TYPES:
            container = cast(InputRichBlockSlideshow | InputRichBlockCollage, block)
            children, child_ids = _drop_media_blocks(container.blocks)
            file_ids.extend(child_ids)
            if not child_ids:
                kept.append(block)
            elif len(children) < _CONTAINER_MIN_BLOCKS:
                kept.extend(children)
            else:
                kept.append(block.model_copy(update={"blocks": children}))
            continue
        kept.append(block)
    return kept, file_ids


def _degraded_rich_message(
    message: InputRichMessage,
    err: TelegramBadRequest,
) -> InputRichMessage | None:
    blocks, file_ids = _drop_media_blocks(list(message.blocks or []))
    if not file_ids:
        return None
    logger.warning(
        "Rich message was rejected with media {} ({}), retrying without media",
        file_ids,
        err.message,
    )
    return message.model_copy(update={"blocks": blocks})


class RichMessageManager(MessageManager):
    def __init__(self, disable_notification: bool = True) -> None:
        self.disable_notification = disable_notification

    async def send_message(self, bot: Bot, new_message: NewMessage) -> Message:
        rich = self._resolve_rich(new_message)
        if rich is not None:
            message, reply_markup = rich
            try:
                return await self._send_rich(bot, new_message, message, reply_markup)
            except TelegramBadRequest as err:
                degraded = _degraded_rich_message(message, err)
                if degraded is None:
                    raise
                return await self._send_rich(bot, new_message, degraded, reply_markup)
        return await super().send_message(bot, new_message)

    async def _send_rich(
        self,
        bot: Bot,
        new_message: NewMessage,
        message: InputRichMessage,
        reply_markup: MarkupVariant | None,
    ) -> Message:
        return await bot.send_rich_message(
            chat_id=new_message.chat.id,
            rich_message=message,
            message_thread_id=new_message.thread_id,
            business_connection_id=new_message.business_connection_id,
            reply_markup=reply_markup,
            protect_content=new_message.protect_content,
            disable_notification=self.disable_notification,
        )

    async def edit_text(
        self,
        bot: Bot,
        new_message: NewMessage,
        old_message: OldMessage,
    ) -> Message:
        rich = self._resolve_rich(new_message)
        try:
            if rich is not None:
                message, reply_markup = rich
                edited = await bot.edit_message_text(
                    message_id=old_message.message_id,
                    chat_id=old_message.chat.id,
                    business_connection_id=new_message.business_connection_id,
                    rich_message=message,
                    reply_markup=cast(InlineKeyboardMarkup | None, reply_markup),
                )
            else:
                edited = await bot.edit_message_text(
                    message_id=old_message.message_id,
                    chat_id=old_message.chat.id,
                    business_connection_id=new_message.business_connection_id,
                    text=new_message.text,
                    parse_mode=new_message.parse_mode,
                    link_preview_options=new_message.link_preview_options,
                    reply_markup=cast(InlineKeyboardMarkup | None, new_message.reply_markup),
                )
        except TelegramBadRequest as err:
            if "message is not modified" in err.message:
                raise
            logger.warning("Message edit failed ({}), replacing the message", err)
            await self.remove_message_safe(bot, old_message, new_message)
            return await self.send_message(bot, new_message)

        return cast(Message, edited)

    async def remove_inline_kbd(
        self,
        bot: Bot,
        old_message: OldMessage | None,
    ) -> Message | None:
        if old_message is None:
            return None
        if old_message.business_connection_id:
            return await super().remove_inline_kbd(bot, old_message)
        logger.debug(
            "deleting msg {} in {} instead of removing its keyboard: because rich btns",
            old_message.message_id,
            old_message.chat.id,
        )
        try:
            await bot.delete_message(
                chat_id=old_message.chat.id,
                message_id=old_message.message_id,
            )
        except TelegramBadRequest as err:
            if "message to delete not found" in err.message:
                return None
            if "message can't be deleted" not in err.message:
                raise
            return None
        return None

    def _resolve_rich(
        self,
        new_message: NewMessage,
    ) -> tuple[InputRichMessage, MarkupVariant | None] | None:
        if new_message.media is not None:
            return None

        if self._is_rich(new_message) and (rich := new_message.rich_message) is not None:
            return rich, new_message.reply_markup

        if not new_message.text:
            return None
        if new_message.parse_mode not in _HTML_PARSE_MODES:
            return None

        blocks = html_to_blocks(new_message.text)
        button_blocks = build_button_blocks(new_message.reply_markup)
        if button_blocks:
            blocks = [*blocks, *button_blocks]

        if not blocks:
            return None
        return InputRichMessage(blocks=blocks), None if button_blocks else new_message.reply_markup

    @staticmethod
    def _is_rich(new_message: NewMessage) -> TypeGuard[RichNewMessage]:
        return (
            isinstance(new_message, RichNewMessage)
            and new_message.rich_message is not None
            and new_message.media is None
        )

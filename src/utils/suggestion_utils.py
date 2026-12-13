from typing import Any, cast

from aiogram.utils.media_group import MediaGroupBuilder

from core.consts import POST_AUTHOR_LIMIT
from core.html import quote
from core.i18n_translator import Translator
from database.dto import SuggestionFullDTO, UserBotDTO
from utils.post_emoji import sanitize_post_emoji
from utils.text_limits import truncate_utf16


SENDABLE_FILE_TYPES = {"animation": "document"}


class SuggestionUtils:
    __slots__ = (
        "_userbot_dto",
        "_translator",
    )

    def __init__(
        self,
        userbot_dto: UserBotDTO,
        translator: Translator,
    ):
        self._userbot_dto = userbot_dto
        self._translator = translator

    def _get_verdict(self, suggestion_dto: SuggestionFullDTO):
        status = suggestion_dto.status.value
        i18n_key = f"suggestion_status_{status}".lower()
        return self._translator.translate(i18n_key)

    def _get_author_plus_origin(self, dto: SuggestionFullDTO):
        author_name = "Anonymous" if dto.anonymous else dto.author.name

        i18n_kwargs = dict(author_name=author_name, forwarded_from=dto.forwarded_from)
        return self._translator.i18n_text(i18n_key="author_plus_origin", i18n_kwargs=i18n_kwargs)

    def get_input_media(self, dto: SuggestionFullDTO, i18n_key: str, i18n_kwargs: dict):
        caption = self._translator.i18n_text(i18n_key, i18n_kwargs)
        mediagroup = MediaGroupBuilder(caption=caption)
        for media in dto.media:
            filetype = SENDABLE_FILE_TYPES.get(media.filetype, media.filetype)
            mediagroup.add(type=cast(Any, filetype), media=media.telegram_file_id)
        return mediagroup.build()

    def get_i18n_kwargs(self, dto: SuggestionFullDTO):
        verdict = self._get_verdict(dto)

        author_string = "Anonymous" if dto.anonymous else dto.author.name
        if dto.forwarded_from:
            author_string = self._get_author_plus_origin(dto)

        i18n_kwargs = dto.to_i18n_kwargs()
        i18n_kwargs.update(
            author_string=quote(truncate_utf16(author_string, POST_AUTHOR_LIMIT)),
            verdict=verdict,
            bot_url=self._userbot_dto.bot_url,
            emoji=sanitize_post_emoji(self._userbot_dto.post_emoji),
        )

        return i18n_kwargs

from collections.abc import Sequence

from aiogram.types import Message
from loguru import logger

from core.consts import SUGGESTION_CAPTION_LIMIT, SUGGESTION_TEXT_LIMIT
from core.exceptions import UnsupportedPayload
from database.dto import SuggestionFullDTO, UserDTO
from events import SuggestionCreated
from interfaces import (
    BotContextProtocol,
    EventBusProtocol,
    SuggestionRepositoryProtocol,
    UnitOfWorkProtocol,
)
from interfaces.mixins import BotMixin
from utils.message_parser import MessageParser
from utils.text_limits import utf16_length


class SubmitSuggestionUseCase(BotMixin):
    __slots__ = ("_uow", "_suggestions", "_parser", "_events")

    def __init__(
        self,
        bot_context: BotContextProtocol,
        uow: UnitOfWorkProtocol,
        suggestion_repo: SuggestionRepositoryProtocol,
        parser: MessageParser,
        events: EventBusProtocol,
    ):
        super().__init__(bot_context)
        self._uow = uow
        self._suggestions = suggestion_repo
        self._parser = parser
        self._events = events

    async def execute(
        self,
        author_dto: UserDTO,
        album: Sequence[Message],
        anonymous: bool = False,
    ) -> SuggestionFullDTO:
        first_msg = album[0]
        caption = first_msg.caption or first_msg.text
        media_group_id = first_msg.media_group_id
        forwarded_from = self._parser.parse_forward_origin(first_msg)
        media_info = [info for msg in album if (info := self._parser.parse_media(msg))]

        self._validate(caption, media_info)

        async with self._uow.transaction():
            created = await self._suggestions.create(
                author_id=author_dto.user_id,
                anonymous=anonymous,
                mediainfo=media_info,
                caption=caption,
                media_group_id=media_group_id,
                forwarded_from=forwarded_from,
            )

            await self._events.publish(
                SuggestionCreated(bot_id=self.bot.id, suggestion_id=created.id)
            )

        logger.info(
            "Suggestion {} submitted by {} for bot {}",
            created.id,
            author_dto.user_id,
            self.bot.id,
        )
        return created

    @staticmethod
    def _validate(caption: str | None, media_info: list) -> None:
        if not caption and not media_info:
            raise UnsupportedPayload
        if caption and media_info and utf16_length(caption) > SUGGESTION_CAPTION_LIMIT:
            raise UnsupportedPayload
        if caption and not media_info and utf16_length(caption) > SUGGESTION_TEXT_LIMIT:
            raise UnsupportedPayload

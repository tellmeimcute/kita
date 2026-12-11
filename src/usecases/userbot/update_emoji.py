from database.dto import UserBotDTO, UserDTO
from utils.post_emoji import validate_post_emoji

from .userbot_usecase import UserbotUseCase


class UserbotUpdateEmojiUseCase(UserbotUseCase):
    __slots__ = ()

    async def execute(
        self, caller_dto: UserDTO, userbot_id: int, raw_emoji: str | None
    ) -> UserBotDTO:
        userbot = await self._fetch_userbot(caller_dto, userbot_id)

        emoji = validate_post_emoji(raw_emoji)

        async with self._uow.transaction():
            userbot.post_emoji = emoji
            await self._userbot_service.save(userbot)

        return userbot

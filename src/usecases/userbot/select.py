from database.dto import UserBotDTO, UserDTO

from .userbot_usecase import UserbotUseCase


class UserbotSelectUseCase(UserbotUseCase):
    """Entry point for the user bot menu."""

    __slots__ = ()

    async def execute(self, caller_dto: UserDTO, userbot_id: int) -> UserBotDTO:
        return await self._fetch_userbot(caller_dto, userbot_id)

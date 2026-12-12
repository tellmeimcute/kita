from database.dto import UserDTO
from interfaces import (
    BotContextProtocol,
    BotResolverProtocol,
    UnitOfWorkProtocol,
    UserBotRepositoryProtocol,
    UserProfileRepositoryProtocol,
)

from .userbot_usecase import UserbotUseCase


class UserbotDemoteAdminsUseCase(UserbotUseCase):
    __slots__ = ("_profile_repo", "_resolver")

    def __init__(
        self,
        bot_context: BotContextProtocol,
        resolver: BotResolverProtocol,
        uow: UnitOfWorkProtocol,
        userbot_repo: UserBotRepositoryProtocol,
        profile_repo: UserProfileRepositoryProtocol,
    ):
        super().__init__(bot_context, uow, userbot_repo)
        self._resolver = resolver
        self._profile_repo = profile_repo

    async def execute(self, caller_dto: UserDTO, userbot_id: int) -> int:
        userbot = await self._fetch_userbot(caller_dto, userbot_id)

        bot = self._resolver.get_or_create(userbot_id, userbot.token.get_secret_value())

        async with self._resolver.with_bot(bot), self._uow.transaction():
            return len(await self._profile_repo.demote_admins())

from dataclasses import dataclass

from aiogram.types import User as AiogramUser
from aiogram.utils.i18n import I18n

from database.dto import Created, UserDTO, UserProfileDTO
from events import UserProfileCreated, UserRegistered
from interfaces import (
    BotContextProtocol,
    EventBusProtocol,
    UserProfileRepositoryProtocol,
    UserRepositoryProtocol,
)
from interfaces.mixins import BotMixin


@dataclass
class RegisterResult:
    user: UserDTO
    profile: UserProfileDTO


class UserRegisterOrUpdateUseCase(BotMixin):
    __slots__ = (
        "_i18n",
        "_users",
        "_profiles",
        "_events",
    )

    def __init__(
        self,
        bot_context: BotContextProtocol,
        i18n: I18n,
        user_repo: UserRepositoryProtocol,
        profile_repo: UserProfileRepositoryProtocol,
        events: EventBusProtocol,
    ):
        super().__init__(bot_context)
        self._i18n = i18n
        self._users = user_repo
        self._profiles = profile_repo
        self._events = events

    async def execute(self, from_user: AiogramUser):
        user = await self._users.get_or_create(self.dto_from_tg(from_user))
        profile = await self._profiles.get_or_create(from_user.id)

        await self.update_user_data(from_user, user.dto, profile.dto)
        await self._publish_registration(user, profile)

        return RegisterResult(user.dto, profile.dto)

    async def _publish_registration(
        self,
        user: Created[UserDTO],
        profile: Created[UserProfileDTO],
    ) -> None:
        if user.created:
            await self._events.publish(
                UserRegistered(bot_id=self.bot.id, user_id=user.dto.user_id)
            )

        if profile.created:
            await self._events.publish(
                UserProfileCreated(bot_id=self.bot.id, user_id=profile.dto.user_id)
            )

    async def update_user_data(
        self,
        from_user: AiogramUser,
        user_dto: UserDTO,
        profile_dto: UserProfileDTO,
    ):
        user_dto.update_from_data(from_user)

        if changed_data := user_dto.prepare_changed_data():
            await self._users.update(user_dto.user_id, **changed_data)

        if profile_dto.is_bot_blocked:
            profile_dto.is_bot_blocked = False

        if changed_data := profile_dto.prepare_changed_data():
            await self._profiles.update(profile_dto.user_id, **changed_data)

    def dto_from_tg(self, from_user: AiogramUser) -> UserDTO:
        language_code = from_user.language_code
        if language_code not in self._i18n.available_locales:
            language_code = self._i18n.default_locale

        return UserDTO(
            user_id=from_user.id,
            username=from_user.username,
            name=from_user.full_name,
            language_code=language_code,
        )

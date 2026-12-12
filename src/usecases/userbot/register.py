from loguru import logger

from core.config import Config
from core.cryptographer import Cryptographer
from core.exceptions import (
    BadRequestError,
    ChannelNotFoundError,
    UserbotAlreadyExistsError,
    UserbotLimitExceededError,
)
from events import UserbotRegistered
from interfaces import (
    BotContextProtocol,
    BotResolverProtocol,
    EventBusProtocol,
    UnitOfWorkProtocol,
    UserBotRepositoryProtocol,
)
from interfaces.mixins import BotMixin
from utils.userbot_probe import probe_userbot, validate_channel_id


class UserBotRegisterUseCase(BotMixin):
    __slots__ = ("_resolver", "_uow", "_userbot_repo", "_crypto", "_events", "_config")

    def __init__(
        self,
        bot_context: BotContextProtocol,
        resolver: BotResolverProtocol,
        uow: UnitOfWorkProtocol,
        userbot_repo: UserBotRepositoryProtocol,
        crypto: Cryptographer,
        config: Config,
        events: EventBusProtocol,
    ):
        super().__init__(bot_context)
        self._resolver = resolver
        self._uow = uow
        self._userbot_repo = userbot_repo
        self._crypto = crypto
        self._config = config
        self._events = events

    async def execute(self, raw_token: str | None, text_id: str | None, owner_id: int):
        if not raw_token or not text_id:
            raise BadRequestError()

        token = self._crypto.decrypt(raw_token)

        channel_id = validate_channel_id(text_id)
        if not channel_id:
            logger.info("Userbot registration failed: provided channel_id is not valid")
            raise ChannelNotFoundError()

        async with self._resolver.temp_bot(token) as tmp_bot:
            probe = await probe_userbot(tmp_bot, channel_id)

        async with self._uow.transaction():
            created = await self._userbot_repo.create(
                token=token,
                bot_id=probe.bot_info.id,
                username=probe.bot_info.username or "",
                owner_id=owner_id,
                channel_id=probe.channel.id,
                channel_name=probe.channel.full_name,
                max_per_owner=self._config.max_userbots_per_user,
            )
            if created is None:
                if await self._userbot_repo.get(probe.bot_info.id):
                    raise UserbotAlreadyExistsError()

                logger.info("Userbot registration failed: owner {} reached the limit", owner_id)
                raise UserbotLimitExceededError()

            await self._events.publish(
                UserbotRegistered(
                    bot_id=self.bot.id,
                    userbot_id=probe.bot_info.id,
                    owner_id=owner_id,
                )
            )

        self._resolver.remove(probe.bot_info.id)
        self._resolver.get_or_create(probe.bot_info.id, token)

        return probe.bot_info

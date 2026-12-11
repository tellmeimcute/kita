import asyncio
from contextlib import suppress
from contextvars import Token

from aiogram import Bot
from dishka import AsyncContainer
from loguru import logger
from taskiq.abc.middleware import TaskiqMiddleware
from taskiq.message import TaskiqMessage

from core.config import Config
from di.event import register_listeners
from events import ListenerRegistry
from interfaces import BotContextProtocol, BotResolverProtocol
from task_queue.sweeper import sweep_stale_broadcasts
from usecases.userbot.token_resolver import UserBotTokenResolver


class BotContextMiddleware(TaskiqMiddleware):
    def __init__(self, container: AsyncContainer):
        self._container = container
        self._state: dict[str, Token[Bot | None]] = {}

    async def pre_execute(self, message: "TaskiqMessage") -> TaskiqMessage:
        bot_id = message.kwargs.get("bot_id")
        if not bot_id:
            return message

        token_resolver = await self._container.get(UserBotTokenResolver)
        token = await token_resolver.resolve(bot_id)
        if not token:
            return message

        resolver = await self._container.get(BotResolverProtocol)
        context = await self._container.get(BotContextProtocol)
        bot = resolver.get_or_create(bot_id, token)
        self._state[message.task_id] = context.set_current(bot)

        return message

    async def post_execute(self, message: "TaskiqMessage", result) -> None:
        await self._reset(message)

    async def on_error(self, message, result, exception) -> None:
        await self._reset(message)

    async def _reset(self, message: "TaskiqMessage"):
        if ctx_token := self._state.pop(message.task_id, None):
            context = await self._container.get(BotContextProtocol)
            context.reset_current(ctx_token)


class ListenerSubscriptionMiddleware(TaskiqMiddleware):
    def __init__(self, container: AsyncContainer):
        self._container = container

    async def startup(self) -> None:
        register_listeners(await self._container.get(ListenerRegistry))


class BroadcastRecoveryMiddleware(TaskiqMiddleware):
    def __init__(self, container: AsyncContainer, config: Config):
        self._container = container
        self._config = config
        self._sweeper: asyncio.Task | None = None

    async def startup(self) -> None:
        self._sweeper = asyncio.create_task(self._sweep_forever())

    async def shutdown(self) -> None:
        if self._sweeper is None:
            return
        self._sweeper.cancel()
        with suppress(asyncio.CancelledError):
            await self._sweeper

    async def _sweep_forever(self) -> None:
        interval = self._config.broadcast.sweep_interval_seconds
        while True:
            await asyncio.sleep(interval)
            try:
                await sweep_stale_broadcasts(self._container)
            except Exception:
                logger.exception("Broadcast recovery sweep failed")

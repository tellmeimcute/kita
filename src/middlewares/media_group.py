import asyncio
from collections.abc import Awaitable, Callable
from typing import Any, ClassVar

from aiogram.types import Message, TelegramObject
from loguru import logger
from redis.asyncio import Redis

from database.redis import MediaGroupKey, MediaGroupKeyBuilder, TgMessageRedis

from .base import KitaMiddleware


class MediaGroupMiddleware(KitaMiddleware):
    __event__types__: ClassVar[set[str]] = {"message"}

    __slots__ = (
        "redis",
        "tg_message_redis",
        "latency",
        "key_builder",
    )

    def __init__(
        self, redis: Redis, tg_message_redis: TgMessageRedis, latency: float = 0.3
    ) -> None:
        self.redis = redis
        self.tg_message_redis = tg_message_redis
        self.latency = latency

        self.key_builder = MediaGroupKeyBuilder()

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if not isinstance(event, Message) or not event.media_group_id:
            return await handler(event, data)

        bot, from_user = event.bot, event.from_user
        if bot is None or from_user is None:  # pragma: no cover - always set by aiogram
            return await handler(event, data)

        redis_key = MediaGroupKey(
            bot_id=bot.id, user_id=from_user.id, media_group_id=event.media_group_id
        )

        key = self.key_builder.build(key=redis_key, part="media_group")
        lock_key = self.key_builder.build(key=redis_key, part="lock")

        await self.tg_message_redis.rpush(key, event)

        if await self.redis.set(lock_key, "1", nx=True, ex=15):
            logger.debug("Start mediagroup processing")
            try:
                await self._process_album(key, handler, event, data)
            finally:
                await self.tg_message_redis.delete(key)
                await self.tg_message_redis.delete(lock_key)

    async def _process_album(
        self,
        key: str,
        handler: Callable[[Message, dict[str, Any]], Awaitable[Any]],
        original_event: Message,
        data: dict[str, Any],
    ) -> None:
        await asyncio.sleep(self.latency + 0.05)

        album = await self.tg_message_redis.lrange(key)

        album.sort(key=lambda m: m.message_id)
        data.update(album=album, media_group_id=original_event.media_group_id)

        await handler(original_event, data)

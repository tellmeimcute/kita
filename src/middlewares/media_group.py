import asyncio
from collections.abc import Awaitable, Callable
from time import monotonic
from typing import Any, ClassVar
from uuid import uuid4

from aiogram.types import Message, TelegramObject
from loguru import logger
from redis.asyncio import Redis

from database.redis import MediaGroupKey, MediaGroupKeyBuilder, TgMessageRedis

from .base import KitaMiddleware

RELEASE_LOCK_SCRIPT = """
if redis.call('get', KEYS[1]) == ARGV[1] then
    return redis.call('del', KEYS[1])
end
return 0
"""


class MediaGroupMiddleware(KitaMiddleware):
    __event__types__: ClassVar[set[str]] = {"message"}

    __slots__ = (
        "redis",
        "tg_message_redis",
        "latency",
        "max_wait",
        "poll_interval",
        "lock_ttl",
        "key_builder",
        "_release_lock_script",
        "_background_tasks",
    )

    def __init__(
        self,
        redis: Redis,
        tg_message_redis: TgMessageRedis,
        *,
        latency: float = 0.3,
        max_wait: float = 3.0,
        poll_interval: float = 0.05,
        lock_ttl: int = 15,
    ) -> None:
        if latency < 0:
            raise ValueError("latency must be >= 0")
        if max_wait < latency:
            raise ValueError("max_wait must be >= latency")
        if poll_interval <= 0:
            raise ValueError("poll_interval must be > 0")
        if lock_ttl <= 0:
            raise ValueError("lock_ttl must be > 0")

        self.redis = redis
        self.tg_message_redis = tg_message_redis
        self.latency = latency
        self.max_wait = max_wait
        self.poll_interval = poll_interval
        self.lock_ttl = lock_ttl

        self.key_builder = MediaGroupKeyBuilder()
        self._release_lock_script = redis.register_script(RELEASE_LOCK_SCRIPT)
        self._background_tasks: set[asyncio.Task] = set()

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

        media_group_key = MediaGroupKey(
            bot_id=bot.id, user_id=from_user.id, media_group_id=event.media_group_id
        )

        key = self.key_builder.build(key=media_group_key, part="media_group")
        lock_key = self.key_builder.build(key=media_group_key, part="lock")

        await self.tg_message_redis.rpush(key, event)

        token = uuid4().hex
        if not await self._acquire_lock(lock_key, token):
            return None

        logger.debug("Start mediagroup processing")

        task = asyncio.create_task(self._process_album(key, lock_key, token, handler, event, data))
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)

        return None

    async def _process_album(
        self,
        key: str,
        lock_key: str,
        token: str,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: Message,
        data: dict[str, Any],
    ) -> None:
        try:
            await self._wait_until_settled(key)

            album = await self._drain_album(key, event)

            data.update(album=album, media_group_id=event.media_group_id)
            logger.debug(
                "Processing media group {}: {} message(s)", event.media_group_id, len(album)
            )
            await handler(event, data)
        except Exception:
            logger.exception("Failed to process media group {}", event.media_group_id)
        finally:
            try:
                await self._release_lock(lock_key, token)
            except Exception:
                logger.exception("Failed to release media group lock {}", lock_key)

    async def _drain_album(self, key: str, event: Message) -> list[Message]:
        album = await self.tg_message_redis.drain(key)
        return self._sorted_unique(album) or [event]

    async def _wait_until_settled(self, key: str) -> None:
        size = await self.tg_message_redis.llen(key)
        settled_since = monotonic()
        deadline = settled_since + self.max_wait

        while True:
            now = monotonic()
            if now - settled_since >= self.latency or now >= deadline:
                return

            await asyncio.sleep(min(self.poll_interval, self.latency))

            new_size = await self.tg_message_redis.llen(key)
            if new_size != size:
                size = new_size
                settled_since = monotonic()

    async def _acquire_lock(self, lock_key: str, token: str) -> bool:
        return bool(await self.redis.set(lock_key, token, nx=True, ex=self.lock_ttl))

    async def _release_lock(self, lock_key: str, token: str) -> None:
        await self._release_lock_script(keys=[lock_key], args=[token])

    @staticmethod
    def _sorted_unique(album: list[Message]) -> list[Message]:
        seen: set[int] = set()
        unique: list[Message] = []
        for message in sorted(album, key=lambda m: m.message_id):
            if message.message_id not in seen:
                seen.add(message.message_id)
                unique.append(message)

        return unique

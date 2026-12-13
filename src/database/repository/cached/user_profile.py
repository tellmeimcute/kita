from collections.abc import Sequence
from typing import Any

from database.dto import Created, UserProfileDTO
from database.enums import UserRole
from database.redis import CacheJournal, IntRedis, KitaKeyBuilder, RedisKey, UserProfileRedis
from interfaces import BotContextProtocol

from ..user_profile import UserProfileRepository
from .base import CachedRepository


class CachedUserProfileRepository(CachedRepository):
    REDIS_KEY_PART = "user_profile"

    __slots__ = (
        "repo",
        "_count_redis",
        "_count_key_builder",
    )

    def __init__(
        self,
        bot_context: BotContextProtocol,
        redis: UserProfileRedis,
        journal: CacheJournal,
        count_redis: IntRedis,
        repo: UserProfileRepository,
    ):
        super().__init__(bot_context, redis, journal)
        self._count_redis = count_redis
        self.repo = repo

        self._count_key_builder = KitaKeyBuilder(with_user_id=False)

    async def get_by_id(self, user_id: int) -> UserProfileDTO | None:
        return await self._cache_or_load(
            self._get_key(user_id),
            lambda: self.repo.get_by_id(user_id),
        )

    async def get_or_create(self, user_id: int) -> Created[UserProfileDTO]:
        key = self._get_key(user_id)

        if (cached := await self._redis.get(key)) is not None:
            return Created(cached, created=False)

        result = await self.repo.get_or_create(user_id)
        if result.created:
            await self._journal.invalidate(self._redis, key)
        else:
            await self._journal.set(self._redis, key, result.dto)
        return result

    async def update(self, user_id: int, **data: Any):
        result = await self.repo.update(user_id, **data)
        await self._journal.invalidate(self._redis, self._get_key(user_id))
        return result

    async def save(self, dto: UserProfileDTO):
        result = await self.repo.save(dto)
        await self._journal.invalidate(self._redis, self._get_key(dto.user_id))
        return result

    async def create(self, user_id: int) -> UserProfileDTO:
        result = await self.repo.create(user_id)
        await self._journal.invalidate(self._redis, self._get_key(user_id))
        return result

    async def mark_bot_blocked(self, user_ids: Sequence[int]) -> None:
        if not user_ids:
            return

        await self.repo.mark_bot_blocked(user_ids)
        for user_id in user_ids:
            await self._journal.invalidate(self._redis, self._get_key(user_id))

    async def get_many(
        self,
        limit: int = 10,
        offset: int = 0,
        order_desc: bool = False,
        role: UserRole | None = None,
        bot_blocked: bool | None = None,
    ) -> Sequence[UserProfileDTO]:
        return await self.repo.get_many(limit, offset, order_desc, role, bot_blocked)

    async def get_active(self) -> Sequence[UserProfileDTO]:
        return await self.repo.get_active()

    async def get_admins(self) -> Sequence[UserProfileDTO]:
        return await self.repo.get_admins()

    async def demote_admins(self) -> Sequence[int]:
        user_ids = await self.repo.demote_admins()
        for user_id in user_ids:
            await self._journal.invalidate(self._redis, self._get_key(user_id))
        return user_ids

    async def get_banned(self) -> Sequence[UserProfileDTO]:
        return await self.repo.get_banned()

    def _get_count_key(self, metric: str):
        redis_key = RedisKey(bot_id=self.bot.id)
        return self._count_key_builder.build(redis_key, [self.REDIS_KEY_PART, metric])

    async def count(self) -> int:
        return await self._cache_or_load(
            self._get_count_key("all"),
            self.repo.count,
            redis_repo=self._count_redis,
        )

    async def admins_count(self) -> int:
        return await self._cache_or_load(
            self._get_count_key("admins"),
            self.repo.admins_count,
            redis_repo=self._count_redis,
        )

    async def banned_count(self) -> int:
        return await self._cache_or_load(
            self._get_count_key("banned"),
            self.repo.banned_count,
            redis_repo=self._count_redis,
        )

    async def active_count(self) -> int:
        return await self._cache_or_load(
            self._get_count_key("active"),
            self.repo.active_count,
            redis_repo=self._count_redis,
        )

    async def get_active_ids(self, after_id: int | None, limit: int) -> Sequence[int]:
        return await self.repo.get_active_ids(after_id, limit)

    async def bot_user_stats(self) -> int:
        return await self.repo.bot_user_stats()

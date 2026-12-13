from collections.abc import Sequence
from typing import Any

from core.schemas import UserStats
from database.dto import DeclinedSuggestion, SuggestionBaseDTO, SuggestionFullDTO, TopAuthor
from database.enums import SuggestionStatus
from database.redis import CacheJournal, RedisKey, TopAuthorsRedis, UserStatsRedis
from interfaces import BotContextProtocol

from ..suggestions import SuggestionRepository
from .base import CachedRepository


class CachedSuggestionRepository(CachedRepository):
    __slots__ = ("_top_authors_redis", "repo")

    def __init__(
        self,
        bot_context: BotContextProtocol,
        user_stats_redis: UserStatsRedis,
        top_authors_redis: TopAuthorsRedis,
        journal: CacheJournal,
        repo: SuggestionRepository,
    ):
        super().__init__(bot_context, user_stats_redis, journal)
        self._top_authors_redis = top_authors_redis
        self.repo = repo

    def _get_user_stats_key(self, user_id: int):
        redis_key = RedisKey(bot_id=self.bot.id, user_id=user_id)
        return self._key_builder.build(redis_key, "user_stats")

    def _get_top_authors_key(self, limit: int) -> str:
        return f"kita:{self.bot.id}:top_authors:{limit}"

    def _get_top_authors_pattern(self) -> str:
        return f"kita:{self.bot.id}:top_authors:*"

    async def _invalidate_top_authors(self) -> None:
        for key in await self._top_authors_redis.scan_keys(self._get_top_authors_pattern()):
            await self._journal.invalidate(self._top_authors_redis, key)

    async def get_by_id(self, suggestion_id: int) -> SuggestionFullDTO | None:
        return await self.repo.get_by_id(suggestion_id)

    async def update(self, suggestion_id: int, **data: Any):
        return await self.repo.update(suggestion_id, **data)

    async def save(self, dto: SuggestionBaseDTO):
        result = await self.repo.save(dto)
        await self._journal.invalidate(self._redis, self._get_user_stats_key(dto.author_id))
        return result

    async def apply_verdict(self, suggestion_id: int, verdict: SuggestionStatus) -> int | None:
        author_id = await self.repo.apply_verdict(suggestion_id, verdict)
        if author_id is None:
            return None

        await self._journal.invalidate(self._redis, self._get_user_stats_key(author_id))
        return author_id

    async def create(
        self,
        author_id: int,
        anonymous: bool,
        mediainfo: list[Any],
        caption: str | None,
        media_group_id: str | None,
        forwarded_from: str | None,
    ):
        result = await self.repo.create(
            author_id,
            anonymous,
            mediainfo,
            caption,
            media_group_id,
            forwarded_from,
        )
        await self._journal.invalidate(self._redis, self._get_user_stats_key(author_id))
        return result

    async def get_active_ids(
        self,
        limit: int = 10,
        offset: int = 0,
    ) -> Sequence[int]:
        return await self.repo.get_active_ids(limit, offset)

    async def get_active_by_id(self, suggestion_id: int) -> SuggestionFullDTO | None:
        return await self.repo.get_active_by_id(suggestion_id)

    async def get_page_by_status(
        self,
        status: SuggestionStatus | None,
        limit: int = 50,
        offset: int = 0,
    ) -> Sequence[SuggestionFullDTO]:
        return await self.repo.get_page_by_status(status, limit, offset)

    async def decline_pending_by_author(self, author_id: int) -> Sequence[int]:
        declined = await self.repo.decline_pending_by_author(author_id)
        if declined:
            await self._journal.invalidate(self._redis, self._get_user_stats_key(author_id))

        return declined

    async def decline_all_pending(self) -> Sequence[DeclinedSuggestion]:
        declined = await self.repo.decline_all_pending()
        if not declined:
            return declined

        for author_id in {suggestion.author_id for suggestion in declined}:
            await self._journal.invalidate(self._redis, self._get_user_stats_key(author_id))

        await self._invalidate_top_authors()
        return declined

    async def user_stats(self, user_id: int) -> UserStats | None:
        key = self._get_user_stats_key(user_id)

        if stats := await self._redis.get(key):
            return stats

        stats = await self.repo.user_stats(user_id)
        if stats is not None:
            await self._journal.set(self._redis, key, stats)
        return stats

    async def count(self) -> int:
        return await self.repo.count()

    async def count_by_status(self, status: SuggestionStatus) -> int:
        return await self.repo.count_by_status(status)

    async def top_authors(self, limit: int = 10) -> Sequence[TopAuthor]:
        key = self._get_top_authors_key(limit)

        if (cached := await self._top_authors_redis.get(key)) is not None:
            return cached

        top_authors = await self.repo.top_authors(limit)
        if top_authors:
            await self._journal.set(self._top_authors_redis, key, list(top_authors))

        return top_authors

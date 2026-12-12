from collections.abc import Sequence
from typing import Any

from loguru import logger

from core.schemas.objects import UserStats
from database.dto import SuggestionBaseDTO, SuggestionFullDTO, TopAuthor, UserDTO
from database.enums import SuggestionStatus
from interfaces import BotContextProtocol, SuggestionRepositoryProtocol

from .base import BaseService


class SuggestionService(BaseService):
    __slots__ = ("repo",)

    def __init__(
        self,
        repo: SuggestionRepositoryProtocol,
        bot_context: BotContextProtocol,
    ):
        super().__init__(bot_context)

        self.repo = repo

    async def decline_pending_by_author(self, author_id: int) -> Sequence[int]:
        declined = await self.repo.decline_pending_by_author(author_id)
        if declined:
            logger.info("Declined {} suggestion(s) of user {}", len(declined), author_id)

        return declined

    async def get_user_stats(self, user_dto: UserDTO) -> UserStats:
        return await self.repo.user_stats(user_dto.user_id) or UserStats(
            total=0,
            accepted=0,
            declined=0,
        )

    async def get(self, suggestion_id: int):
        return await self.repo.get_by_id(suggestion_id)

    async def get_active_ids(self, limit: int = 10, offset: int = 0) -> Sequence[int]:
        return await self.repo.get_active_ids(limit, offset)

    async def get_top_authors(self, limit: int = 10) -> Sequence[TopAuthor]:
        return await self.repo.top_authors(limit)

    async def get_active_by_id(self, suggestion_id: int) -> SuggestionFullDTO | None:
        return await self.repo.get_active_by_id(suggestion_id)

    async def update(self, suggestion_dto: SuggestionBaseDTO):
        await self.repo.save(suggestion_dto)

        logger.info("Update suggestion {}", suggestion_dto.id)

    async def update_by_id(self, suggestion_id: int, **data: Any):
        await self.repo.update(suggestion_id, **data)
        logger.info("Update suggestion {}", suggestion_id)

    async def apply_verdict(self, suggestion_id: int, verdict: SuggestionStatus) -> bool:
        if await self.repo.apply_verdict(suggestion_id, verdict) is None:
            logger.info("Suggestion {} already has a verdict", suggestion_id)
            return False

        logger.info("Apply verdict {} to suggestion {}", verdict, suggestion_id)
        return True

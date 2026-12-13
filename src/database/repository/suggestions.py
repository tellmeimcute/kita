from collections.abc import Sequence
from dataclasses import asdict
from typing import Any

from sqlalchemy import Result, func, select, update
from sqlalchemy.orm import selectinload

from core.schemas import MediaInfo, UserStats
from database.dto import (
    DeclinedSuggestion,
    SuggestionBaseDTO,
    SuggestionFullDTO,
    TopAuthor,
    UserDTO,
)
from database.enums import SuggestionStatus
from database.models import Media, Suggestion, UserAlchemy

from .base import BaseRepository


class SuggestionRepository(BaseRepository):
    __slots__ = ()

    async def get_by_id(self, suggestion_id: int) -> SuggestionFullDTO | None:
        stmt = (
            select(Suggestion)
            .where(
                Suggestion.id == suggestion_id,
                Suggestion.bot_id == self.bot.id,
            )
            .options(selectinload(Suggestion.media), selectinload(Suggestion.author))
        )

        result = await self._session.execute(stmt)
        orm_model = result.scalar_one_or_none()
        if not orm_model:
            return None
        return SuggestionFullDTO.model_validate(orm_model)

    async def update(self, suggestion_id: int, **data: Any):
        stmt = (
            update(Suggestion)
            .where(
                Suggestion.id == suggestion_id,
                Suggestion.bot_id == self.bot.id,
            )
            .values(**data)
        )
        await self._session.execute(stmt)

    async def save(self, dto: SuggestionBaseDTO):
        if changed := dto.prepare_changed_data():
            return await self.update(dto.id, **changed)

    async def apply_verdict(self, suggestion_id: int, verdict: SuggestionStatus) -> int | None:
        """
        Returns the author id of the moderated suggestion, None → verdict already exist.
        """
        stmt = (
            update(Suggestion)
            .where(
                Suggestion.id == suggestion_id,
                Suggestion.bot_id == self.bot.id,
                Suggestion.status == SuggestionStatus.PENDING,
            )
            .values(status=verdict)
            .returning(Suggestion.author_id)
        )
        return await self._session.scalar(stmt)

    async def create(
        self,
        author_id: int,
        anonymous: bool,
        mediainfo: list[MediaInfo],
        caption: str | None,
        media_group_id: str | None,
        forwarded_from: str | None,
    ):
        bot_id = self.bot.id
        suggestion_orm = Suggestion(
            bot_id=bot_id,
            author_id=author_id,
            anonymous=anonymous,
            media_group_id=media_group_id,
            caption=caption,
            forwarded_from=forwarded_from,
            media=[Media(bot_id=bot_id, **asdict(info)) for info in mediainfo],
        )

        self._session.add(suggestion_orm)
        await self._session.flush()
        await self._session.refresh(suggestion_orm, attribute_names=["media", "author"])
        return SuggestionFullDTO.model_validate(suggestion_orm)

    async def get_active_ids(
        self,
        limit: int = 10,
        offset: int = 0,
    ) -> Sequence[int]:
        stmt = (
            select(Suggestion.id)
            .where(
                Suggestion.status == SuggestionStatus.PENDING,
                Suggestion.bot_id == self.bot.id,
            )
            .order_by(Suggestion.id.asc())
            .offset(offset)
            .limit(limit)
        )

        result = await self._session.scalars(stmt)
        return result.all()

    async def get_active_by_id(self, suggestion_id: int) -> SuggestionFullDTO | None:
        """Returns the suggestion only while it is pending, None → missing or verdict exists."""
        stmt = (
            select(Suggestion)
            .where(
                Suggestion.id == suggestion_id,
                Suggestion.bot_id == self.bot.id,
                Suggestion.status == SuggestionStatus.PENDING,
            )
            .options(selectinload(Suggestion.media), selectinload(Suggestion.author))
        )

        result = await self._session.execute(stmt)
        orm_model = result.scalar_one_or_none()
        if not orm_model:
            return None
        return SuggestionFullDTO.model_validate(orm_model)

    async def get_page_by_status(
        self,
        status: SuggestionStatus | None,
        limit: int = 50,
        offset: int = 0,
    ) -> Sequence[SuggestionFullDTO]:
        stmt = (
            select(Suggestion)
            .where(Suggestion.bot_id == self.bot.id)
            .order_by(Suggestion.created_at.desc(), Suggestion.id.desc())
            .offset(offset)
            .limit(limit)
            .options(selectinload(Suggestion.media), selectinload(Suggestion.author))
        )
        if status is not None:
            stmt = stmt.where(Suggestion.status == status)

        result = await self._session.scalars(stmt)
        return [SuggestionFullDTO.model_validate(orm_model) for orm_model in result.all()]

    async def decline_pending_by_author(self, author_id: int) -> Sequence[int]:
        stmt = (
            update(Suggestion)
            .where(
                Suggestion.author_id == author_id,
                Suggestion.bot_id == self.bot.id,
                Suggestion.status == SuggestionStatus.PENDING,
            )
            .values(status=SuggestionStatus.DECLINED)
            .returning(Suggestion.id)
        )

        return list(await self._session.scalars(stmt))

    async def decline_all_pending(self) -> Sequence[DeclinedSuggestion]:
        stmt = (
            update(Suggestion)
            .where(
                Suggestion.bot_id == self.bot.id,
                Suggestion.status == SuggestionStatus.PENDING,
            )
            .values(status=SuggestionStatus.DECLINED)
            .returning(Suggestion.id, Suggestion.author_id)
        )

        rows = (await self._session.execute(stmt)).all()
        return [
            DeclinedSuggestion(id=suggestion_id, author_id=author_id)
            for suggestion_id, author_id in rows
        ]

    async def user_stats(self, user_id: int) -> UserStats | None:
        stmt = select(
            func.count(Suggestion.id).label("total"),
            func.count(Suggestion.id)
            .filter(Suggestion.status == SuggestionStatus.ACCEPTED)
            .label("accepted"),
            func.count(Suggestion.id)
            .filter(Suggestion.status == SuggestionStatus.DECLINED)
            .label("declined"),
        ).where(
            Suggestion.author_id == user_id,
            Suggestion.bot_id == self.bot.id,
        )

        result: Result = await self._session.execute(stmt)
        row = result.one_or_none()
        if not row:
            return None
        return UserStats.model_validate(row)

    async def count(self) -> int:
        stmt = select(func.count(Suggestion.id)).where(Suggestion.bot_id == self.bot.id)

        count = await self._session.scalar(stmt)
        return count or 0

    async def count_by_status(self, status: SuggestionStatus) -> int:
        stmt = select(func.count(Suggestion.id)).where(
            Suggestion.status == status,
            Suggestion.bot_id == self.bot.id,
        )

        count = await self._session.scalar(stmt)
        return count or 0

    async def top_authors(self, limit: int = 10) -> Sequence[TopAuthor]:
        author_stats = (
            select(
                Suggestion.author_id.label("author_id"),
                func.count(Suggestion.id).label("total"),
                func.count(Suggestion.id)
                .filter(Suggestion.status == SuggestionStatus.ACCEPTED)
                .label("accepted"),
                func.count(Suggestion.id)
                .filter(Suggestion.status == SuggestionStatus.DECLINED)
                .label("declined"),
            )
            .where(Suggestion.bot_id == self.bot.id)
            .group_by(Suggestion.author_id)
            .subquery("author_stats")
        )

        stmt = (
            select(
                UserAlchemy,
                author_stats.c.total,
                author_stats.c.accepted,
                author_stats.c.declined,
            )
            .join(author_stats, author_stats.c.author_id == UserAlchemy.user_id)
            .where(author_stats.c.accepted > 0)
            .order_by(
                author_stats.c.accepted.desc(),
                author_stats.c.total.desc(),
                UserAlchemy.user_id,
            )
            .limit(limit)
        )

        rows = (await self._session.execute(stmt)).all()

        return [
            TopAuthor(
                author=UserDTO.model_validate(user),
                stats=UserStats(total=total, accepted=accepted, declined=declined),
            )
            for user, total, accepted, declined in rows
        ]

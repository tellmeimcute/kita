from collections.abc import Sequence
from typing import Any

from sqlalchemy import Result, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import joinedload, selectinload

from database.dto import Created, UserProfileDTO
from database.enums import UserRole
from database.models import UserBot, UserProfile

from .base import BaseRepository


class UserProfileRepository(BaseRepository):
    __slots__ = ()

    async def get_by_id(self, user_id: int) -> UserProfileDTO | None:
        stmt = (
            select(UserProfile)
            .where(
                UserProfile.user_id == user_id,
                UserProfile.bot_id == self.bot.id,
            )
            .options(joinedload(UserProfile.user))
        )

        result = await self._session.execute(stmt)
        orm_model = result.scalar_one_or_none()
        if not orm_model:
            return None
        return UserProfileDTO.model_validate(orm_model)

    async def get_many(
        self,
        limit: int = 10,
        offset: int = 0,
        order_desc: bool = False,
        role: UserRole | None = None,
        bot_blocked: bool | None = None,
    ) -> list[UserProfileDTO]:
        order_by = UserProfile.id if not order_desc else UserProfile.id.desc()

        stmt = (
            select(UserProfile)
            .where(
                UserProfile.bot_id == self.bot.id,
            )
            .options(joinedload(UserProfile.user))
            .limit(limit)
            .offset(offset)
            .order_by(order_by)
        )
        if role is not None:
            stmt = stmt.where(UserProfile.role == role)
        if bot_blocked is not None:
            stmt = stmt.where(UserProfile.is_bot_blocked.is_(bot_blocked))

        result = await self._session.execute(stmt)
        orm_models = result.scalars().all()
        return UserProfileDTO.from_model_list(orm_models)

    async def get_or_create(self, user_id: int) -> Created[UserProfileDTO]:
        stmt = (
            insert(UserProfile)
            .values(bot_id=self.bot.id, user_id=user_id)
            .on_conflict_do_nothing(constraint="uq_user_profile_bot_user")
            .returning(UserProfile)
            .options(selectinload(UserProfile.user))
        )

        result = await self._session.execute(stmt)
        orm_model = result.scalar_one_or_none()
        if orm_model is None:
            existing = await self.get_by_id(user_id)
            if existing is None:  # pragma: no cover - the row exists after ON CONFLICT
                raise RuntimeError(f"Profile for user {user_id} is missing after upsert")
            return Created(existing, created=False)

        return Created(UserProfileDTO.model_validate(orm_model), created=True)

    async def create(self, user_id: int) -> UserProfileDTO:
        orm = UserProfile(bot_id=self.bot.id, user_id=user_id)
        self._session.add(orm)
        await self._session.flush()
        await self._session.refresh(orm, attribute_names=["user"])
        return UserProfileDTO.model_validate(orm)

    async def update(self, user_id: int, **data: Any):
        stmt = (
            update(UserProfile)
            .where(
                UserProfile.user_id == user_id,
                UserProfile.bot_id == self.bot.id,
            )
            .values(**data)
        )
        await self._session.execute(stmt)

    async def save(self, dto: UserProfileDTO):
        if changed := dto.prepare_changed_data():
            await self.update(dto.user_id, **changed)

    async def mark_bot_blocked(self, user_ids: Sequence[int]) -> None:
        if not user_ids:
            return

        stmt = (
            update(UserProfile)
            .where(
                UserProfile.bot_id == self.bot.id,
                UserProfile.user_id.in_(user_ids),
            )
            .values(is_bot_blocked=True)
        )
        await self._session.execute(stmt)

    async def get_active(self) -> Sequence[UserProfileDTO]:
        stmt = (
            select(UserProfile)
            .where(
                UserProfile.bot_id == self.bot.id,
                (UserProfile.role != UserRole.BANNED) & UserProfile.is_bot_blocked.is_not(True),
            )
            .options(joinedload(UserProfile.user))
        )

        result = await self._session.execute(stmt)
        orm_models = result.scalars().all()
        return UserProfileDTO.from_model_list(orm_models)

    async def get_admins(self) -> Sequence[UserProfileDTO]:
        stmt = (
            select(UserProfile)
            .where(
                UserProfile.bot_id == self.bot.id,
                UserProfile.role == UserRole.ADMIN,
            )
            .options(joinedload(UserProfile.user))
        )

        result = await self._session.execute(stmt)
        orm_models = result.scalars().all()
        return UserProfileDTO.from_model_list(orm_models)

    async def demote_admins(self) -> Sequence[int]:  # ids of the demoted admins
        owner_id = (
            select(UserBot.owner_id).where(UserBot.bot_id == UserProfile.bot_id).scalar_subquery()
        )

        stmt = (
            update(UserProfile)
            .where(
                UserProfile.bot_id == self.bot.id,
                UserProfile.role == UserRole.ADMIN,
                UserProfile.user_id != owner_id,
            )
            .values(role=UserRole.USER)
            .returning(UserProfile.user_id)
        )

        result = await self._session.execute(stmt)
        return result.scalars().all()

    async def get_banned(self) -> Sequence[UserProfileDTO]:
        stmt = (
            select(UserProfile)
            .where(
                UserProfile.bot_id == self.bot.id,
                UserProfile.role == UserRole.BANNED,
            )
            .options(joinedload(UserProfile.user))
        )

        result = await self._session.execute(stmt)
        orm_models = result.scalars().all()
        return UserProfileDTO.from_model_list(orm_models)

    async def count(self) -> int:
        stmt = select(func.count(UserProfile.id)).where(UserProfile.bot_id == self.bot.id)
        count = await self._session.scalar(stmt)
        return count or 0

    async def admins_count(self) -> int:
        stmt = select(func.count(UserProfile.id)).where(
            UserProfile.bot_id == self.bot.id,
            UserProfile.role == UserRole.ADMIN,
        )
        count = await self._session.scalar(stmt)
        return count or 0

    async def banned_count(self) -> int:
        stmt = select(func.count(UserProfile.id)).where(
            UserProfile.bot_id == self.bot.id,
            UserProfile.role == UserRole.BANNED,
        )
        count = await self._session.scalar(stmt)
        return count or 0

    async def active_count(self):
        stmt = select(func.count(UserProfile.id)).where(
            UserProfile.bot_id == self.bot.id,
            UserProfile.role != UserRole.BANNED,
            UserProfile.is_bot_blocked.is_not(True),
        )

        result = await self._session.scalar(stmt)
        return result or 0

    async def get_active_ids(self, after_id: int | None, limit: int) -> Sequence[int]:
        stmt = (
            select(UserProfile.user_id)
            .where(
                UserProfile.bot_id == self.bot.id,
                UserProfile.role != UserRole.BANNED,
                UserProfile.is_bot_blocked.is_not(True),
            )
            .order_by(UserProfile.user_id)
            .limit(limit)
        )
        if after_id is not None:
            stmt = stmt.where(UserProfile.user_id > after_id)

        result = await self._session.scalars(stmt)
        return result.all()

    async def bot_user_stats(self):
        stmt = select(
            func.count(UserProfile.id).label("users_total"),
            func.count(UserProfile.id).filter(UserProfile.role == UserRole.USER).label("users"),
            func.count(UserProfile.id).filter(UserProfile.role == UserRole.ADMIN).label("admins"),
            func.count(UserProfile.id).filter(UserProfile.role == UserRole.BANNED).label("banned"),
            func.count(UserProfile.id)
            .filter(UserProfile.is_bot_blocked.is_(True))
            .label("bot_blocked"),
        ).where(UserProfile.bot_id == self.bot.id)
        result: Result = await self._session.execute(stmt)
        return result.one()

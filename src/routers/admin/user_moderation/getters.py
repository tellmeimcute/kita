from dataclasses import dataclass

from aiogram_dialog import DialogManager
from dishka import FromDishka
from dishka.integrations.aiogram_dialog import inject

from core.html import quote
from core.i18n_translator import Translator
from core.schemas import UserStats
from database.dto import UserProfileDTO
from database.enums import UserRole
from interfaces import (
    SuggestionRepositoryProtocol,
    UnitOfWorkProtocol,
    UserProfileRepositoryProtocol,
    UserRepositoryProtocol,
)

DEFAULT_USER_FILTER = "all"

USER_FILTERS: dict[str, dict] = {
    "all": {},
    "users": {"role": UserRole.USER},
    "admins": {"role": UserRole.ADMIN},
    "banned": {"role": UserRole.BANNED},
    "blocked": {"bot_blocked": True},
}

USER_FILTER_LABEL_KEYS: dict[str, str] = {
    "all": "user_filter_all",
    "users": "user_filter_users",
    "admins": "user_filter_admins",
    "banned": "user_filter_banned",
    "blocked": "user_filter_blocked",
}


@dataclass(frozen=True)
class UserProfileListItem:
    user_id: int
    label: str


def user_label(profile: UserProfileDTO) -> str:
    name = quote(profile.user.name[:10]) if profile.user else ""
    return f"{profile.user_id} | {name}"


@inject
async def get_userbot_user_profiles(
    dialog_manager: DialogManager,
    uow: FromDishka[UnitOfWorkProtocol],
    profile_repo: FromDishka[UserProfileRepositoryProtocol],
    translator: FromDishka[Translator],
    **kwargs,
):
    filter_key = dialog_manager.dialog_data.get("user_filter", DEFAULT_USER_FILTER)
    if filter_key not in USER_FILTERS:
        filter_key = DEFAULT_USER_FILTER

    async with uow.transaction():
        profiles = await profile_repo.get_many(
            limit=50,
            order_desc=True,
            **USER_FILTERS[filter_key],
        )

    return {
        "profiles": [
            UserProfileListItem(user_id=profile.user_id, label=user_label(profile))
            for profile in profiles
        ],
        "filter_label": translator.translate(USER_FILTER_LABEL_KEYS[filter_key]),
    }


@inject
async def get_selected_user(
    dialog_manager: DialogManager,
    uow: FromDishka[UnitOfWorkProtocol],
    user_repo: FromDishka[UserRepositoryProtocol],
    profile_repo: FromDishka[UserProfileRepositoryProtocol],
    suggestion_repo: FromDishka[SuggestionRepositoryProtocol],
    translator: FromDishka[Translator],
    **kwargs,
):
    user_id = dialog_manager.dialog_data.get("selected_user_id")
    if not user_id:
        return {"selected_user": None}

    user_id = int(user_id)

    async with uow.transaction():
        target_user = await user_repo.get_by_id(user_id)
        target_profile = await profile_repo.get_by_id(user_id)
        target_stats = await suggestion_repo.user_stats(user_id) or UserStats(
            total=0,
            accepted=0,
            declined=0,
        )

    target_blocked = (
        translator.translate("user_blocked_bot") + "\n"
        if target_profile and target_profile.is_bot_blocked
        else ""
    )

    return {
        "target_dto": target_user,
        "target_profile": target_profile,
        "target_stats": target_stats,
        "target_blocked": target_blocked,
    }

from aiogram_dialog import DialogManager
from dishka import FromDishka
from dishka.integrations.aiogram_dialog import inject

from core.html import quote
from core.i18n_translator import Translator
from core.schemas.objects import UserStats
from database.dto import UserBotDTO, UserDTO, UserProfileDTO
from interfaces import SuggestionRepositoryProtocol, UnitOfWorkProtocol


@inject
async def get_menu_i18n_kwargs(
    dialog_manager: DialogManager,
    userbot_dto: UserBotDTO,
    uow: FromDishka[UnitOfWorkProtocol],
    suggestion_repo: FromDishka[SuggestionRepositoryProtocol],
    translator: FromDishka[Translator],
    **kwargs,
):
    user_dto: UserDTO = dialog_manager.middleware_data["user_dto"]
    profile_dto: UserProfileDTO = dialog_manager.middleware_data["profile_dto"]

    async with uow.transaction():
        stats = await suggestion_repo.user_stats(user_dto.user_id) or UserStats(
            total=0,
            accepted=0,
            declined=0,
        )
    i18n_kwargs = stats.model_dump()

    stats_text = translator.i18n_text(i18n_key="user_stats", i18n_kwargs=i18n_kwargs)
    signature = "Anonymous" if profile_dto.prefer_anonymous else quote(user_dto.name)

    return {
        "stats_text": stats_text,
        "user_stats": i18n_kwargs,
        "signature": signature,
        "channel_name": quote(userbot_dto.channel_name),
    }

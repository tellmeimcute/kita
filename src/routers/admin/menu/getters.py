from aiogram_dialog import DialogManager
from dishka import FromDishka
from dishka.integrations.aiogram_dialog import inject

from database.dto import UserBotStats
from interfaces import BroadcastServiceProtocol, UserBotStatsRepositoryProtocol


@inject
async def get_app_stats(
    dialog_manager: DialogManager,
    app_stats: FromDishka[UserBotStatsRepositoryProtocol],
    **kwargs,
):
    stats: UserBotStats = await app_stats.get()

    return {"userbot_stats": stats}


@inject
async def get_active_broadcast(
    dialog_manager: DialogManager,
    broadcasts: FromDishka[BroadcastServiceProtocol],
    **kwargs,
):
    active = await broadcasts.get_active()
    return {"active_broadcast": active, "has_active_broadcast": active is not None}

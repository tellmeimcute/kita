from aiogram.types import CallbackQuery
from aiogram_dialog import DialogManager
from aiogram_dialog.widgets.kbd import Button
from dishka import FromDishka
from dishka.integrations.aiogram_dialog import inject
from loguru import logger

from core.exceptions import BroadcastCancelNotAllowed, BroadcastNotFound
from core.i18n_translator import Translator
from interfaces import BroadcastServiceProtocol
from ui.state_groups import AdminMenuSG
from usecases.broadcast import CancelBroadcastUseCase


@inject
async def cancel_active_broadcast(
    callback: CallbackQuery,
    button: Button,
    manager: DialogManager,
    cancel_broadcast: FromDishka[CancelBroadcastUseCase],
    broadcasts: FromDishka[BroadcastServiceProtocol],
    tl: FromDishka[Translator],
):
    active = await broadcasts.get_active()

    if active is None or not active.is_active:
        await callback.answer(tl.translate("broadcast_not_running"))
        await manager.switch_to(AdminMenuSG.main)
        return

    try:
        await cancel_broadcast.execute(active.id)
    except (BroadcastCancelNotAllowed, BroadcastNotFound):
        await callback.answer(tl.translate("broadcast_not_running"))
        await manager.switch_to(AdminMenuSG.main)
        return

    logger.info("Broadcast {} cancel requested via admin menu", active.id)
    await callback.answer(tl.translate("broadcast_cancelled"))
    await manager.switch_to(AdminMenuSG.main)

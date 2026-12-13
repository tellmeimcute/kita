from aiogram.types import CallbackQuery
from aiogram_dialog import DialogManager
from aiogram_dialog.widgets.kbd import Button, Select
from dishka import FromDishka
from dishka.integrations.aiogram_dialog import inject
from loguru import logger

from core.i18n_translator import Translator
from interfaces import SuggestionRepositoryProtocol, UnitOfWorkProtocol
from ui.state_groups import AdminMenuSG


async def on_suggestion_queue_clear_requested(
    callback: CallbackQuery,
    button: Button,
    manager: DialogManager,
):
    await manager.switch_to(AdminMenuSG.suggestion_queue_clear_confirm)


async def on_suggestion_selected(
    callback: CallbackQuery,
    widget: Select,
    manager: DialogManager,
    item_id: str,
):
    manager.dialog_data["selected_suggestion_id"] = int(item_id)
    await manager.switch_to(AdminMenuSG.suggestion_detail)


@inject
async def clear_suggestion_queue(
    callback: CallbackQuery,
    button: Button,
    manager: DialogManager,
    uow: FromDishka[UnitOfWorkProtocol],
    suggestion_repo: FromDishka[SuggestionRepositoryProtocol],
    translator: FromDishka[Translator],
):
    async with uow.transaction():
        declined = await suggestion_repo.decline_all_pending()

    count = len(declined)
    logger.info("Suggestion queue cleared via admin menu, {} suggestions declined", count)

    await callback.answer(translator.i18n_text("suggestion_queue_cleared", {"count": str(count)}))
    await manager.switch_to(AdminMenuSG.suggestion_queue)

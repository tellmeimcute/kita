import uuid

from aiogram.types import CallbackQuery, Message
from aiogram_dialog import DialogManager, ShowMode
from aiogram_dialog.widgets.input import MessageInput
from aiogram_dialog.widgets.kbd import Button
from dishka import FromDishka
from dishka.integrations.aiogram_dialog import inject
from loguru import logger

from core.exceptions import BroadcastAlreadyRunning, BroadcastSourceUnavailable
from core.i18n_translator import Translator
from core.schemas.broadcast import BroadcastData
from database.dto import UserBotDTO
from ui.state_groups import AdminMenuSG, BroadcastMenuSG
from usecases.broadcast import StartBroadcastUseCase


@inject
async def prepare_broadcast(
    message: Message,
    message_input: MessageInput,
    manager: DialogManager,
    start_broadcast: FromDishka[StartBroadcastUseCase],
):
    album = manager.middleware_data.get("album")
    if not album:
        album = (message,)

    broadcast_data = start_broadcast.prepare(message, album)

    manager.dialog_data.update(
        {
            "broadcast_data": broadcast_data.model_dump(mode="json"),
            "idempotency_key": str(uuid.uuid4()),
        }
    )
    await manager.switch_to(BroadcastMenuSG.broadcast_confirm, show_mode=ShowMode.DELETE_AND_SEND)


@inject
async def execute_broadcast(
    callback: CallbackQuery,
    button: Button,
    manager: DialogManager,
    start_broadcast: FromDishka[StartBroadcastUseCase],
    userbot: FromDishka[UserBotDTO],
    tl: FromDishka[Translator],
):
    raw_data: dict | None = manager.dialog_data.get("broadcast_data")
    try:
        data = BroadcastData.model_validate(raw_data)
    except ValueError:
        # Stale dialog state (a restart between the two steps): nothing to send.
        await callback.answer(tl.translate("broadcast_source_unavailable"))
        await manager.start(AdminMenuSG.main, show_mode=ShowMode.DELETE_AND_SEND)
        return

    idempotency_key = manager.dialog_data.get("idempotency_key") or str(uuid.uuid4())

    try:
        created = await start_broadcast.execute(
            caller_id=callback.from_user.id,
            payload=data,
            idempotency_key=idempotency_key,
        )
    except BroadcastAlreadyRunning:
        await callback.answer(tl.translate("broadcast_already_running"))
        return
    except BroadcastSourceUnavailable:
        await callback.answer(tl.translate("broadcast_source_unavailable"))
        return

    if not created.created:
        await callback.answer(tl.translate("broadcast_already_started"))
    else:
        logger.info(
            "Broadcast {} started by {} for bot {}",
            created.dto.id,
            callback.from_user.id,
            userbot.bot_id,
        )
        await callback.answer(tl.translate("broadcast_started"))

    manager.dialog_data.pop("broadcast_data", None)
    manager.dialog_data.pop("idempotency_key", None)
    await manager.start(AdminMenuSG.main, show_mode=ShowMode.DELETE_AND_SEND)

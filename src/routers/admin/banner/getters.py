from aiogram_dialog import DialogManager
from dishka import FromDishka
from dishka.integrations.aiogram_dialog import inject

from core.i18n_translator import Translator


@inject
async def get_banner_confirm_data(
    dialog_manager: DialogManager,
    translator: FromDishka[Translator],
    **kwargs,
):
    return {
        "banner_button_text": dialog_manager.dialog_data.get("banner_button_text")
        or translator.translate("channel_banner_btn"),
    }

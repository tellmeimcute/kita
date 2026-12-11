from aiogram import F
from aiogram_dialog import Dialog, ShowMode, Window
from aiogram_dialog.widgets.input import MessageInput
from aiogram_dialog.widgets.kbd import Start
from aiogram_dialog.widgets.text import Const, Format, Multi

from routers.shared_getters import get_additional_text, get_error_text
from ui.state_groups import SuggestionSG, UserMenuSG
from ui.widgets.i18n_text import I18nText

from .handlers import on_album_received

WHEN_NO_ERROR = ~F["error"]
WHEN_NO_ADDITIONAL_TEXT = ~F["additional_text"] & WHEN_NO_ERROR

make_suggestion_window = Window(
    Multi(
        I18nText("suggestion_mode_title"),
        Const("\n"),
        sep="",
        when=WHEN_NO_ERROR,
    ),
    Format("{additional_text}", when="additional_text"),
    I18nText("suggestion_mode_hint", when=WHEN_NO_ADDITIONAL_TEXT),
    Format("{error}", when="error"),
    MessageInput(on_album_received),  # type: ignore
    Start(I18nText("menu_btn"), id="menu", state=UserMenuSG.main, show_mode=ShowMode.AUTO),
    state=SuggestionSG.make_suggestion,
    getter=[get_error_text, get_additional_text],
)


dialog = Dialog(make_suggestion_window)

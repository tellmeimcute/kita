from aiogram import F
from aiogram_dialog import Dialog, ShowMode, Window
from aiogram_dialog.widgets.input import MessageInput
from aiogram_dialog.widgets.kbd import Button, Row, Start
from aiogram_dialog.widgets.style import Style
from aiogram_dialog.widgets.text import Format

from routers.shared_getters import get_error_text
from ui.state_groups import AdminMenuSG, BannerMenuSG
from ui.widgets.i18n_text import I18nFormat, I18nText
from ui.widgets.navigation import back_button

from .getters import get_banner_confirm_data
from .handlers import (
    execute_banner,
    get_banner_button_text,
    get_banner_text,
    use_default_button_text,
)

prepare_banner_window = Window(
    I18nFormat("banner_wait_for_text", when=~F["error"]),
    Format("{error}", when="error"),
    MessageInput(get_banner_text),
    Start(
        I18nText("admin_menu_btn"),
        id="admin_menu",
        state=AdminMenuSG.main,
        show_mode=ShowMode.AUTO,
    ),
    state=BannerMenuSG.prepare_banner,
    getter=get_error_text,
)

prepare_button_text_window = Window(
    I18nFormat("banner_wait_for_button_text", when=~F["error"]),
    Format("{error}", when="error"),
    MessageInput(get_banner_button_text),
    Button(
        I18nText("banner_button_text_default"),
        id="use_default_button_text",
        on_click=use_default_button_text,  # type: ignore
    ),
    Row(
        back_button(BannerMenuSG.prepare_banner, id="back_to_prepare_banner"),
        Start(
            I18nText("admin_menu_btn"),
            id="admin_menu_from_button_text",
            state=AdminMenuSG.main,
            show_mode=ShowMode.AUTO,
        ),
    ),
    state=BannerMenuSG.prepare_button_text,
    getter=get_error_text,
)

confirm_banner_window = Window(
    I18nText("banner_confirm"),
    Row(
        back_button(BannerMenuSG.prepare_button_text, id="back_to_button_text"),
        Button(
            I18nText("confirm"),
            id="confirm",
            on_click=execute_banner,  # type: ignore
            style=Style("success"),
        ),
    ),
    state=BannerMenuSG.confirm_banner,
    getter=get_banner_confirm_data,
)

dialog = Dialog(prepare_banner_window, prepare_button_text_window, confirm_banner_window)

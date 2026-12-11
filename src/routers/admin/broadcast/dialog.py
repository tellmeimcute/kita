from aiogram_dialog import Dialog, ShowMode, Window
from aiogram_dialog.widgets.input import MessageInput
from aiogram_dialog.widgets.kbd import Button, Row, Start
from aiogram_dialog.widgets.style import Style

from ui.state_groups import AdminMenuSG, BroadcastMenuSG
from ui.widgets.i18n_text import I18nText
from ui.widgets.navigation import back_button

from .getters import get_recipients_count
from .handlers import execute_broadcast, prepare_broadcast

wait_broadcast_window = Window(
    I18nText("broadcast_wait_message_text"),
    MessageInput(prepare_broadcast),  # type: ignore
    Start(
        I18nText("admin_menu_btn"),
        id="admin_menu",
        state=AdminMenuSG.main,
        show_mode=ShowMode.AUTO,
    ),
    state=BroadcastMenuSG.wait_broadcast_content,
)

confirm_broadcast = Window(
    I18nText("mass_message_confirm"),
    Row(
        back_button(BroadcastMenuSG.wait_broadcast_content, id="back_to_content"),
        Button(
            I18nText("confirm"),
            id="confirm",
            on_click=execute_broadcast,  # type: ignore
            style=Style("success"),
        ),
    ),
    state=BroadcastMenuSG.broadcast_confirm,
    getter=get_recipients_count,
)

dialog = Dialog(
    wait_broadcast_window,
    confirm_broadcast,
)

from aiogram import F
from aiogram_dialog import ShowMode, Window
from aiogram_dialog.widgets.kbd import Button, Row, ScrollingGroup, Select, SwitchTo
from aiogram_dialog.widgets.style import Style
from aiogram_dialog.widgets.text import Format

from ui.rich import RichText, RichWindow
from ui.state_groups import AdminMenuSG
from ui.widgets.i18n_text import I18nFormat, I18nText
from ui.widgets.navigation import back_button

from .content import build_suggestion_detail_content
from .getters import get_suggestion_detail, get_suggestion_history, get_suggestion_queue
from .handlers import (
    clear_suggestion_queue,
    on_suggestion_queue_clear_requested,
    on_suggestion_selected,
)

suggestion_queue_window = Window(
    I18nFormat("suggestion_queue_text"),
    Row(
        SwitchTo(
            I18nText("suggestion_history_btn"),
            id="suggestion_history",
            state=AdminMenuSG.suggestion_history,
        ),
        Button(
            I18nText("suggestion_queue_clear_btn"),
            id="suggestion_queue_clear",
            on_click=on_suggestion_queue_clear_requested,
            when=F["pending_count"] > 0,
            style=Style("danger"),
        ),
    ),
    back_button(AdminMenuSG.main, id="back_to_admin_menu", show_mode=ShowMode.AUTO),
    state=AdminMenuSG.suggestion_queue,
    getter=get_suggestion_queue,
)

suggestion_queue_clear_confirm_window = Window(
    I18nFormat("suggestion_queue_clear_confirm_text"),
    Row(
        Button(
            I18nText("confirm"),
            id="suggestion_queue_clear_confirm",
            on_click=clear_suggestion_queue,  # type: ignore
            style=Style("danger"),
        ),
        back_button(AdminMenuSG.suggestion_queue, id="back_to_queue"),
    ),
    state=AdminMenuSG.suggestion_queue_clear_confirm,
    getter=get_suggestion_queue,
)

suggestion_history_window = Window(
    I18nFormat("suggestion_history_text", when=F["has_suggestions"]),
    I18nText("suggestion_history_empty", when=~F["has_suggestions"]),
    ScrollingGroup(
        Select(
            Format("{item.label}"),
            id="suggestion_select",
            on_click=on_suggestion_selected,
            item_id_getter=lambda item: item.id,
            items="suggestions",
        ),
        id="suggestion_history_pager",
        width=1,
        height=5,
    ),
    Row(
        back_button(AdminMenuSG.suggestion_queue, id="back_to_queue", show_mode=ShowMode.AUTO),
        SwitchTo(
            I18nText("admin_menu_btn"),
            id="admin_menu_from_history",
            state=AdminMenuSG.main,
            show_mode=ShowMode.AUTO,
        ),
    ),
    state=AdminMenuSG.suggestion_history,
    getter=get_suggestion_history,
)

suggestion_detail_window = RichWindow(
    RichText(build_suggestion_detail_content),
    Row(
        back_button(AdminMenuSG.suggestion_history, id="back_to_history", show_mode=ShowMode.AUTO),
        SwitchTo(
            I18nText("admin_menu_btn"),
            id="admin_menu_from_detail",
            state=AdminMenuSG.main,
            show_mode=ShowMode.AUTO,
        ),
    ),
    rich_buttons=True,
    state=AdminMenuSG.suggestion_detail,
    getter=get_suggestion_detail,
)

suggestion_queue_windows = (
    suggestion_queue_window,
    suggestion_queue_clear_confirm_window,
    suggestion_history_window,
    suggestion_detail_window,
)

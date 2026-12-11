from aiogram import F
from aiogram_dialog import Dialog, ShowMode, Window
from aiogram_dialog.widgets.input import MessageInput
from aiogram_dialog.widgets.kbd import Button, Row, ScrollingGroup, Select, Start, SwitchTo
from aiogram_dialog.widgets.text import Format

from database.enums import UserRole
from routers.shared_getters import get_error_text
from ui.state_groups import AdminMenuSG, ModerationMenuSG
from ui.widgets.i18n_text import I18nFormat, I18nText
from ui.widgets.navigation import back_button

from .getters import get_selected_user, get_userbot_user_profiles
from .handlers import (
    message_to_user,
    on_user_selected,
    select_user,
    set_user_filter,
    user_ban,
    user_demote,
    user_promote,
)

user_select_window = Window(
    I18nText("wait_user_id_text"),
    Format("{error}", when="error"),
    MessageInput(select_user),  # type: ignore
    I18nFormat("user_filter_title"),
    Row(
        Button(I18nText("user_filter_all"), id="filter_all", on_click=set_user_filter),
        Button(I18nText("user_filter_admins"), id="filter_admins", on_click=set_user_filter),
        Button(I18nText("user_filter_banned"), id="filter_banned", on_click=set_user_filter),
    ),
    Row(
        Button(I18nText("user_filter_users"), id="filter_users", on_click=set_user_filter),
        Button(
            I18nText("user_filter_blocked"),
            id="filter_blocked",
            on_click=set_user_filter,
        ),
    ),
    ScrollingGroup(
        Select(
            Format("{item.user_id} | {item.user.name:.10}"),
            id="user_profile_select",
            on_click=on_user_selected,  # type: ignore
            item_id_getter=lambda item: item.user_id,
            items="profiles",
        ),
        id="users_pager",
        width=1,
        height=5,
    ),
    Start(
        I18nText("admin_menu_btn"),
        id="admin_menu",
        state=AdminMenuSG.main,
        show_mode=ShowMode.AUTO,
    ),
    state=ModerationMenuSG.user_select,
    getter=[get_error_text, get_userbot_user_profiles],
)

user_moderation_window = Window(
    I18nFormat("admin_moderation_user_profile"),
    SwitchTo(
        I18nText("message_user_btn"),
        id="message_user",
        state=ModerationMenuSG.user_message,
    ),
    Button(
        I18nText("demote_user_btn"),
        id="change_to_user",
        on_click=user_demote,  # type: ignore
        when=F["target_profile"].role == UserRole.ADMIN,
    ),
    Button(
        I18nText("promote_admin_btn"),
        id="promote_admin",
        on_click=user_promote,  # type: ignore
        when=F["target_profile"].role == UserRole.USER,
    ),
    Button(
        I18nText("ban_user_btn"),
        id="ban",
        on_click=user_ban,  # type: ignore
        when=F["target_profile"].role != UserRole.BANNED,
    ),
    Button(
        I18nText("unban_user_btn"),
        id="unban",
        on_click=user_demote,  # type: ignore
        when=F["target_profile"].role == UserRole.BANNED,
    ),
    Row(
        back_button(ModerationMenuSG.user_select, id="back_to_users"),
        Start(
            I18nText("admin_menu_btn"),
            id="admin_menu",
            state=AdminMenuSG.main,
        ),
    ),
    state=ModerationMenuSG.user_moderation,
    getter=get_selected_user,
)

user_message_window = Window(
    I18nText("wait_message_text"),
    MessageInput(message_to_user),  # type: ignore
    back_button(
        ModerationMenuSG.user_moderation,
        id="back_to_user_card",
        show_mode=ShowMode.AUTO,
    ),
    state=ModerationMenuSG.user_message,
)

dialog = Dialog(
    user_select_window,
    user_moderation_window,
    user_message_window,
)

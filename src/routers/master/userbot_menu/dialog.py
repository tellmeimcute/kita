from aiogram import F
from aiogram_dialog import Dialog, DialogManager, ShowMode, Window
from aiogram_dialog.widgets.input import MessageInput
from aiogram_dialog.widgets.kbd import Button, Row, Select, Start, SwitchTo
from aiogram_dialog.widgets.text import Format

from routers.shared_getters import get_error_text
from ui.state_groups import RegistrarMenuSG, UserBotSelectSG
from ui.widgets.i18n_text import I18nFormat, I18nText
from ui.widgets.navigation import back_button

from .getters import default_emoji, get_selected_userbot, owned_userbots
from .handlers import (
    on_bot_selected,
    userbot_demote_admins,
    userbot_reset_emoji,
    userbot_set_active,
    userbot_set_inactive,
    userbot_update_channel,
    userbot_update_emoji,
    userbot_update_token,
)


def has_userbots(data: dict, widget, manager: DialogManager) -> bool:
    return bool(data.get("userbots"))


def no_userbots(data: dict, widget, manager: DialogManager) -> bool:
    return not data.get("userbots")


userbot_main_window = Window(
    I18nText("userbots_moderation_select"),
    I18nText("userbots_empty_state", when=no_userbots),
    Select(
        Format("{item.label}"),
        id="userbot_select_group",
        on_click=on_bot_selected,  # type: ignore
        item_id_getter=lambda item: item.bot_id,
        items="userbots",
        when=has_userbots,
    ),
    Start(
        I18nText("menu_btn"),
        id="main_menu",
        state=RegistrarMenuSG.menu,
    ),
    state=UserBotSelectSG.select,
    getter=owned_userbots,
)

userbot_moderation_window = Window(
    Format("{error}", when="error"),
    I18nFormat("userbot_window_description"),
    Button(
        I18nText("userbot_set_inactive_btn"),
        id="userbot_set_inactive",
        on_click=userbot_set_inactive,  # type: ignore
        when=F["selected_userbot"].active,
    ),
    Button(
        I18nText("userbot_set_active_btn"),
        id="userbot_set_active",
        on_click=userbot_set_active,  # type: ignore
        when=F["selected_userbot"].active.is_(False),
    ),
    Row(
        SwitchTo(
            I18nText("userbot_update_token_btn"),
            id="userbot_update_token",
            state=UserBotSelectSG.update_token,
        ),
        SwitchTo(
            I18nText("userbot_update_channel_btn"),
            id="userbot_update_channel",
            state=UserBotSelectSG.update_channel,
        ),
    ),
    SwitchTo(
        I18nText("userbot_update_emoji_btn"),
        id="userbot_update_emoji",
        state=UserBotSelectSG.update_emoji,
    ),
    SwitchTo(
        I18nText("userbot_demote_all_admins_btn"),
        id="userbot_demote_all_admins",
        state=UserBotSelectSG.confirm_demote,
    ),
    back_button(UserBotSelectSG.select, id="back_to_userbots"),
    state=UserBotSelectSG.moderation,
    getter=[get_selected_userbot, get_error_text],
)

confirm_demote_window = Window(
    I18nFormat("userbot_demote_confirm"),
    Row(
        back_button(UserBotSelectSG.moderation, id="back_to_userbot"),
        Button(
            I18nText("confirm"),
            id="confirm_demote",
            on_click=userbot_demote_admins,  # type: ignore
        ),
    ),
    state=UserBotSelectSG.confirm_demote,
    getter=[get_selected_userbot, get_error_text],
)

update_token_window = Window(
    I18nText("userbot_update_token"),
    Format("{error}", when="error"),
    MessageInput(userbot_update_token),  # type: ignore
    back_button(
        UserBotSelectSG.moderation,
        id="back_to_userbot",
        show_mode=ShowMode.AUTO,
    ),
    state=UserBotSelectSG.update_token,
    getter=get_error_text,
)

update_channel_window = Window(
    I18nText("userbot_update_channel"),
    Format("{error}", when="error"),
    MessageInput(userbot_update_channel),  # type: ignore
    back_button(
        UserBotSelectSG.moderation,
        id="back_to_userbot",
        show_mode=ShowMode.AUTO,
    ),
    state=UserBotSelectSG.update_channel,
    getter=get_error_text,
)


update_emoji_window = Window(
    I18nText("userbot_update_emoji"),
    Format("{error}", when="error"),
    MessageInput(userbot_update_emoji),  # type: ignore
    Button(
        I18nText("userbot_reset_emoji_btn"),
        id="userbot_reset_emoji",
        on_click=userbot_reset_emoji,  # type: ignore
    ),
    back_button(
        UserBotSelectSG.moderation,
        id="back_to_userbot",
        show_mode=ShowMode.AUTO,
    ),
    state=UserBotSelectSG.update_emoji,
    getter=[get_error_text, default_emoji],
)


dialog = Dialog(
    userbot_main_window,
    userbot_moderation_window,
    confirm_demote_window,
    update_token_window,
    update_channel_window,
    update_emoji_window,
    name="userbot_menu_dialog",
)

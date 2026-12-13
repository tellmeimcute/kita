from aiogram import F
from aiogram_dialog import Dialog, LaunchMode, StartMode, Window
from aiogram_dialog.widgets.kbd import Button, Row, Start, SwitchTo
from aiogram_dialog.widgets.style import Style

from ui.rich import RichText, RichWindow
from ui.state_groups import (
    AdminMenuSG,
    BannerMenuSG,
    BroadcastMenuSG,
    ModerationMenuSG,
    UserMenuSG,
)
from ui.widgets.i18n_text import I18nText

from .getters import get_active_broadcast, get_app_stats, get_top_authors
from .handlers import cancel_active_broadcast
from .leaderboard import build_top_authors_content
from .suggestion_queue import suggestion_queue_windows

main_window = Window(
    I18nText("admin_menu_text"),
    Start(
        I18nText("broadcast_btn"),
        id="broadcast",
        state=BroadcastMenuSG.wait_broadcast_content,
        when=~F["has_active_broadcast"],
    ),
    SwitchTo(
        I18nText("broadcast_cancel_btn"),
        id="broadcast_cancel",
        state=AdminMenuSG.broadcast_cancel_confirm,
        style=Style("danger"),
        when=F["has_active_broadcast"],
    ),
    Start(I18nText("user_moderation_btn"), id="user_select", state=ModerationMenuSG.user_select),
    SwitchTo(
        I18nText("suggestion_queue_btn"),
        id="suggestion_queue",
        state=AdminMenuSG.suggestion_queue,
    ),
    Row(
        SwitchTo(I18nText("app_stats_btn"), id="app_stats", state=AdminMenuSG.app_stats),
        SwitchTo(I18nText("top_authors_btn"), id="top_authors", state=AdminMenuSG.top_authors),
    ),
    Start(I18nText("post_banner_btn"), id="post_banner", state=BannerMenuSG.prepare_banner),
    Start(
        I18nText("menu_btn"),
        id="main_menu",
        mode=StartMode.RESET_STACK,
        state=UserMenuSG.main,
    ),
    state=AdminMenuSG.main,
    getter=get_active_broadcast,
)

bot_stats_window = Window(
    I18nText("userbot_statistic"),
    SwitchTo(I18nText("admin_menu_btn"), id="admin_menu", state=AdminMenuSG.main),
    state=AdminMenuSG.app_stats,
    getter=get_app_stats,
)

top_authors_window = RichWindow(
    RichText(build_top_authors_content),
    SwitchTo(I18nText("admin_menu_btn"), id="admin_menu_top", state=AdminMenuSG.main),
    rich_buttons=True,
    state=AdminMenuSG.top_authors,
    getter=get_top_authors,
)

broadcast_cancel_window = Window(
    I18nText("broadcast_cancel_confirm_text"),
    Row(
        SwitchTo(I18nText("admin_menu_btn"), id="admin_menu_back", state=AdminMenuSG.main),
        Button(
            I18nText("confirm"),
            id="broadcast_cancel_execute",
            on_click=cancel_active_broadcast,  # type: ignore
            style=Style("danger"),
        ),
    ),
    state=AdminMenuSG.broadcast_cancel_confirm,
)

dialog = Dialog(
    main_window,
    bot_stats_window,
    top_authors_window,
    broadcast_cancel_window,
    *suggestion_queue_windows,
    launch_mode=LaunchMode.ROOT,
)

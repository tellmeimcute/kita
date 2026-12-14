from aiogram.filters.state import State, StatesGroup


class UserMenuSG(StatesGroup):
    main = State()
    settings = State()
    language = State()


class SuggestionSG(StatesGroup):
    make_suggestion = State()


class AdminMenuSG(StatesGroup):
    main = State()

    app_stats = State()
    top_authors = State()
    broadcast_cancel_confirm = State()

    suggestion_queue = State()
    suggestion_history = State()
    suggestion_detail = State()
    suggestion_queue_clear_confirm = State()


class ModerationMenuSG(StatesGroup):
    user_select = State()
    user_moderation = State()

    user_message = State()


class BannerMenuSG(StatesGroup):
    prepare_banner = State()
    prepare_button_text = State()
    confirm_banner = State()


class BroadcastMenuSG(StatesGroup):
    wait_broadcast_content = State()
    broadcast_confirm = State()


class SuggestionViewerSG(StatesGroup):
    in_viewer = State()
    message_user = State()


class RegistrarMenuSG(StatesGroup):
    menu = State()
    language = State()


class UserBotRegisterSG(StatesGroup):
    wait_token = State()
    wait_channel_id = State()


class UserBotSelectSG(StatesGroup):
    select = State()
    moderation = State()

    confirm_demote = State()

    update_token = State()
    update_channel = State()
    update_emoji = State()

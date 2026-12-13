from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram import Bot, Dispatcher, F, Router
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackGame,
    Chat,
    ContentType,
    CopyTextButton,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaAnimation,
    InputMediaPhoto,
    InputRichBlockAnimation,
    InputRichBlockParagraph,
    InputRichBlockPhoto,
    InputRichBlockSlideshow,
    InputRichMessage,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    RichBlockParagraph,
    RichBlockTableCell,
    RichMessage,
    WebAppInfo,
)
from aiogram_dialog import Dialog, DialogManager, ShowMode, Window, setup_dialogs
from aiogram_dialog.api.entities import MarkupVariant, MediaAttachment, NewMessage, OldMessage
from aiogram_dialog.test_tools import BotClient, MockMessageManager
from aiogram_dialog.test_tools.keyboard import InlineButtonTextLocator
from aiogram_dialog.widgets.kbd import SwitchTo
from aiogram_dialog.widgets.text import Const

from core.schemas import UserStats
from database.dto import TopAuthor, UserDTO
from routers.admin.menu.getters import get_top_authors
from routers.admin.menu.leaderboard import LeaderboardRow, build_top_authors_content
from ui.rich import RichMessageManager, RichNewMessage, RichText, RichWindow, build_button_blocks
from ui.rich.html_blocks import html_to_blocks

CHAT = Chat(id=1, type="private")
NOW = datetime(2026, 12, 10, tzinfo=UTC)
LEADERBOARD_DATA = {
    "title": "🏆 Топ авторов",
    "subtitle": "По принятым постам",
    "empty_text": "пусто",
    "rows": [
        LeaderboardRow("🥇", "Иван"),
        LeaderboardRow("🥈", "Пётр"),
        LeaderboardRow("4.", "Олег"),
    ],
}
GET_TOP_AUTHORS = cast(Any, get_top_authors).__dishka_orig_func__
KEYBOARD = InlineKeyboardMarkup(
    inline_keyboard=[
        [
            InlineKeyboardButton(text="Топ", callback_data="a\x1dtop", style="primary"),
            InlineKeyboardButton(text="Назад", callback_data="a\x1dback"),
        ],
    ],
)
REPLY_KEYBOARD = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="Меню")]])
BROKEN_RICH_EDIT = TelegramBadRequest(method=MagicMock(), message="message can't be edited")
MEDIA_INVALID = TelegramBadRequest(method=MagicMock(), message="RICH_MESSAGE_DOCUMENT_INVALID")


class MenuStates(StatesGroup):
    main = State()
    top = State()


class RecordingMessageManager(MockMessageManager):
    def __init__(self) -> None:
        super().__init__()
        self.new_messages: list[NewMessage] = []

    async def show_message(
        self,
        bot: Bot,
        new_message: NewMessage,
        old_message: OldMessage | None,
    ) -> OldMessage:
        self.new_messages.append(new_message)
        return await super().show_message(bot, new_message, old_message)


def text_message(message_id: int = 9) -> Message:
    return Message(message_id=message_id, date=NOW, chat=CHAT, text="plain")


def rich_message(message_id: int = 9) -> Message:
    return Message(
        message_id=message_id,
        date=NOW,
        chat=CHAT,
        rich_message=RichMessage(blocks=[RichBlockParagraph(text="row")]),
    )


def old_rich_message(message_id: int = 5) -> OldMessage:
    return OldMessage(
        chat=CHAT,
        message_id=message_id,
        media_id=None,
        media_uniq_id=None,
        content_type=ContentType.RICH_MESSAGE,
    )


def frame(
    text: str = "<b>Меню</b>",
    reply_markup: MarkupVariant | None = None,
    parse_mode: str | None = ParseMode.HTML,
) -> NewMessage:
    return NewMessage(chat=CHAT, text=text, reply_markup=reply_markup, parse_mode=parse_mode)


def rich_frame(
    payload: InputRichMessage,
    show_mode: ShowMode = ShowMode.SEND,
    reply_markup: MarkupVariant | None = None,
) -> RichNewMessage:
    return RichNewMessage(
        chat=CHAT,
        text="",
        reply_markup=reply_markup,
        rich_message=payload,
        show_mode=show_mode,
    )


def media_payload() -> InputRichMessage:
    return InputRichMessage(
        blocks=[
            InputRichBlockParagraph(text="Заявка #7"),
            InputRichBlockSlideshow(
                blocks=[
                    InputRichBlockPhoto(photo=InputMediaPhoto(media="photo-1")),
                    InputRichBlockAnimation(animation=InputMediaAnimation(media="animation-1")),
                ]
            ),
            *build_button_blocks(KEYBOARD),
        ]
    )


def cell_text(cell: RichBlockTableCell) -> str:
    text: Any = cell.text
    while not isinstance(text, str):
        text = text.text
    return text


def top_author(user_dto: UserDTO) -> TopAuthor:
    return TopAuthor(
        author=user_dto,
        stats=UserStats(total=1, accepted=1, declined=0),
    )


@pytest.fixture
def bot() -> MagicMock:
    bot = MagicMock(spec=Bot)
    bot.send_rich_message = AsyncMock(return_value=rich_message())
    bot.edit_message_text = AsyncMock(return_value=rich_message())
    bot.send_message = AsyncMock(return_value=text_message())
    bot.send_photo = AsyncMock(return_value=text_message())
    bot.delete_message = AsyncMock(return_value=True)
    return bot


def test_html_to_blocks_keeps_inline_formatting() -> None:
    blocks = html_to_blocks(
        '🏆 <b>Топ</b>\n<i>Подзаголовок</i>\n<a href="https://t.me/post">пост</a> '
        "<code>abc</code> &lt;штука&gt;",
    )

    text = blocks[0].text
    assert [part.type.value for part in text if not isinstance(part, str)] == [
        "bold",
        "italic",
        "url",
        "code",
    ]
    assert "<штука>" in "".join(part for part in text if isinstance(part, str))


def test_html_to_blocks_drops_malformed_html() -> None:
    assert html_to_blocks("<b>без закрытия") == []
    assert html_to_blocks("<b>жирный<i>курсив</b></i>") == []


def test_html_to_blocks_keeps_text_of_unknown_tags() -> None:
    blocks = html_to_blocks("<blockquote>цитата</blockquote> <span>текст</span>")

    assert blocks[0].text == "цитата текст"


def test_leaderboard_content_renders_table_block() -> None:
    content = build_top_authors_content(LEADERBOARD_DATA)

    assert [block.type.value for block in content.blocks] == [
        "heading",
        "paragraph",
        "divider",
        "table",
    ]

    winner = content.blocks[-1].cells[0][1].text
    assert winner.type.value == "marked"
    assert winner.text.type.value == "bold"
    assert cell_text(content.blocks[-1].cells[0][1]) == "Иван"
    assert cell_text(content.blocks[-1].cells[1][1]) == "Пётр"


def test_leaderboard_content_without_rows_has_no_table() -> None:
    content = build_top_authors_content({**LEADERBOARD_DATA, "rows": []})

    assert [block.type.value for block in content.blocks] == ["paragraph"]
    assert content.blocks[0].text == "пусто"


def test_button_blocks_keep_dialog_rows() -> None:
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Топ", callback_data="top", style="primary"),
                InlineKeyboardButton(text="Назад", callback_data="back"),
            ],
            [InlineKeyboardButton(text="Сайт", url="https://t.me")],
            [
                InlineKeyboardButton(text="Скопировать", copy_text=CopyTextButton(text="номер")),
                InlineKeyboardButton(text="WebApp", web_app=WebAppInfo(url="https://x")),
            ],
            [InlineKeyboardButton(text="Игра", callback_game=CallbackGame())],
        ],
    )

    blocks = build_button_blocks(keyboard)

    assert [len(block.buttons) for block in blocks] == [2, 1, 2]
    assert blocks[0].buttons[0].style == "primary"
    assert blocks[1].buttons[0].url == "https://t.me"
    assert blocks[2].buttons[0].copy_text.text == "номер"
    assert blocks[2].buttons[1].web_app.url == "https://x"


async def test_send_converts_window_html_into_rich_blocks(bot: MagicMock) -> None:
    await RichMessageManager().send_message(bot, frame("<b>Меню</b>", KEYBOARD))

    send_kwargs = bot.send_rich_message.await_args.kwargs
    assert [block.type.value for block in send_kwargs["rich_message"].blocks] == [
        "paragraph",
        "buttons",
    ]
    assert send_kwargs["reply_markup"] is None
    assert send_kwargs["disable_notification"] is True


async def test_manager_can_enable_notifications(bot: MagicMock) -> None:
    await RichMessageManager(disable_notification=False).send_message(bot, frame())

    assert bot.send_rich_message.await_args.kwargs["disable_notification"] is False


async def test_send_forwards_explicit_rich_frame_as_is(bot: MagicMock) -> None:
    content = build_top_authors_content(LEADERBOARD_DATA)
    new_message = RichNewMessage(
        chat=CHAT,
        text="",
        reply_markup=REPLY_KEYBOARD,
        rich_message=content,
        show_mode=ShowMode.SEND,
    )

    await RichMessageManager().send_message(bot, new_message)

    send_kwargs = bot.send_rich_message.await_args.kwargs
    assert send_kwargs["rich_message"] is content
    assert send_kwargs["reply_markup"] is REPLY_KEYBOARD


async def test_send_keeps_non_inline_reply_markup(bot: MagicMock) -> None:
    await RichMessageManager().send_message(bot, frame("<b>Меню</b>", REPLY_KEYBOARD))

    assert bot.send_rich_message.await_args.kwargs["reply_markup"] is REPLY_KEYBOARD


async def test_send_errors_are_not_swallowed(bot: MagicMock) -> None:
    bot.send_rich_message.side_effect = TelegramBadRequest(
        method=MagicMock(), message="unsupported"
    )

    with pytest.raises(TelegramBadRequest):
        await RichMessageManager().send_message(bot, frame("<b>Меню</b>", KEYBOARD))

    bot.send_message.assert_not_called()


async def test_media_rejection_is_retried_without_media_blocks(bot: MagicMock) -> None:
    bot.send_rich_message.side_effect = [MEDIA_INVALID, rich_message(11)]

    result = await RichMessageManager().send_message(bot, rich_frame(media_payload()))

    assert bot.send_rich_message.await_count == 2
    retried = bot.send_rich_message.await_args.kwargs["rich_message"]
    assert [block.type.value for block in retried.blocks] == ["paragraph", "buttons"]
    assert result.message_id == 11
    bot.send_message.assert_not_called()


async def test_degraded_slideshow_collapses_to_its_text_children(bot: MagicMock) -> None:
    bot.send_rich_message.side_effect = [MEDIA_INVALID, rich_message(12)]
    payload = InputRichMessage(
        blocks=[
            InputRichBlockSlideshow(
                blocks=[
                    InputRichBlockParagraph(text="Подпись"),
                    InputRichBlockPhoto(photo=InputMediaPhoto(media="photo-1")),
                    InputRichBlockAnimation(animation=InputMediaAnimation(media="animation-1")),
                ]
            )
        ]
    )

    await RichMessageManager().send_message(bot, rich_frame(payload))

    retried = bot.send_rich_message.await_args.kwargs["rich_message"]
    assert [block.type.value for block in retried.blocks] == ["paragraph"]
    assert retried.blocks[0].text == "Подпись"


async def test_failure_without_media_blocks_is_not_retried(bot: MagicMock) -> None:
    bot.send_rich_message.side_effect = MEDIA_INVALID
    payload = InputRichMessage(
        blocks=[InputRichBlockParagraph(text="Заявка #7"), *build_button_blocks(KEYBOARD)]
    )

    with pytest.raises(TelegramBadRequest):
        await RichMessageManager().send_message(bot, rich_frame(payload))

    assert bot.send_rich_message.await_count == 1
    bot.send_message.assert_not_called()


async def test_retried_media_failure_is_raised(bot: MagicMock) -> None:
    bot.send_rich_message.side_effect = [MEDIA_INVALID, MEDIA_INVALID]

    with pytest.raises(TelegramBadRequest):
        await RichMessageManager().send_message(bot, rich_frame(media_payload()))

    assert bot.send_rich_message.await_count == 2
    bot.send_message.assert_not_called()


async def test_edit_renders_window_as_rich_in_place(bot: MagicMock) -> None:
    await RichMessageManager().show_message(
        bot, frame("<b>Меню</b>", KEYBOARD), old_rich_message()
    )

    edit_kwargs = bot.edit_message_text.await_args.kwargs
    assert edit_kwargs["message_id"] == 5
    assert [block.type.value for block in edit_kwargs["rich_message"].blocks] == [
        "paragraph",
        "buttons",
    ]
    assert edit_kwargs["reply_markup"] is None
    bot.delete_message.assert_not_called()


async def test_edit_falls_back_to_replacing_the_message(bot: MagicMock) -> None:
    bot.edit_message_text.side_effect = BROKEN_RICH_EDIT

    result = await RichMessageManager().show_message(bot, frame(), old_rich_message())

    bot.delete_message.assert_awaited_once()
    bot.send_rich_message.assert_awaited_once()
    assert result.message_id == 9


async def test_edit_fallback_resends_a_media_card_without_media_blocks(
    bot: MagicMock,
) -> None:
    calls: list[str] = []

    def fail_edit(**kwargs: Any) -> Message:
        calls.append("edit")
        raise MEDIA_INVALID

    def fail_delete(**kwargs: Any) -> bool:
        calls.append("delete")
        return True

    def send_media_card(**kwargs: Any) -> Message:
        calls.append("send")
        if calls.count("send") == 1:
            raise MEDIA_INVALID
        return rich_message(13)

    bot.edit_message_text.side_effect = fail_edit
    bot.delete_message.side_effect = fail_delete
    bot.send_rich_message.side_effect = send_media_card

    result = await RichMessageManager().show_message(
        bot,
        rich_frame(media_payload(), show_mode=ShowMode.EDIT, reply_markup=KEYBOARD),
        old_rich_message(),
    )

    assert calls == ["edit", "delete", "send", "send"]
    assert bot.edit_message_text.await_count == 1
    assert bot.delete_message.await_count == 1
    assert bot.send_rich_message.await_count == 2
    assert bot.edit_message_text.await_args.kwargs["reply_markup"] is KEYBOARD
    retried = bot.send_rich_message.await_args.kwargs["rich_message"]
    assert [block.type.value for block in retried.blocks] == ["paragraph", "buttons"]
    assert bot.send_rich_message.await_args.kwargs["reply_markup"] is KEYBOARD
    assert result.message_id == 13
    bot.send_message.assert_not_called()


async def test_keyboard_removal_deletes_the_message(bot: MagicMock) -> None:
    await RichMessageManager().remove_kbd(bot, ShowMode.AUTO, old_rich_message(9))

    bot.delete_message.assert_awaited_once_with(chat_id=CHAT.id, message_id=9)
    bot.edit_message_reply_markup.assert_not_called()


async def test_keyboard_removal_ignores_already_deleted_message(bot: MagicMock) -> None:
    bot.delete_message.side_effect = TelegramBadRequest(
        method=MagicMock(), message="message to delete not found"
    )

    await RichMessageManager().remove_kbd(bot, ShowMode.AUTO, old_rich_message(9))

    bot.edit_message_reply_markup.assert_not_called()


async def test_undeletable_message_is_left_as_is(bot: MagicMock) -> None:
    bot.delete_message.side_effect = TelegramBadRequest(
        method=MagicMock(), message="message can't be deleted"
    )

    await RichMessageManager().remove_kbd(bot, ShowMode.AUTO, old_rich_message(9))

    bot.edit_message_reply_markup.assert_not_called()


async def test_business_message_is_not_deleted(bot: MagicMock) -> None:
    business_message = OldMessage(
        chat=CHAT,
        message_id=9,
        media_id=None,
        media_uniq_id=None,
        business_connection_id="business",
    )

    await RichMessageManager().remove_kbd(bot, ShowMode.AUTO, business_message)

    bot.delete_message.assert_not_called()
    bot.edit_message_reply_markup.assert_awaited_once()


@pytest.mark.parametrize(
    ("text", "parse_mode"),
    [
        ("*Меню*", ParseMode.MARKDOWN),
        ("просто текст", None),
    ],
)
async def test_non_html_frames_stay_plain(
    bot: MagicMock, text: str, parse_mode: str | None
) -> None:
    await RichMessageManager().send_message(bot, frame(text, parse_mode=parse_mode))

    bot.send_rich_message.assert_not_called()
    assert bot.send_message.await_args.kwargs["text"] == text


async def test_media_frames_stay_plain(bot: MagicMock) -> None:
    await RichMessageManager().send_message(
        bot,
        NewMessage(
            chat=CHAT,
            text="<b>Подпись</b>",
            media=MediaAttachment(type=ContentType.PHOTO, url="https://example.com/photo.jpg"),
            parse_mode=ParseMode.HTML,
        ),
    )

    bot.send_rich_message.assert_not_called()
    bot.send_photo.assert_awaited_once()


async def test_rich_text_cannot_render_as_plain_text() -> None:
    widget = RichText(build_top_authors_content)

    with pytest.raises(TypeError, match="RichText requires RichWindow"):
        await widget.render_text({}, MagicMock())


async def test_rich_window_renders_structured_table() -> None:
    router = Router()
    message_manager = RecordingMessageManager()

    @router.message(F.text == "/start")
    async def start(message: Message, dialog_manager: DialogManager) -> None:
        await dialog_manager.start(MenuStates.main)

    menu_window = Window(
        Const("Меню"),
        SwitchTo(Const("Топ"), id="top", state=MenuStates.top),
        state=MenuStates.main,
    )
    top_window = RichWindow(
        RichText(build_top_authors_content),
        SwitchTo(Const("Назад"), id="back", state=MenuStates.main),
        rich_buttons=True,
        state=MenuStates.top,
        getter=dict(LEADERBOARD_DATA),
    )
    dp = Dispatcher()
    dp.include_router(router)
    dp.include_router(Dialog(menu_window, top_window))
    setup_dialogs(dp, message_manager=message_manager)

    client = BotClient(dp)
    await client.send("/start")
    await client.click(message_manager.last_message(), InlineButtonTextLocator("Топ"))

    top_message = message_manager.new_messages[-1]

    assert isinstance(top_message, RichNewMessage)
    assert top_message.reply_markup is None
    assert [block.type.value for block in top_message.rich_message.blocks] == [
        "heading",
        "paragraph",
        "divider",
        "table",
        "buttons",
    ]
    table, buttons = top_message.rich_message.blocks[3], top_message.rich_message.blocks[-1]
    assert cell_text(table.cells[0][1]) == "Иван"
    assert buttons.buttons[0].text == "Назад"


async def test_getter_returns_localized_rows_for_rich_window(
    mock_translator: MagicMock,
    user_dto_factory: Callable[..., UserDTO],
) -> None:
    mock_translator.translate.side_effect = {
        "top_authors_rich_title": "🏆 Топ авторов",
        "top_authors_rich_subtitle": "По принятым постам",
        "top_authors_empty": "пусто",
    }.get
    suggestion_repo = AsyncMock()
    suggestion_repo.top_authors.return_value = [
        top_author(user_dto_factory(name=name)) for name in ("Иван", "Пётр", "Анна", "Олег")
    ]

    data = await GET_TOP_AUTHORS(
        MagicMock(),
        suggestion_repo=suggestion_repo,
        translator=mock_translator,
    )

    assert data["title"] == "🏆 Топ авторов"
    assert data["subtitle"] == "По принятым постам"
    assert data["rows"] == [
        LeaderboardRow("🥇", "Иван"),
        LeaderboardRow("🥈", "Пётр"),
        LeaderboardRow("🥉", "Анна"),
        LeaderboardRow("4.", "Олег"),
    ]

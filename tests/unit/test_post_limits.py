import html
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest
from babel.messages.pofile import read_po

from core.consts import (
    DEFAULT_POST_EMOJI,
    POST_AUTHOR_LIMIT,
    POST_EMOJI_LIMIT,
    SUGGESTION_CAPTION_LIMIT,
    SUGGESTION_TEXT_LIMIT,
    TELEGRAM_CAPTION_LIMIT,
    TELEGRAM_TEXT_LIMIT,
)
from core.i18n_translator import Translator
from database.dto import MediaDTO, SuggestionFullDTO, UserBotDTO, UserDTO
from database.enums import SuggestionStatus
from utils.suggestion_utils import SuggestionUtils
from utils.text_limits import utf16_length

LOCALES_DIR = Path(__file__).parents[2] / "locales"
LANGUAGES = ("ru", "en")
MOMENT = datetime(2026, 1, 1, tzinfo=UTC)
POST_TEMPLATE_KEY = "channel_post_message"

MAX_AUTHOR_NAME = "К" * 129  # first_name + last_name по лимитам Telegram
MAX_FORWARD_ORIGIN = "О" * 128  # title канала
WORST_EMOJI = "🔥" * POST_EMOJI_LIMIT  # каждый эмоджи = 2 UTF-16 unit
TAGS = re.compile(r"<[^>]+>")


class CatalogTranslator:
    def __init__(self, catalog):
        self._catalog = catalog

    def translate(self, i18n_key: str) -> str:
        return self._catalog.get(i18n_key).string

    def i18n_text(self, i18n_key: str, i18n_kwargs: dict) -> str:
        return self.translate(i18n_key).format(**i18n_kwargs)


def load_catalog(language: str):
    with (LOCALES_DIR / language / "LC_MESSAGES" / "messages.po").open("rb") as source:
        return read_po(source)


def make_author() -> UserDTO:
    return UserDTO(
        user_id=1,
        username="author",
        name=MAX_AUTHOR_NAME,
        language_code="ru",
        created_at=MOMENT,
        updated_at=MOMENT,
    )


def make_userbot(post_emoji: str | None) -> UserBotDTO:
    return UserBotDTO(
        token="123456789:token",
        bot_id=123456789,
        username="suggestion_bot",
        owner_id=1,
        channel_id=-100123456789,
        channel_name="Channel",
        post_emoji=post_emoji,
        active=True,
        banned=False,
    )


def make_suggestion(caption: str, *, media: bool, forwarded_from: str | None) -> SuggestionFullDTO:
    kwargs: dict[str, Any] = {
        "id": 1,
        "author_id": 1,
        "status": SuggestionStatus.PENDING,
        "caption": caption,
        "media_group_id": None,
        "forwarded_from": forwarded_from,
        "anonymous": False,
        "author": make_author(),
        "created_at": MOMENT,
        "updated_at": MOMENT,
        "media": [MediaDTO(id=1, filetype="photo", telegram_file_id="photo-1")] if media else [],
    }
    return SuggestionFullDTO(**kwargs)


def render_post(language: str, dto: SuggestionFullDTO, userbot: UserBotDTO) -> str:
    catalog = load_catalog(language)
    utils = SuggestionUtils(userbot, cast(Translator, CatalogTranslator(catalog)))
    i18n_kwargs = utils.get_i18n_kwargs(dto)
    return catalog.get(POST_TEMPLATE_KEY).string.format(**i18n_kwargs)


def visible_length(post: str) -> int:
    # Telegram считает длину после разбора entities, а не длину html-разметки
    return utf16_length(html.unescape(TAGS.sub("", post)))


def ascii_at(limit: int) -> str:
    return "x" * limit


def emoji_at(limit: int) -> str:
    return "🔥" * (limit // 2)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("fill", [ascii_at, emoji_at])
@pytest.mark.parametrize(
    ("media", "suggestion_limit", "telegram_limit"),
    [
        (False, SUGGESTION_TEXT_LIMIT, TELEGRAM_TEXT_LIMIT),
        (True, SUGGESTION_CAPTION_LIMIT, TELEGRAM_CAPTION_LIMIT),
    ],
)
def test_max_emoji_and_suggestion_text_fit_telegram_limit(
    language: str,
    fill,
    media: bool,
    suggestion_limit: int,
    telegram_limit: int,
):
    dto = make_suggestion(fill(suggestion_limit), media=media, forwarded_from=MAX_FORWARD_ORIGIN)

    post = render_post(language, dto, make_userbot(WORST_EMOJI))

    assert visible_length(post) <= telegram_limit


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize(
    ("media", "suggestion_limit", "telegram_limit"),
    [
        (False, SUGGESTION_TEXT_LIMIT, TELEGRAM_TEXT_LIMIT),
        (True, SUGGESTION_CAPTION_LIMIT, TELEGRAM_CAPTION_LIMIT),
    ],
)
def test_default_emoji_and_suggestion_text_fit_telegram_limit(
    language: str,
    media: bool,
    suggestion_limit: int,
    telegram_limit: int,
):
    dto = make_suggestion("x" * suggestion_limit, media=media, forwarded_from=MAX_FORWARD_ORIGIN)

    post = render_post(language, dto, make_userbot(None))

    assert visible_length(post) <= telegram_limit
    assert DEFAULT_POST_EMOJI in post


@pytest.mark.parametrize("language", LANGUAGES)
def test_author_string_is_truncated_to_its_limit(language: str):
    catalog = load_catalog(language)
    utils = SuggestionUtils(
        make_userbot(WORST_EMOJI), cast(Translator, CatalogTranslator(catalog))
    )
    dto = make_suggestion("x", media=False, forwarded_from=MAX_FORWARD_ORIGIN)

    author_string = utils.get_i18n_kwargs(dto)["author_string"]

    assert utf16_length(author_string) <= POST_AUTHOR_LIMIT
    assert author_string.endswith("…")

import unicodedata

from aiogram.enums import MessageEntityType
from aiogram.types import Message

from core.consts import DEFAULT_POST_EMOJI, POST_EMOJI_LIMIT
from core.exceptions import InvalidPostEmojiError

UNSAFE_CHARS = frozenset("<>&")
BLOCKED_CATEGORIES = frozenset({"Cc", "Cs", "Zl", "Zp"})


def has_custom_emoji(message: Message) -> bool:
    if not message.text or not message.entities:
        return False

    return any(
        entity.type == MessageEntityType.CUSTOM_EMOJI and entity.custom_emoji_id
        for entity in message.entities
    )


def has_blocked_chars(value: str) -> bool:
    return any(unicodedata.category(char) in BLOCKED_CATEGORIES for char in value)


def validate_post_emoji(raw: str | None) -> str | None:
    if raw is None:
        return None

    provided = raw.strip()
    if not provided:
        return None
    if len(provided) > POST_EMOJI_LIMIT or has_blocked_chars(provided):
        raise InvalidPostEmojiError()
    if UNSAFE_CHARS.intersection(provided):
        raise InvalidPostEmojiError()

    return provided


def sanitize_post_emoji(value: str | None) -> str:
    try:
        return validate_post_emoji(value) or DEFAULT_POST_EMOJI
    except InvalidPostEmojiError:
        return DEFAULT_POST_EMOJI

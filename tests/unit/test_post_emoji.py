from datetime import UTC, datetime
from typing import Any

import pytest
from aiogram.types import Chat, Message, MessageEntity

from core.consts import DEFAULT_POST_EMOJI, POST_EMOJI_LIMIT
from core.exceptions import InvalidPostEmojiError
from utils.post_emoji import has_custom_emoji, sanitize_post_emoji, validate_post_emoji

CHAT = Chat(id=1, type="private")
CUSTOM_EMOJI_ID = "5368324170671202286"
CUSTOM_EMOJI = f'<tg-emoji emoji-id="{CUSTOM_EMOJI_ID}">🔥</tg-emoji>'


def make_message(text: str | None = None, entities: list[MessageEntity] | None = None) -> Message:
    kwargs: dict[str, Any] = {"message_id": 1, "date": datetime.now(UTC), "chat": CHAT}
    if text is not None:
        kwargs["text"] = text
    if entities is not None:
        kwargs["entities"] = entities
    return Message(**kwargs)


def premium_emoji_entity(offset: int = 0, length: int = 2) -> MessageEntity:
    return MessageEntity(
        type="custom_emoji",
        offset=offset,
        length=length,
        custom_emoji_id=CUSTOM_EMOJI_ID,
    )


class TestValidatePostEmoji:
    def test_plain_emoji(self):
        assert validate_post_emoji("🔥") == "🔥"

    def test_trims_whitespace(self):
        assert validate_post_emoji("  🔥  ") == "🔥"

    def test_multiple_emojis(self):
        assert validate_post_emoji("🔥💬") == "🔥💬"

    def test_text_at_limit(self):
        assert validate_post_emoji("x" * POST_EMOJI_LIMIT) == "x" * POST_EMOJI_LIMIT

    @pytest.mark.parametrize(
        "value",
        ["👨‍👩‍👧‍👦", "👩‍💻", "❤️‍🔥", "🏴󠁧󠁢󠁳󠁣󠁴󠁿", "❤️", "🇷🇺", "👍🏽", "1️⃣"],
    )
    def test_keeps_zwj_and_modifier_emoji(self, value: str):
        assert validate_post_emoji(value) == value

    @pytest.mark.parametrize("value", ["🔥\n💬", "🔥\t💬", "🔥\u2028💬", "🔥\x00"])
    def test_rejects_control_and_separator_chars(self, value: str):
        with pytest.raises(InvalidPostEmojiError):
            validate_post_emoji(value)

    def test_none_resets_to_default(self):
        assert validate_post_emoji(None) is None

    def test_blank_resets_to_default(self):
        assert validate_post_emoji("   ") is None

    @pytest.mark.parametrize(
        "raw",
        [CUSTOM_EMOJI, "<b>🔥</b>", "🔥 & 💬", "🔥\n💬", "a" * (POST_EMOJI_LIMIT + 1)],
    )
    def test_rejects_unsafe_input(self, raw: str):
        with pytest.raises(InvalidPostEmojiError):
            validate_post_emoji(raw)

    def test_rejects_broken_custom_emoji(self):
        with pytest.raises(InvalidPostEmojiError):
            validate_post_emoji('<tg-emoji emoji-id="123">🔥</b>')


class TestSanitizePostEmoji:
    def test_keeps_valid_value(self):
        assert sanitize_post_emoji("🔥") == "🔥"

    def test_defaults_on_none(self):
        assert sanitize_post_emoji(None) == DEFAULT_POST_EMOJI

    def test_defaults_on_unsafe_value(self):
        markup = '<tg-emoji emoji-id="5368324170671202286">🔥</tg-emoji>'

        assert sanitize_post_emoji(markup) == DEFAULT_POST_EMOJI


class TestHasCustomEmoji:
    def test_premium_emoji(self):
        message = make_message(text="🔥", entities=[premium_emoji_entity()])

        assert has_custom_emoji(message) is True

    def test_skips_other_entities(self):
        message = make_message(
            text="🔥🔥",
            entities=[
                MessageEntity(type="bold", offset=0, length=2),
                premium_emoji_entity(offset=2, length=2),
            ],
        )

        assert has_custom_emoji(message) is True

    def test_without_entities(self):
        assert has_custom_emoji(make_message(text="🔥")) is False

    def test_without_text(self):
        assert has_custom_emoji(make_message(entities=[premium_emoji_entity()])) is False

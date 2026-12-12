from unittest.mock import AsyncMock, MagicMock

import pytest

from core.consts import SUGGESTION_CAPTION_LIMIT, SUGGESTION_TEXT_LIMIT
from core.exceptions import UnsupportedPayload
from database.dto import SuggestionFullDTO
from usecases.submit_suggestion import SubmitSuggestionUseCase


@pytest.fixture
def mock_repo():
    repo = MagicMock()
    repo.create = AsyncMock()
    return repo


@pytest.fixture
def mock_parser():
    parser = MagicMock()
    parser.parse_forward_origin.return_value = "origin"
    parser.parse_media.return_value = MagicMock()
    return parser


@pytest.fixture
def use_case(mock_repo, mock_bot_context, mock_parser):
    uow = MagicMock()
    uow.transaction = MagicMock(return_value=AsyncMock())

    events = MagicMock()
    events.publish = AsyncMock()

    return SubmitSuggestionUseCase(
        bot_context=mock_bot_context,
        uow=uow,
        suggestion_repo=mock_repo,
        parser=mock_parser,
        events=events,
    )


@pytest.fixture
def make_message():
    def _make_message(
        caption: str | None = None,
        text: str | None = None,
        media_group_id: str | None = None,
    ) -> MagicMock:
        msg = MagicMock()
        msg.caption = caption
        msg.text = text
        msg.media_group_id = media_group_id
        return msg

    return _make_message


class TestSubmitSuggestionUseCase:
    async def test_caption_too_long_with_media_raises(self, use_case, mock_parser, make_message):
        mock_parser.parse_media.return_value = MagicMock()
        msg = make_message(caption="x" * (SUGGESTION_CAPTION_LIMIT + 1))

        with pytest.raises(UnsupportedPayload):
            await use_case.execute(MagicMock(user_id=111), [msg])

    async def test_text_too_long_raises(self, use_case, mock_parser, make_message):
        mock_parser.parse_media.return_value = None
        msg = make_message(text="x" * (SUGGESTION_TEXT_LIMIT + 1))

        with pytest.raises(UnsupportedPayload):
            await use_case.execute(MagicMock(user_id=111), [msg])

    async def test_caption_of_emoji_counts_utf16_units(self, use_case, mock_parser, make_message):
        mock_parser.parse_media.return_value = MagicMock()
        too_long = make_message(caption="🔥" * (SUGGESTION_CAPTION_LIMIT // 2 + 1))

        with pytest.raises(UnsupportedPayload):
            await use_case.execute(MagicMock(user_id=111), [too_long])

    async def test_text_at_limit_passes(self, use_case, mock_repo, mock_parser, make_message):
        mock_parser.parse_media.return_value = None
        msg = make_message(caption="x" * SUGGESTION_TEXT_LIMIT)

        expected = MagicMock(spec=SuggestionFullDTO)
        expected.id = 42
        mock_repo.create.return_value = expected

        result = await use_case.execute(MagicMock(user_id=111), [msg])

        assert result == expected

    async def test_empty_payload_raises(self, use_case, mock_parser, make_message):
        mock_parser.parse_media.return_value = None

        with pytest.raises(UnsupportedPayload):
            await use_case.execute(MagicMock(user_id=111), [make_message()])

    async def test_rejected_payload_writes_nothing(self, use_case, mock_repo, mock_parser):
        mock_parser.parse_media.return_value = None

        with pytest.raises(UnsupportedPayload):
            await use_case.execute(MagicMock(user_id=111), [MagicMock(caption=None, text=None)])

        mock_repo.create.assert_not_awaited()

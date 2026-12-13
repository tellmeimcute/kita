from collections.abc import Callable

import pytest
from aiogram.types import Message

from core.consts import SUGGESTION_CAPTION_LIMIT, SUGGESTION_TEXT_LIMIT
from core.enums import RenderType
from core.exceptions import UnsupportedPayload
from database.dto import SuggestionFullDTO
from events import SuggestionCreated

from ..conftest import SuggestionTestContext
from ..readers import count_media, count_suggestions, load_suggestion
from ..scaffold import BOT_ID, EventRecorder


async def submit(
    ctx: SuggestionTestContext,
    *messages: Message,
    anonymous: bool = False,
) -> SuggestionFullDTO:
    return await ctx.submit.execute(ctx.author, list(messages), anonymous=anonymous)


async def test_creates_from_text_message(
    suggestion_context: SuggestionTestContext,
    make_tg_message: Callable[..., Message],
):
    ctx = suggestion_context

    created = await submit(ctx, make_tg_message(text="hello"))

    assert created.caption == "hello"
    assert created.media == []
    assert created.render_type is RenderType.MESSAGE
    assert created.author.user_id == ctx.author.user_id

    row = await load_suggestion(ctx, created.id)
    assert row.caption == "hello"
    assert row.anonymous is False


async def test_keeps_every_media_of_the_album(
    suggestion_context: SuggestionTestContext,
    make_tg_album: Callable[..., list[Message]],
):
    ctx = suggestion_context

    created = await submit(ctx, *make_tg_album(3, caption="album caption"))

    assert created.caption == "album caption"
    assert created.media_group_id == "album"
    assert created.render_type is RenderType.MEDIAGROUP
    assert [media.telegram_file_id for media in created.media] == [
        "photo-0",
        "photo-1",
        "photo-2",
    ]

    assert await count_media(ctx, created.id) == len(created.media)


@pytest.mark.parametrize(
    ("media_kwargs", "expected"),
    [
        ({"photo": "photo-id"}, ("photo", "photo-id")),
        ({"video": "video-id"}, ("video", "video-id")),
        ({"document": "document-id"}, ("document", "document-id")),
        ({"animation": "animation-id"}, ("animation", "animation-id")),
    ],
)
async def test_maps_the_media_type(
    suggestion_context: SuggestionTestContext,
    media_kwargs: dict,
    expected: tuple[str, str],
    make_tg_message: Callable[..., Message],
):
    created = await submit(suggestion_context, make_tg_message(**media_kwargs))

    assert [(media.filetype, media.telegram_file_id) for media in created.media] == [expected]


async def test_stores_forwarded_from(
    suggestion_context: SuggestionTestContext,
    make_tg_message: Callable[..., Message],
):
    message = make_tg_message(text="look at this", forwarded_from="Source Channel")

    created = await submit(suggestion_context, message)

    assert created.forwarded_from == "Source Channel"


async def test_stores_the_anonymous_flag(
    suggestion_context: SuggestionTestContext,
    make_tg_message: Callable[..., Message],
):
    ctx = suggestion_context

    created = await submit(ctx, make_tg_message(text="hidden author"), anonymous=True)

    assert created.anonymous is True
    assert (await load_suggestion(ctx, created.id)).anonymous is True


async def test_rejects_empty_payload(
    suggestion_context: SuggestionTestContext,
    make_tg_message: Callable[..., Message],
):
    ctx = suggestion_context

    with pytest.raises(UnsupportedPayload):
        await submit(ctx, make_tg_message())

    assert await count_suggestions(ctx) == 0


async def test_rejects_too_long_caption_with_media(
    suggestion_context: SuggestionTestContext,
    make_tg_message: Callable[..., Message],
):
    ctx = suggestion_context
    message = make_tg_message(caption="x" * (SUGGESTION_CAPTION_LIMIT + 1), photo="photo-id")

    with pytest.raises(UnsupportedPayload):
        await submit(ctx, message)

    assert await count_suggestions(ctx) == 0


async def test_rejects_too_long_text(
    suggestion_context: SuggestionTestContext,
    make_tg_message: Callable[..., Message],
):
    ctx = suggestion_context
    message = make_tg_message(text="x" * (SUGGESTION_TEXT_LIMIT + 1))

    with pytest.raises(UnsupportedPayload):
        await submit(ctx, message)

    assert await count_suggestions(ctx) == 0


async def test_publishes_the_event_after_commit(
    suggestion_context: SuggestionTestContext,
    make_tg_message: Callable[..., Message],
    event_recorder: EventRecorder,
):
    created = await submit(suggestion_context, make_tg_message(text="notify admins"))

    assert event_recorder.events == [SuggestionCreated(bot_id=BOT_ID, suggestion_id=created.id)]


async def test_publishes_nothing_when_the_transaction_rolls_back(
    suggestion_context: SuggestionTestContext,
    make_tg_message: Callable[..., Message],
    event_recorder: EventRecorder,
):
    ctx = suggestion_context

    with pytest.raises(RuntimeError):
        async with ctx.uow.transaction():
            await ctx.submit.execute(ctx.author, [make_tg_message(text="rolled back")])
            raise RuntimeError("boom")

    assert event_recorder.events == []
    assert await count_suggestions(ctx) == 0

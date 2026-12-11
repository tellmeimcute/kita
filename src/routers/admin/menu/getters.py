from aiogram_dialog import DialogManager
from dishka import FromDishka
from dishka.integrations.aiogram_dialog import inject

from core.i18n_translator import Translator
from interfaces import (
    BroadcastServiceProtocol,
    SuggestionServiceProtocol,
    UserBotStatsRepositoryProtocol,
)

from .leaderboard import LeaderboardRow

TOP_AUTHORS_LIMIT = 10
TOP_AUTHOR_MARKERS = {1: "🥇", 2: "🥈", 3: "🥉"}
TOP_AUTHOR_NAME_LIMIT = 32
_EMOJI_TAIL = "\u200d\ufe0f"


def _truncate_author_name(raw_name: str) -> str:
    name = raw_name.strip()
    if len(name) <= TOP_AUTHOR_NAME_LIMIT:
        return name

    name = name[:TOP_AUTHOR_NAME_LIMIT]
    while name and (
        name[-1] in _EMOJI_TAIL
        or "\ufe00" <= name[-1] <= "\ufe0f"
        or "\U0001f3fb" <= name[-1] <= "\U0001f3ff"
    ):
        name = name[:-1]

    return f"{name.rstrip()}…"


@inject
async def get_app_stats(
    dialog_manager: DialogManager,
    app_stats: FromDishka[UserBotStatsRepositoryProtocol],
    **kwargs,
):
    stats = await app_stats.get()

    return {"userbot_stats": stats}


@inject
async def get_active_broadcast(
    dialog_manager: DialogManager,
    broadcasts: FromDishka[BroadcastServiceProtocol],
    **kwargs,
):
    active = await broadcasts.get_active()
    return {"active_broadcast": active, "has_active_broadcast": active is not None}


@inject
async def get_top_authors(
    dialog_manager: DialogManager,
    suggestion_service: FromDishka[SuggestionServiceProtocol],
    translator: FromDishka[Translator],
    **kwargs,
):
    top_authors = await suggestion_service.get_top_authors(
        limit=TOP_AUTHORS_LIMIT,
    )

    return {
        "title": translator.translate("top_authors_rich_title"),
        "subtitle": translator.translate("top_authors_rich_subtitle"),
        "empty_text": translator.translate("top_authors_empty"),
        "rows": [
            LeaderboardRow(
                marker=TOP_AUTHOR_MARKERS.get(place, f"{place}."),
                name=_truncate_author_name(top_author.author.name),
            )
            for place, top_author in enumerate(top_authors, start=1)
        ],
    }

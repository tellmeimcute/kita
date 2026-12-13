from dataclasses import dataclass

from aiogram_dialog import DialogManager
from dishka import FromDishka
from dishka.integrations.aiogram_dialog import inject

from core.consts import POST_AUTHOR_LIMIT
from core.i18n_translator import Translator
from database.dto import SuggestionFullDTO
from database.enums import SuggestionStatus
from interfaces import SuggestionRepositoryProtocol, UnitOfWorkProtocol
from utils.text_limits import truncate_utf16

from .content import DetailMedia

HISTORY_LIMIT = 50
# inline-button text is limited to 64 UTF-16 units by Telegram, the ellipsis is inside the budget
HISTORY_LABEL_LIMIT = 60
HISTORY_AUTHOR_LIMIT = 16
HISTORY_DATE_FORMAT = "%d/%m/%Y"
DETAIL_DATE_FORMAT = "%d/%m/%Y, %H:%M:%S"
LABEL_SEPARATOR = " · "
ANONYMOUS_MARKER = "🙈"

EMPTY_DETAIL = {
    "found": False,
    "not_found_text": "",
    "heading": "",
    "meta": "",
    "caption": "",
    "media": [],
}


@dataclass(frozen=True)
class SuggestionHistoryRow:
    id: int
    label: str


def _status_label(dto: SuggestionFullDTO, translator: Translator) -> str:
    return translator.translate(f"suggestion_status_{dto.status.value}".lower())


def _history_author_label(dto: SuggestionFullDTO) -> str:
    if dto.anonymous:
        return ANONYMOUS_MARKER
    return truncate_utf16(dto.author.name.strip(), HISTORY_AUTHOR_LIMIT)


def _detail_author_label(dto: SuggestionFullDTO) -> str:
    if dto.anonymous:
        return ANONYMOUS_MARKER
    return truncate_utf16(dto.author.name, POST_AUTHOR_LIMIT)


def _detail_media(dto: SuggestionFullDTO) -> list[DetailMedia]:
    ordered = sorted(dto.media, key=lambda media: media.id)
    return [
        DetailMedia(filetype=media.filetype, telegram_file_id=media.telegram_file_id)
        for media in ordered
    ]


def _not_found_detail(translator: Translator, suggestion_id: object = "") -> dict:
    detail = dict(EMPTY_DETAIL)
    detail["not_found_text"] = translator.i18n_text(
        "suggestion_not_found",
        {"suggestion_id": str(suggestion_id or "")},
    )
    return detail


def _build_history_row(dto: SuggestionFullDTO, translator: Translator) -> SuggestionHistoryRow:
    label = LABEL_SEPARATOR.join(
        (
            f"#{dto.id}",
            _status_label(dto, translator),
            _history_author_label(dto),
            dto.created_at.strftime(HISTORY_DATE_FORMAT),
        ),
    )
    return SuggestionHistoryRow(id=dto.id, label=truncate_utf16(label, HISTORY_LABEL_LIMIT))


@inject
async def get_suggestion_queue(
    dialog_manager: DialogManager,
    uow: FromDishka[UnitOfWorkProtocol],
    suggestion_repo: FromDishka[SuggestionRepositoryProtocol],
    **kwargs,
):
    async with uow.transaction():
        pending_count = await suggestion_repo.count_by_status(SuggestionStatus.PENDING)

    return {"pending_count": pending_count}


@inject
async def get_suggestion_history(
    dialog_manager: DialogManager,
    uow: FromDishka[UnitOfWorkProtocol],
    suggestion_repo: FromDishka[SuggestionRepositoryProtocol],
    translator: FromDishka[Translator],
    **kwargs,
):
    async with uow.transaction():
        suggestions = await suggestion_repo.get_page_by_status(None, limit=HISTORY_LIMIT)

    rows = [_build_history_row(dto, translator) for dto in suggestions]

    return {"suggestions": rows, "has_suggestions": bool(rows)}


@inject
async def get_suggestion_detail(
    dialog_manager: DialogManager,
    uow: FromDishka[UnitOfWorkProtocol],
    suggestion_repo: FromDishka[SuggestionRepositoryProtocol],
    translator: FromDishka[Translator],
    **kwargs,
):
    selected_id = dialog_manager.dialog_data.get("selected_suggestion_id")
    if not selected_id:
        return _not_found_detail(translator)

    async with uow.transaction():
        dto = await suggestion_repo.get_by_id(int(selected_id))

    if dto is None:
        return _not_found_detail(translator, selected_id)

    return {
        "found": True,
        "not_found_text": "",
        "heading": translator.i18n_text(
            "suggestion_detail_heading",
            {"suggestion_id": str(dto.id)},
        ),
        "meta": translator.i18n_text(
            "suggestion_detail_meta",
            {
                "status_label": _status_label(dto, translator),
                "author_label": _detail_author_label(dto),
                "created_at": dto.created_at.strftime(DETAIL_DATE_FORMAT),
            },
        ),
        "caption": dto.caption or "",
        "media": _detail_media(dto),
    }

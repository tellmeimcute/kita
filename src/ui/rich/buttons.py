from collections.abc import Sequence

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputRichBlockButtons,
    RichMessageButton,
)
from aiogram_dialog.api.entities import MarkupVariant

_RICH_FIELDS = frozenset(RichMessageButton.model_fields)
_PAYLOAD_FIELDS = _RICH_FIELDS - {"text", "style"}


def to_rich_button(button: InlineKeyboardButton) -> RichMessageButton | None:
    payload = button.model_dump(include=_RICH_FIELDS, exclude_none=True)
    if _PAYLOAD_FIELDS.isdisjoint(payload):
        return None
    return RichMessageButton.model_validate(payload)


def convert_row(row: Sequence[InlineKeyboardButton]) -> list[RichMessageButton]:
    buttons = [to_rich_button(button) for button in row]
    return [button for button in buttons if button is not None]


def build_button_blocks(markup: MarkupVariant | None) -> list[InputRichBlockButtons]:
    if not isinstance(markup, InlineKeyboardMarkup):
        return []
    rows = [buttons for row in markup.inline_keyboard if (buttons := convert_row(row))]
    return [InputRichBlockButtons(buttons=buttons) for buttons in rows]

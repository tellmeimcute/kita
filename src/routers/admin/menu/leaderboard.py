from collections.abc import Sequence
from dataclasses import dataclass

from aiogram.types import (
    InputRichBlockDivider,
    InputRichBlockParagraph,
    InputRichBlockSectionHeading,
    InputRichBlockTable,
    InputRichMessage,
    RichBlockTableCell,
    RichTextBold,
    RichTextItalic,
    RichTextMarked,
    RichTextUnion,
)

_HEADING_SIZE = 3
_WINNER_MARKER = "🥇"


@dataclass(frozen=True, slots=True)
class LeaderboardRow:
    marker: str
    name: str


def _cell(text: RichTextUnion, *, align: str) -> RichBlockTableCell:
    return RichBlockTableCell(align=align, valign="middle", text=text)


def _name_cell(row: LeaderboardRow) -> RichBlockTableCell:
    name = RichTextBold(text=row.name)
    if row.marker == _WINNER_MARKER:
        return _cell(RichTextMarked(text=name), align="left")
    return _cell(name, align="left")


def _build_table(rows: Sequence[LeaderboardRow]) -> InputRichBlockTable:
    return InputRichBlockTable(
        cells=[[_cell(row.marker, align="center"), _name_cell(row)] for row in rows],
        is_bordered=False,
        is_striped=True,
        is_compact=True,
    )


def build_top_authors_content(data: dict) -> InputRichMessage:
    rows: Sequence[LeaderboardRow] = data["rows"]
    empty_text: str = data["empty_text"]

    if not rows:
        return InputRichMessage(blocks=[InputRichBlockParagraph(text=empty_text)])

    return InputRichMessage(
        blocks=[
            InputRichBlockSectionHeading(text=data["title"], size=_HEADING_SIZE),
            InputRichBlockParagraph(text=RichTextItalic(text=data["subtitle"])),
            InputRichBlockDivider(),
            _build_table(rows),
        ],
    )

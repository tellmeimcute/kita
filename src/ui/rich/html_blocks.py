from html.parser import HTMLParser

from aiogram.types import (
    InputRichBlockParagraph,
    InputRichBlockUnion,
    RichTextBold,
    RichTextCode,
    RichTextItalic,
    RichTextSpoiler,
    RichTextStrikethrough,
    RichTextUnderline,
    RichTextUnion,
    RichTextUrl,
)
from loguru import logger

_FORMATTERS = {
    "b": RichTextBold,
    "i": RichTextItalic,
    "u": RichTextUnderline,
    "s": RichTextStrikethrough,
    "code": RichTextCode,
    "tg-spoiler": RichTextSpoiler,
}

_START_KINDS = {
    "b": "b",
    "strong": "b",
    "i": "i",
    "em": "i",
    "u": "u",
    "ins": "u",
    "s": "s",
    "strike": "s",
    "del": "s",
    "code": "code",
    "pre": "code",
    "tg-spoiler": "tg-spoiler",
}

_END_KINDS = {**_START_KINDS, "a": "url"}

_ROOT_FRAME = 0


def _join(parts: list[RichTextUnion]) -> RichTextUnion:
    merged: list[RichTextUnion] = []
    for part in parts:
        if isinstance(part, str):
            if not part:
                continue
            if merged and isinstance(merged[-1], str):
                merged[-1] += part
                continue
        merged.append(part)

    if len(merged) == 1 and isinstance(merged[0], str):
        return merged[0]
    return merged or ""


def _trim(text: RichTextUnion) -> RichTextUnion:
    if isinstance(text, str):
        return text.rstrip()
    if isinstance(text, list):
        while text and isinstance(text[-1], str) and not text[-1].strip():
            text.pop()
    return text


class _HtmlRichTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._stack: list[tuple[list[RichTextUnion], str | None, str | None]] = [
            ([], None, None),
        ]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "br":
            self._stack[-1][0].append("\n")
            return
        if tag == "a":
            self._stack.append(([], "url", dict(attrs).get("href") or ""))
            return
        if kind := _START_KINDS.get(tag):
            self._stack.append(([], kind, None))

    def handle_endtag(self, tag: str) -> None:
        expected = _END_KINDS.get(tag)
        if expected is None or len(self._stack) <= _ROOT_FRAME + 1:
            return
        parts, kind, extra = self._stack[-1]
        if kind != expected:
            return
        self._stack.pop()
        text = _join(parts)
        entity: RichTextUnion
        if kind == "url":
            entity = RichTextUrl(text=text, url=extra or "")
        else:
            entity = _FORMATTERS[kind](text=text)
        self._stack[-1][0].append(entity)

    def handle_data(self, data: str) -> None:
        self._stack[-1][0].append(data)

    def has_unclosed_tags(self) -> bool:
        return len(self._stack) > _ROOT_FRAME + 1

    def text(self) -> RichTextUnion:
        return _join(self._stack[_ROOT_FRAME][0])


def html_to_blocks(html: str) -> list[InputRichBlockUnion]:
    parser = _HtmlRichTextParser()
    parser.feed(html)
    parser.close()
    text = _trim(parser.text())

    if html.strip() and (parser.has_unclosed_tags() or not text):
        logger.warning("Dialog HTML is malformed, part of the message is lost: {!r}", html)
    if not text:
        return []
    return [InputRichBlockParagraph(text=text)]

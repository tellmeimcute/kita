from dataclasses import dataclass

from aiogram.types import (
    InputMediaAnimation,
    InputMediaDocument,
    InputMediaPhoto,
    InputMediaVideo,
    InputRichBlockAnimation,
    InputRichBlockDocument,
    InputRichBlockParagraph,
    InputRichBlockPhoto,
    InputRichBlockSectionHeading,
    InputRichBlockSlideshow,
    InputRichBlockUnion,
    InputRichBlockVideo,
    InputRichMessage,
)

PHOTO_TYPE = "photo"
VIDEO_TYPE = "video"
DOCUMENT_TYPE = "document"
ANIMATION_TYPE = "animation"
MEDIA_BLOCK_LIMIT = 10
SLIDESHOW_MIN_BLOCKS = 2
HEADING_SIZE = 3


@dataclass(frozen=True)
class DetailMedia:
    filetype: str
    telegram_file_id: str


def _media_block(item: DetailMedia) -> InputRichBlockUnion | None:
    if item.filetype == PHOTO_TYPE:
        return InputRichBlockPhoto(photo=InputMediaPhoto(media=item.telegram_file_id))
    if item.filetype == VIDEO_TYPE:
        return InputRichBlockVideo(video=InputMediaVideo(media=item.telegram_file_id))
    if item.filetype == DOCUMENT_TYPE:
        return InputRichBlockDocument(document=InputMediaDocument(media=item.telegram_file_id))
    if item.filetype == ANIMATION_TYPE:
        return InputRichBlockAnimation(animation=InputMediaAnimation(media=item.telegram_file_id))
    return None


def _media_blocks(media: list[DetailMedia]) -> list[InputRichBlockUnion]:
    blocks: list[InputRichBlockUnion] = []
    for item in media:
        block = _media_block(item)
        if block is None:
            continue
        blocks.append(block)
        if len(blocks) == MEDIA_BLOCK_LIMIT:
            break

    if len(blocks) < SLIDESHOW_MIN_BLOCKS:
        return blocks

    return [InputRichBlockSlideshow(blocks=blocks)]


def build_suggestion_detail_content(data: dict) -> InputRichMessage:
    if not data["found"]:
        return InputRichMessage(blocks=[InputRichBlockParagraph(text=data["not_found_text"])])

    blocks: list[InputRichBlockUnion] = [
        InputRichBlockSectionHeading(text=data["heading"], size=HEADING_SIZE),
        InputRichBlockParagraph(text=data["meta"]),
    ]
    blocks.extend(_media_blocks(data["media"]))

    caption: str = data["caption"]
    if caption.strip():
        blocks.append(InputRichBlockParagraph(text=caption))

    return InputRichMessage(blocks=blocks)

from dataclasses import dataclass
from datetime import datetime

from pydantic import computed_field

from core.enums import RenderType
from core.html import quote
from database.enums import SuggestionStatus

from .base import TrackableDto
from .media import MediaDTO
from .user import UserDTO


@dataclass(frozen=True, slots=True)
class DeclinedSuggestion:
    id: int
    author_id: int


class SuggestionBaseDTO(TrackableDto):
    id: int
    author_id: int
    status: SuggestionStatus

    caption: str | None
    media_group_id: str | None
    forwarded_from: str | None
    anonymous: bool = False

    created_at: datetime
    updated_at: datetime


class SuggestionFullDTO(SuggestionBaseDTO):
    author: UserDTO
    media: list[MediaDTO] = []

    @computed_field
    @property
    def render_type(self) -> RenderType:
        if not self.media and self.caption:
            return RenderType.MESSAGE
        return RenderType.MEDIAGROUP

    def to_i18n_kwargs(self) -> dict:
        data = self.model_dump(
            mode="json",
            exclude={"author", "media", "created_at", "updated_at"},
        )
        author = self.author.to_i18n_kwargs()

        updated_at = self.updated_at.strftime("%d/%m/%Y, %H:%M:%S")
        created_at = self.created_at.strftime("%d/%m/%Y, %H:%M:%S")

        data.update(
            author=author,
            caption=quote(self.caption or ""),
            forwarded_from=quote(self.forwarded_from),
            updated_at=updated_at,
            created_at=created_at,
        )

        return data

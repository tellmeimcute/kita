from datetime import datetime
from typing import TYPE_CHECKING

from core.html import quote

from .base import TrackableDto

if TYPE_CHECKING:
    from aiogram.types import User as AiogramUser


def _format_moment(value: datetime | None) -> str:
    return value.strftime("%d/%m/%Y, %H:%M:%S") if value else "—"


class UserDTO(TrackableDto):
    user_id: int
    username: str | None
    name: str
    language_code: str

    created_at: datetime | None = None
    updated_at: datetime | None = None

    def update_from_data(self, user_data: "AiogramUser"):
        new_data = {
            "name": user_data.full_name,
            "username": user_data.username,
        }

        current_data = self.model_dump(include=set(new_data))
        for key, value in new_data.items():
            if current_data[key] != value:
                setattr(self, key, value)

    def to_i18n_kwargs(self) -> dict:
        data = self.model_dump(mode="json")
        updated_at = _format_moment(self.updated_at)
        created_at = _format_moment(self.created_at)

        username = f"@{self.username}" if self.username else "N/A"

        data.update(
            name=quote(self.name),
            username=quote(username),
            updated_at=updated_at,
            created_at=created_at,
        )

        return data

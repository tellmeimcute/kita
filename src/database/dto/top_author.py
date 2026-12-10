from pydantic import BaseModel, ConfigDict

from core.schemas import UserStats

from .user import UserDTO


class TopAuthor(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    author: UserDTO
    stats: UserStats

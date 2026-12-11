from dataclasses import dataclass

from aiogram.types import InputRichMessage
from aiogram_dialog.api.entities import NewMessage


@dataclass
class RichNewMessage(NewMessage):
    rich_message: InputRichMessage | None = None

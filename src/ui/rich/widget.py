from collections.abc import Callable

from aiogram.types import InputRichMessage
from aiogram_dialog import DialogManager
from aiogram_dialog.widgets.common import WhenCondition
from aiogram_dialog.widgets.text import Text

RichBuilder = Callable[[dict], InputRichMessage]


class RichText(Text):
    def __init__(self, builder: RichBuilder, when: WhenCondition = None) -> None:
        super().__init__(when=when)
        self.builder = builder

    async def render_rich(self, data: dict) -> InputRichMessage:
        return self.builder(data)

    async def _render_text(self, data: dict, manager: DialogManager) -> str:
        raise TypeError("RichText requires RichWindow")

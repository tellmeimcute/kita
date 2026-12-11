from typing import Any, cast

from aiogram.types import UNSET_PARSE_MODE, InputRichMessage
from aiogram_dialog import DialogManager
from aiogram_dialog.api.entities import EVENT_CONTEXT_KEY, EventContext, MarkupVariant
from aiogram_dialog.api.protocols import DialogProtocol
from aiogram_dialog.widgets.utils import WidgetSrc
from aiogram_dialog.window import Window
from loguru import logger

from .buttons import build_button_blocks
from .entities import RichNewMessage
from .widget import RichText


class RichWindow(Window):
    def __init__(
        self,
        *widgets: WidgetSrc,
        rich_buttons: bool = False,
        **kwargs: Any,
    ) -> None:
        super().__init__(*widgets, **kwargs)
        if not isinstance(self.text, RichText):
            raise TypeError("RichWindow requires a RichText widget as its first widget")
        self.rich_text = self.text
        self.rich_buttons = rich_buttons
        if self.parse_mode is not UNSET_PARSE_MODE:
            logger.warning(
                "RichWindow ignores parse_mode: rich messages carry formatting themselves",
            )
            self.parse_mode = None

    async def render(
        self,
        dialog: DialogProtocol,
        manager: DialogManager,
    ) -> RichNewMessage:
        logger.debug("Show rich window: {}", self)
        chat = manager.middleware_data["event_chat"]
        try:
            data = await self.load_data(dialog, manager)
        except Exception:
            logger.error("Cannot get window data for state {}", self.state)
            raise
        try:
            rich_message = await self.rich_text.render_rich(data)
            keyboard = await self.render_kbd(data, manager)
            rich_message, reply_markup = self._with_body_buttons(rich_message, keyboard)

            event_context = cast(EventContext, manager.middleware_data.get(EVENT_CONTEXT_KEY))
            return RichNewMessage(
                chat=chat,
                thread_id=event_context.thread_id,
                business_connection_id=event_context.business_connection_id,
                text="",
                reply_markup=reply_markup,
                parse_mode=None,
                protect_content=self.protect_content,
                media=await self.render_media(data, manager),
                link_preview_options=await self.render_link_preview(data, manager),
                rich_message=rich_message,
            )
        except Exception:
            logger.error("Cannot render window for state {}", self.state)
            raise

    def _with_body_buttons(
        self,
        message: InputRichMessage,
        keyboard: MarkupVariant | None,
    ) -> tuple[InputRichMessage, MarkupVariant | None]:
        if not self.rich_buttons:
            return message, keyboard
        button_blocks = build_button_blocks(keyboard)
        if not button_blocks:
            return message, keyboard
        return (
            InputRichMessage(
                blocks=[*(message.blocks or []), *button_blocks],
                is_rtl=message.is_rtl,
            ),
            None,
        )

from aiogram.types import KeyboardButton, ReplyKeyboardMarkup
from aiogram.utils.i18n import gettext as _


class ReplyKeyboard:
    @classmethod
    def build(cls, *buttons: list[KeyboardButton], one_time: bool = False):
        return ReplyKeyboardMarkup(
            keyboard=list(buttons),
            resize_keyboard=True,
            one_time_keyboard=one_time,
        )

    @classmethod
    def viewer_actions(cls):
        return cls.build(
            [KeyboardButton(text=_("viewer_accept")), KeyboardButton(text=_("viewer_decline"))],
            [
                KeyboardButton(text=_("viewer_message_to_user_btn")),
                KeyboardButton(text=_("ban_btn")),
            ],
            [KeyboardButton(text=_("command_cancel"))],
        )

    @classmethod
    def viewer_back(cls):
        return cls.build([KeyboardButton(text=_("viewer_back_btn"))])

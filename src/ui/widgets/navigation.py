from aiogram.fsm.state import State
from aiogram_dialog import ShowMode
from aiogram_dialog.widgets.common import WhenCondition
from aiogram_dialog.widgets.kbd import SwitchTo

from ui.widgets.i18n_text import I18nText


def back_button(
    state: State,
    id: str = "back",  # noqa: A002
    show_mode: ShowMode | None = None,
    when: WhenCondition = None,
) -> SwitchTo:
    return SwitchTo(
        I18nText("back_btn"),
        id=id,
        state=state,
        show_mode=show_mode,
        when=when,
    )

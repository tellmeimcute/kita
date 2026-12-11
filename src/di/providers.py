from typing import cast

from aiogram import Bot
from aiogram.fsm.context import FSMContext
from aiogram.types import Chat, User
from aiogram.utils.i18n import I18n
from aiogram_dialog import BgManagerFactory
from aiogram_dialog.manager.bg_manager import BgManager
from dishka import Provider, Scope, provide
from dishka.integrations.aiogram import AiogramMiddlewareData

from core.i18n_translator import Translator
from interfaces import SuggestionQueueProtocol, SuggestionViewerProtocol
from ui.suggestion_queue import SuggestionQueue
from ui.suggestion_viewer import SuggestionViewer
from utils.message_parser import MessageParser
from utils.suggestion_utils import SuggestionUtils


class ViewerProvider(Provider):
    scope = Scope.REQUEST

    suggestion_queue = provide(SuggestionQueue, provides=SuggestionQueueProtocol)
    suggestion_viewer = provide(SuggestionViewer, provides=SuggestionViewerProtocol)


class UtilsProvider(Provider):
    scope = Scope.APP

    suggestion_utils = provide(SuggestionUtils, scope=Scope.REQUEST)
    translator = provide(Translator)
    message_parser = provide(MessageParser)

    @provide
    def i18n(self) -> I18n:
        return I18n(path="locales", default_locale="ru", domain="messages")


class FSMProvider(Provider):
    scope = Scope.REQUEST

    @provide
    async def fsm_context(self, middleware_data: AiogramMiddlewareData) -> FSMContext:
        return middleware_data["state"]

    @provide
    async def background_manager(self, middleware_data: AiogramMiddlewareData) -> BgManager:
        bg_factory: BgManagerFactory = middleware_data["dialog_bg_factory"]
        from_user: User = middleware_data["event_from_user"]
        chat: Chat = middleware_data["event_chat"]
        bot: Bot = middleware_data["bot"]
        
        return cast(BgManager, bg_factory.bg(bot, from_user.id, chat.id))

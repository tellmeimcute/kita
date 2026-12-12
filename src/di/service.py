from dishka import Provider, Scope, provide

from interfaces import (
    BroadcastServiceProtocol,
    MessageNotifierProtocol,
    SuggestionNotifierProtocol,
    SuggestionServiceProtocol,
    WebhookServiceProtocol,
)
from services.broadcast import BroadcastService
from services.notifier import MessageNotifier, SuggestionNotifier
from services.suggestion import SuggestionService
from services.webhooks import WebhookService


class ServiceProvider(Provider):
    scope = Scope.REQUEST

    webhook_service = provide(WebhookService, provides=WebhookServiceProtocol, scope=Scope.APP)
    msg_notifier = provide(MessageNotifier, provides=MessageNotifierProtocol)
    suggestion_notifier = provide(SuggestionNotifier, provides=SuggestionNotifierProtocol)
    suggestion_service = provide(SuggestionService, provides=SuggestionServiceProtocol)
    broadcast_service = provide(BroadcastService, provides=BroadcastServiceProtocol)

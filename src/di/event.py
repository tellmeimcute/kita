from typing import Any, cast

from dishka import AsyncContainer, Provider, Scope, provide

from events import EventBus, EventListener, ListenerRegistry
from events.listeners import (
    EnqueueAdminNotifyNewSuggestion,
    EnqueueAdminNotifyNewUser,
    EnqueueBroadcastStarted,
    EnqueueNewUserbot,
    EnqueueSuggestionAccepted,
    ReportBroadcastFinished,
)
from interfaces import EventBusProtocol, ListenerResolverProtocol

APPLICATION_LISTENERS: tuple[type[EventListener[Any]], ...] = (
    EnqueueAdminNotifyNewSuggestion,
    EnqueueBroadcastStarted,
    EnqueueSuggestionAccepted,
    EnqueueAdminNotifyNewUser,
    EnqueueNewUserbot,
    ReportBroadcastFinished,
)


def register_listeners(registry: ListenerRegistry) -> None:
    for listener_type in APPLICATION_LISTENERS:
        registry.add(listener_type)


class EventProvider(Provider):
    scope = Scope.REQUEST

    notify_new_suggestion = provide(EnqueueAdminNotifyNewSuggestion)
    broadcast_started = provide(EnqueueBroadcastStarted)
    broadcast_finished = provide(ReportBroadcastFinished)
    suggestion_accepted = provide(EnqueueSuggestionAccepted)
    notify_new_user = provide(EnqueueAdminNotifyNewUser)
    new_userbot = provide(EnqueueNewUserbot)

    @provide(scope=Scope.APP)
    def listener_registry(self) -> ListenerRegistry:
        """Filled by ``register_listeners`` at startup."""

        return ListenerRegistry()

    @provide
    def event_bus(
        self,
        registry: ListenerRegistry,
        container: AsyncContainer,
    ) -> EventBusProtocol:
        return EventBus(registry, cast(ListenerResolverProtocol, container))

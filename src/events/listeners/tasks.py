from aiogram.utils.i18n import I18n

from core.userbot_dispatcher import UserbotDispatcherState
from database.enums import BroadcastStatus
from events.base import EventListener
from events.definitions import (
    BroadcastFinished,
    BroadcastStarted,
    SuggestionAccepted,
    SuggestionCreated,
    UserbotRegistered,
    UserProfileCreated,
)
from interfaces import MessageNotifierProtocol, UserBotServiceProtocol, UserServiceProtocol
from task_queue.tasks import (
    admin_notify_new_suggestion,
    admin_notify_new_user,
    new_userbot,
    run_broadcast,
    suggestion_accepted,
)

BROADCAST_REPORTS = {
    BroadcastStatus.COMPLETED: "broadcast_completed",
    BroadcastStatus.COMPLETED_WITH_ERRORS: "broadcast_completed",
    BroadcastStatus.CANCELLED: "broadcast_report_cancelled",
    BroadcastStatus.FAILED: "broadcast_report_failed",
}


class EnqueueAdminNotifyNewSuggestion(EventListener[SuggestionCreated]):
    event_type = SuggestionCreated

    async def handle(self, event: SuggestionCreated) -> None:
        await admin_notify_new_suggestion.kiq(  # ty: ignore[no-matching-overload]
            bot_id=event.bot_id,
            suggestion_id=event.suggestion_id,
        )


class EnqueueSuggestionAccepted(EventListener[SuggestionAccepted]):
    event_type = SuggestionAccepted

    async def handle(self, event: SuggestionAccepted) -> None:
        await suggestion_accepted.kiq(  # ty: ignore[no-matching-overload]
            bot_id=event.bot_id,
            suggestion_id=event.suggestion_id,
        )


class EnqueueAdminNotifyNewUser(EventListener[UserProfileCreated]):
    event_type = UserProfileCreated

    def __init__(self, userbot_service: UserBotServiceProtocol):
        self._userbot_service = userbot_service

    async def handle(self, event: UserProfileCreated) -> None:
        # the registrar bot is not a row of ``userbots``: it has no owner to notify
        if await self._userbot_service.get(event.bot_id) is None:
            return

        await admin_notify_new_user.kiq(  # ty: ignore[no-matching-overload]
            bot_id=event.bot_id,
            new_user_id=event.user_id,
        )


class EnqueueNewUserbot(EventListener[UserbotRegistered]):
    event_type = UserbotRegistered

    def __init__(self, userbot_dispatcher: UserbotDispatcherState):
        self._userbot_dispatcher = userbot_dispatcher

    async def handle(self, event: UserbotRegistered) -> None:
        await new_userbot.kiq(  # ty: ignore[no-matching-overload]
            bot_id=event.bot_id,
            userbot_id=event.userbot_id,
            owner_id=event.owner_id,
            allowed_updates=self._userbot_dispatcher.allowed_updates,
        )


class EnqueueBroadcastStarted(EventListener[BroadcastStarted]):
    event_type = BroadcastStarted

    async def handle(self, event: BroadcastStarted) -> None:
        await run_broadcast.kiq(  # ty: ignore[no-matching-overload]
            bot_id=event.bot_id,
            broadcast_id=event.broadcast_id,
        )


class ReportBroadcastFinished(EventListener[BroadcastFinished]):
    event_type = BroadcastFinished

    def __init__(
        self,
        user_service: UserServiceProtocol,
        notifier: MessageNotifierProtocol,
        i18n: I18n,
    ):
        self._user_service = user_service
        self._notifier = notifier
        self._i18n = i18n

    async def handle(self, event: BroadcastFinished) -> None:
        i18n_key = BROADCAST_REPORTS.get(event.status)
        if i18n_key is None:
            return

        caller = await self._user_service.get(event.created_by)
        if caller is None:
            return

        with self._i18n.context(), self._i18n.use_locale(caller.language_code):
            await self._notifier.send_text(
                caller,
                i18n_key,
                {
                    "total": event.total,
                    "delivered": event.delivered,
                    "failure": event.failure,
                    "reason": event.error or "-",
                },
            )

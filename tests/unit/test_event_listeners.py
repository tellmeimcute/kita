from unittest.mock import AsyncMock, MagicMock

from database.enums import BroadcastStatus
from events import BroadcastFinished, UserProfileCreated
from events.listeners import EnqueueAdminNotifyNewUser, ReportBroadcastFinished
from task_queue.tasks import admin_notify_new_user

EVENT = UserProfileCreated(bot_id=100, user_id=555)


async def test_new_profile_of_a_registered_bot_notifies_the_owner(monkeypatch):
    kiq = AsyncMock()
    monkeypatch.setattr(admin_notify_new_user, "kiq", kiq)
    userbot_service = MagicMock(get=AsyncMock(return_value=MagicMock()))

    await EnqueueAdminNotifyNewUser(userbot_service).handle(EVENT)

    userbot_service.get.assert_awaited_once_with(100)
    kiq.assert_awaited_once_with(bot_id=100, new_user_id=555)


async def test_new_profile_of_a_bot_without_owner_is_skipped(monkeypatch):
    kiq = AsyncMock()
    monkeypatch.setattr(admin_notify_new_user, "kiq", kiq)
    userbot_service = MagicMock(get=AsyncMock(return_value=None))

    await EnqueueAdminNotifyNewUser(userbot_service).handle(EVENT)

    kiq.assert_not_awaited()


def make_report_listener(caller) -> tuple[ReportBroadcastFinished, MagicMock, MagicMock]:
    user_service = MagicMock(get=AsyncMock(return_value=caller))
    notifier = MagicMock(send_text=AsyncMock())
    listener = ReportBroadcastFinished(user_service, notifier, MagicMock())
    return listener, user_service, notifier


async def test_broadcast_report_failure_carries_the_reason():
    caller = MagicMock(language_code="ru")
    listener, user_service, notifier = make_report_listener(caller)
    event = BroadcastFinished(
        bot_id=100,
        broadcast_id=7,
        created_by=555,
        status=BroadcastStatus.FAILED,
        total=25,
        delivered=0,
        failure=25,
        error="unauthorized",
    )

    await listener.handle(event)

    user_service.get.assert_awaited_once_with(555)
    notifier.send_text.assert_awaited_once_with(
        caller,
        "broadcast_report_failed",
        {"total": 25, "delivered": 0, "failure": 25, "reason": "unauthorized"},
    )


async def test_broadcast_report_cancelled():
    caller = MagicMock(language_code="ru")
    listener, _, notifier = make_report_listener(caller)
    event = BroadcastFinished(
        bot_id=100,
        broadcast_id=7,
        created_by=555,
        status=BroadcastStatus.CANCELLED,
        total=10,
        delivered=3,
        failure=7,
    )

    await listener.handle(event)

    notifier.send_text.assert_awaited_once_with(
        caller,
        "broadcast_report_cancelled",
        {"total": 10, "delivered": 3, "failure": 7, "reason": "-"},
    )


async def test_broadcast_report_without_a_caller_is_skipped():
    listener, _, notifier = make_report_listener(None)

    await listener.handle(
        BroadcastFinished(
            bot_id=100,
            broadcast_id=7,
            created_by=555,
            status=BroadcastStatus.COMPLETED,
            total=1,
            delivered=1,
            failure=0,
        )
    )

    notifier.send_text.assert_not_awaited()

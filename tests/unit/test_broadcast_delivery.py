from datetime import UTC, datetime
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, MagicMock

from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
    TelegramUnauthorizedError,
)
from aiogram.types import Chat, Message

from core.config import Config
from core.config.broadcast import BroadcastConfig
from database.dto import BroadcastDTO, BroadcastRecipientDTO, SendResult
from database.enums import BroadcastRecipientStatus, BroadcastStatus
from usecases.broadcast import RunBroadcastUseCase, StartBroadcastUseCase
from usecases.broadcast.deliver import DeliverBroadcastBatchUseCase

METHOD = MagicMock()


def test_user_blocked_bot_is_blocked() -> None:
    status, code, delay = classify(
        TelegramForbiddenError(METHOD, "Forbidden: bot was blocked by the user")
    )

    assert status is BroadcastRecipientStatus.BLOCKED
    assert code == "user_blocked_bot"
    assert delay is None


def test_user_deactivated_is_dead() -> None:
    status, code, delay = classify(
        TelegramForbiddenError(METHOD, "Forbidden: user is deactivated")
    )

    assert status is BroadcastRecipientStatus.DEAD
    assert code == "user_deactivated"
    assert delay is None


def test_forbidden_chat_is_source_unavailable() -> None:
    status, code, delay = classify(
        TelegramForbiddenError(METHOD, "Forbidden: bot is not a member of the channel chat")
    )

    assert status is BroadcastRecipientStatus.DEAD
    assert code == "source_chat_unavailable"
    assert delay is None


def test_retry_after_reschedules_at_telegram_delay() -> None:
    status, code, delay = classify(TelegramRetryAfter(METHOD, "flood", retry_after=42))

    assert status is BroadcastRecipientStatus.PENDING
    assert code == "retry_after"
    assert delay == 42.0


def test_bad_request_on_source_message() -> None:
    status, code, delay = classify(
        TelegramBadRequest(METHOD, "Bad Request: message to copy not found")
    )

    assert status is BroadcastRecipientStatus.DEAD
    assert code == "source_message_unavailable"
    assert delay is None


def test_bad_request_is_dead_but_not_systemic() -> None:
    status, code, delay = classify(TelegramBadRequest(METHOD, "Bad Request: PEER_ID_INVALID"))

    assert status is BroadcastRecipientStatus.DEAD
    assert code == "bad_request"
    assert delay is None


def test_unauthorized_is_dead() -> None:
    status, code, delay = classify(TelegramUnauthorizedError(METHOD, "Unauthorized"))

    assert status is BroadcastRecipientStatus.DEAD
    assert code == "unauthorized"
    assert delay is None


def test_network_error_is_retryable() -> None:
    status, code, delay = classify(TelegramNetworkError(METHOD, "Connection reset"))

    assert status is BroadcastRecipientStatus.PENDING
    assert code == "telegramnetworkerror"
    assert delay is None


def test_server_error_is_retryable() -> None:
    status, code, delay = classify(TelegramServerError(METHOD, "Bad Gateway"))

    assert status is BroadcastRecipientStatus.PENDING
    assert code == "telegramservererror"
    assert delay is None


def test_unexpected_error_is_retryable() -> None:
    status, code, delay = classify(ValueError("boom"))

    assert status is BroadcastRecipientStatus.PENDING
    assert code == "valueerror"
    assert delay is None


def make_result(code: str | None, status=BroadcastRecipientStatus.DEAD) -> SendResult:
    return SendResult(
        broadcast_id=1,
        recipient_id=1,
        user_id=555,
        attempts=1,
        status=status,
        error_code=code,
    )


def test_abort_code_on_systemic_batch() -> None:
    results = [make_result("unauthorized") for _ in range(5)]

    assert make_run()._abort_code(results) == "unauthorized"


def test_abort_code_ignores_small_batches() -> None:
    results = [make_result("unauthorized")]

    assert make_run()._abort_code(results) is None


def test_abort_code_ignores_mixed_failures() -> None:
    results = [make_result("source_message_unavailable"), make_result("bad_request")]

    assert make_run(min_samples=2)._abort_code(results) is None


def test_abort_code_ignores_per_user_failures() -> None:
    results = [make_result("bad_request") for _ in range(5)]

    assert make_run()._abort_code(results) is None


def test_abort_code_ignores_delivered_batch() -> None:
    results = [make_result(None, BroadcastRecipientStatus.SENT) for _ in range(5)]

    assert make_run()._abort_code(results) is None


def test_retry_code_on_transient_batch() -> None:
    results = [
        make_result("telegramnetworkerror", BroadcastRecipientStatus.PENDING) for _ in range(5)
    ]

    assert make_run()._retry_code(results) == "telegramnetworkerror"


def test_retry_code_ignores_flood_waits() -> None:
    results = [make_result("retry_after", BroadcastRecipientStatus.PENDING) for _ in range(5)]

    assert make_run()._retry_code(results) is None


def test_retry_code_ignores_retired_recipients() -> None:
    results = [make_result("bad_request") for _ in range(5)]

    assert make_run()._retry_code(results) is None


def make_broadcast(**kwargs) -> BroadcastDTO:
    now = datetime.now(UTC)
    defaults = {
        "id": 1,
        "bot_id": 123,
        "created_by": 555,
        "idempotency_key": "key-1",
        "source_chat_id": 999,
        "source_message_ids": [10, 11],
        "is_forwarded": False,
        "status": BroadcastStatus.RUNNING,
        "total_recipients": 1,
        "delivered": 0,
        "failed": 0,
        "blocked": 0,
        "worker_id": None,
        "owned_since": None,
        "heartbeat_at": None,
        "snapshot_at": None,
        "last_error": None,
        "started_at": now,
        "finished_at": None,
        "created_at": now,
        "updated_at": now,
    }
    defaults.update(kwargs)
    return BroadcastDTO(**defaults)


def make_claim(**kwargs) -> BroadcastRecipientDTO:
    now = datetime.now(UTC)
    defaults = {
        "id": 77,
        "broadcast_id": 1,
        "bot_id": 123,
        "user_id": 555,
        "status": BroadcastRecipientStatus.SENDING,
        "attempts": 1,
        "next_attempt_at": now,
        "claimed_at": now,
        "sent_at": None,
        "message_ids": None,
        "error_code": None,
        "created_at": now,
        "updated_at": now,
    }
    defaults.update(kwargs)
    return BroadcastRecipientDTO(**defaults)


def classify(exc: BaseException) -> tuple[BroadcastRecipientStatus, str, float | None]:
    return make_deliver(MagicMock())._classify(exc)


def make_run(min_samples: int = 5) -> RunBroadcastUseCase:
    context = MagicMock()
    context.get_current.return_value = MagicMock(id=123)
    config = cast(
        Config, SimpleNamespace(broadcast=BroadcastConfig(abort_min_samples=min_samples))
    )
    return RunBroadcastUseCase(
        context,
        MagicMock(),
        MagicMock(),
        MagicMock(),
        MagicMock(),
        config,
        MagicMock(),
        MagicMock(),
    )


def make_deliver(notifier) -> DeliverBroadcastBatchUseCase:
    context = MagicMock()
    context.get_current.return_value = MagicMock(id=123)
    config = cast(Config, SimpleNamespace(broadcast=BroadcastConfig()))
    return DeliverBroadcastBatchUseCase(context, notifier, config)


async def test_deliver_copies_and_reports_sent_ids() -> None:
    notifier = MagicMock()
    notifier.copy = AsyncMock(
        return_value=[SimpleNamespace(message_id=1), SimpleNamespace(message_id=2)]
    )
    notifier.forward = AsyncMock()

    results = await make_deliver(notifier).execute(make_broadcast(), [make_claim()])

    assert len(results) == 1
    assert results[0].status is BroadcastRecipientStatus.SENT
    assert results[0].message_ids == (1, 2)
    notifier.copy.assert_awaited_once_with(555, 999, [10, 11])
    notifier.forward.assert_not_awaited()


async def test_deliver_forwards_when_flagged() -> None:
    notifier = MagicMock()
    notifier.forward = AsyncMock(return_value=[SimpleNamespace(message_id=3)])
    notifier.copy = AsyncMock()

    results = await make_deliver(notifier).execute(
        make_broadcast(is_forwarded=True), [make_claim()]
    )

    assert results[0].status is BroadcastRecipientStatus.SENT
    notifier.forward.assert_awaited_once_with(555, 999, [10, 11])


async def test_deliver_blocked_user() -> None:
    notifier = MagicMock()
    notifier.copy = AsyncMock(
        side_effect=TelegramForbiddenError(METHOD, "bot was blocked by the user")
    )

    results = await make_deliver(notifier).execute(make_broadcast(), [make_claim()])

    assert results[0].status is BroadcastRecipientStatus.BLOCKED
    assert results[0].error_code == "user_blocked_bot"


async def test_deliver_reschedules_on_flood() -> None:
    notifier = MagicMock()
    notifier.copy = AsyncMock(
        side_effect=TelegramRetryAfter(METHOD, "too many requests", retry_after=30)
    )

    results = await make_deliver(notifier).execute(make_broadcast(), [make_claim()])

    assert results[0].status is BroadcastRecipientStatus.PENDING
    assert results[0].error_code == "retry_after"
    assert results[0].reschedule_delay_seconds == 30.0


async def test_deliver_empty_result_is_dead() -> None:
    notifier = MagicMock()
    notifier.copy = AsyncMock(return_value=[])

    results = await make_deliver(notifier).execute(make_broadcast(), [make_claim()])

    assert results[0].status is BroadcastRecipientStatus.DEAD
    assert results[0].error_code == "empty_result"


async def test_deliver_handles_every_recipient_independently() -> None:
    notifier = MagicMock()

    async def copy(target, source_chat, message_ids):
        if target == 2:
            raise TelegramBadRequest(METHOD, "message to copy not found")
        return [SimpleNamespace(message_id=target)]

    notifier.copy = AsyncMock(side_effect=copy)

    claims = [make_claim(id=1, user_id=1), make_claim(id=2, user_id=2)]
    results = await make_deliver(notifier).execute(make_broadcast(), claims)

    by_user = {r.user_id: r.status for r in results}
    assert by_user == {
        1: BroadcastRecipientStatus.SENT,
        2: BroadcastRecipientStatus.DEAD,
    }


def test_prepare_reads_album_and_forward_origin() -> None:
    chat = Chat(id=-100999, type="private")
    first = Message(message_id=10, date=datetime.now(UTC), chat=chat)
    second = Message(message_id=11, date=datetime.now(UTC), chat=chat)

    data = StartBroadcastUseCase.prepare(first, (first, second))

    assert data.source_chat_id == -100999
    assert data.source_message_ids == [10, 11]
    assert data.is_forwarded is False

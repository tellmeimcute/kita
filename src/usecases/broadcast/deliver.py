import asyncio
from collections.abc import Sequence

from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramRetryAfter,
    TelegramUnauthorizedError,
)
from loguru import logger

from core.config import Config
from core.consts import FLOOD_CONTROL_ERROR_CODE
from database.dto import BroadcastDTO, BroadcastRecipientDTO, SendResult
from database.enums import BroadcastRecipientStatus
from interfaces import BotContextProtocol, MessageNotifierProtocol
from interfaces.mixins import BotMixin

SYSTEMIC_ERROR_CODES = frozenset(
    {
        "unauthorized",
        "source_message_unavailable",
        "source_chat_unavailable",
    }
)

BLOCKED_MARKERS = ("blocked by the user",)
DEACTIVATED_MARKERS = ("deactivated",)
SOURCE_CHAT_MARKERS = (
    "chat not found",
    "not a member",
    "not enough rights",
    "chat_write_forbidden",
    "kicked",
)
SOURCE_MESSAGE_MARKERS = (
    "message to copy not found",
    "message to forward not found",
    "message can't be copied",
    "message can't be forwarded",
    "message not found",
    "message_id_invalid",
)


class DeliverBroadcastBatchUseCase(BotMixin):
    __slots__ = ("_notifier", "_config", "_semaphore")

    def __init__(
        self,
        bot_context: BotContextProtocol,
        notifier: MessageNotifierProtocol,
        config: Config,
    ):
        super().__init__(bot_context)
        self._notifier = notifier
        self._config = config
        self._semaphore = asyncio.Semaphore(config.broadcast.concurrency)

    async def execute(
        self,
        broadcast: BroadcastDTO,
        claims: Sequence[BroadcastRecipientDTO],
    ) -> list[SendResult]:
        if not claims:
            return []

        outcomes = await asyncio.gather(
            *(self._deliver_one(broadcast, claim) for claim in claims),
            return_exceptions=True,
        )

        results: list[SendResult] = []
        for claim, outcome in zip(claims, outcomes, strict=True):
            if isinstance(outcome, asyncio.CancelledError):
                raise outcome
            if isinstance(outcome, SendResult):
                results.append(outcome)
                continue

            logger.error(
                "Broadcast {} delivery to {} crashed: {}",
                broadcast.id,
                claim.user_id,
                type(outcome).__name__,
            )
            results.append(
                SendResult(
                    broadcast_id=broadcast.id,
                    recipient_id=claim.id,
                    user_id=claim.user_id,
                    attempts=claim.attempts,
                    status=BroadcastRecipientStatus.PENDING,
                    error_code=type(outcome).__name__.lower(),
                    reschedule_delay_seconds=self._config.broadcast.retry_backoff_seconds,
                )
            )
        return results

    async def _deliver_one(
        self,
        broadcast: BroadcastDTO,
        claim: BroadcastRecipientDTO,
    ) -> SendResult:
        send = self._notifier.forward if broadcast.is_forwarded else self._notifier.copy

        async with self._semaphore:
            try:
                sent = await send(
                    claim.user_id,
                    broadcast.source_chat_id,
                    list(broadcast.source_message_ids),
                )
            except Exception as exc:
                status, error_code, delay = self._classify(exc)
                if status is BroadcastRecipientStatus.PENDING and delay is None:
                    delay = self._config.broadcast.retry_backoff_seconds
                logger.warning(
                    "Broadcast {} delivery to {} failed: {} ({}) -> {} delay={}",
                    broadcast.id,
                    claim.user_id,
                    type(exc).__name__,
                    error_code,
                    status,
                    delay,
                )
                return SendResult(
                    broadcast_id=broadcast.id,
                    recipient_id=claim.id,
                    user_id=claim.user_id,
                    attempts=claim.attempts,
                    status=status,
                    error_code=error_code,
                    reschedule_delay_seconds=delay,
                )

        message_ids = tuple(message.message_id for message in sent or ())
        if not message_ids:
            return SendResult(
                broadcast_id=broadcast.id,
                recipient_id=claim.id,
                user_id=claim.user_id,
                attempts=claim.attempts,
                status=BroadcastRecipientStatus.DEAD,
                error_code="empty_result",
            )

        return SendResult(
            broadcast_id=broadcast.id,
            recipient_id=claim.id,
            user_id=claim.user_id,
            attempts=claim.attempts,
            status=BroadcastRecipientStatus.SENT,
            message_ids=message_ids,
        )

    def _classify(
        self,
        exc: BaseException,
    ) -> tuple[BroadcastRecipientStatus, str, float | None]:
        if isinstance(exc, TelegramRetryAfter):
            return (
                BroadcastRecipientStatus.PENDING,
                FLOOD_CONTROL_ERROR_CODE,
                float(exc.retry_after),
            )
        if isinstance(exc, TelegramUnauthorizedError):
            return BroadcastRecipientStatus.DEAD, "unauthorized", None

        detail = (getattr(exc, "message", None) or str(exc)).lower()
        error_code = type(exc).__name__.lower()

        if isinstance(exc, TelegramForbiddenError):
            if any(marker in detail for marker in BLOCKED_MARKERS):
                return BroadcastRecipientStatus.BLOCKED, "user_blocked_bot", None

            error_code = "forbidden"
            if any(marker in detail for marker in DEACTIVATED_MARKERS):
                error_code = "user_deactivated"
            elif any(marker in detail for marker in SOURCE_CHAT_MARKERS):
                error_code = "source_chat_unavailable"
            return BroadcastRecipientStatus.DEAD, error_code, None

        if isinstance(exc, TelegramBadRequest):
            error_code = "bad_request"
            if any(marker in detail for marker in SOURCE_MESSAGE_MARKERS):
                error_code = "source_message_unavailable"
            return BroadcastRecipientStatus.DEAD, error_code, None

        return BroadcastRecipientStatus.PENDING, error_code, None

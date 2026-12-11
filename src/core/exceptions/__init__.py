from .bot import BotNotRegisteredError
from .broadcast import (
    BroadcastAlreadyRunning,
    BroadcastCancelNotAllowed,
    BroadcastError,
    BroadcastNotFound,
    BroadcastSourceUnavailable,
)
from .payload import UnsupportedPayload
from .sql import UserImmuneError
from .userbot import (
    BadRequestError,
    ChannelNotFoundError,
    InsufficientPermissionsError,
    InvalidPostEmojiError,
    InvalidTokenError,
    NotAChannelError,
    TokenFromAnotherBotError,
    UserbotAlreadyExistsError,
    UserbotBanned,
    UserbotError,
    UserbotLimitExceededError,
    UserbotNotFoundError,
)

__all__ = (
    "BotNotRegisteredError",
    "BroadcastAlreadyRunning",
    "BroadcastCancelNotAllowed",
    "BroadcastError",
    "BroadcastNotFound",
    "BroadcastSourceUnavailable",
    "UnsupportedPayload",
    "UserImmuneError",
    "UserbotError",
    "InvalidPostEmojiError",
    "InvalidTokenError",
    "ChannelNotFoundError",
    "NotAChannelError",
    "InsufficientPermissionsError",
    "UserbotAlreadyExistsError",
    "BadRequestError",
    "UserbotNotFoundError",
    "UserbotBanned",
    "UserbotLimitExceededError",
    "TokenFromAnotherBotError",
)

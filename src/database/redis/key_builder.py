from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class RedisKey:
    bot_id: int | None = None
    user_id: int | None = None


@dataclass(frozen=True)
class MediaGroupKey(RedisKey):
    media_group_id: str | None = None


class KeyBuilder(ABC):
    @abstractmethod
    def build(
        self,
        key: RedisKey,
        part: str | list[str] | None = None,
    ) -> str: ...


class KitaKeyBuilder(KeyBuilder):
    def __init__(
        self,
        *,
        prefix: str = "kita",
        separator: str = ":",
        with_bot_id: bool = True,
        with_user_id: bool = True,
    ):
        self.prefix = prefix
        self.separator = separator
        self.with_user_id = with_user_id
        self.with_bot_id = with_bot_id

    def build(
        self,
        key: RedisKey,
        part: str | list[str] | None = None,
    ) -> str:
        parts = [self.prefix]
        if self.with_bot_id:
            parts.append(str(key.bot_id))
        if self.with_user_id:
            parts.append(str(key.user_id))

        if isinstance(part, str):
            parts.append(part)
        if isinstance(part, list):
            parts.extend(part)

        return self.separator.join(parts)


class MediaGroupKeyBuilder(KitaKeyBuilder):
    def build(
        self,
        key: RedisKey,
        part: str | list[str] | None = None,
    ) -> str:
        if not isinstance(key, MediaGroupKey):
            raise TypeError("MediaGroupKeyBuilder takes MediaGroupKey only")

        parts = [self.prefix]

        if self.with_bot_id:
            parts.append(str(key.bot_id))
        if self.with_user_id:
            parts.append(str(key.user_id))

        parts.append(str(key.media_group_id))
        if isinstance(part, str):
            parts.append(part)
        elif part:
            parts.extend(part)

        return self.separator.join(parts)

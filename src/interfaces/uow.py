from typing import Protocol

from .repository import (
    BroadcastRecipientRepositoryProtocol,
    BroadcastRepositoryProtocol,
    MediaRepositoryProtocol,
    SuggestionRepositoryProtocol,
    UserProfileRepositoryProtocol,
    UserRepositoryProtocol,
)


class UnitOfWorkProtocol(Protocol):
    users: UserRepositoryProtocol
    profiles: UserProfileRepositoryProtocol
    suggestions: SuggestionRepositoryProtocol
    medias: MediaRepositoryProtocol
    broadcasts: BroadcastRepositoryProtocol
    broadcast_recipients: BroadcastRecipientRepositoryProtocol

    async def transaction(self): ...

    async def commit(self): ...

    async def rollback(self): ...

from contextlib import AbstractAsyncContextManager
from typing import Protocol


class UnitOfWorkProtocol(Protocol):
    def transaction(self) -> AbstractAsyncContextManager[None]: ...

    async def commit(self): ...

    async def rollback(self): ...

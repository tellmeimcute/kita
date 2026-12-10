from contextlib import asynccontextmanager

from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from database.redis import CacheJournal
from interfaces import (
    BotContextProtocol,
    BroadcastRecipientRepositoryProtocol,
    BroadcastRepositoryProtocol,
    EventBusProtocol,
    MediaRepositoryProtocol,
    SuggestionRepositoryProtocol,
    UserProfileRepositoryProtocol,
    UserRepositoryProtocol,
)


class UnitOfWork:
    __slots__ = (
        "_session",
        "_bot_context",
        "_journal",
        "_events",
        "_in_transaction",
        "users",
        "profiles",
        "suggestions",
        "medias",
        "broadcasts",
        "broadcast_recipients",
    )

    def __init__(
        self,
        session: AsyncSession,
        bot_context: BotContextProtocol,
        journal: CacheJournal,
        events: EventBusProtocol,
        user_repo: UserRepositoryProtocol,
        user_profile_repo: UserProfileRepositoryProtocol,
        suggestion_repo: SuggestionRepositoryProtocol,
        media_repo: MediaRepositoryProtocol,
        broadcast_repo: BroadcastRepositoryProtocol,
        broadcast_recipient_repo: BroadcastRecipientRepositoryProtocol,
    ):
        self._session = session
        self._bot_context = bot_context
        self._journal = journal
        self._events = events
        self._in_transaction = False

        self.users = user_repo
        self.profiles = user_profile_repo
        self.suggestions = suggestion_repo
        self.medias = media_repo
        self.broadcasts = broadcast_repo
        self.broadcast_recipients = broadcast_recipient_repo

    @asynccontextmanager
    async def transaction(self):
        if self._in_transaction:
            # Inside an existing transaction: only the outer block handles commit/rollback.
            yield
            return

        logger.debug("Transaction begin")
        self._in_transaction = True
        self._journal.begin()
        self._events.begin()
        try:
            yield
            await self.commit()
        except BaseException:
            # Cancellation is a rollback too: a half-open transaction must not
            # leak into the caller's next block.
            await self.rollback()
            raise
        finally:
            self._in_transaction = False
            self._journal.end()
            self._events.end()

        await self._events.flush()

        logger.debug("Transaction close")

    async def commit(self):
        await self._session.commit()
        await self._journal.flush()
        logger.debug("Transaction committed")

    async def rollback(self):
        await self._session.rollback()
        self._journal.discard()
        self._events.discard()
        logger.warning("Transaction rollback")

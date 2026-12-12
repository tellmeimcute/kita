import os
from collections.abc import AsyncIterator, Callable, Generator, Iterable
from dataclasses import dataclass
from itertools import count
from typing import cast
from unittest.mock import MagicMock

import pytest
from aiogram.types import Message
from aiogram.types import User as AiogramUser
from alembic import command
from alembic.config import Config as AlembicConfig
from dishka import AsyncContainer, Provider, Scope, make_async_container, provide
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from testcontainers.community.postgres import PostgresContainer
from testcontainers.community.redis import AsyncRedisContainer

from core.config import Config
from database.dto import UserDTO
from database.redis import TopAuthorsRedis, UserProfileRedis, UserRedis, UserStatsRedis
from database.repository import UserRepository
from database.repository.cached import (
    CachedSuggestionRepository,
    CachedUserProfileRepository,
    CachedUserRepository,
)
from di import (
    BotProvider,
    ConfigProvider,
    DatabaseProvider,
    EventProvider,
    RateLimitProvider,
    RedisProvider,
    RepositoryProvider,
    ServiceProvider,
    UseCaseProvider,
    UtilsProvider,
)
from events import ListenerRegistry
from events.registry import ListenerEntry
from interfaces import (
    BotContextProtocol,
    BotResolverProtocol,
    BotSessionProtocol,
    SuggestionRepositoryProtocol,
    SuggestionServiceProtocol,
    UnitOfWorkProtocol,
    UserProfileRepositoryProtocol,
    UserRepositoryProtocol,
    WebhookServiceProtocol,
)
from services.bots import BotCache
from usecases import SubmitSuggestionUseCase

from .factories import make_tg_message as build_tg_message
from .scaffold import BotStack, EventRecorder, FakeBotSessions, FakeWebhookService


class TestProvider(Provider):
    scope = Scope.APP

    @provide
    def bot_sessions_mock(self) -> BotSessionProtocol:
        return cast(BotSessionProtocol, FakeBotSessions())

    @provide
    def webhook_service_mock(self) -> WebhookServiceProtocol:
        return cast(WebhookServiceProtocol, FakeWebhookService())

    @provide(scope=Scope.REQUEST)
    def event_recorder(self) -> EventRecorder:
        return EventRecorder()

    @provide(scope=Scope.REQUEST, override=True)
    def listener_registry(self, recorder: EventRecorder) -> ListenerRegistry:
        return ListenerRegistry(cast(Iterable[ListenerEntry], recorder.listeners()))

    @provide
    def postgres_docker(self) -> Generator[PostgresContainer]:
        container = PostgresContainer(
            "postgres:17-alpine",
            username="postgres",
            password="test_password",
            dbname="kita_test",
            driver="asyncpg",
        )

        container.start()

        os.environ["POSTGRES_HOST"] = container.get_container_host_ip()
        os.environ["POSTGRES_PORT"] = str(container.get_exposed_port(5432))
        os.environ["POSTGRES_USER"] = container.username
        os.environ["POSTGRES_PASSWORD"] = container.password
        os.environ["POSTGRES_DB"] = container.dbname

        alembic_cfg = AlembicConfig("alembic.ini")
        alembic_cfg.set_main_option("sqlalchemy.url", container.get_connection_url())
        command.upgrade(alembic_cfg, "head")

        yield container

        container.stop()

    @provide
    def redis_docker(self) -> Generator[AsyncRedisContainer]:
        container = AsyncRedisContainer(
            "redis:7-alpine",
        )
        container.start()

        os.environ["REDIS_HOST"] = container.get_container_host_ip()
        os.environ["REDIS_PORT"] = str(container.get_exposed_port(6379))

        yield container

        container.stop()

    @provide
    def config(
        self,
        postgres_docker: PostgresContainer,
        redis_docker: AsyncRedisContainer,
    ) -> Config:
        return Config(max_userbots_per_user=2)


@pytest.fixture(scope="session", autouse=True)
async def dishka_container():
    container = make_async_container(
        ConfigProvider(),
        RepositoryProvider(),
        ServiceProvider(),
        UseCaseProvider(),
        BotProvider(),
        UtilsProvider(),
        DatabaseProvider(),
        EventProvider(),
        RedisProvider(),
        RateLimitProvider(pace=False),
        TestProvider(),
    )

    yield container

    await container.close()


@pytest.fixture()
async def request_container(dishka_container: AsyncContainer):
    async with dishka_container() as req:
        yield req


@pytest.fixture(autouse=True)
async def bots(request_container: AsyncContainer) -> AsyncIterator[BotStack]:
    stack = BotStack(
        sessions=cast(FakeBotSessions, await request_container.get(BotSessionProtocol)),
        cache=await request_container.get(BotCache),
        context=await request_container.get(BotContextProtocol),
        resolver=await request_container.get(BotResolverProtocol),
    )
    stack.reset()

    # outside a ``with_bot`` scope the real context is empty
    token = stack.context.set_current(stack.bot)
    try:
        yield stack
    finally:
        stack.context.reset_current(token)


@pytest.fixture
async def event_recorder(request_container: AsyncContainer) -> EventRecorder:
    return await request_container.get(EventRecorder)


@pytest.fixture
async def webhook_service(request_container: AsyncContainer) -> FakeWebhookService:
    service = cast(FakeWebhookService, await request_container.get(WebhookServiceProtocol))
    service.reset()
    return service


@pytest.fixture
async def tg_bot(bots: BotStack) -> MagicMock:
    return bots.bot


@pytest.fixture
async def tg_channel(bots: BotStack) -> MagicMock:
    return bots.channel


@pytest.fixture(autouse=True)
async def clean_state(request_container: AsyncContainer):
    redis = await request_container.get(Redis)
    session = await request_container.get(AsyncSession)
    uow = await request_container.get(UnitOfWorkProtocol)

    await redis.flushdb()

    async with uow.transaction():
        result = await session.execute(
            text("""
            SELECT tablename
            FROM pg_tables
            WHERE schemaname = 'public'
            AND tablename != 'alembic_version'
        """)
        )

        tables = [row[0] for row in result.fetchall()]

        assert tables

        tables_str = ", ".join(f'"{table}"' for table in tables)
        await session.execute(text("SET LOCAL lock_timeout = '5s'"))
        await session.execute(text(f"TRUNCATE TABLE {tables_str} RESTART IDENTITY CASCADE"))

    yield


@pytest.fixture
def make_tg_message() -> Callable[..., Message]:
    message_ids = count(start=1)

    def _make_message(**kwargs) -> Message:
        return build_tg_message(message_id=next(message_ids), **kwargs)

    return _make_message


@pytest.fixture
def make_tg_album(make_tg_message: Callable[..., Message]) -> Callable[..., list[Message]]:
    def _make_album(media_count: int = 2, *, caption: str | None = None) -> list[Message]:
        return [
            make_tg_message(
                photo=f"photo-{index}",
                caption=caption if index == 0 else None,
                media_group_id="album",
            )
            for index in range(media_count)
        ]

    return _make_album


@dataclass(frozen=True)
class UserTestContext:
    uow: UnitOfWorkProtocol
    user_repo: UserRepositoryProtocol
    profile_repo: UserProfileRepositoryProtocol
    user_redis: UserRedis
    profile_redis: UserProfileRedis
    test_user_dto: UserDTO
    user_redis_key: str
    profile_redis_key: str
    session_maker: async_sessionmaker[AsyncSession]


@pytest.fixture
async def user_test_context(
    request_container: AsyncContainer,
    user_dto_factory: Callable[..., UserDTO],
) -> UserTestContext:
    uow = await request_container.get(UnitOfWorkProtocol)
    user_repo = cast(CachedUserRepository, await request_container.get(UserRepositoryProtocol))
    profile_repo = cast(
        CachedUserProfileRepository,
        await request_container.get(UserProfileRepositoryProtocol),
    )

    test_user_dto = user_dto_factory()
    test_user_id = test_user_dto.user_id

    return UserTestContext(
        uow=uow,
        user_repo=user_repo,
        profile_repo=profile_repo,
        user_redis=await request_container.get(UserRedis),
        profile_redis=await request_container.get(UserProfileRedis),
        test_user_dto=test_user_dto,
        user_redis_key=user_repo._get_key(test_user_id),
        profile_redis_key=profile_repo._get_key(test_user_id),
        session_maker=await request_container.get(async_sessionmaker[AsyncSession]),
    )


@pytest.fixture
def aiogram_user(user_test_context: UserTestContext) -> AiogramUser:
    dto = user_test_context.test_user_dto

    return AiogramUser(
        id=dto.user_id,
        username=dto.username,
        first_name=dto.name,
        is_bot=False,
    )


@dataclass(frozen=True)
class SuggestionTestContext:
    uow: UnitOfWorkProtocol
    submit: SubmitSuggestionUseCase
    suggestion_service: SuggestionServiceProtocol
    author: UserDTO
    stats_redis: UserStatsRedis
    stats_key: str
    top_authors_redis: TopAuthorsRedis
    top_authors_key: str
    session_maker: async_sessionmaker[AsyncSession]


@pytest.fixture
async def suggestion_context(
    request_container: AsyncContainer,
    user_dto_factory: Callable[..., UserDTO],
) -> SuggestionTestContext:
    uow = await request_container.get(UnitOfWorkProtocol)
    user_repo = await request_container.get(UserRepository)
    suggestion_repo = cast(
        CachedSuggestionRepository,
        await request_container.get(SuggestionRepositoryProtocol),
    )

    author = user_dto_factory()

    async with uow.transaction():
        await user_repo.create(author)

    return SuggestionTestContext(
        uow=uow,
        submit=await request_container.get(SubmitSuggestionUseCase),
        suggestion_service=await request_container.get(SuggestionServiceProtocol),
        author=author,
        stats_redis=await request_container.get(UserStatsRedis),
        stats_key=suggestion_repo._get_user_stats_key(author.user_id),
        top_authors_redis=await request_container.get(TopAuthorsRedis),
        top_authors_key=suggestion_repo._get_top_authors_key(10),
        session_maker=await request_container.get(async_sessionmaker[AsyncSession]),
    )

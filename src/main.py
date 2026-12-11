import orjson
import uvicorn
from aiogram import Dispatcher
from aiogram.fsm.storage.base import BaseEventIsolation, DefaultKeyBuilder
from aiogram.fsm.storage.redis import RedisStorage
from dishka import AsyncContainer, make_async_container
from dishka.integrations.aiogram import AiogramProvider
from dishka.integrations.aiogram import setup_dishka as setup_dishka_aiogram
from dishka.integrations.fastapi import setup_dishka as setup_dishka_fastapi
from fastapi import FastAPI
from loguru import logger

from core.config import Config
from core.logging_config import setup_logging
from di import (
    BotProvider,
    ConfigProvider,
    DatabaseProvider,
    EventProvider,
    FSMProvider,
    MiddlewareProvider,
    RateLimitProvider,
    RedisProvider,
    RepositoryProvider,
    ServiceProvider,
    UseCaseProvider,
    UtilsProvider,
    ViewerProvider,
)
from web import get_app

config = Config.get()
setup_logging(config.log_level.upper())


def create_container() -> AsyncContainer:
    return make_async_container(
        ConfigProvider(),
        RepositoryProvider(),
        ServiceProvider(),
        UseCaseProvider(),
        UtilsProvider(),
        BotProvider(),
        DatabaseProvider(),
        EventProvider(),
        RedisProvider(),
        RateLimitProvider(pace=False),
        ViewerProvider(),
        FSMProvider(),
        MiddlewareProvider(),
        AiogramProvider(),
    )


def get_storage(config: Config):
    return RedisStorage.from_url(
        url=config.redis.redis_url,
        key_builder=DefaultKeyBuilder(with_destiny=True, with_bot_id=True),
        json_loads=orjson.loads,
        json_dumps=orjson.dumps,
    )


def get_dispatcher(
    storage: RedisStorage,
    events_isolation: BaseEventIsolation,
) -> Dispatcher:
    dp = Dispatcher(
        storage=storage,
        events_isolation=events_isolation,
        name="dispatcher",
    )
    logger.info("Initialized Dispatcher with {} Redis storage", id(storage))
    return dp


def application() -> FastAPI:
    container = create_container()
    storage = get_storage(config)
    events_isolation = storage.create_isolation()

    registrar_dp = get_dispatcher(storage, events_isolation)
    setup_dishka_aiogram(container, registrar_dp, auto_inject=True)

    dp = get_dispatcher(storage, events_isolation)
    setup_dishka_aiogram(container, dp, auto_inject=True)

    app = get_app(config, registrar_dp, dp)
    setup_dishka_fastapi(container, app)

    return app


if __name__ == "__main__":
    uvicorn.run(
        app=application,
        host="127.0.0.1",
        port=8000,
        factory=True,
        log_config=None,
    )

from collections.abc import Callable
from dataclasses import dataclass
from unittest.mock import AsyncMock

import pytest
from dishka import AsyncContainer
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from core.cryptographer import Cryptographer
from core.userbot_dispatcher import UserbotDispatcherState
from database.dto import UserDTO
from database.repository import UserRepository
from interfaces import (
    BotResolverProtocol,
    UnitOfWorkProtocol,
    UserBotRepositoryProtocol,
    UserBotServiceProtocol,
    UserProfileServiceProtocol,
)
from services.bots import BotCache
from usecases import (
    UserbotActivateUseCase,
    UserbotDeactivateUseCase,
    UserbotDemoteAdminsUseCase,
    UserBotRegisterUseCase,
    UserbotUpdateChannelUseCase,
    UserbotUpdateEmojiUseCase,
    UserbotUpdateTokenUseCase,
)

from ..scaffold import (
    BOT_TOKEN,
    USERBOT_ALLOWED_UPDATES,
    BotStack,
    FakeWebhookService,
    seed_userbot,
)


@dataclass(frozen=True)
class BaseContext:
    uow: UnitOfWorkProtocol
    userbot_service: UserBotServiceProtocol
    resolver: BotResolverProtocol
    cache: BotCache
    session_maker: async_sessionmaker[AsyncSession]


@dataclass(frozen=True)
class UserBotTestContext(BaseContext):
    register: UserBotRegisterUseCase
    userbot_repo: UserBotRepositoryProtocol
    owner_id: int
    raw_token: str


@dataclass(frozen=True)
class ManagementContext(BaseContext):
    update_token: UserbotUpdateTokenUseCase
    update_channel: UserbotUpdateChannelUseCase
    update_emoji: UserbotUpdateEmojiUseCase
    demote_admins: UserbotDemoteAdminsUseCase
    activate: UserbotActivateUseCase
    deactivate: UserbotDeactivateUseCase
    user_repo: UserRepository
    profile_service: UserProfileServiceProtocol
    set_webhook: AsyncMock
    remove_webhook: AsyncMock
    owner: UserDTO
    stranger: UserDTO


@pytest.fixture
async def userbot_test_context(
    request_container: AsyncContainer,
    user_dto_factory: Callable[..., UserDTO],
    bots: BotStack,
) -> UserBotTestContext:
    uow = await request_container.get(UnitOfWorkProtocol)
    user_repo = await request_container.get(UserRepository)
    crypto = await request_container.get(Cryptographer)

    owner_dto = user_dto_factory()
    async with uow.transaction():
        await user_repo.create(owner_dto)

    return UserBotTestContext(
        uow=uow,
        register=await request_container.get(UserBotRegisterUseCase),
        userbot_service=await request_container.get(UserBotServiceProtocol),
        userbot_repo=await request_container.get(UserBotRepositoryProtocol),
        resolver=bots.resolver,
        cache=bots.cache,
        session_maker=await request_container.get(async_sessionmaker[AsyncSession]),
        owner_id=owner_dto.user_id,
        raw_token=crypto.encrypt(BOT_TOKEN),
    )


@pytest.fixture
async def management_context(
    request_container: AsyncContainer,
    user_dto_factory: Callable[..., UserDTO],
    bots: BotStack,
    webhook_service: FakeWebhookService,
) -> ManagementContext:
    uow = await request_container.get(UnitOfWorkProtocol)
    user_repo = await request_container.get(UserRepository)
    userbot_service = await request_container.get(UserBotServiceProtocol)
    profile_service = await request_container.get(UserProfileServiceProtocol)

    # the webhook update types normaly come from the userbot dispatcher at startup
    dispatcher_state = await request_container.get(UserbotDispatcherState)
    dispatcher_state.allowed_updates = list(USERBOT_ALLOWED_UPDATES)

    owner = user_dto_factory()
    stranger = user_dto_factory()
    async with uow.transaction():
        await user_repo.create(owner)
        await user_repo.create(stranger)

    await seed_userbot(uow, userbot_service, owner_id=owner.user_id)

    return ManagementContext(
        uow=uow,
        update_token=await request_container.get(UserbotUpdateTokenUseCase),
        update_channel=await request_container.get(UserbotUpdateChannelUseCase),
        update_emoji=await request_container.get(UserbotUpdateEmojiUseCase),
        demote_admins=await request_container.get(UserbotDemoteAdminsUseCase),
        activate=await request_container.get(UserbotActivateUseCase),
        deactivate=await request_container.get(UserbotDeactivateUseCase),
        userbot_service=userbot_service,
        user_repo=user_repo,
        profile_service=profile_service,
        set_webhook=webhook_service.set_webhook,
        remove_webhook=webhook_service.remove_webhook,
        resolver=bots.resolver,
        cache=bots.cache,
        session_maker=await request_container.get(async_sessionmaker[AsyncSession]),
        owner=owner,
        stranger=stranger,
    )

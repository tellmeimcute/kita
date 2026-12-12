from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass

import pytest
from dishka import AsyncContainer

from database.dto import UserDTO
from database.enums import UserRole
from database.repository import UserProfileRepository, UserRepository
from interfaces import (
    BotContextProtocol,
    BotResolverProtocol,
    BroadcastRecipientRepositoryProtocol,
    BroadcastServiceProtocol,
    UnitOfWorkProtocol,
    UserBotRepositoryProtocol,
    UserProfileRepositoryProtocol,
)
from usecases.broadcast import (
    CancelBroadcastUseCase,
    RunBroadcastUseCase,
    StartBroadcastUseCase,
)

from ..scaffold import BOT_ID, BOT_TOKEN, BotStack, seed_userbot


@dataclass(frozen=True)
class BroadcastTestContext:
    uow: UnitOfWorkProtocol
    start: StartBroadcastUseCase
    run: RunBroadcastUseCase
    cancel: CancelBroadcastUseCase
    broadcasts: BroadcastServiceProtocol
    recipients: BroadcastRecipientRepositoryProtocol
    profiles: UserProfileRepositoryProtocol
    user_repo: UserRepository
    profile_repo: UserProfileRepository
    owner_id: int
    test_user_dto: UserDTO


@pytest.fixture
async def broadcast_context(
    request_container: AsyncContainer,
    test_user_dto: UserDTO,
) -> BroadcastTestContext:
    uow = await request_container.get(UnitOfWorkProtocol)
    user_repo = await request_container.get(UserRepository)
    userbot_repo = await request_container.get(UserBotRepositoryProtocol)

    ctx = BroadcastTestContext(
        uow=uow,
        start=await request_container.get(StartBroadcastUseCase),
        run=await request_container.get(RunBroadcastUseCase),
        cancel=await request_container.get(CancelBroadcastUseCase),
        broadcasts=await request_container.get(BroadcastServiceProtocol),
        recipients=await request_container.get(BroadcastRecipientRepositoryProtocol),
        profiles=await request_container.get(UserProfileRepositoryProtocol),
        user_repo=user_repo,
        profile_repo=await request_container.get(UserProfileRepository),
        owner_id=test_user_dto.user_id,
        test_user_dto=test_user_dto,
    )

    async with uow.transaction():
        await user_repo.create(test_user_dto)
    await seed_userbot(uow, userbot_repo, owner_id=test_user_dto.user_id)

    return ctx


async def seed_recipient(
    ctx: BroadcastTestContext,
    user_id: int,
    *,
    role: UserRole = UserRole.USER,
    is_bot_blocked: bool = False,
) -> None:
    dto = ctx.test_user_dto.model_copy(
        update={"user_id": user_id, "username": f"recipient_{user_id}"}
    )

    async with ctx.uow.transaction():
        await ctx.user_repo.create(dto)
        await ctx.profile_repo.create(user_id)
        if role is not UserRole.USER or is_bot_blocked:
            await ctx.profile_repo.update(user_id, role=role, is_bot_blocked=is_bot_blocked)


@dataclass(frozen=True)
class WorkerProcess:
    uow: UnitOfWorkProtocol
    run: RunBroadcastUseCase
    broadcasts: BroadcastServiceProtocol
    recipients: BroadcastRecipientRepositoryProtocol


@asynccontextmanager
async def spawn_worker(
    container: AsyncContainer,
    bots: BotStack,
    *,
    bot_id: int = BOT_ID,
    token: str = BOT_TOKEN,
) -> AsyncGenerator[WorkerProcess]:
    async with container() as request:
        context = await request.get(BotContextProtocol)
        resolver = await request.get(BotResolverProtocol)
        reset_token = context.set_current(resolver.get_or_create(bot_id, token))
        try:
            yield WorkerProcess(
                uow=await request.get(UnitOfWorkProtocol),
                run=await request.get(RunBroadcastUseCase),
                broadcasts=await request.get(BroadcastServiceProtocol),
                recipients=await request.get(BroadcastRecipientRepositoryProtocol),
            )
        finally:
            context.reset_current(reset_token)

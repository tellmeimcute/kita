from aiogram.types import User as AiogramUser
from dishka import AsyncContainer

from database.dto import UserDTO, UserProfileDTO
from usecases.register_user import RegisterResult, UserRegisterOrUpdateUseCase

from ..conftest import UserTestContext


async def test_rollback_leaves_neither_row_nor_cache_entry(user_test_context: UserTestContext):
    ctx = user_test_context

    async with ctx.uow.transaction():
        await ctx.user_repo.get_or_create(ctx.test_user_dto)
        await ctx.profile_repo.get_or_create(ctx.test_user_dto.user_id)
        await ctx.uow.rollback()

    async with ctx.uow.transaction():
        assert await ctx.user_repo.get_by_id(ctx.test_user_dto.user_id) is None
        assert await ctx.profile_repo.get_by_id(ctx.test_user_dto.user_id) is None

    assert await ctx.user_redis.get(ctx.user_redis_key) is None
    assert await ctx.profile_redis.get(ctx.profile_redis_key) is None


async def test_user_repo_get_or_create_redis_stalling_data(user_test_context: UserTestContext):
    """Rollback after read path: redis should be clear"""

    ctx = user_test_context

    async with ctx.uow.transaction():
        await ctx.user_repo.get_or_create(ctx.test_user_dto)  # write path
        await ctx.user_repo.get_or_create(ctx.test_user_dto)  # read path (should be cached)
        await ctx.uow.rollback()

    assert await ctx.user_redis.get(ctx.user_redis_key) is None


async def test_user_repos_get_or_create_when_register_dont_cache(
    user_test_context: UserTestContext,
):
    """Write path should not put data into Redis"""
    ctx = user_test_context

    async with ctx.uow.transaction():
        await ctx.user_repo.get_or_create(ctx.test_user_dto)
        await ctx.profile_repo.get_or_create(ctx.test_user_dto.user_id)

    assert await ctx.user_redis.get(ctx.user_redis_key) is None
    assert await ctx.profile_redis.get(ctx.profile_redis_key) is None


async def test_register_or_update_usecase_caches_existing(
    request_container: AsyncContainer,
    user_test_context: UserTestContext,
    aiogram_user: AiogramUser,
):
    ctx = user_test_context
    register_or_update = await request_container.get(UserRegisterOrUpdateUseCase)

    async with ctx.uow.transaction():
        await register_or_update.execute(aiogram_user)  # create: write path, no cache
        await register_or_update.execute(aiogram_user)  # existing hit: cache on commit

    assert isinstance(await ctx.user_redis.get(ctx.user_redis_key), UserDTO)
    assert isinstance(await ctx.profile_redis.get(ctx.profile_redis_key), UserProfileDTO)


async def test_mark_bot_blocked_drops_the_cached_profile(
    request_container: AsyncContainer,
    user_test_context: UserTestContext,
    aiogram_user: AiogramUser,
):
    ctx = user_test_context
    register_or_update = await request_container.get(UserRegisterOrUpdateUseCase)

    async with ctx.uow.transaction():
        await register_or_update.execute(aiogram_user)  # create: write path, no cache
        await register_or_update.execute(aiogram_user)  # existing hit: cache on commit

    assert isinstance(await ctx.profile_redis.get(ctx.profile_redis_key), UserProfileDTO)

    async with ctx.uow.transaction():
        await ctx.profile_repo.mark_bot_blocked([ctx.test_user_dto.user_id])

    assert await ctx.profile_redis.get(ctx.profile_redis_key) is None

    async with ctx.uow.transaction():
        profile = await ctx.profile_repo.get_by_id(ctx.test_user_dto.user_id)

    assert profile is not None
    assert profile.is_bot_blocked is True


async def test_register_or_update_usecase(
    request_container: AsyncContainer,
    user_test_context: UserTestContext,
    aiogram_user: AiogramUser,
):
    ctx = user_test_context
    register_or_update = await request_container.get(UserRegisterOrUpdateUseCase)

    async with ctx.uow.transaction():
        result = await register_or_update.execute(aiogram_user)

    assert isinstance(result, RegisterResult)
    assert isinstance(result.user, UserDTO)
    assert isinstance(result.profile, UserProfileDTO)

    assert result.user.user_id == ctx.test_user_dto.user_id
    assert result.profile.user_id == ctx.test_user_dto.user_id


async def test_register_or_update_usecase_new_username(
    request_container: AsyncContainer,
    user_test_context: UserTestContext,
    aiogram_user: AiogramUser,
):
    ctx = user_test_context
    register_or_update = await request_container.get(UserRegisterOrUpdateUseCase)

    new_username = "EternalGoonSesh"

    async with ctx.uow.transaction():
        initial_result = await register_or_update.execute(aiogram_user)

        updated_user = aiogram_user.model_copy(update={"username": new_username})
        updated_result = await register_or_update.execute(updated_user)

        get_user_dto = await ctx.user_repo.get_by_id(ctx.test_user_dto.user_id)

    assert initial_result.user.username != updated_result.user.username
    assert updated_result.user.user_id == get_user_dto.user_id
    assert updated_result.user.username == new_username
    assert updated_result.user.username == get_user_dto.username

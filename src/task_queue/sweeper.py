from dishka import AsyncContainer

from usecases.broadcast import RecoverStaleBroadcastsUseCase


async def sweep_stale_broadcasts(container: AsyncContainer) -> list[int]:
    async with container() as request:
        recover = await request.get(RecoverStaleBroadcastsUseCase)
        return await recover.execute()

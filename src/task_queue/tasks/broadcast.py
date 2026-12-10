from dishka.integrations.taskiq import FromDishka, inject
from loguru import logger

from task_queue.broker import get_broker
from usecases.broadcast import RunBroadcastUseCase

broker = get_broker()


@broker.task
@inject(patch_module=True)
async def run_broadcast(
    bot_id: int,
    broadcast_id: int,
    run_usecase: FromDishka[RunBroadcastUseCase],
):
    # ``bot_id`` is what BotContextMiddleware resolves the tenant token by; the
    # report to the caller is sent by the BroadcastFinished listener.
    finalized = await run_usecase.execute(broadcast_id)
    if finalized is None:
        logger.info("Broadcast {} left alone by this worker", broadcast_id)

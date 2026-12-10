from aiogram_dialog import DialogManager
from dishka import FromDishka
from dishka.integrations.aiogram_dialog import inject

from interfaces import UnitOfWorkProtocol, UserProfileServiceProtocol


@inject
async def get_recipients_count(
    dialog_manager: DialogManager,
    uow: FromDishka[UnitOfWorkProtocol],
    profile_service: FromDishka[UserProfileServiceProtocol],
    **kwargs,
):
    async with uow.transaction():
        recipients_count = await profile_service.active_count()

    return {"recipients_count": recipients_count}

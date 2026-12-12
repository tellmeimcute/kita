from aiogram.types import Message
from aiogram_dialog import DialogManager
from aiogram_dialog.widgets.input import MessageInput
from dishka import FromDishka
from dishka.integrations.aiogram_dialog import inject

from core.exceptions import UnsupportedPayload
from database.dto import UserDTO, UserProfileDTO
from usecases import SubmitSuggestionUseCase


@inject
async def on_album_received(
    message: Message,
    message_input: MessageInput,
    manager: DialogManager,
    submit_suggestion: FromDishka[SubmitSuggestionUseCase],
):
    user_dto: UserDTO = manager.middleware_data["user_dto"]
    profile_dto: UserProfileDTO = manager.middleware_data["profile_dto"]
    album = manager.middleware_data.get("album")

    if not album:
        album = [message]

    try:
        await submit_suggestion.execute(
            user_dto,
            album,
            anonymous=profile_dto.prefer_anonymous,
        )
    except UnsupportedPayload:
        manager.dialog_data["something_wrong"] = "suggestion_error_media"
        return

    manager.dialog_data["additional_text_key"] = "suggestion_sent_to_moderation"

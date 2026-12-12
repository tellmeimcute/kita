from dishka import Provider, Scope, provide

from usecases import (
    BanUserUseCase,
    CancelBroadcastUseCase,
    DeliverBroadcastBatchUseCase,
    DemoteUserUseCase,
    MessageUserUseCase,
    ModerateSuggestionUseCase,
    PromoteUserUseCase,
    RecoverStaleBroadcastsUseCase,
    RunBroadcastUseCase,
    StartBroadcastUseCase,
    SubmitSuggestionUseCase,
    UserbotActivateUseCase,
    UserbotDeactivateUseCase,
    UserbotDemoteAdminsUseCase,
    UserBotRegisterUseCase,
    UserbotSelectUseCase,
    UserbotUpdateChannelUseCase,
    UserbotUpdateEmojiUseCase,
    UserbotUpdateTokenUseCase,
    UserRegisterOrUpdateUseCase,
)


class UseCaseProvider(Provider):
    scope = Scope.REQUEST

    moderate_suggestion = provide(ModerateSuggestionUseCase)
    submit_suggestion = provide(SubmitSuggestionUseCase)
    ban_user = provide(BanUserUseCase)
    promote_user = provide(PromoteUserUseCase)
    demote_user = provide(DemoteUserUseCase)
    broadcast_start = provide(StartBroadcastUseCase)
    broadcast_run = provide(RunBroadcastUseCase)
    broadcast_deliver = provide(DeliverBroadcastBatchUseCase)
    broadcast_cancel = provide(CancelBroadcastUseCase)
    broadcast_recover = provide(RecoverStaleBroadcastsUseCase)
    message_user = provide(MessageUserUseCase)
    register_or_update_user = provide(UserRegisterOrUpdateUseCase)
    ub_register = provide(UserBotRegisterUseCase)
    ub_select = provide(UserbotSelectUseCase)
    ub_activate = provide(UserbotActivateUseCase)
    ub_deactivate = provide(UserbotDeactivateUseCase)
    ub_update_token = provide(UserbotUpdateTokenUseCase)
    ub_update_channel = provide(UserbotUpdateChannelUseCase)
    ub_update_emoji = provide(UserbotUpdateEmojiUseCase)
    ub_demote_admins = provide(UserbotDemoteAdminsUseCase)

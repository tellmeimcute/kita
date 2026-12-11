from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, ForeignKey, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.consts import POST_EMOJI_LIMIT
from database.types.encrypted_str import EncryptedString

from .abstract_model import AbstractModel
from .timestamp import TimestampMixin

if TYPE_CHECKING:
    from .user import UserAlchemy


class UserBot(AbstractModel, TimestampMixin):
    __tablename__ = "userbot"

    token: Mapped[str] = mapped_column(EncryptedString)
    bot_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    username: Mapped[str] = mapped_column()
    owner_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.user_id"), index=True)

    channel_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    channel_name: Mapped[str | None] = mapped_column(nullable=True)

    post_emoji: Mapped[str | None] = mapped_column(String(POST_EMOJI_LIMIT), nullable=True)

    active: Mapped[bool] = mapped_column(default=True, server_default=text("true"), index=True)
    banned: Mapped[bool] = mapped_column(default=False, server_default=text("false"))

    owner: Mapped["UserAlchemy"] = relationship(back_populates="bots")

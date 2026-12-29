"""ORM model representing a Telegram user."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from neorecall.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from neorecall.models.membership import GroupMembership
    from neorecall.models.message import Message


class User(TimestampMixin, Base):
    """A Telegram user observed by NeoRecall."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)

    memberships: Mapped[list[GroupMembership]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
    messages: Mapped[list[Message]] = relationship(
        back_populates="sender",
        passive_deletes=True,
    )

    def __repr__(self) -> str:
        return f"<User id={self.id} telegram_user_id={self.telegram_user_id}>"

"""ORM model representing a Telegram group or supergroup."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from neorecall.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from neorecall.models.membership import GroupMembership
    from neorecall.models.message import Message


class Group(TimestampMixin, Base):
    """A Telegram group or supergroup monitored by NeoRecall."""

    __tablename__ = "groups"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # Telegram group/supergroup chat IDs are negative 64-bit integers.
    telegram_chat_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)

    memberships: Mapped[list[GroupMembership]] = relationship(
        back_populates="group",
        cascade="all, delete-orphan",
    )
    messages: Mapped[list[Message]] = relationship(
        back_populates="group",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<Group id={self.id} telegram_chat_id={self.telegram_chat_id}>"

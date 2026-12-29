"""ORM model representing a collected Telegram message."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from neorecall.db.base import Base

if TYPE_CHECKING:
    from neorecall.models.group import Group
    from neorecall.models.user import User


class Message(Base):
    """A collected Telegram group message isolated by group."""

    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint(
            "group_id",
            "telegram_message_id",
            name="uq_messages_group_telegram_message",
        ),
        Index("ix_messages_group_sent_at_id", "group_id", "sent_at", "telegram_message_id"),
        Index("ix_messages_group_sender_sent_at", "group_id", "sender_id", "sent_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    telegram_message_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    group_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("groups.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Nullable for messages without a regular user sender (e.g., anonymous admins/channels).
    sender_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reply_to_message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    telegram_thread_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    # Serialized Telegram MessageEntity payloads (mentions, text_mentions, etc.).
    entities: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    group: Mapped[Group] = relationship(back_populates="messages")
    sender: Mapped[User | None] = relationship(back_populates="messages")

    def __repr__(self) -> str:
        return (
            f"<Message id={self.id} group_id={self.group_id} "
            f"telegram_message_id={self.telegram_message_id}>"
        )

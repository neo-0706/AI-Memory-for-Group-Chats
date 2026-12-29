"""Catch-up orchestration service connecting PostgreSQL history and AI summarization."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from neorecall.ai import CatchupSummary, ConversationSummarizer, PreparedMessage
from neorecall.db import Database
from neorecall.models import Message
from neorecall.repositories import (
    GroupMembershipRepository,
    GroupRepository,
    MessageRepository,
    UserRepository,
)
from neorecall.services.ingestion import IncomingGroup, IncomingSender
from neorecall.services.mentions import is_explicit_mention_of_user

CatchupOutcome = Literal["ready", "empty", "in_progress"]


@dataclass(frozen=True)
class CatchupReport:
    """Generated catch-up report ready for delivery before advancing user progress."""

    outcome: CatchupOutcome
    group_db_id: int | None = None
    user_db_id: int | None = None
    window_start: datetime | None = None
    window_end: datetime | None = None
    is_first_catchup: bool = False
    truncated_by_message_cap: bool = False
    lookback_hours: int = 72
    message_count: int = 0
    chunk_count: int = 0
    explicit_mention_count: int = 0
    summary: CatchupSummary | None = None


def _format_sender_label(message: Message) -> str:
    sender = message.sender
    if sender is None:
        return "Anonymous/Channel"
    if sender.username:
        return f"{sender.display_name} (@{sender.username})"
    return sender.display_name


def _prepare_messages(
    messages: list[Message],
    *,
    requester_telegram_user_id: int,
    requester_username: str | None,
) -> tuple[list[PreparedMessage], int]:
    prepared: list[PreparedMessage] = []
    explicit_mentions = 0

    for msg in messages:
        if not msg.text or not msg.text.strip():
            continue
        is_mention = is_explicit_mention_of_user(
            text=msg.text,
            entities=msg.entities,
            telegram_user_id=requester_telegram_user_id,
            username=requester_username,
        )
        if is_mention:
            explicit_mentions += 1
        prepared.append(
            PreparedMessage(
                telegram_message_id=msg.telegram_message_id,
                sent_at=msg.sent_at,
                sender_label=_format_sender_label(msg),
                text=msg.text,
                reply_to_message_id=msg.reply_to_message_id,
                is_explicit_mention=is_mention,
                is_edited=msg.edited_at is not None,
            )
        )

    return prepared, explicit_mentions


class CatchupService:
    """Orchestrates retrieval, AI summarization, and delivery-gated progress tracking."""

    def __init__(
        self,
        db: Database,
        summarizer: ConversationSummarizer,
        *,
        default_lookback_hours: int = 72,
        max_messages: int = 1000,
    ) -> None:
        self._db = db
        self._summarizer = summarizer
        self._default_lookback_hours = default_lookback_hours
        self._max_messages = max_messages
        self._in_flight: set[tuple[int, int]] = set()

    def try_acquire(self, telegram_chat_id: int, telegram_user_id: int) -> bool:
        """Reserve an in-flight slot for this user/group to prevent duplicate concurrent runs."""
        key = (telegram_chat_id, telegram_user_id)
        if key in self._in_flight:
            return False
        self._in_flight.add(key)
        return True

    def release(self, telegram_chat_id: int, telegram_user_id: int) -> None:
        self._in_flight.discard((telegram_chat_id, telegram_user_id))

    async def prepare_catchup(
        self,
        *,
        group: IncomingGroup,
        requester: IncomingSender,
        request_time: datetime | None = None,
    ) -> CatchupReport:
        """Fetch missed messages and generate a summary WITHOUT advancing `last_catchup_at`."""
        now = request_time.astimezone(UTC) if request_time is not None else datetime.now(UTC)

        async with self._db.session() as session:
            groups = GroupRepository(session)
            users = UserRepository(session)
            memberships = GroupMembershipRepository(session)
            messages_repo = MessageRepository(session)

            # Ensure group, user, and membership rows exist without advancing last_activity_at.
            group_row = await groups.upsert(group.telegram_chat_id, title=group.title)
            user_row = await users.upsert(
                requester.telegram_user_id,
                display_name=requester.display_name,
                username=requester.username,
            )
            membership = await memberships.upsert(group_row.id, user_row.id)

            is_first_catchup = membership.last_catchup_at is None
            if is_first_catchup:
                window_start = now - timedelta(hours=self._default_lookback_hours)
                start_inclusive = True
            else:
                window_start = membership.last_catchup_at
                start_inclusive = False

            fetched = await messages_repo.list_by_group_and_time_range(
                group_row.id,
                after=window_start,
                before=now,
                start_inclusive=start_inclusive,
                end_inclusive=True,
                # Fetch +1 row to detect whether the cap was exceeded without dropping silently.
                limit=self._max_messages + 1,
                include_sender=True,
            )

            truncated = len(fetched) > self._max_messages
            selected = fetched[: self._max_messages]
            if not selected:
                return CatchupReport(
                    outcome="empty",
                    group_db_id=group_row.id,
                    user_db_id=user_row.id,
                    window_start=window_start,
                    window_end=now,
                    is_first_catchup=is_first_catchup,
                    lookback_hours=self._default_lookback_hours,
                )

            # Advance progress only through the last actually analyzed message when capped.
            effective_end = selected[-1].sent_at if truncated else now
            prepared, mention_count = _prepare_messages(
                selected,
                requester_telegram_user_id=requester.telegram_user_id,
                requester_username=requester.username,
            )
            if not prepared:
                return CatchupReport(
                    outcome="empty",
                    group_db_id=group_row.id,
                    user_db_id=user_row.id,
                    window_start=window_start,
                    window_end=effective_end,
                    is_first_catchup=is_first_catchup,
                    lookback_hours=self._default_lookback_hours,
                )

            group_title = group_row.title or f"Group {group.telegram_chat_id}"
            requester_name = (
                f"{user_row.display_name} (@{user_row.username})"
                if user_row.username
                else user_row.display_name
            )
            group_db_id = group_row.id
            user_db_id = user_row.id

        # Execute the external LLM call OUTSIDE the database transaction.
        summary, chunk_count = await self._summarizer.summarize(
            group_title=group_title,
            requester_name=requester_name,
            messages=prepared,
        )

        # If our deterministic scan found zero explicit mentions, never allow the LLM to invent one.
        if mention_count == 0 and summary.personal_mentions:
            summary = summary.model_copy(update={"personal_mentions": []})

        return CatchupReport(
            outcome="ready",
            group_db_id=group_db_id,
            user_db_id=user_db_id,
            window_start=window_start,
            window_end=effective_end,
            is_first_catchup=is_first_catchup,
            truncated_by_message_cap=truncated,
            lookback_hours=self._default_lookback_hours,
            message_count=len(prepared),
            chunk_count=chunk_count,
            explicit_mention_count=mention_count,
            summary=summary,
        )

    async def mark_catchup_delivered(self, report: CatchupReport) -> None:
        """Persist `last_catchup_at` only after Telegram delivery has succeeded."""
        if (
            report.outcome != "ready"
            or report.group_db_id is None
            or report.user_db_id is None
            or report.window_end is None
        ):
            return

        async with self._db.session() as session:
            await GroupMembershipRepository(session).update_last_catchup(
                report.group_db_id,
                report.user_db_id,
                report.window_end,
            )

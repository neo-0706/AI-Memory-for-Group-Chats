"""Validated Pydantic output schemas for structured catch-up summaries."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class MentionItem(BaseModel):
    """Explanation of one explicit Telegram mention targeting the requester."""

    mentioned_by: str
    timestamp: str
    context: str
    expected_from_user: str | None = None
    response_needed: Literal["yes", "no", "unclear"] = "unclear"
    source_ref: str


class CatchupSummary(BaseModel):
    """Structured, grounded summary returned by the LLM and merged across chunks."""

    overview: str = ""
    main_topics: list[str] = Field(default_factory=list)
    important_updates: list[str] = Field(default_factory=list)
    decisions: list[str] = Field(default_factory=list)
    tasks_deadlines_plans: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    personal_mentions: list[MentionItem] = Field(default_factory=list)
    notes_and_uncertainty: list[str] = Field(default_factory=list)

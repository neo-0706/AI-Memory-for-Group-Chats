from __future__ import annotations

import json
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from neorecall.ai import (
    CatchupSummary,
    ConversationSummarizer,
    LLMConfigurationError,
    LLMProviderError,
    MentionItem,
    OpenAICompatibleProvider,
    PreparedMessage,
    chunk_messages,
    format_message_line,
)
from neorecall.ai.prompts import MERGE_SYSTEM_PROMPT, SUMMARIZE_SYSTEM_PROMPT
from neorecall.bot.formatting import (
    render_catchup_html,
    render_catchup_text,
    split_telegram_message,
)
from neorecall.services import CatchupReport, is_explicit_mention_of_user

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)


def test_explicit_mention_detection_utf16_text_mention_and_non_mentions() -> None:
    # "👋 " occupies 3 UTF-16 code units (emoji=2, space=1), so "@ali" starts at offset 3.
    text = "👋 @ali please review"
    entities = [{"type": "mention", "offset": 3, "length": 4}]
    assert is_explicit_mention_of_user(
        text=text,
        entities=entities,
        telegram_user_id=10,
        username="Ali",
    )
    assert not is_explicit_mention_of_user(
        text=text,
        entities=entities,
        telegram_user_id=99,
        username="bob",
    )

    # text_mention matches immutable user ID even when username is None.
    tm_entities = [{"type": "text_mention", "offset": 0, "length": 3, "user": {"id": 42}}]
    assert is_explicit_mention_of_user(
        text="Ali check this",
        entities=tm_entities,
        telegram_user_id=42,
        username=None,
    )

    # Plain name occurrences without mention entities are NOT explicit mentions.
    assert not is_explicit_mention_of_user(
        text="Ali check this",
        entities=None,
        telegram_user_id=42,
        username="ali",
    )


def test_chunk_messages_preserves_order_metadata_and_truncates_oversized_single_message() -> None:
    m1 = PreparedMessage(
        telegram_message_id=1,
        sent_at=NOW,
        sender_label="Ali (@ali)",
        text="First message",
        reply_to_message_id=None,
        is_explicit_mention=False,
    )
    m2 = PreparedMessage(
        telegram_message_id=2,
        sent_at=NOW,
        sender_label="Sara",
        text="@ali please review",
        reply_to_message_id=1,
        is_explicit_mention=True,
        is_edited=True,
    )

    line2 = format_message_line(m2)
    assert "msg#2" in line2
    assert "reply_to#1" in line2
    assert "edited" in line2
    assert "[EXPLICIT_MENTION]" in line2

    chunks = chunk_messages([m1, m2], max_chunk_chars=len(line2) + 5)
    assert len(chunks) == 2
    assert "First message" in chunks[0]
    assert "@ali please review" in chunks[1]

    huge = PreparedMessage(
        telegram_message_id=3,
        sent_at=NOW,
        sender_label="Bob",
        text="x" * 500,
    )
    huge_chunks = chunk_messages([huge], max_chunk_chars=120)
    assert len(huge_chunks) == 1
    assert len(huge_chunks[0]) <= 120
    assert "truncated" in huge_chunks[0]

    with pytest.raises(ValueError):
        chunk_messages([m1], max_chunk_chars=0)


def test_prompts_contain_strict_grounding_and_mention_rules() -> None:
    assert "NEVER invent" in SUMMARIZE_SYSTEM_PROMPT
    assert "[EXPLICIT_MENTION]" in SUMMARIZE_SYSTEM_PROMPT
    assert "Do NOT treat replies or plain name references" in SUMMARIZE_SYSTEM_PROMPT
    assert "Never claim that any user read messages" in SUMMARIZE_SYSTEM_PROMPT
    assert "personal_mentions" in MERGE_SYSTEM_PROMPT


async def test_conversation_summarizer_single_and_multi_chunk_merge() -> None:
    provider = AsyncMock()
    single_payload = CatchupSummary(
        overview="Brief chat.",
        main_topics=["Release"],
        decisions=["Ship Friday"],
        personal_mentions=[
            MentionItem(
                mentioned_by="Sara",
                timestamp="2026-12-29 12:00 UTC",
                context="Asked for review",
                expected_from_user="Review PR",
                response_needed="yes",
                source_ref="msg#2",
            )
        ],
    )
    provider.generate_json.return_value = f"```json\n{single_payload.model_dump_json()}\n```"

    summarizer = ConversationSummarizer(provider, max_chunk_chars=2000)
    msgs = [
        PreparedMessage(telegram_message_id=1, sent_at=NOW, sender_label="Ali", text="Topic A"),
        PreparedMessage(
            telegram_message_id=2,
            sent_at=NOW,
            sender_label="Sara",
            text="@ali please review",
            is_explicit_mention=True,
        ),
    ]
    summary, chunk_count = await summarizer.summarize(
        group_title="Core",
        requester_name="Ali",
        messages=msgs,
    )
    assert chunk_count == 1
    assert provider.generate_json.await_count == 1
    assert summary.decisions == ["Ship Friday"]
    assert summary.personal_mentions[0].source_ref == "msg#2"

    # Force 2 chunks -> 2 map calls + 1 reduce merge call = 3 total calls.
    provider.generate_json.reset_mock()
    provider.generate_json.side_effect = [
        json.dumps({"overview": "Part 1", "decisions": ["D1"], "personal_mentions": []}),
        json.dumps(
            {"overview": "Part 2", "tasks_deadlines_plans": ["T1"], "personal_mentions": []}
        ),
        json.dumps(
            {
                "overview": "Combined",
                "decisions": ["D1"],
                "tasks_deadlines_plans": ["T1"],
                "personal_mentions": [],
            }
        ),
    ]
    small_summarizer = ConversationSummarizer(provider, max_chunk_chars=65)
    merged, merged_chunks = await small_summarizer.summarize(
        group_title="Core",
        requester_name="Ali",
        messages=msgs,
    )
    assert merged_chunks == 2
    assert provider.generate_json.await_count == 3
    assert merged.decisions == ["D1"]
    assert merged.tasks_deadlines_plans == ["T1"]

    # Invalid JSON raises LLMProviderError.
    provider.generate_json.side_effect = None
    provider.generate_json.return_value = "not json at all"
    with pytest.raises(LLMProviderError):
        await summarizer.summarize(group_title="Core", requester_name="Ali", messages=msgs)


async def test_openai_compatible_provider_config_success_and_error_paths() -> None:
    unconfigured = OpenAICompatibleProvider(
        api_key=None,
        base_url="https://api.openai.com/v1",
        model="gpt-4o-mini",
    )
    with pytest.raises(LLMConfigurationError):
        await unconfigured.generate_json(system_prompt="s", user_prompt="u", max_tokens=100)

    def _fake_session(status: int, payload: dict[str, object]) -> SimpleNamespace:
        response = AsyncMock()
        response.status = status
        response.json = AsyncMock(return_value=payload)
        post_cm = AsyncMock()
        post_cm.__aenter__.return_value = response
        post_cm.__aexit__.return_value = False
        session = SimpleNamespace(closed=False, post=lambda *a, **kw: post_cm)
        return session

    ok_provider = OpenAICompatibleProvider(
        api_key="sk-secret-value-12345",
        base_url="https://api.openai.com/v1",
        model="gpt-4o-mini",
        session=_fake_session(200, {"choices": [{"message": {"content": '{"overview":"ok"}'}}]}),  # type: ignore[arg-type]
    )
    assert await ok_provider.generate_json(system_prompt="s", user_prompt="u", max_tokens=100) == (
        '{"overview":"ok"}'
    )

    err_provider = OpenAICompatibleProvider(
        api_key="sk-secret-value-12345",
        base_url="https://api.openai.com/v1",
        model="gpt-4o-mini",
        session=_fake_session(429, {"error": "rate limit"}),  # type: ignore[arg-type]
    )
    with pytest.raises(LLMProviderError) as exc_info:
        await err_provider.generate_json(system_prompt="s", user_prompt="u", max_tokens=100)
    assert "429" in str(exc_info.value)
    assert "sk-secret-value-12345" not in str(exc_info.value)


def test_render_catchup_text_and_split_telegram_message() -> None:
    empty_report = CatchupReport(
        outcome="empty",
        window_start=NOW,
        window_end=NOW,
        is_first_catchup=True,
        lookback_hours=72,
    )
    empty_text = render_catchup_text(empty_report, requester_name="Ali")
    assert "72 hours" in empty_text
    assert "No eligible messages" in empty_text
    assert "<b>Group Catch-up</b>" in empty_text

    # Empty repeat catch-up.
    repeat_empty = CatchupReport(
        outcome="empty",
        window_start=NOW,
        window_end=NOW,
        is_first_catchup=False,
    )
    assert "No new eligible messages" in render_catchup_html(repeat_empty, requester_name="Ali")

    # Populated report with all sections + mentions + leading bullet cleanup + HTML escaping.
    later = NOW.replace(hour=14, minute=30)
    report = CatchupReport(
        outcome="ready",
        window_start=NOW,
        window_end=later,
        is_first_catchup=True,
        truncated_by_message_cap=True,
        lookback_hours=72,
        message_count=5,
        chunk_count=1,
        summary=CatchupSummary(
            overview="Short <overview> & summary.",
            main_topics=["- Deploy", "• Monitoring"],
            important_updates=["v2 released"],
            decisions=["Use Postgres 17"],
            tasks_deadlines_plans=["Ali to test by Friday"],
            open_questions=["   ", "When to freeze?"],
            personal_mentions=[
                MentionItem(
                    mentioned_by="Sara <PM>",
                    timestamp="2026-12-29 12:15 UTC",
                    context="Requested deploy review",
                    expected_from_user="Review PR #12",
                    response_needed="yes",
                    source_ref="msg#42",
                )
            ],
            notes_and_uncertainty=["Deadline time unspecified"],
        ),
    )
    rendered = render_catchup_html(report, requester_name="Ali & Co <dev>")
    assert "📌 <b>Group Catch-up</b>" in rendered
    assert "Period: 2026-12-29, 12:00–14:30 UTC · 5 messages" in rendered
    assert "Ali &amp; Co &lt;dev&gt;" in rendered
    assert "Short &lt;overview&gt; &amp; summary." in rendered
    for heading in (
        "<b>Main Topics</b>",
        "<b>Key Updates</b>",
        "<b>Decisions</b>",
        "<b>Tasks &amp; Commitments</b>",
        "<b>Open Questions</b>",
        "<b>Your Mentions</b>",
        "<b>Notes &amp; Uncertainty</b>",
    ):
        assert heading in rendered
    assert "• - Deploy" not in rendered
    assert "• • Monitoring" not in rendered
    assert "• Deploy" in rendered
    assert "• Monitoring" in rendered
    assert "<b>Sara &lt;PM&gt;</b>" in rendered
    assert "Action: Review PR #12 (response: yes)" in rendered
    assert "Message cap reached" in rendered
    assert "Based on collected messages only." in rendered

    # Empty sections MUST be omitted cleanly.
    sparse = CatchupReport(
        outcome="ready",
        window_start=NOW,
        window_end=later,
        is_first_catchup=False,
        message_count=2,
        chunk_count=1,
        summary=CatchupSummary(
            overview="گفتگو کوتاه درباره زمان جلسه.",
            main_topics=["هماهنگی جلسه"],
            important_updates=[],
            decisions=["   "],
            tasks_deadlines_plans=[],
            open_questions=[],
            personal_mentions=[],
            notes_and_uncertainty=[],
        ),
    )
    sparse_rendered = render_catchup_html(sparse, requester_name="علی")
    assert "<b>Main Topics</b>" in sparse_rendered
    assert "هماهنگی جلسه" in sparse_rendered
    for omitted in (
        "Key Updates",
        "Decisions",
        "Tasks &amp; Commitments",
        "Open Questions",
        "Your Mentions",
        "Notes &amp; Uncertainty",
    ):
        assert omitted not in sparse_rendered

    # Block-aware splitting prefers section boundaries (\n\n).
    section_a = "<b>Main Topics</b>\n" + "\n".join(f"• Topic {i}" for i in range(10))
    section_b = "<b>Decisions</b>\n" + "\n".join(f"• Decision {i}" for i in range(10))
    combined = f"{section_a}\n\n{section_b}"
    parts = split_telegram_message(combined, max_length=max(len(section_a), len(section_b)) + 5)
    assert parts == [section_a, section_b]

    # Very long single text still splits safely within limit.
    long_text = "\n".join(f"Line {i} " + ("a" * 50) for i in range(150))
    parts = split_telegram_message(long_text, max_length=1000)
    assert len(parts) > 1
    assert all(len(part) <= 1000 for part in parts)

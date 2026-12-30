"""Telegram-safe HTML rendering and block-aware message splitting for catch-up reports."""

from __future__ import annotations

import html
import re
from datetime import UTC, datetime

from neorecall.services.catchup import CatchupReport

TELEGRAM_SAFE_MAX_LENGTH = 4000

_LEADING_BULLET_RE = re.compile(r"^(?:[-*•–—]\s+)+")
_MULTI_SPACE_RE = re.compile(r"[ \t]+")


def _esc(text: str) -> str:
    """Escape text for Telegram HTML parse mode without altering quotes."""
    return html.escape(text, quote=False)


def _clean_text(text: str) -> str:
    """Collapse repeated whitespace and strip leading bullet symbols."""
    lines = [_MULTI_SPACE_RE.sub(" ", line).strip() for line in text.strip().splitlines()]
    cleaned = " ".join(line for line in lines if line)
    return _LEADING_BULLET_RE.sub("", cleaned).strip()


def _clean_items(items: list[str]) -> list[str]:
    result: list[str] = []
    for item in items:
        cleaned = _clean_text(item)
        if cleaned:
            result.append(cleaned)
    return result


def _fmt_utc(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")


def _fmt_period(start: datetime, end: datetime) -> str:
    start_utc = start.astimezone(UTC)
    end_utc = end.astimezone(UTC)
    if start_utc.date() == end_utc.date():
        return (
            f"{start_utc.strftime('%Y-%m-%d')}, "
            f"{start_utc.strftime('%H:%M')}–{end_utc.strftime('%H:%M')} UTC"
        )
    return f"{start_utc.strftime('%Y-%m-%d %H:%M')} – {end_utc.strftime('%Y-%m-%d %H:%M')} UTC"


def _build_bullet_block(title: str, items: list[str]) -> str | None:
    cleaned = _clean_items(items)
    if not cleaned:
        return None
    lines = [f"<b>{_esc(title)}</b>"]
    lines.extend(f"• {_esc(item)}" for item in cleaned)
    return "\n".join(lines)


def _build_mentions_block(report: CatchupReport) -> str | None:
    assert report.summary is not None
    mentions = report.summary.personal_mentions
    if not mentions:
        return None

    entries: list[str] = []
    for mention in mentions:
        sender = _clean_text(mention.mentioned_by) or "Unknown"
        timestamp = _clean_text(mention.timestamp)
        source_ref = _clean_text(mention.source_ref)
        context = _clean_text(mention.context)
        expected = _clean_text(mention.expected_from_user or "")

        meta_parts = [part for part in (timestamp, source_ref) if part]
        meta_suffix = f" ({_esc(' · '.join(meta_parts))})" if meta_parts else ""
        entry_lines = [f"• <b>{_esc(sender)}</b>{meta_suffix}"]
        if context:
            entry_lines.append(f"  {_esc(context)}")

        if expected:
            entry_lines.append(f"  Action: {_esc(expected)} (response: {mention.response_needed})")
        elif mention.response_needed != "unclear":
            entry_lines.append(f"  Response needed: {mention.response_needed}")

        entries.append("\n".join(entry_lines))

    return "\n".join(["<b>Your Mentions</b>", *entries])


def render_catchup_html(report: CatchupReport, *, requester_name: str) -> str:
    """Render a `CatchupReport` using compact, escaped Telegram HTML.

    Only uses single-line `<b>` and `<i>` tags around static headings and metadata
    so dynamic content (Persian/Unicode, `_`, `*`, `<`, `>`, `&`) can never break
    Telegram parsing.
    """
    safe_name = _esc(_clean_text(requester_name) or "member")

    if report.outcome == "empty":
        if report.is_first_catchup:
            return (
                f"📌 <b>Group Catch-up</b>\n"
                f"No eligible messages found for {safe_name} in the last "
                f"{report.lookback_hours} hours.\n"
                f"<i>Only messages received after collection began are stored.</i>"
            )
        since = _fmt_utc(report.window_start) if report.window_start else "your last catch-up"
        return (
            f"📌 <b>Group Catch-up</b>\n"
            f"No new eligible messages for {safe_name} since <i>{_esc(since)}</i>."
        )

    assert report.summary is not None
    summary = report.summary

    header_lines = ["📌 <b>Group Catch-up</b>"]
    meta_parts: list[str] = []
    if report.window_start and report.window_end:
        meta_parts.append(f"Period: {_fmt_period(report.window_start, report.window_end)}")
    if report.message_count:
        label = "message" if report.message_count == 1 else "messages"
        meta_parts.append(f"{report.message_count} {label}")
    if meta_parts:
        header_lines.append(f"<i>{_esc(' · '.join(meta_parts))}</i>")
    header_lines.append(f"For: {safe_name}")

    blocks: list[str] = ["\n".join(header_lines)]

    overview = _clean_text(summary.overview)
    if overview:
        blocks.append(_esc(overview))

    section_blocks = [
        _build_bullet_block("Main Topics", summary.main_topics),
        _build_bullet_block("Key Updates", summary.important_updates),
        _build_bullet_block("Decisions", summary.decisions),
        _build_bullet_block("Tasks & Commitments", summary.tasks_deadlines_plans),
        _build_bullet_block("Open Questions", summary.open_questions),
        _build_mentions_block(report),
        _build_bullet_block("Notes & Uncertainty", summary.notes_and_uncertainty),
    ]
    non_empty_sections = [block for block in section_blocks if block is not None]
    blocks.extend(non_empty_sections)

    if not overview and not non_empty_sections:
        blocks.append("No notable topics, updates, or action items were found in these messages.")

    footer_notes: list[str] = []
    if report.is_first_catchup:
        footer_notes.append(f"First catch-up covers up to the last {report.lookback_hours}h.")
    if report.truncated_by_message_cap:
        footer_notes.append("Message cap reached; run /catchup again for newer messages.")
    footer_notes.append("Based on collected messages only.")
    blocks.append("\n".join(f"<i>{_esc(note)}</i>" for note in footer_notes))

    return "\n\n".join(blocks)


def render_catchup_text(report: CatchupReport, *, requester_name: str) -> str:
    """Backward-compatible wrapper returning the formatted Telegram catch-up text."""
    return render_catchup_html(report, requester_name=requester_name)


def split_telegram_message(text: str, *, max_length: int = TELEGRAM_SAFE_MAX_LENGTH) -> list[str]:
    """Split text cleanly preferring section breaks, then newlines, then whitespace."""
    if len(text) <= max_length:
        return [text]

    chunks: list[str] = []
    remaining = text
    while remaining:
        if len(remaining) <= max_length:
            chunks.append(remaining)
            break

        # Prefer splitting between sections so headings stay attached to their items.
        split_at = remaining.rfind("\n\n", 0, max_length)
        if split_at <= 0:
            split_at = remaining.rfind("\n", 0, max_length)
        if split_at <= 0:
            split_at = remaining.rfind(" ", 0, max_length)
        if split_at <= 0:
            split_at = max_length

        chunks.append(remaining[:split_at].rstrip())
        remaining = remaining[split_at:].lstrip("\n ")

    return [chunk for chunk in chunks if chunk]


def render_catchup_messages(report: CatchupReport, *, requester_name: str) -> list[str]:
    return split_telegram_message(render_catchup_html(report, requester_name=requester_name))

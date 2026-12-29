"""Telegram-safe plain-text rendering and message splitting for catch-up reports."""

from __future__ import annotations

from datetime import UTC, datetime

from neorecall.services.catchup import CatchupReport

TELEGRAM_SAFE_MAX_LENGTH = 4000


def _fmt_utc(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")


def _append_bullet_section(lines: list[str], title: str, items: list[str]) -> None:
    if not items:
        return
    lines.append("")
    lines.append(title)
    for item in items:
        lines.append(f"- {item}")


def render_catchup_text(report: CatchupReport, *, requester_name: str) -> str:
    """Render a `CatchupReport` as clean plain text with no fragile markup escaping."""
    if report.outcome == "empty":
        if report.is_first_catchup:
            return (
                f"Catch-up for {requester_name}: no eligible messages were found in the last "
                f"{report.lookback_hours} hours.\n"
                "NeoRecall can only analyze messages received after collection began."
            )
        since = _fmt_utc(report.window_start) if report.window_start else "your last catch-up"
        return (
            f"Catch-up for {requester_name}: no new eligible messages were collected since {since}."
        )

    assert report.summary is not None
    summary = report.summary

    lines: list[str] = [f"Catch-up Report for {requester_name}"]
    if report.window_start and report.window_end:
        lines.append(f"Period: {_fmt_utc(report.window_start)} → {_fmt_utc(report.window_end)}")
    lines.append(f"Messages analyzed: {report.message_count}")
    if report.is_first_catchup:
        lines.append(
            f"(First catch-up: covered available collected messages from the last "
            f"{report.lookback_hours} hours.)"
        )
    if report.truncated_by_message_cap:
        lines.append(
            "(Note: message limit reached; run /catchup again to continue with newer messages.)"
        )

    if summary.overview.strip():
        lines.append("")
        lines.append(summary.overview.strip())

    _append_bullet_section(lines, "Main Topics", summary.main_topics)
    _append_bullet_section(lines, "Important Updates", summary.important_updates)
    _append_bullet_section(lines, "Decisions", summary.decisions)
    _append_bullet_section(lines, "Tasks, Deadlines, and Plans", summary.tasks_deadlines_plans)
    _append_bullet_section(lines, "Open Questions", summary.open_questions)

    lines.append("")
    lines.append("Personal Mentions")
    if summary.personal_mentions:
        for mention in summary.personal_mentions:
            expected = mention.expected_from_user or "Unclear"
            lines.append(
                f"- {mention.mentioned_by} ({mention.timestamp}, {mention.source_ref}): "
                f"{mention.context} | Expected: {expected} | "
                f"Response needed: {mention.response_needed}"
            )
    else:
        lines.append("- No explicit mentions of you were found in the analyzed messages.")

    _append_bullet_section(lines, "Notes & Uncertainty", summary.notes_and_uncertainty)

    lines.append("")
    lines.append("Only collected messages are covered (no pre-join history or read-presence data).")
    return "\n".join(lines)


def split_telegram_message(text: str, *, max_length: int = TELEGRAM_SAFE_MAX_LENGTH) -> list[str]:
    """Split text into Telegram-safe chunks preferring newline boundaries."""
    if len(text) <= max_length:
        return [text]

    chunks: list[str] = []
    remaining = text
    while remaining:
        if len(remaining) <= max_length:
            chunks.append(remaining)
            break

        split_at = remaining.rfind("\n", 0, max_length)
        if split_at <= 0:
            split_at = max_length
        chunks.append(remaining[:split_at].rstrip())
        remaining = remaining[split_at:].lstrip("\n")

    return [chunk for chunk in chunks if chunk]


def render_catchup_messages(report: CatchupReport, *, requester_name: str) -> list[str]:
    return split_telegram_message(render_catchup_text(report, requester_name=requester_name))

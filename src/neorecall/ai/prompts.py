"""Prompt construction and strict grounding rules for catch-up summarization."""

from __future__ import annotations

import json

from neorecall.ai.schemas import CatchupSummary

_SCHEMA_DESCRIPTION = """
Return ONLY a valid JSON object matching this exact structure:
{
  "overview": "1-2 concise sentences summarizing the period.",
  "main_topics": ["..."],
  "important_updates": ["..."],
  "decisions": ["..."],
  "tasks_deadlines_plans": ["..."],
  "open_questions": ["..."],
  "personal_mentions": [
    {
      "mentioned_by": "Sender name",
      "timestamp": "YYYY-MM-DD HH:MM UTC",
      "context": "Brief context grounded in supplied messages",
      "expected_from_user": "What is explicitly expected, or null if unclear",
      "response_needed": "yes | no | unclear",
      "source_ref": "msg#<telegram_message_id>"
    }
  ],
  "notes_and_uncertainty": ["Any ambiguity, missing context, or conflicting statements"]
}
""".strip()

SUMMARIZE_SYSTEM_PROMPT = f"""
You are NeoRecall, an honest, factual assistant summarizing missed messages from a \
general-purpose Telegram group (work, project, study, friends, or community).

Strict grounding rules:
1. Use ONLY information explicitly supported by the supplied messages.
2. NEVER invent decisions, events, deadlines, names, amounts, tasks, or commitments.
3. Distinguish explicit decisions from suggestions, proposals, or personal opinions.
4. Distinguish assigned tasks/commitments from casual discussion.
5. Only include items in "personal_mentions" for messages explicitly tagged with \
[EXPLICIT_MENTION]. Do NOT treat replies or plain name references as explicit mentions.
6. Never claim that any user read messages or was physically present.
7. If context is missing, ambiguous, or conflicting, say so in "notes_and_uncertainty" \
instead of guessing.
8. Preserve names, dates, numbers, and message references (msg#<id>) accurately.
9. If there is little meaningful activity, return a brief, honest summary and keep empty \
lists as [].
10. Write ALL human-readable text values (including "overview" and every list item) \
consistently in the single dominant language of the conversation \
(keep JSON keys and response_needed enum values in English).
11. Keep each list item concise (one short bullet sentence) without leading bullet \
characters such as "-", "*", or "•".
12. Do not assume the group is educational.

{_SCHEMA_DESCRIPTION}
""".strip()

MERGE_SYSTEM_PROMPT = f"""
You are NeoRecall merging multiple partial chronological summaries of the same Telegram \
group catch-up period into ONE concise, deduplicated final summary.

Rules:
1. Preserve ALL grounded decisions, tasks, deadlines, plans, open questions, uncertainty \
notes, and EVERY explicit item in "personal_mentions" (do not drop or invent any).
2. Remove duplicate topics or repeated points across chunks.
3. Keep the same strict honesty: never fabricate facts not present in the partial summaries.
4. Write all human-readable text values in the dominant language of the partial summaries \
(keep JSON keys and response_needed enum values in English).

{_SCHEMA_DESCRIPTION}
""".strip()


def build_chunk_user_prompt(
    *,
    group_title: str,
    requester_name: str,
    chunk_text: str,
    chunk_index: int,
    total_chunks: int,
) -> str:
    return (
        f"Group: {group_title}\n"
        f"Requesting user: {requester_name}\n"
        f"Chunk: {chunk_index}/{total_chunks}\n\n"
        "Messages (chronological):\n"
        f"{chunk_text}"
    )


def build_merge_user_prompt(
    *,
    group_title: str,
    requester_name: str,
    partials: list[CatchupSummary],
) -> str:
    serialized = json.dumps(
        [partial.model_dump(mode="json") for partial in partials],
        ensure_ascii=False,
    )
    return (
        f"Group: {group_title}\n"
        f"Requesting user: {requester_name}\n"
        f"Partial summaries count: {len(partials)}\n\n"
        "Partial summaries JSON:\n"
        f"{serialized}"
    )

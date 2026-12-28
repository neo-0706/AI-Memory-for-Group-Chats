# NeoRecall — Software Requirements Specification (SRS)
**Version:** 0.1 (MVP Planning Draft)  
**Status:** Initial specification  
**Project type:** AI-powered Telegram group catch-up bot  
**Working name:** NeoRecall

---

## 1. Project Overview

NeoRecall is a Telegram bot that helps a group member catch up on conversations they missed while they were away.

The bot continuously stores messages it is permitted to receive after it has been added and configured in a group. When a member returns after a period of inactivity, they can request a catch-up report covering the messages since their last recorded activity.

NeoRecall is intended for **general-purpose Telegram groups**, including:
- Study and university groups
- Work and project teams
- Friend groups
- Communities and other group conversations

The product must not assume that all groups are educational or that messages are about classes, assignments, or teachers.

The MVP should provide a reliable, useful catch-up report without unnecessary architectural complexity. It must be designed so that additional capabilities can be introduced later.

## 2. Problem Statement

When a person is away from a busy group for hours or days, returning to hundreds of messages can be overwhelming. Important details may be buried in casual conversation, and manually reading everything takes time.

NeoRecall should help the user quickly understand:
- What topics were discussed
- What important events or updates occurred
- What decisions were made
- What tasks, deadlines, or plans were mentioned, when applicable
- Where and why the user was mentioned or tagged
- Which messages or discussions may require the user's attention

The bot must distinguish clearly between information stated in messages and conclusions inferred by the AI. It must not invent events, decisions, tasks, dates, or reasons for mentions.

## 3. Goals and MVP Scope

### 3.1 MVP Goals
1. Receive and store group messages that Telegram makes available to the bot.
2. Associate messages with their group, sender, timestamp, and available message metadata.
3. Track each user's last recorded activity in a group.
4. Allow a user to request a catch-up report for the period since their last activity.
5. Summarize the relevant conversation in a structured, readable format.
6. Identify messages that mention or tag the requesting user and explain the context and apparent reason for each mention.
7. Extract useful items such as announcements, decisions, tasks, deadlines, plans, and questions when they appear in the conversation.
8. Handle missing, ambiguous, or insufficient information honestly.
9. Keep the implementation testable, maintainable, documented, and suitable for incremental development.

### 3.2 Explicitly Out of Scope for MVP
Do not implement these unless requested in a later phase:
- Automatic scheduled daily or weekly summaries
- Proactive notifications without a user request
- Semantic search or open-ended question answering over the full group history
- Per-group topic classification configuration
- Personalized summary preferences or adjustable verbosity
- Calendar integration or automatic task reminders
- Web dashboard or separate frontend
- Multi-platform support beyond Telegram
- Complex multi-agent orchestration
- Access to messages sent before the bot was added or before message collection began
- Automatic moderation, message deletion, or other actions on behalf of group administrators

## 4. Users and Main Use Cases

### UC-1: Catch up after being away
A group member returns after a period of inactivity and sends `/catchup`. The bot summarizes messages since the user's last recorded activity in that group.

### UC-2: Catch up for a specified period
A user requests a summary for a supported time range, if this command is included in the MVP implementation plan. The bot summarizes only messages within that range.

### UC-3: Understand mentions
The report identifies messages that mention the requesting user, explains the surrounding discussion, and provides the apparent reason or requested action when supported by the messages.

### UC-4: Review important information
The user can quickly see key topics, announcements, decisions, tasks, deadlines, plans, questions, and unresolved points found in the covered conversation.

### UC-5: Handle insufficient history
If the bot has not collected messages for the full requested period, it clearly states the available coverage and does not imply that it has summarized unseen history.

## 5. Functional Requirements

### FR-1: Telegram Integration
- The application must operate as a Telegram bot using the Telegram Bot API.
- Use `aiogram` as the Telegram bot framework.
- The bot must support being added to groups and receiving messages according to Telegram's permissions, privacy mode, and group configuration.
- The system must document any Telegram limitations affecting message collection.
- Do not assume the bot can retrieve the group's historical messages from before it joined.

### FR-2: Message Collection
- Store eligible incoming group messages.
- Store, where available: Telegram message ID, group/chat ID, sender ID, sender display name or username, timestamp, text/caption, reply-to message reference, and mention entities.
- Handle edited messages and deleted-message limitations explicitly. Do not claim to track deletions if Telegram does not provide the required event.
- Avoid duplicate message records.
- Ignore unsupported or non-text content safely, while preserving available metadata where appropriate.
- Message collection must be isolated by group.

### FR-3: User Activity Tracking
- Track the last recorded activity timestamp for each user in each group.
- Activity means a message or other clearly defined user interaction received by the bot; the definition must be documented.
- `/catchup` itself must not silently overwrite the user's previous activity timestamp before the catch-up interval is calculated.
- Define and test how a user's first use is handled when no previous activity exists.
- Do not claim to know when a user read messages or was physically present; Telegram does not provide reliable read-presence data to bots.

### FR-4: Catch-up Request
- Provide a `/catchup` command as the primary MVP interaction.
- Determine the target group and requesting user from Telegram's update context.
- Select messages after the user's last recorded activity and up to the request time.
- If there is no prior activity record, use a clearly documented fallback, such as a configurable default lookback or the oldest available collected message.
- If no messages are available, return a helpful response.
- If the message volume is too large for a single AI request, process it in bounded batches and combine results without losing important information.

### FR-5: Summary Generation
The summary should use a structured format, with sections as applicable:
1. Brief overall overview
2. Main topics and discussion highlights
3. Important announcements and updates
4. Decisions and agreements
5. Tasks, deadlines, plans, and commitments
6. Questions or issues still awaiting an answer
7. Mentions and tags involving the requesting user
8. Other noteworthy context

- Omit empty sections or explicitly indicate that no relevant items were found.
- Keep the report concise but informative.
- Do not force educational categories onto general groups.
- Preserve names, dates, amounts, and other important facts accurately.
- Clearly mark uncertainty and conflicting statements.
- Where feasible, include message links or message references that allow the user to verify important claims.

### FR-6: Mention and Tag Context
- Detect Telegram message entities that mention the requesting user, including supported username mentions and direct user mentions.
- Also consider replies or conversational references where the user is clearly addressed, but distinguish these from explicit Telegram mentions.
- For each relevant mention, report:
  - Who mentioned the user
  - When it happened
  - The message or surrounding topic
  - Why the user appears to have been mentioned
  - Whether an action, answer, decision, or response seems to be expected
- The explanation must be grounded in the mention message and relevant surrounding messages.
- If the reason is unclear, say that the reason is unclear instead of guessing.
- Avoid treating every occurrence of a name as a definite mention unless the identity is clear.

### FR-7: Error Handling and User Feedback
- Handle Telegram API errors, database errors, and AI provider failures gracefully.
- Provide useful user-facing error messages without exposing secrets or internal stack traces.
- Log diagnostic details securely.
- If only part of the time range is available, disclose that limitation in the report.

## 6. Non-Functional Requirements

### NFR-1: Maintainability
Use clear separation of concerns and a modular structure. Avoid unnecessary abstractions and overengineering.

### NFR-2: Reliability
Message ingestion should be idempotent where possible. Failures must not silently produce misleading summaries.

### NFR-3: Security and Privacy
- Store bot tokens, database credentials, and AI provider keys in environment variables or a secure configuration mechanism.
- Never commit secrets to Git.
- Restrict database access and validate user/group context.
- Do not expose one group's messages or summaries to another group.
- Document data retention and deletion behavior.
- Treat group messages as private user content and send them to an external AI provider only as required for summary generation, with this behavior documented.
- Avoid logging full message content by default.

### NFR-4: Testability
- Use `pytest`.
- Cover message ingestion, activity tracking, catch-up interval selection, mention detection/context assembly, summary formatting, and error paths.
- Keep business logic testable without requiring live Telegram or AI API calls.

### NFR-5: Configuration
Use `Pydantic Settings` for typed application configuration. Provide an example environment file without real credentials.

### NFR-6: Deployment and CI
- Use Docker for reproducible local development and deployment.
- Use GitHub Actions for automated checks such as linting and tests.
- Provide clear setup and run instructions.

## 7. Proposed Technology Stack

- Python
- aiogram — Telegram Bot API framework
- PostgreSQL — persistent message and activity storage
- SQLAlchemy — database ORM and data access
- Alembic — schema migrations
- Pydantic Settings — configuration management
- pytest — automated tests
- Docker / Docker Compose — local environment and deployment
- Git and GitHub — version control and collaboration
- GitHub Actions — CI workflow
- An LLM provider or model API — conversation analysis and summary generation

The AI provider should be integrated behind a small service/interface so it can be replaced without rewriting core bot logic.

## 8. Suggested High-Level Architecture

Keep the MVP as a modular monolith.

Suggested modules:
- `bot/` — aiogram handlers, commands, and Telegram-specific behavior
- `services/` — catch-up orchestration, activity tracking, summary generation
- `repositories/` — database access
- `models/` — SQLAlchemy models
- `schemas/` — validated request/response and AI output structures
- `ai/` — LLM client, prompts, batching, and response validation
- `core/` — settings, logging, shared utilities
- `tests/` — unit and integration tests
- `migrations/` — Alembic migrations

Exact directory structure can be refined during the Foundation phase. Do not create modules that have no current responsibility.

## 9. Initial Data Model Concepts

These are conceptual entities, not a requirement to implement every field immediately:

### Group
- Internal ID
- Telegram chat ID
- Title/name if available
- Created/registered timestamp
- Configuration/settings if needed

### User
- Telegram user ID
- Display name and username if available
- Created/updated timestamps

### Group Membership / User Activity
- Group reference
- User reference
- Last recorded activity timestamp
- Activity source or type, if useful

### Message
- Telegram message ID
- Group reference
- Sender reference
- Timestamp
- Text/caption
- Reply-to reference
- Mention entities / metadata
- Edit or processing metadata where supported

Do not store redundant data without a clear reason. Use proper constraints and indexes for group/time queries and deduplication.

## 10. MVP Commands and Interaction

Initial command:
- `/catchup` — generate a summary since the user's last recorded activity in the current group.

Potential supporting commands, subject to scope:
- `/start` — explain the bot and its limitations
- `/help` — list supported commands
- `/status` — show how far back message collection currently covers

Keep commands minimal for the first release. Do not add a large command system prematurely.

## 11. Acceptance Criteria

The MVP is acceptable when:
1. The bot can be configured and run locally using documented instructions.
2. It can be added to a Telegram group and receives eligible new messages.
3. Messages are stored with correct group, sender, and timestamp information.
4. Duplicate updates do not create duplicate stored messages.
5. User activity is tracked according to the documented definition.
6. `/catchup` selects the correct messages for the user's catch-up interval.
7. A structured summary is returned with key topics and relevant items.
8. Explicit mentions of the user are identified and explained using message context.
9. The bot reports uncertainty and missing history rather than fabricating details.
10. Group data is isolated and secrets are not committed.
11. Automated tests cover the core business logic and pass in CI.
12. Docker-based setup, database migrations, and project documentation are available.

## 12. Development Phases

### Phase 0 — Foundation
- Repository and project structure
- Configuration and logging
- Docker Compose with PostgreSQL
- SQLAlchemy setup and initial Alembic migration
- pytest setup
- GitHub Actions CI
- Documentation and local development instructions

### Phase 1 — Telegram Message Collection
- aiogram bot setup
- Group message ingestion
- Message persistence
- Basic user/group records
- Deduplication and initial tests

### Phase 2 — Activity Tracking and Catch-up Selection
- Track per-user, per-group activity
- Implement `/catchup`
- Select messages for the correct interval
- Handle first-time use and missing history

### Phase 3 — AI Summary
- AI provider integration
- Structured prompts and output schema
- Batching for large message ranges
- Summary sections and uncertainty handling
- Tests with mocked AI responses

### Phase 4 — Mention Context and Report Quality
- Explicit mention detection
- Context retrieval around mentions
- Explain why the user was tagged and whether action is expected
- Improve summary clarity, accuracy, and source references

### Phase 5 — Testing, Hardening, and Release
- Integration and edge-case testing
- Privacy/security review
- Rate limits and error handling
- Deployment instructions
- MVP release checklist

## 13. Development Rules for the AI Coding Agent

- Read this SRS fully before proposing or writing code.
- Work incrementally: **one small, clearly defined task at a time**.
- Begin with Phase 0; do not jump ahead to AI summarization or future features.
- Before each task, briefly explain the goal, files likely to change, and the acceptance criteria.
- Do not implement the entire project in one response or one large commit.
- Prefer straightforward, production-conscious solutions over clever or excessive abstractions.
- Do not add features that are out of MVP scope.
- Write tests for business logic and explain the testing approach.
- After implementation, provide commands to run tests and verify behavior.
- Do not claim tests pass unless they were actually run and their result is known.
- Keep documentation and configuration examples up to date.
- Suggest a meaningful Git commit message after each completed milestone; do not commit unless explicitly asked.
- If a requirement is ambiguous or a Telegram/API limitation may affect the design, stop and explain the issue before making assumptions.
- Preserve the user's learning process: explain unfamiliar decisions and let the user implement or review key parts step by step.

## 14. Open Design Decisions

Resolve these deliberately during implementation, without blocking basic project setup:
- Which LLM provider/model will be used?
- What fallback time range applies to a user's first `/catchup`?
- Should catch-up reports be sent in the group or privately to the user?
- What message retention period is appropriate?
- How should summaries cite or link source messages?
- What exact activity events update the user's last-activity timestamp?
- How will the bot handle groups where it cannot receive all message types?

These decisions must be documented before the relevant feature is finalized.

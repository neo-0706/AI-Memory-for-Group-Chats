# NeoRecall

NeoRecall is an AI-powered Telegram bot that helps members of general-purpose groups (work, study, friends, communities) catch up on messages they missed while away.

> **Important limitation:** NeoRecall can only process eligible messages received by the bot *after* it is added to a group and configured. It cannot access prior Telegram history or determine when a user has read messages.

## Status

**Phase 2–3 — Catch-up Engine & AI Summarization (Milestone 1.1 complete)**  
See [docs/SRS.md](docs/SRS.md) for full requirements, MVP scope, architecture, and development phases.

## Message & Catch-up Flow

```text
Collection: Telegram Update → aiogram Handler → MessageIngestionService → Repositories → PostgreSQL
Catch-up:   /catchup → CatchupService → PostgreSQL + Explicit Mention Scan → Chunking → LLMProvider → Telegram
```

Commands are registered ahead of group message ingestion so `/start`, `/help`, `/status`, and `/catchup` are never persisted as chat messages and never overwrite a user's `last_activity_at` timestamp. A user's `last_catchup_at` timestamp advances **only after** the summary is generated and every Telegram chunk is delivered.

## Project Structure

```text
.
├── docs/
│   └── SRS.md
├── migrations/
│   ├── versions/
│   │   ├── 077bd35b81a2_initial_schema.py
│   │   ├── 3f2c20e4e2e4_add_message_reply_and_entities.py
│   │   └── 21a0c19a9bc0_add_last_catchup_at_to_group_memberships.py
│   ├── env.py
│   └── script.py.mako
├── src/
│   └── neorecall/
│       ├── ai/
│       │   ├── __init__.py
│       │   ├── base.py
│       │   ├── chunking.py
│       │   ├── openai_compatible.py
│       │   ├── prompts.py
│       │   ├── schemas.py
│       │   └── summarizer.py
│       ├── bot/
│       │   ├── handlers/
│       │   │   ├── __init__.py
│       │   │   ├── commands.py
│       │   │   └── messages.py
│       │   ├── __init__.py
│       │   ├── app.py
│       │   ├── extractors.py
│       │   └── formatting.py
│       ├── core/
│       │   ├── __init__.py
│       │   ├── config.py
│       │   └── logging.py
│       ├── db/
│       │   ├── __init__.py
│       │   ├── base.py
│       │   ├── cli.py
│       │   └── session.py
│       ├── models/
│       │   ├── __init__.py
│       │   ├── group.py
│       │   ├── membership.py
│       │   ├── message.py
│       │   └── user.py
│       ├── repositories/
│       │   ├── __init__.py
│       │   ├── groups.py
│       │   ├── memberships.py
│       │   ├── messages.py
│       │   └── users.py
│       ├── services/
│       │   ├── __init__.py
│       │   ├── catchup.py
│       │   ├── ingestion.py
│       │   └── mentions.py
│       ├── __init__.py
│       └── __main__.py
├── tests/
│   ├── test_ai_unit.py
│   ├── test_bot_unit.py
│   ├── test_config.py
│   ├── test_db_integration.py
│   ├── test_db_unit.py
│   ├── test_logging.py
│   └── test_package.py
├── .env.example
├── .gitignore
├── alembic.ini
├── compose.yaml
├── pyproject.toml
└── README.md
```

## Planned Technology Stack

- **Language:** Python 3.12+
- **Bot framework:** `aiogram`
- **Database:** PostgreSQL, async SQLAlchemy (`asyncpg`), Alembic
- **Configuration:** Pydantic Settings
- **Testing & Linting:** `pytest`, `ruff`
- **Deployment & CI:** Docker / Docker Compose, GitHub Actions
- **AI:** Replaceable LLM service interface

Dependencies are added incrementally as each module is introduced.

## Local Development Setup

Requires Python 3.12 or newer.

### Windows (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

### Linux / macOS

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

## Configuration

Copy `.env.example` to `.env` and fill in your local values before running the application:

```powershell
Copy-Item .env.example .env
```

Never commit `.env` or real secrets. All secrets are validated via `Pydantic Settings` (`neorecall.core.config.Settings`) and wrapped in `SecretStr`.

## Logging

NeoRecall uses Python's standard `logging` module configured through `neorecall.core.logging.configure_logging()`:

- Log verbosity is controlled by `LOG_LEVEL` (default: `INFO`).
- `development` and `test` emit human-readable pipe-delimited structured logs to `stderr`.
- `staging` and `production` emit single-line JSON logs (JSONL) suitable for log aggregators.
- Configured secrets (Telegram bot token, database URL/password) plus common credential/token patterns are automatically redacted from messages, `extra` fields, and tracebacks.

```python
import logging
from neorecall.core import configure_logging

configure_logging()
logger = logging.getLogger(__name__)
logger.info("Bot started", extra={"app_env": "development"})
```

## Database (Docker Compose)

Make sure `.env` exists with `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, and a matching `DATABASE_URL` (using the `postgresql+asyncpg` scheme).

```powershell
# Start PostgreSQL in the background
docker compose up -d

# Check container status and health
docker compose ps

# View PostgreSQL logs
docker compose logs -f postgres

# Stop PostgreSQL (keeps data volume)
docker compose down
```

PostgreSQL is bound only to `127.0.0.1` (default port `5432`, overridable via `POSTGRES_PORT`) and persists data in the named volume `postgres_data`.

## Database Migrations & Connectivity

Schema management uses **Alembic** configured for async SQLAlchemy (`asyncpg`). The database URL is loaded dynamically from `DATABASE_URL` in `.env` (never stored in `alembic.ini`).

```powershell
# Verify database connectivity from Python
python -m neorecall.db.cli check

# Apply all pending migrations
alembic upgrade head

# View migration history and current revision
alembic history
alembic current

# Roll back the latest migration
alembic downgrade -1

# Generate a new migration after changing SQLAlchemy models
alembic revision --autogenerate -m "describe your change"
```

Always review autogenerated migrations before applying or committing them.

## Running the Telegram Bot

Ensure PostgreSQL is running, migrations are at `head`, and `.env` contains a valid `TELEGRAM_BOT_TOKEN` from `@BotFather`:

```powershell
python -m neorecall
```

Stop the bot with `Ctrl+C` (aiogram closes HTTP sessions and SQLAlchemy disposes DB connections cleanly during shutdown). Logs are written to `stderr` (pipe-delimited structured text in `development`/`test`, JSONL in `staging`/`production`), and full group message contents are **never** logged by default.

### Supported Commands

| Command | Behavior |
|---|---|
| `/start` | Brief overview, group setup steps, and collection limitations |
| `/help` | Lists supported commands and their purpose |
| `/status` | Reports bot health and (inside a group) stored message count and time coverage |
| `/catchup` | Generates and delivers a structured AI summary of missed messages since your last successful catch-up in the group |

### AI Provider Configuration (for `/catchup`)

NeoRecall integrates with any **OpenAI-compatible Chat Completions API** behind the replaceable `LLMProvider` protocol (`src/neorecall/ai/base.py`) using `aiohttp`:

```env
LLM_API_KEY=replace-with-your-api-key
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
LLM_TIMEOUT_SECONDS=45
LLM_MAX_CHUNK_CHARS=12000
LLM_MAX_OUTPUT_TOKENS=1500
CATCHUP_DEFAULT_LOOKBACK_HOURS=72
CATCHUP_MAX_MESSAGES=1000
```

- Leaving `LLM_API_KEY` empty allows message collection to run normally; `/catchup` will reply honestly that AI summarization is not configured yet without advancing catch-up progress.
- Compatible providers include OpenAI, OpenRouter, Groq, DeepSeek, or local Ollama/LM Studio endpoints by changing `LLM_BASE_URL` and `LLM_MODEL`.
- **Privacy note:** Group messages are sent to the configured external AI provider only when a user invokes `/catchup`. Never commit API keys to Git.

### Catch-up Progress & First-Use Semantics

- Progress is tracked independently per `(group_id, user_id)` in `group_memberships.last_catchup_at` (separate from `last_activity_at`).
- **First `/catchup`:** Covers available collected messages from the last `CATCHUP_DEFAULT_LOOKBACK_HOURS` hours (default: `72`) up to the request time.
- **Subsequent `/catchup`:** Covers messages strictly after `last_catchup_at` up to the request time.
- **Safe advancement:** `last_catchup_at` advances monotonically (`GREATEST`) **only after** the summary is generated and all Telegram message chunks are delivered. LLM, DB, or Telegram failures never advance progress.
- **Message cap & chunking:** Long conversations are split on message boundaries into bounded chunks (`LLM_MAX_CHUNK_CHARS`) and merged across stages without silently dropping messages. If more than `CATCHUP_MAX_MESSAGES` exist in the window, the oldest batch is processed and `last_catchup_at` stops at the last analyzed message so the next `/catchup` continues seamlessly.
- **Explicit mentions:** Detected deterministically from Telegram `entities` (`mention` via UTF-16 offsets and `text_mention` via immutable `user.id`). Replies and plain name occurrences are **not** flagged as explicit mentions.
- **Delivery:** In this MVP milestone, summaries are sent as compact, escaped Telegram HTML (`<b>`/`<i>` headings, empty sections omitted) in the same group where `/catchup` was requested and automatically split on section boundaries to stay within Telegram's 4096-character limit.

### Telegram Group Setup, Privacy Mode & Limitations

- **Privacy Mode:** By default, Telegram bots in groups only see commands, replies to the bot, and certain service messages. To collect regular group conversation, disable Privacy Mode in `@BotFather` (`/setprivacy` → `Disable`) and re-add the bot if needed, **or** grant suitable administrator permissions in the group.
- **No pre-join history:** Telegram Bot API does not allow bots to backfill messages sent before the bot joined or before collection began.
- **Message deletions:** Telegram does not reliably emit delete events to bots; NeoRecall does **not** claim to track deletions.
- **Message edits:** Eligible `edited_message` updates update stored text, `edited_at`, and entities while preserving `id`, `sent_at`, `created_at`, and `sender_id`. Edits to messages that were never stored are ignored safely.
- **Eligible content:** Stores group/supergroup text messages and media captions (preserving `reply_to_message_id`, `telegram_thread_id`, and serialized `entities` such as `mention` and `text_mention`). Private chats, bot senders, commands, and non-text updates without captions are ignored.

### MVP Progress & Remaining Milestones

- Completed: Phase 0 foundation (skeleton, config, logging, Docker PostgreSQL, async SQLAlchemy + Alembic), Phase 1 Telegram message collection, and Milestone 1.1 catch-up engine with structured AI summarization and explicit mention detection.
- Remaining: GitHub Actions CI, hardening/rate limiting, deployment instructions, and release checklist (Phase 5).

## Checks

```powershell
# Linting and formatting
ruff check .
ruff format --check .

# All tests (unit + PostgreSQL integration)
pytest

# Unit tests only (no running database required)
pytest -m "not integration"

# PostgreSQL integration tests only
pytest -m integration
```

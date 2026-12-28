# NeoRecall

NeoRecall is an AI-powered Telegram bot that helps members of general-purpose groups (work, study, friends, communities) catch up on messages they missed while away.

> **Important limitation:** NeoRecall can only process eligible messages received by the bot *after* it is added to a group and configured. It cannot access prior Telegram history or determine when a user has read messages.

## Status

**Phase 0 — Foundation (Task 0.4 complete)**  
See [docs/SRS.md](docs/SRS.md) for full requirements, MVP scope, architecture, and development phases.

## Project Structure

```text
.
├── docs/
│   └── SRS.md
├── src/
│   └── neorecall/
│       ├── core/
│       │   ├── __init__.py
│       │   ├── config.py
│       │   └── logging.py
│       └── __init__.py
├── tests/
│   ├── test_config.py
│   ├── test_logging.py
│   └── test_package.py
├── .env.example
├── .gitignore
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

## Checks

```bash
ruff check .
ruff format --check .
pytest
```

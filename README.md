# NeoRecall

NeoRecall is an AI-powered Telegram bot that helps members of general-purpose groups (work, study, friends, communities) catch up on messages they missed while away.

> **Important limitation:** NeoRecall can only process eligible messages received by the bot *after* it is added to a group and configured. It cannot access prior Telegram history or determine when a user has read messages.

## Status

**Phase 0 — Foundation (Task 0.1 complete)**  
See [docs/SRS.md](docs/SRS.md) for full requirements, MVP scope, architecture, and development phases.

## Project Structure

```text
.
├── docs/
│   └── SRS.md
├── src/
│   └── neorecall/
│       └── __init__.py
├── tests/
│   └── test_package.py
├── .gitignore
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

## Checks

```bash
ruff check .
ruff format --check .
pytest
```

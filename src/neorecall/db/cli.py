"""Minimal CLI for verifying database connectivity."""

from __future__ import annotations

import asyncio
import logging
import sys

from neorecall.core import configure_logging, get_settings
from neorecall.db import Database

logger = logging.getLogger(__name__)


async def _check_database() -> None:
    settings = get_settings()
    configure_logging(settings)
    db = Database.from_settings(settings)
    try:
        await db.check_connection()
        logger.info("Database connection verified")
    finally:
        await db.dispose()


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if args != ["check"]:
        print("Usage: python -m neorecall.db.cli check", file=sys.stderr)
        return 2

    try:
        asyncio.run(_check_database())
    except Exception:
        logger.exception("Database connectivity check failed")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from collections.abc import Awaitable, Callable
from typing import TypeVar

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import telegram_collector as collector


T = TypeVar("T")
CHERRY_RETRY_ATTEMPTS = 3
CHERRY_RETRY_DELAY_SECONDS = 60


def _is_database_locked_error(exc: BaseException) -> bool:
    """Return true only for Telethon/SQLite's transient lock diagnostic."""
    return "database is locked" in str(exc).lower()


async def _run_with_locked_retry(
    operation: Callable[[], Awaitable[T]],
    *,
    sleep: Callable[[float], Awaitable[object]] = asyncio.sleep,
    attempts: int = CHERRY_RETRY_ATTEMPTS,
    delay_seconds: float = CHERRY_RETRY_DELAY_SECONDS,
) -> T:
    """Retry only SQLite lock failures; preserve every other failure unchanged."""
    for attempt in range(attempts):
        try:
            return await operation()
        except Exception as exc:
            if not _is_database_locked_error(exc) or attempt == attempts - 1:
                raise
            await sleep(delay_seconds)
    raise AssertionError("unreachable")


async def main() -> None:
    channels = [
        {
            "channel_id": "체리형부 채널 26.06.01~08.31",
            "channel_name": "체리형부 채널 26.06.01~08.31",
            "entity_hint": "-1003907826971",
        }
    ]
    # Scheduled collection must never fall back to Telethon's interactive
    # phone/code prompt.  The collector uses TELEGRAM_SESSION_PATH when set,
    # otherwise the runtime-local telegram_session session base.
    await _run_with_locked_retry(
        lambda: collector.run_collect(
            channels, limit=5000, since_days=None, fail_on_channel_error=True
        )
    )


if __name__ == "__main__":
    asyncio.run(main())

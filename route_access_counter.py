"""Low-overhead, in-memory route access counters for operational review."""
from __future__ import annotations

import atexit
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DEFAULT_DB_PATH = Path(__file__).resolve().parent / "data" / "route_access.db"
FLUSH_INTERVAL_SECONDS = 10 * 60


class RouteAccessMiddleware:
    """Count matched HTTP routes without doing work on the request I/O path."""

    def __init__(self, app: Any, db_path: str | Path = DEFAULT_DB_PATH,
                 flush_interval: float = FLUSH_INTERVAL_SECONDS) -> None:
        self.app = app
        self.db_path = Path(db_path)
        self.flush_interval = flush_interval
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._hits: dict[tuple[str, str], dict[str, Any]] = {}
        self._thread = threading.Thread(
            target=self._flush_loop, name="RouteAccessCounterFlush", daemon=True
        )
        self._thread.start()
        atexit.register(self.flush)

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        scope_type = scope.get("type")
        if scope_type == "lifespan":
            await self.app(scope, receive, send)
            self.flush()
            return
        if scope_type != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method", "")).upper()
        raw_path = str(scope.get("path", ""))
        if method == "OPTIONS" or raw_path == "/static" or raw_path.startswith("/static/"):
            await self.app(scope, receive, send)
            return

        try:
            await self.app(scope, receive, send)
        finally:
            route = scope.get("route")
            path = getattr(route, "path", None) or raw_path
            now = datetime.now(timezone.utc).isoformat()
            with self._lock:
                entry = self._hits.setdefault((method, str(path)), {"hits": 0, "last_seen": now})
                entry["hits"] += 1
                entry["last_seen"] = now

    def _flush_loop(self) -> None:
        while not self._stop.wait(self.flush_interval):
            self.flush()

    def flush(self) -> None:
        with self._lock:
            if not self._hits:
                return
            pending = self._hits
            self._hits = {}

        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            with sqlite3.connect(str(self.db_path), timeout=5) as conn:
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS route_access_daily (
                        day TEXT NOT NULL,
                        method TEXT NOT NULL,
                        path TEXT NOT NULL,
                        hits INTEGER NOT NULL,
                        last_seen TEXT NOT NULL,
                        PRIMARY KEY(day, method, path)
                    )"""
                )
                conn.executemany(
                    """INSERT INTO route_access_daily(day, method, path, hits, last_seen)
                       VALUES (?, ?, ?, ?, ?)
                       ON CONFLICT(day, method, path) DO UPDATE SET
                         hits = route_access_daily.hits + excluded.hits,
                         last_seen = CASE WHEN excluded.last_seen > route_access_daily.last_seen
                                          THEN excluded.last_seen ELSE route_access_daily.last_seen END""",
                    [
                        (entry["last_seen"][:10], method, path, entry["hits"], entry["last_seen"])
                        for (method, path), entry in pending.items()
                    ],
                )
        except Exception:
            with self._lock:
                for key, entry in pending.items():
                    current = self._hits.setdefault(key, {"hits": 0, "last_seen": entry["last_seen"]})
                    current["hits"] += entry["hits"]
                    if entry["last_seen"] > current["last_seen"]:
                        current["last_seen"] = entry["last_seen"]

    def close(self) -> None:
        self._stop.set()
        self.flush()


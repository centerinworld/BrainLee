"""Kiwoom ka10008 daily foreign-limit collection contract.

This module is deliberately transport- and connection-injectable.  The first
rollout can therefore run a no-write dry-run and unit tests without touching
the live database.  Production writes are only performed when a caller passes
an explicit connection and ``dry_run=False``.
"""

from __future__ import annotations

import gzip
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable


REQUIRED_FIELDS = ("dt", "close_pric", "chg_qty", "poss_stkcnt", "wght", "limit_exh_rt")
RAW_ROOT = Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/kiwoom_ka10008")


@dataclass(frozen=True)
class ForeignLimitRow:
    stock_code: str
    trade_date: str
    close_price: float
    change_qty: float
    holding_qty: float
    holding_ratio: float
    limit_exhaustion_rate: float
    raw_path: str
    run_id: str


def _num(value: Any) -> float:
    try:
        return float(str(value or "0").replace(",", "").strip() or 0)
    except (TypeError, ValueError):
        return 0.0


def classify_response(payload: dict[str, Any], target_date: str) -> tuple[str, list[dict[str, Any]]]:
    """Return COMPLETE only when the requested date has all required fields."""
    rows = payload.get("stk_frgnr") or []
    if not isinstance(rows, list):
        return "INCOMPLETE", []
    matched = [row for row in rows if str(row.get("dt") or "") == target_date]
    if not rows and str(payload.get("return_code", "0")) == "0":
        return "NO_DATA", []
    if not matched or any(any(field not in row for field in REQUIRED_FIELDS) for row in matched):
        return "INCOMPLETE", matched
    return "COMPLETE", matched


def save_raw(root: Path, trade_date: str, stock_code: str, payload: dict[str, Any], status: str, attempt: int) -> Path:
    folder = root / trade_date
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{stock_code}.json.gz"
    if path.exists():
        n = attempt
        path = folder / f"{stock_code}.retry{n}.json.gz"
        while path.exists():
            n += 1
            path = folder / f"{stock_code}.retry{n}.json.gz"
    envelope = {
        "status": status,
        "attempt": attempt,
        "fetched_at": datetime.now().astimezone().isoformat(),
        "response": payload,
    }
    with gzip.open(path, "wt", encoding="utf-8") as stream:
        json.dump(envelope, stream, ensure_ascii=False)
    return path


def build_row(stock_code: str, target_date: str, row: dict[str, Any], raw_path: Path, run_id: str) -> ForeignLimitRow:
    return ForeignLimitRow(
        stock_code=stock_code,
        trade_date=target_date,
        close_price=_num(row.get("close_pric")),
        change_qty=_num(row.get("chg_qty")),
        holding_qty=_num(row.get("poss_stkcnt")),
        holding_ratio=_num(row.get("wght")),
        limit_exhaustion_rate=_num(row.get("limit_exh_rt")),
        raw_path=str(raw_path),
        run_id=run_id,
    )


def collect_one(
    stock_code: str,
    target_date: str,
    run_id: str,
    request: Callable[[str], dict[str, Any]],
    *,
    raw_root: Path = RAW_ROOT,
    conn: Any | None = None,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Collect one code, retry one incomplete response, and optionally insert.

    The natural key is ``(stock_code, trade_date)``.  The insert contract uses
    ``ON CONFLICT DO NOTHING`` so repeating the same date is a zero-change run.
    """
    last_status = "INCOMPLETE"
    last_paths: list[str] = []
    for attempt in (1, 2):
        payload = request(stock_code)
        if payload.get("_request_failed"):
            raw_path = save_raw(raw_root, target_date, stock_code, payload, "FAILED", attempt)
            last_paths.append(str(raw_path))
            last_status = "FAILED"
            continue
        status, rows = classify_response(payload, target_date)
        raw_path = save_raw(raw_root, target_date, stock_code, payload, status, attempt)
        last_paths.append(str(raw_path))
        last_status = status
        if status == "NO_DATA":
            return {"status": status, "inserted": False, "row": None, "raw_paths": last_paths}
        if status != "COMPLETE":
            continue
        item = build_row(stock_code, target_date, rows[0], raw_path, run_id)
        inserted = False
        if conn is not None and not dry_run:
            cur = conn.execute(
                """
                INSERT INTO kiwoom_foreign_limit_daily
                (stock_code, trade_date, close_price, change_qty, holding_qty,
                 holding_ratio, limit_exhaustion_rate, raw_path, run_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (stock_code, trade_date) DO NOTHING
                """,
                (item.stock_code, item.trade_date, item.close_price, item.change_qty,
                 item.holding_qty, item.holding_ratio, item.limit_exhaustion_rate,
                 item.raw_path, item.run_id),
            )
            inserted = bool(getattr(cur, "rowcount", 0) == 1)
        return {"status": "COMPLETE", "inserted": inserted, "row": item, "raw_paths": last_paths}
    return {"status": last_status, "inserted": False, "row": None, "raw_paths": last_paths, "next_retry": True}


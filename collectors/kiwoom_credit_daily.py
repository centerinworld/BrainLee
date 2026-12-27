"""Read-only-first contract helpers for Kiwoom ka10013 credit history."""
from __future__ import annotations

import gzip
import json
from datetime import datetime
from pathlib import Path
from typing import Any

RAW_ROOT = Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/kiwoom_ka10013")
REQUIRED = ("dt", "remn", "amt", "remn_rt")


def classify_response(payload: dict[str, Any], target_date: str) -> tuple[str, list[dict[str, Any]]]:
    rows = payload.get("crd_trde_trend") or payload.get("stk_crdt_trde_tend") or []
    if not isinstance(rows, list):
        return "INCOMPLETE", []
    matched = [r for r in rows if str(r.get("dt") or r.get("base_dt") or "") == target_date]
    if not matched or any(any(field not in row for field in REQUIRED) for row in matched):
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
    with gzip.open(path, "wt", encoding="utf-8") as stream:
        json.dump({"status": status, "attempt": attempt,
                   "fetched_at": datetime.now().astimezone().isoformat(),
                   "response": payload}, stream, ensure_ascii=False)
    return path

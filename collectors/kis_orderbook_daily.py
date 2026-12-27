"""Raw-first KIS order-book collection contract.

The current KIS endpoint is a point-in-time top-of-book API.  This module
keeps that limitation explicit: it stores the response and its parse status,
but never fabricates historical depth from OHLCV data.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import time
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Iterable


SCHEMA_VERSION = "orderbook_v1"
RAW_ROOT = Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/kis_orderbook")
REQUIRED_FIELDS = ("bid1", "ask1", "bid_qty1", "ask_qty1", "total_bid_qty", "total_ask_qty")


@dataclass(frozen=True)
class UniverseItem:
    stock_code: str
    stock_name: str = ""
    market: str = ""
    stock_type: str = ""
    universe_run_id: str = ""
    universe_asof: str = ""


def load_universe(conn: Any, asof: str) -> list[UniverseItem]:
    """Read the reproducible collection universe; this query is SELECT-only."""
    rows = conn.execute(
        """SELECT stock_code, COALESCE(stock_name,''), COALESCE(market,''),
                  COALESCE(stock_type,''), COALESCE(base_date,''), COALESCE(listed_date,'')
           FROM stock_universe
          WHERE stock_code IS NOT NULL AND stock_code <> ''
          ORDER BY stock_code"""
    ).fetchall()
    base = [UniverseItem(str(row[0]), str(row[1]), str(row[2]), str(row[3]), universe_asof=asof) for row in rows]
    run_id = universe_run_id(base, asof)
    return [UniverseItem(item.stock_code, item.stock_name, item.market, item.stock_type, run_id, asof) for item in base]


def run_id_for_date(target_date: str, scope: str = "all") -> str:
    normalized = str(target_date).replace("-", "")
    return f"kis_orderbook_{normalized}_{scope}"


def universe_run_id(items: Iterable[UniverseItem], asof: str) -> str:
    payload = [asdict(item) | {"universe_run_id": ""} for item in items]
    canonical = json.dumps(sorted(payload, key=lambda x: x["stock_code"]), ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha256(canonical.encode()).hexdigest()[:16]
    return f"orderbook_universe_{str(asof).replace('-', '')}_{digest}"


def build_fingerprint(item: UniverseItem, observed_at_bucket: str, orderbook: dict[str, Any]) -> str:
    payload = {
        "stock_code": item.stock_code,
        "observed_at_bucket": observed_at_bucket,
        "source": "KIS_ORDERBOOK",
        "schema_version": SCHEMA_VERSION,
        "bid1": orderbook.get("bid1"),
        "ask1": orderbook.get("ask1"),
        "bid_qty1": orderbook.get("bid_qty1"),
        "ask_qty1": orderbook.get("ask_qty1"),
        "total_bid_qty": orderbook.get("total_bid_qty"),
        "total_ask_qty": orderbook.get("total_ask_qty"),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _bucket(observed_at: str, minutes: int = 5) -> str:
    parsed = datetime.fromisoformat(str(observed_at).replace("Z", "+00:00"))
    parsed = parsed.replace(second=0, microsecond=0, minute=(parsed.minute // minutes) * minutes)
    return parsed.isoformat()


def classify_response(payload: dict[str, Any]) -> tuple[str, str, dict[str, Any] | None]:
    """Return request/payload status and a normalized top-of-book row."""
    if not isinstance(payload, dict):
        return "permanent_failure", "incomplete", None
    status = int(payload.get("_http_status") or 200)
    if payload.get("_auth_error") or status in {401, 403}:
        return "permanent_failure", "incomplete", None
    if payload.get("_request_failed") or status == 429 or status >= 500:
        return "retryable", "incomplete", None
    row = payload.get("orderbook") or payload.get("output1") or payload.get("output")
    if isinstance(row, list):
        row = row[0] if row else None
    if not isinstance(row, dict):
        return "success", "incomplete", None
    normalized = {
        "bid1": row.get("bid1", row.get("bidp1")),
        "ask1": row.get("ask1", row.get("askp1")),
        "bid_qty1": row.get("bid_qty1", row.get("bidp_rsqn1")),
        "ask_qty1": row.get("ask_qty1", row.get("askp_rsqn1")),
        "total_bid_qty": row.get("total_bid_qty", row.get("total_bidp_rsqn")),
        "total_ask_qty": row.get("total_ask_qty", row.get("total_askp_rsqn")),
    }
    if any(value in (None, "") for value in normalized.values()):
        return "success", "incomplete", normalized
    try:
        if float(normalized["bid1"] or 0) <= 0 or float(normalized["ask1"] or 0) <= 0:
            return "success", "incomplete", normalized
    except (TypeError, ValueError):
        return "success", "incomplete", normalized
    return "success", "complete", normalized


def save_raw(root: Path, target_date: str, stock_code: str, payload: dict[str, Any], attempt: int) -> tuple[Path, str]:
    folder = root / target_date
    folder.mkdir(parents=True, exist_ok=True)
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()
    digest = hashlib.sha256(body).hexdigest()
    suffix = "" if attempt == 1 else f".retry{attempt}"
    path = folder / f"{stock_code}{suffix}.json.gz"
    if path.exists():
        path = folder / f"{stock_code}.retry{attempt}.{digest[:8]}.json.gz"
    with gzip.open(path, "wb") as stream:
        stream.write(body)
    return path, digest


def collect_one(
    item: UniverseItem,
    target_date: str,
    run_id: str,
    request: Callable[[str], dict[str, Any]],
    *,
    raw_root: Path = RAW_ROOT,
    conn: Any | None = None,
    dry_run: bool = True,
    sleep: Callable[[float], None] = time.sleep,
    max_attempts: int = 2,
) -> dict[str, Any]:
    """Collect and optionally persist one snapshot; default is no DB write."""
    last: dict[str, Any] = {}
    raw_paths: list[str] = []
    for attempt in range(1, max_attempts + 1):
        payload = request(item.stock_code) or {}
        request_status, payload_status, normalized = classify_response(payload)
        path, raw_sha256 = save_raw(raw_root, target_date, item.stock_code, payload, attempt)
        raw_paths.append(str(path))
        last = {
            "stock_code": item.stock_code,
            "request_status": request_status,
            "payload_status": payload_status,
            "normalization_status": "parsed" if normalized and payload_status == "complete" else "rejected",
            "error_code": payload.get("error_code") or payload.get("msg_cd") or "",
            "raw_paths": raw_paths,
            "raw_sha256": raw_sha256,
            "attempt_count": attempt,
        }
        if request_status == "permanent_failure":
            last["retryable"] = False
            return last
        if request_status == "retryable" or payload_status == "incomplete":
            if attempt < max_attempts:
                sleep(min(8.0, 2.0 ** (attempt - 1)))
                continue
            last["retryable"] = True
            return last

        observed_at = str(payload.get("observed_at") or datetime.now().astimezone().isoformat(timespec="seconds"))
        bucket = _bucket(observed_at)
        fingerprint = build_fingerprint(item, bucket, normalized or {})
        last.update({"observed_at": observed_at, "observed_at_bucket": bucket, "fingerprint": fingerprint, **normalized})
        if conn is not None and not dry_run:
            conn.execute(
                """INSERT INTO orderbook_snapshots(
                    stock_code, observed_at, bid1, ask1, bid_qty1, ask_qty1,
                    total_bid_qty, total_ask_qty, source, raw_json,
                    universe_run_id, universe_asof, stock_type, market,
                    observed_at_bucket, schema_version, request_status,
                    payload_status, normalization_status, error_code, raw_path,
                    raw_sha256, fingerprint, run_id
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT (stock_code, observed_at_bucket, source, schema_version) DO NOTHING""",
                (item.stock_code, observed_at, normalized["bid1"], normalized["ask1"], normalized["bid_qty1"], normalized["ask_qty1"],
                 normalized["total_bid_qty"], normalized["total_ask_qty"], "KIS_ORDERBOOK", json.dumps(payload, ensure_ascii=False),
                 item.universe_run_id, item.universe_asof, item.stock_type, item.market, bucket, SCHEMA_VERSION, "success",
                 "complete", "parsed", "", raw_paths[-1], raw_sha256, fingerprint, run_id),
            )
        last["inserted"] = bool(conn is not None and not dry_run)
        return last
    return last


def collect_many(items: list[UniverseItem], target_date: str, request: Callable[[str], dict[str, Any]], *, raw_root: Path = RAW_ROOT, conn: Any | None = None, dry_run: bool = True, run_id: str | None = None) -> dict[str, Any]:
    run_id = run_id or run_id_for_date(target_date)
    results = [collect_one(item, target_date, run_id, request, raw_root=raw_root, conn=conn, dry_run=dry_run) for item in items]
    summary = {"run_id": run_id, "target_date": target_date, "universe_count": len(items), "complete": 0, "incomplete": 0, "retryable_failure": 0, "permanent_failure": 0, "results": results}
    for result in results:
        if result.get("payload_status") == "complete": summary["complete"] += 1
        elif result.get("request_status") == "permanent_failure": summary["permanent_failure"] += 1
        elif result.get("request_status") == "retryable": summary["retryable_failure"] += 1
        else: summary["incomplete"] += 1
    if conn is not None and not dry_run:
        conn.execute(
            """INSERT INTO orderbook_collection_runs(
                run_id, target_date, universe_run_id, universe_asof, universe_count,
                complete_count, incomplete_count, retryable_failure_count, permanent_failure_count
            ) VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(run_id) DO NOTHING""",
            (run_id, target_date, items[0].universe_run_id if items else "", items[0].universe_asof if items else target_date,
             summary["universe_count"], summary["complete"], summary["incomplete"], summary["retryable_failure"], summary["permanent_failure"]),
        )
        conn.commit()
    return summary

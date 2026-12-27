#!/usr/bin/env python3
"""Aggregate the daily data-quality scoreboard and optionally alert.

This is intentionally read-only with respect to PostgreSQL.  It combines the
already-recorded price/supply/financial metric rows with filesystem evidence
for retention, the 03:30 disclosure job, and KRX raw-file coverage.  The
``--notify`` option sends only actionable alerts through the existing notifier;
between 22:00 and 08:00 KST it records the alert as deferred instead.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = ROOT.parent
OUT = ROOT / "research_outputs"
KST = ZoneInfo("Asia/Seoul")
PRICE_THRESHOLD = 99.999
SUPPLY_THRESHOLD = 99.999
FINANCE_DROP_PP = 0.01
COLLECTION_FAILURE_RATE = 10.0

FINANCIAL_AREAS = {
    "손익·재무상태": "financial_resolution_rate",
    "현금흐름": "cashflow_resolution_rate",
    "CapEx": "capex_resolution_rate",
    "감가상각": "depreciation_resolution_rate",
}


def _as_float(value: Any) -> float | None:
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def _metric_value(row: dict[str, Any] | None, *keys: str) -> float | None:
    if not row:
        return None
    for key in keys:
        value = _as_float(row.get(key))
        if value is not None:
            return value
    return None


def _row_dict(row: Any, columns: list[str]) -> dict[str, Any]:
    return {name: row[idx] for idx, name in enumerate(columns)}


def load_metric_history(conn, areas: Iterable[str] | None = None) -> dict[str, list[dict[str, Any]]]:
    """Load the newest row per area/day without writing to the database."""
    wanted = set(areas or ())
    rows = conn.execute(
        """SELECT area, measured_at, total_cells, confirmed, investigating,
                  db_missing, resolution_rate, confirm_rate_all, run_id, kpi_scope
             FROM data_quality_metrics_daily
            ORDER BY measured_at DESC"""
    ).fetchall()
    columns = [
        "area", "measured_at", "total_cells", "confirmed", "investigating",
        "db_missing", "resolution_rate", "confirm_rate_all", "run_id", "kpi_scope",
    ]
    result: dict[str, list[dict[str, Any]]] = {}
    seen: set[tuple[str, str]] = set()
    for raw in rows:
        item = _row_dict(raw, columns)
        area = str(item["area"])
        if wanted and area not in wanted:
            continue
        day = str(item["measured_at"])[:10]
        key = (area, day)
        if key in seen:
            continue
        seen.add(key)
        result.setdefault(area, []).append(item)
    return result


def _latest_area(history: dict[str, list[dict[str, Any]]], area: str) -> dict[str, Any] | None:
    rows = history.get(area) or []
    return rows[0] if rows else None


def _previous_area(history: dict[str, list[dict[str, Any]]], area: str) -> dict[str, Any] | None:
    rows = history.get(area) or []
    return rows[1] if len(rows) > 1 else None


def _scoped_area(history: dict[str, list[dict[str, Any]]], area: str,
                 *scope_terms: str) -> dict[str, Any] | None:
    """Select a metric row whose scope documents a requested comparison."""
    rows = history.get(area) or []
    for row in rows:
        scope = str(row.get("kpi_scope") or "")
        if all(term in scope for term in scope_terms):
            return row
    return None


def _retention_summary(output_dir: Path) -> dict[str, Any]:
    files = sorted(output_dir.glob("fix_retention_after_morning_*.json"))
    if not files:
        files = sorted(output_dir.glob("fix_retention_*.json"))
    if not files:
        return {"source": None, "retained": None, "superseded_by_approved": None,
                "overwritten": None}
    path = files[-1]
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        totals = payload.get("totals") or {}
        return {"source": str(path), "retained": totals.get("retained"),
                "superseded_by_approved": totals.get("superseded_by_approved"),
                "overwritten": totals.get("overwritten")}
    except (OSError, ValueError, TypeError) as exc:
        return {"source": str(path), "error": str(exc), "overwritten": None}


def _jsonl_collection_summary(output_dir: Path, day: str) -> dict[str, Any]:
    path = output_dir / f"disclosure_ingest_{day.replace('-', '')}.jsonl"
    if not path.exists():
        return {"source": str(path), "total": 0, "success": 0, "failed": 0,
                "failure_rate_percent": None, "missing": True}
    success = failed = total = 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        total += 1
        try:
            item = json.loads(line)
        except ValueError:
            failed += 1
            continue
        status = str(item.get("status") or item.get("result") or item.get("outcome") or "").lower()
        if item.get("error") or status in {"failed", "failure", "error", "retry_exhausted"}:
            failed += 1
        else:
            success += 1
    rate = failed / total * 100 if total else None
    return {"source": str(path), "total": total, "success": success, "failed": failed,
            "failure_rate_percent": rate, "missing": False}


def _recent_weekdays(end: date, count: int = 7) -> list[date]:
    days = []
    cursor = end
    while len(days) < count:
        if cursor.weekday() < 5:
            days.append(cursor)
        cursor -= timedelta(days=1)
    return days


def krx_raw_missing_days(raw_root: Path, end: date, count: int = 7) -> dict[str, Any]:
    """Check the two stock KRX raw services; ETF/indices are out of this KPI."""
    services = ("sto_stk_bydd_trd", "ksq_bydd_trd")
    missing = []
    checked = []
    for day in _recent_weekdays(end, count):
        stamp = day.strftime("%Y%m%d")
        checked.append(stamp)
        for service in services:
            candidates = list((raw_root / service).glob(f"*{stamp}*"))
            if not candidates:
                missing.append({"date": stamp, "service": service})
    return {"checked_days": checked, "expected_files": len(checked) * len(services),
            "missing_files": len(missing), "missing": missing}


def build_snapshot(conn, *, as_of: date | None = None, output_dir: Path = OUT,
                   raw_root: Path | None = None) -> dict[str, Any]:
    as_of = as_of or datetime.now(KST).date()
    raw_root = raw_root or (DATA_ROOT / "data_raw" / "krx_openapi")
    history = load_metric_history(conn)
    price = _latest_area(history, "가격")
    supply = _latest_area(history, "수급")
    previous_price = _previous_area(history, "가격")
    previous_supply = _previous_area(history, "수급")
    metrics: dict[str, Any] = {
        "가격": {"run_id": price.get("run_id") if price else None,
                 "pass_rate_percent": _metric_value(price, "resolution_rate", "confirm_rate_all"),
                 "failed": (_metric_value(price, "investigating") or 0) + (_metric_value(price, "db_missing") or 0)},
        "수급": {"run_id": supply.get("run_id") if supply else None,
                 "pass_rate_percent": _metric_value(supply, "resolution_rate", "confirm_rate_all"),
                 "failed": (_metric_value(supply, "investigating") or 0) + (_metric_value(supply, "db_missing") or 0)},
    }
    for area, key in FINANCIAL_AREAS.items():
        row = _latest_area(history, area)
        metrics[area] = {"run_id": row.get("run_id") if row else None,
                         "resolution_rate_percent": _metric_value(row, "resolution_rate", "confirm_rate_all"),
                         "total_cells": row.get("total_cells") if row else None,
                         "investigating": row.get("investigating") if row else None,
                         "db_missing": row.get("db_missing") if row else None,
                         "kpi_scope": row.get("kpi_scope") if row else None}
    da_self = _scoped_area(history, "감가상각", "자기")
    metrics["D&A 자기비교"] = {
        "run_id": da_self.get("run_id") if da_self else None,
        "resolution_rate_percent": _metric_value(da_self, "resolution_rate", "confirm_rate_all"),
        "total_cells": da_self.get("total_cells") if da_self else None,
        "kpi_scope": da_self.get("kpi_scope") if da_self else None,
    }
    retention = _retention_summary(output_dir)
    collection = _jsonl_collection_summary(output_dir, as_of.isoformat())
    raw = krx_raw_missing_days(raw_root, as_of)
    previous_finance = {
        area: _metric_value(_previous_area(history, area), "resolution_rate", "confirm_rate_all")
        for area in FINANCIAL_AREAS
    }
    snapshot = {"as_of": as_of.isoformat(), "measured_at": datetime.now(KST).isoformat(timespec="seconds"),
                "metrics": metrics, "previous": {"price": _metric_value(previous_price, "resolution_rate", "confirm_rate_all"),
                                                   "supply": _metric_value(previous_supply, "resolution_rate", "confirm_rate_all"),
                                                   "finance_resolution_rates": previous_finance},
                "retention": retention, "disclosure_collection": collection, "krx_raw": raw,
                "read_only": True, "db_writes": 0}
    return snapshot


def evaluate_alerts(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    metrics = snapshot.get("metrics") or {}
    previous = snapshot.get("previous") or {}
    alerts: list[dict[str, Any]] = []
    for area, label, threshold in (("가격", "가격", PRICE_THRESHOLD), ("수급", "수급", SUPPLY_THRESHOLD)):
        value = _as_float((metrics.get(area) or {}).get("pass_rate_percent"))
        if value is not None and value < threshold:
            alerts.append({"rule": f"{label}_below_threshold", "value": value, "threshold": threshold})
    for area in FINANCIAL_AREAS:
        current = _as_float((metrics.get(area) or {}).get("resolution_rate_percent"))
        old = _as_float((previous.get("finance_resolution_rates") or {}).get(area))
        if current is not None and old is not None and old - current >= FINANCE_DROP_PP:
            alerts.append({"rule": f"{area}_resolution_drop", "value": current, "previous": old,
                           "drop_pp": round(old - current, 4), "threshold_pp": FINANCE_DROP_PP})
    overwritten = _as_float((snapshot.get("retention") or {}).get("overwritten"))
    if overwritten is not None and overwritten > 0:
        alerts.append({"rule": "retention_overwritten", "value": int(overwritten), "threshold": 0})
    failure_rate = _as_float((snapshot.get("disclosure_collection") or {}).get("failure_rate_percent"))
    if failure_rate is not None and failure_rate > COLLECTION_FAILURE_RATE:
        alerts.append({"rule": "disclosure_collection_failure_rate", "value": failure_rate,
                       "threshold": COLLECTION_FAILURE_RATE})
    return alerts


def should_defer_alert(now: datetime | None = None) -> bool:
    now = now or datetime.now(KST)
    local = now.astimezone(KST)
    return local.hour >= 22 or local.hour < 8


def render_markdown(snapshot: dict[str, Any], alerts: list[dict[str, Any]]) -> str:
    lines = [f"# 데이터 정확도 일일 감시 — {snapshot['as_of']}", "", "| 영역 | 값 | 기준/상태 | run_id |", "|---|---:|---|---|"]
    for area, row in (snapshot.get("metrics") or {}).items():
        value = row.get("pass_rate_percent", row.get("resolution_rate_percent"))
        lines.append(f"| {area} | {value if value is not None else '-'}% | resolution/confirm | {row.get('run_id') or '-'} |")
    ret = snapshot.get("retention") or {}
    coll = snapshot.get("disclosure_collection") or {}
    raw = snapshot.get("krx_raw") or {}
    lines += [
        f"| 보존성 OVERWRITTEN | {ret.get('overwritten', '-')} | 0이어야 함 | - |",
        f"| 03:30 수집 실패율 | {coll.get('failure_rate_percent', '-')}% | ≤ 10% | - |",
        f"| KRX raw 누락 파일 | {raw.get('missing_files', '-')} | 최근 7영업일·2서비스 | - |",
        "", "## 경보", "",
    ]
    lines.extend([f"- `{a['rule']}`: {a}" for a in alerts] or ["- 없음"])
    return "\n".join(lines) + "\n"


def notify_alerts(alerts: list[dict[str, Any]], snapshot: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    if not alerts:
        return {"attempted": False, "deferred": False, "sent": False}
    if should_defer_alert(now):
        return {"attempted": False, "deferred": True, "sent": False, "reason": "22:00~08:00 KST"}
    from notifier import send
    text = "⚠️ <b>데이터 정확도 경보</b>\n" + "\n".join(
        f"• {a['rule']}: {a.get('value')} (기준 {a.get('threshold', a.get('threshold_pp', '-'))})" for a in alerts
    )
    sent = bool(send(text, key=f"data_quality_watch_{snapshot['as_of']}"))
    return {"attempted": True, "deferred": False, "sent": sent}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", default="")
    ap.add_argument("--notify", action="store_true")
    args = ap.parse_args()
    sys.path.insert(0, str(ROOT))
    from db_compat import connect_primary_db
    conn = connect_primary_db(readonly=True, timeout=180)
    try:
        snapshot = build_snapshot(conn)
    finally:
        conn.close()
    alerts = evaluate_alerts(snapshot)
    notification = notify_alerts(alerts, snapshot) if args.notify else {"attempted": False, "deferred": False, "sent": False}
    snapshot["alerts"] = alerts
    snapshot["notification"] = notification
    path = Path(args.output) if args.output else OUT / f"data_quality_watch_{snapshot['as_of'].replace('-', '')}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    path.with_suffix(".md").write_text(render_markdown(snapshot, alerts), encoding="utf-8")
    print(json.dumps({"output": str(path), "alerts": len(alerts), "notification": notification,
                      "db_writes": 0}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Scheduled collect-only Kiwoom credit/foreign-limit staging job."""
from __future__ import annotations

import json
import logging
import re
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

import requests

from collection_health import finish_collection_run, start_collection_run
from collectors.kiwoom_credit_daily import classify_response, save_raw as save_credit_raw
from collectors.kiwoom_foreign_limit_daily import classify_response as classify_foreign
from collectors.kiwoom_foreign_limit_daily import save_raw as save_foreign_raw
from db_utils import connect_stock_db
from trading_calendar import is_kr_trading_day

logger = logging.getLogger(__name__)
JOB_NAME = "키움신용외국인스테이징"
DEFAULT_REPORT_ROOT = Path(__file__).resolve().parents[1] / "staging" / "kiwoom_credit_foreign"
DEFAULT_LIMIT = 50
DEFAULT_RATE_LIMIT_SECONDS = 1.0
COLLECT_AFTER = (18, 45)
COLLECT_BEFORE = (23, 30)


def in_collect_window(now: datetime) -> bool:
    if not is_kr_trading_day(now.date()):
        return False
    current = (now.hour, now.minute)
    return COLLECT_AFTER <= current <= COLLECT_BEFORE


def _previous_trading_date(now: datetime) -> str:
    candidate = now.date() - timedelta(days=1)
    while not is_kr_trading_day(candidate):
        candidate -= timedelta(days=1)
    return candidate.strftime("%Y%m%d")


def _stock_codes(limit: int) -> list[str]:
    with connect_stock_db(timeout=30, readonly=True, row_factory=None) as conn:
        rows = conn.execute(
            """
            SELECT stock_code FROM stock_universe
            WHERE market IN ('유가증권','코스닥','KOSPI','KOSDAQ')
              AND LENGTH(stock_code)=6
              AND market_cap IS NOT NULL
            ORDER BY market_cap DESC LIMIT ?
            """, (limit,),
        ).fetchall()
    return [str(row[0]).upper() for row in rows
            if row and re.fullmatch(r"[0-9A-Z]{6}", str(row[0] or "").upper())]


def _request(collector: Any, api_id: str, path: str, body: dict[str, Any]) -> dict[str, Any]:
    if not collector.ensure_token():
        return {"_request_failed": True, "reason": "token_fail"}
    response = requests.post(
        f"{collector.base_url}{path}",
        headers=collector._auth_headers(api_id=api_id),
        json=body, timeout=10,
    )
    payload = response.json() if response.content else {}
    if response.status_code >= 400:
        return {"_request_failed": True, "reason": f"HTTP {response.status_code}", "response": payload}
    return payload if isinstance(payload, dict) else {"_request_failed": True, "reason": "non_object_response"}


def _collect_code(collector: Any, stock_code: str, target_date: str, raw_root: Path,
                  sleep_fn: Callable[[float], None], rate_limit_seconds: float) -> dict[str, Any]:
    result: dict[str, Any] = {"stock_code": stock_code, "credit": {}, "foreign_limit": {}}
    try:
        payload = _request(collector, "ka10013", "/api/dostk/stkinfo",
                           {"stk_cd": stock_code, "dt": target_date, "qry_tp": "1"})
        status, _ = classify_response(payload, target_date)
        path = save_credit_raw(raw_root / "credit", target_date, stock_code, payload, status, 1)
        result["credit"] = {"status": status, "raw_path": str(path)}
    except Exception as exc:
        result["credit"] = {"status": "FAILED", "error": str(exc)[:300]}
    finally:
        sleep_fn(rate_limit_seconds)
    try:
        payload = _request(collector, "ka10008", "/api/dostk/frgnistt", {"stk_cd": stock_code})
        status, _ = classify_foreign(payload, target_date)
        path = save_foreign_raw(raw_root / "foreign_limit", target_date, stock_code, payload, status, 1)
        result["foreign_limit"] = {"status": status, "raw_path": str(path)}
    except Exception as exc:
        result["foreign_limit"] = {"status": "FAILED", "error": str(exc)[:300]}
    finally:
        sleep_fn(rate_limit_seconds)
    return result


def run_collect_only_once(*, now: datetime | None = None, stock_codes: list[str] | None = None,
                          collector_factory: Callable[[], Any] | None = None,
                          report_root: Path = DEFAULT_REPORT_ROOT, limit: int = DEFAULT_LIMIT,
                          rate_limit_seconds: float = DEFAULT_RATE_LIMIT_SECONDS,
                          sleep_fn: Callable[[float], None] = time.sleep) -> dict[str, Any]:
    """Collect bounded raw candidates and a report; canonical writes are always zero."""
    now = now or datetime.now().astimezone()
    if not in_collect_window(now):
        return {"status": "SKIPPED_MARKET_HOURS", "attempted": 0, "canonical_writes": 0}
    from collectors.kiwoom_collector import KiwoomCollector
    report_root.mkdir(parents=True, exist_ok=True)
    run_id = f"{now.strftime('%Y%m%dT%H%M%S%z')}-{uuid.uuid4().hex[:8]}"
    target_date = _previous_trading_date(now)
    codes = [str(code).zfill(6) for code in (stock_codes if stock_codes is not None else _stock_codes(limit))][:limit]
    collector = (collector_factory or KiwoomCollector)()
    records: list[dict[str, Any]] = []
    for code in codes:
        try:
            records.append(_collect_code(collector, code, target_date, report_root, sleep_fn, rate_limit_seconds))
        except Exception as exc:
            records.append({"stock_code": code, "status": "FAILED", "error": str(exc)[:300]})
    report = {
        "run_id": run_id, "job_name": JOB_NAME, "mode": "collect_only",
        "promotion": "manual_only_requires_apply_and_approval_ref",
        "target_date": target_date, "started_at": now.isoformat(),
        "finished_at": datetime.now().astimezone().isoformat(),
        "attempted": len(codes), "records": records, "canonical_writes": 0,
    }
    report_path = report_root / f"run-{run_id}.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    report["report_path"] = str(report_path)
    return report


def run_scheduled_once(**kwargs: Any) -> dict[str, Any]:
    run_id = start_collection_run(JOB_NAME, attempt=1)
    try:
        result = run_collect_only_once(**kwargs)
        finish_collection_run(run_id, "success", details=result)
        return result
    except Exception as exc:
        finish_collection_run(run_id, "failed", error=str(exc))
        raise


def run_scheduler_loop(stop_event: Any) -> None:
    while not stop_event.is_set():
        now = datetime.now().astimezone()
        target = now.replace(hour=19, minute=30, second=0, microsecond=0)
        if target <= now:
            target += timedelta(days=1)
        if stop_event.wait(max(0.0, (target - now).total_seconds())):
            return
        # stop() can race with the loop condition; check immediately before
        # entering the collection path.
        if stop_event.is_set():
            return
        if in_collect_window(datetime.now().astimezone()):
            try:
                run_scheduled_once()
            except Exception:
                logger.exception("[%s] scheduled collect-only run failed", JOB_NAME)

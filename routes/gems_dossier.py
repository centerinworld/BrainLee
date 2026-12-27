"""Deterministic, read-only sector research dossiers."""
from __future__ import annotations

import json
import re
from datetime import date
from typing import Any, Mapping

from fastapi import APIRouter, HTTPException

from db_compat import connect_primary_db
from endpoint_swr_cache import swr_endpoint

router = APIRouter()

# Keep the dossier's gate byte-for-byte aligned with routes.gems.py without
# importing the parent router (which would create an import cycle).
MIN_REPORT_CHARS = 1500


def _quality_status(status, report_text):
    if status == "done" and len((report_text or "").strip()) < MIN_REPORT_CHARS:
        return "failed", "report_too_short"
    return status, None

_THESIS_STATUSES = ("new", "strengthened", "maintained", "weakened", "rejected")


def _value(row: Any, key: str, index: int | None = None, default: Any = None) -> Any:
    if isinstance(row, Mapping):
        return row.get(key, default)
    if index is not None:
        try:
            return row[index]
        except (IndexError, KeyError, TypeError):
            pass
    return default


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _ledger(value: Any) -> dict[str, Any] | None:
    if isinstance(value, dict):
        return value
    if not value:
        return None
    try:
        parsed = json.loads(value)
        return parsed if isinstance(parsed, dict) else None
    except (TypeError, ValueError, json.JSONDecodeError):
        return None


def _effective_run(run: Any) -> tuple[str, str | None]:
    status, error = _quality_status(_value(run, "status", 3), _value(run, "report_text", 7))
    return status, error or _value(run, "error", 9)


def _done_runs(run_rows: list[Any]) -> list[Any]:
    return [run for run in run_rows if _effective_run(run)[0] == "done"]


def _run_id(run: Any) -> Any:
    return _value(run, "id", 0)


def _run_date(run: Any) -> str | None:
    return _value(run, "finished_at", 12) or _value(run, "started_at", 11)


def _sort_runs(run_rows: list[Any]) -> list[Any]:
    return sorted(run_rows, key=lambda row: (str(_run_date(row) or ""), _run_id(row) or 0))


def _as_number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _date_key(value: Any) -> str:
    return str(value or "")[:10]


def _upcoming(value: Any, today: date) -> bool:
    text = str(value or "")
    try:
        if re.fullmatch(r"\d{4}-\d{2}", text):
            return text >= today.strftime("%Y-%m")
        return date.fromisoformat(text[:10]) >= today
    except ValueError:
        return False


def _source_files(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    text = str(value or "").strip()
    if not text:
        return []
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return [str(item).strip() for item in parsed if str(item).strip()]
    except (TypeError, ValueError, json.JSONDecodeError):
        pass
    return [line.strip() for line in text.splitlines() if line.strip()]


def build_dossier(topic_row: Any, run_rows: list[Any], today: date, memory_prices: Any = None) -> dict[str, Any]:
    """Assemble a dossier from database-shaped rows without side effects."""
    topic_key = _value(topic_row, "topic_key", 0)
    label = _value(topic_row, "label", 1) or topic_key
    ordered = _sort_runs(list(run_rows))
    done = _done_runs(ordered)
    latest_done = done[-1] if done else None
    latest_quality_report = next(
        (run for run in reversed(done) if len((_value(run, "report_text", 7) or "").strip()) >= MIN_REPORT_CHARS),
        None,
    )

    thesis_map: dict[tuple[str, str], dict[str, Any]] = {}
    kpi_map: dict[tuple[str, str], list[dict[str, Any]]] = {}
    catalyst_map: dict[tuple[str, str], dict[str, Any]] = {}
    companies: list[dict[str, Any]] = []
    source_map: dict[str, dict[str, Any]] = {}
    changelog = []

    for run in ordered:
        status, quality_error = _effective_run(run)
        led = _ledger(_value(run, "ledger_json", 14)) if status == "done" else None
        status_counts = {key: 0 for key in _THESIS_STATUSES}
        if led:
            for thesis in led.get("theses") or []:
                if not isinstance(thesis, dict):
                    continue
                thesis_status = str(thesis.get("status") or "")
                if thesis_status in status_counts:
                    status_counts[thesis_status] += 1
        changelog.append({
            "run_id": _run_id(run), "started_at": _value(run, "started_at", 11),
            "finished_at": _value(run, "finished_at", 12), "status": status,
            "account": _value(run, "account", 4), "source_count": _value(run, "source_count", 5) or 0,
            "report_chars": len(_value(run, "report_text", 7) or ""),
            "error": quality_error, "status_counts": status_counts,
        })
        if not led:
            continue
        run_id = _run_id(run)
        run_date = _run_date(run)
        for thesis in led.get("theses") or []:
            if not isinstance(thesis, dict) or not _clean(thesis.get("claim")):
                continue
            claim = _clean(thesis.get("claim"))
            key = (str(thesis.get("id") or ""), claim.casefold())
            item = thesis_map.setdefault(key, {"claim": claim, "stance": None, "latest": {}, "timeline": []})
            item["stance"] = thesis.get("stance")
            item["latest"] = {"status": thesis.get("status"), "confidence": thesis.get("confidence")}
            item["timeline"].append({"run_id": run_id, "date": run_date, "status": thesis.get("status"), "evidence": thesis.get("evidence")})
        for kpi in led.get("kpis") or []:
            if not isinstance(kpi, dict) or not _clean(kpi.get("name")):
                continue
            name, unit = _clean(kpi.get("name")), _clean(kpi.get("unit"))
            point = {"as_of": kpi.get("as_of"), "value": kpi.get("value"), "source": kpi.get("source"), "run_id": run_id}
            kpi_map.setdefault((name, unit), []).append(point | {"_direction": kpi.get("direction")})
        for catalyst in (led.get("catalysts") or []) if run in done[-3:] else []:
            if not isinstance(catalyst, dict):
                continue
            key = (_date_key(catalyst.get("date")), _clean(catalyst.get("event")))
            if key[0] and key[1]:
                catalyst_map[key] = {**catalyst, "upcoming": _upcoming(catalyst.get("date"), today)}
        for company in led.get("companies") or []:
            if latest_done is run and isinstance(company, dict):
                companies = [{"name": company.get("name"), "stance": company.get("stance"), "reason": company.get("reason")} for company in led.get("companies") if isinstance(company, dict)]
        for filename in _source_files(_value(run, "source_files", 6)):
            source = source_map.setdefault(filename, {"file_name": filename, "first_seen_run": run_id, "last_seen_run": run_id, "runs_count": 0})
            source["last_seen_run"] = run_id
            source["runs_count"] += 1
    changelog.sort(key=lambda item: (str(item.get("finished_at") or item.get("started_at") or ""), item.get("run_id") or 0), reverse=True)
    for item in thesis_map.values():
        latest = item.pop("latest")
        item["status"] = latest.get("status")
        item["confidence"] = latest.get("confidence")
        item["timeline"].sort(key=lambda point: (str(point.get("date") or ""), point.get("run_id") or 0))
    kpi_series = []
    for (name, unit), points in kpi_map.items():
        points.sort(key=lambda point: (str(point.get("as_of") or ""), point.get("run_id") or 0))
        latest = points[-1] if points else None
        direction = (latest or {}).pop("_direction", None)
        if direction is None and len(points) > 1:
            before, after = _as_number(points[-2].get("value")), _as_number(points[-1].get("value"))
            direction = "up" if after > before else "down" if after < before else "flat" if before is not None and after is not None else None
        for point in points:
            point.pop("_direction", None)
        kpi_series.append({"name": name, "unit": unit, "points": points, "latest": latest, "direction": direction})
    for source in source_map.values():
        match = re.search(r"_(\d{8})(?:\D|$)", source["file_name"])
        source["date"] = f"{match.group(1)[:4]}-{match.group(1)[4:6]}-{match.group(1)[6:]}" if match else None

    notes = []
    if not done:
        notes.append("성공한 연구 회차가 없습니다")
    if done and not any(_ledger(_value(run, "ledger_json", 14)) for run in done):
        notes.append("원장 JSON 없음")
    if any(len(series["points"]) == 1 for series in kpi_series):
        notes.append("KPI 1개 시점뿐이라 추이 불가")
    if done and latest_quality_report is None:
        notes.append("기준 길이 이상의 본문이 없습니다")

    return {
        "header": {"label": label, "last_done_at": _run_date(latest_done) if latest_done else None, "runs_done": len(done),
                   "runs_failed": sum(1 for run in ordered if _effective_run(run)[0] != "done"), "latest_run_id": _run_id(latest_done) if latest_done else None,
                   "latest_report_chars": len(_value(latest_quality_report, "report_text", 7) or "") if latest_quality_report else 0},
        "latest_report": (_value(latest_quality_report, "report_text", 7) if latest_quality_report else None),
        "thesis_history": list(thesis_map.values()), "kpi_series": kpi_series, "catalysts": sorted(catalyst_map.values(), key=lambda item: str(item.get("date") or "")),
        "companies": companies, "analyst_reports": list(source_map.values()), "changelog": changelog, "linked_data": memory_prices if topic_key == "semiconductor" else None,
        "coverage_notes": notes,
    }


def _load_rows(topic_key: str | None = None):
    conn = connect_primary_db(timeout=15, readonly=True)
    try:
        topics = conn.execute("SELECT topic_key, label FROM gems_research_topics" + (" WHERE topic_key=?" if topic_key else "") + " ORDER BY topic_key", ((topic_key,) if topic_key else ())).fetchall()
        runs = conn.execute("""SELECT id, topic_key, NULL AS label, status, account, source_count, source_files, report_text, chat_url, error, previous_run_id, started_at, finished_at, prompt_version, ledger_json, ledger_error
                              FROM gems_topic_research_runs""" + (" WHERE topic_key=?" if topic_key else "") + " ORDER BY id" , ((topic_key,) if topic_key else ())).fetchall()
        return topics, runs
    finally:
        conn.close()


def _topic_dict(row):
    return {"topic_key": _value(row, "topic_key", 0), "label": _value(row, "label", 1)}


@router.get("/sector-dossier")
@swr_endpoint(("gems", "sector-dossier", "index"), 120)
def get_dossier_index():
    topics, runs = _load_rows()
    grouped = {}
    for run in runs:
        grouped.setdefault(_value(run, "topic_key", 1), []).append(run)
    items = []
    for topic in topics:
        row = _topic_dict(topic)
        topic_runs = grouped.get(row["topic_key"], [])
        done = _done_runs(topic_runs)
        latest = done[-1] if done else None
        items.append({"topic_key": row["topic_key"], "label": row["label"], "runs_done": len(done), "runs_failed": len(topic_runs) - len(done),
                      "last_done_at": _run_date(latest) if latest else None, "has_report": any(len((_value(run, "report_text", 7) or "").strip()) >= MIN_REPORT_CHARS for run in done),
                      "thesis_count": len(((_ledger(_value(latest, "ledger_json", 14)) or {}).get("theses") or [])) if latest else 0,
                      "analyst_report_count": len(_source_files(_value(latest, "source_files", 6))) if latest else 0})
    return {"topics": items}


@router.get("/sector-dossier/{topic_key}")
@swr_endpoint(("gems", "sector-dossier", "detail"), 120)
def get_dossier(topic_key: str):
    topics, runs = _load_rows(topic_key)
    if not topics:
        raise HTTPException(status_code=404, detail="unknown_topic")
    topic = _topic_dict(topics[0])
    memory_prices = None
    if topic_key == "semiconductor":
        try:
            from routes.semiconductor_memory import get_memory_prices
            memory_prices = get_memory_prices()
        except Exception:
            memory_prices = None
    return build_dossier(topic, runs, date.today(), memory_prices)

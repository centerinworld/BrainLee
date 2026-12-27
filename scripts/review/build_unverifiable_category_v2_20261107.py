#!/usr/bin/env python3
"""Read-only union/audit for the unverifiable financial-field category.

The script deliberately does not connect to PostgreSQL.  A DART-013 result is
report-level evidence (field='*') and is therefore not counted as a
registration-ready five-key cell until a field mapping is supplied.
"""
from __future__ import annotations

import gzip
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "research_outputs" / "unverifiable_category_v2_20261107.json"
R = ROOT / "research_outputs"
RAW_ROOT = ROOT.parent / "data_raw" / "dart_fnltt"

KEY_FIELDS = ("stock_code", "year", "quarter", "report_type", "field")
AREAS = {
    "손익·재무상태": {"revenue", "operating_profit", "net_income", "total_assets", "total_liabilities", "total_equity"},
    "현금흐름": {"operating_cf", "investing_cf", "financing_cf"},
    "CapEx": {"capex", "capex_q"},
    "D&A": {"depreciation", "depreciation_q", "depreciation_amortization"},
}
PPE_IDS = {
    "ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
    "ifrs-full_PurchaseOfPropertyPlantAndEquipment",
}


def key_of(row: dict[str, Any]) -> tuple[str, int, int, str, str]:
    return (str(row["stock_code"]), int(row["year"]), int(row["quarter"]), str(row["report_type"]), str(row["field"]))


def area_of(field: str) -> str:
    return next((a for a, fs in AREAS.items() if field in fs), "기타")


def evidence_missing(evidence: dict[str, Any], required: tuple[str, ...]) -> list[str]:
    return [k for k in required if evidence.get(k) in (None, "", [], {})]


def raw_rows(path: Path) -> list[dict[str, Any]]:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        value = json.load(fh)
    return value if isinstance(value, list) else list(value.get("list", []))


def raw_account_evidence(row: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    paths = [Path(p) for p in row.get("raw_paths", [])]
    if not paths or not all(p.exists() for p in paths):
        return None, "raw_file_missing"
    all_rows: list[dict[str, Any]] = []
    for p in paths:
        all_rows.extend(raw_rows(p))
    ids = sorted({str(x.get("account_id")) for x in all_rows if x.get("account_id")})
    names = sorted({str(x.get("account_nm")) for x in all_rows if x.get("account_nm")})
    rcepts = sorted({str(x.get("rcept_no")) for x in all_rows if x.get("rcept_no")})
    field = str(row["field"])
    account_present = False
    if field in {"capex", "capex_q"}:
        account_present = bool(PPE_IDS.intersection(ids)) or any("유형자산의 취득" in n for n in names)
    evidence = {
        "raw_paths": [str(p) for p in paths],
        "rcept_nos": rcepts,
        "account_ids": ids,
        "account_names": names,
        "target_account_absent": not account_present,
    }
    if not rcepts:
        return None, "rcept_no_missing"
    if account_present:
        return None, "target_account_present"
    return evidence, None


def load_dart_013() -> tuple[list[dict[str, Any]], dict[str, int]]:
    audit_path = R / "dart_priority_fetch_20261107.jsonl"
    audit = [json.loads(x) for x in audit_path.read_text(encoding="utf-8").splitlines()]
    prior = json.loads((R / "session1_1_35_20261107.json").read_text(encoding="utf-8"))["dart_013_exception_dry_run"]
    prior_keys = {tuple(x["key"]) for x in prior["rows"]}
    by_key = {(x["stock_code"], int(x["year"]), int(x["quarter"]), x["report_type"]): x for x in audit if x.get("status") == "NO_DATA_013"}
    rows: list[dict[str, Any]] = []
    excluded = Counter()
    for k, x in by_key.items():
        # 1-35's candidate verdict is the authoritative same-period FS check.
        prior_row = next((r for r in prior["rows"] if tuple(r["key"]) == k), None)
        other_absent = bool(prior_row and prior_row.get("verdict") == "candidate")
        if k in prior_keys and not other_absent:
            excluded["other_report_type_exists"] += 1
            continue
        # For the 27 new rows, both raw FS paths must be absent to support the
        # same-period absence claim; this is still report-level, not a cell.
        code, year, quarter, fs = k
        raw_exists = any((RAW_ROOT / code / f"{year}_{quarter}_{other}.json.gz").exists() for other in ("CFS", "OFS"))
        if raw_exists:
            excluded["other_report_type_raw_exists"] += 1
            continue
        ev = {
            "response_code": "013",
            "queried_at": x.get("run_at"),
            "endpoint": "https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json",
            "other_report_type_absent": True,
            "audit_run": "dart_priority_fetch_20261107",
        }
        # A status assertion is not evidence by itself.  Only retain a
        # candidate when the fetch audit supplies a path to the raw 013
        # response; the registration validator re-reads that JSON/GZ payload.
        raw_response_path = x.get("raw_response_path") or x.get("raw_path")
        if raw_response_path:
            ev["raw_response_path"] = raw_response_path
        else:
            excluded["013_raw_response_missing"] += 1
            continue
        missing = evidence_missing(ev, ("response_code", "queried_at", "endpoint", "other_report_type_absent"))
        if missing:
            excluded["013_evidence_missing"] += 1
            continue
        rows.append({"key": [code, year, quarter, fs, "*"], "reason_code": "UNVERIFIABLE_DART_013", "evidence": ev, "registration_key_grain_ready": False, "source": str(audit_path)})
    return rows, dict(excluded)


def main() -> None:
    all_rows: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []

    dart_rows, dart_excluded = load_dart_013()
    all_rows.extend(dart_rows)

    # Session C is the strict source for currency+unit evidence.
    fx = json.loads((R / "sessionC_foreign_fx_v3_20261106.json").read_text(encoding="utf-8"))
    for r in fx["rows"]:
        if r.get("classification") != "unit_unverified":
            continue
        raw = r.get("raw") or {}
        ev = {"raw_path": raw.get("path"), "rcept_no": raw.get("rcept_no"), "currency": raw.get("currency"), "unit": raw.get("unit"), "raw_value": raw.get("raw_value")}
        missing = evidence_missing(ev, ("raw_path", "rcept_no", "currency", "unit"))
        if missing:
            excluded.append({"key": [r["stock_code"], r["year"], r["quarter"], r["report_type"], r["field"]], "reason": "foreign_evidence_missing", "missing": missing})
            continue
        all_rows.append({"key": [r["stock_code"], r["year"], r["quarter"], r["report_type"], r["field"]], "reason_code": "UNVERIFIABLE_FOREIGN_UNIT", "evidence": ev, "registration_key_grain_ready": True, "source": "sessionC_foreign_fx_v3_20261106.json"})

    # Session A IS/BS and Session B CapEx account-not-disclosed candidates.
    account_inputs = [R / "sessionA_isbs_final_v2_20261107.json", R / "unverifiable_candidates_capex_20261107.json"]
    for inp in account_inputs:
        data = json.loads(inp.read_text(encoding="utf-8"))
        rows = data.get("unverifiable_candidates") or data.get("rows") or []
        for r in rows:
            if r.get("reason_code") != "UNVERIFIABLE_ACCOUNT_NOT_DISCLOSED":
                continue
            try:
                ev, why = raw_account_evidence(r)
            except (OSError, EOFError, json.JSONDecodeError) as exc:
                ev, why = None, f"raw_read_error:{type(exc).__name__}"
            k = [r["stock_code"], r["year"], r["quarter"], r["report_type"], r["field"]]
            if why:
                excluded.append({"key": k, "reason": why, "source": str(inp)})
                continue
            missing = evidence_missing(ev or {}, ("raw_paths", "rcept_nos", "account_ids", "account_names", "target_account_absent"))
            if missing:
                excluded.append({"key": k, "reason": "account_evidence_missing", "missing": missing, "source": str(inp)})
                continue
            all_rows.append({"key": k, "reason_code": "UNVERIFIABLE_ACCOUNT_NOT_DISCLOSED", "evidence": ev, "registration_key_grain_ready": True, "source": str(inp)})

    # Dedupe by the table's five-key grain; preserve deterministic first source.
    unique: dict[tuple[Any, ...], dict[str, Any]] = {}
    duplicates = []
    for row in all_rows:
        k = tuple(row["key"])
        if k in unique:
            duplicates.append(k)
        else:
            unique[k] = row
    candidates = list(unique.values())
    evidence_nulls = sum(len(evidence_missing(r["evidence"], tuple(r["evidence"].keys()))) for r in candidates)
    assert evidence_nulls == 0

    counts = Counter((r["reason_code"], area_of(r["key"][4])) for r in candidates)
    registration = [r for r in candidates if r.get("registration_key_grain_ready")]
    reg_counts = Counter((r["reason_code"], area_of(r["key"][4])) for r in registration)
    # The fixed denominator is an explicit, reproducible key file.  Do not
    # subtract a candidate merely because it exists in the broader KPI run.
    baseline_path = R / "baseline_keys_B20261009.csv"
    import csv
    with baseline_path.open(encoding="utf-8") as fh:
        baseline_keys = {(x["stock_code"], int(x["year"]), int(x["quarter"]), x["report_type"], x["field"]) for x in csv.DictReader(fh)}
    exact_registration_keys = {tuple([str(x) if i in (0, 3, 4) else int(x) for i, x in enumerate(r["key"])]) for r in registration}
    fixed_scope_hits = sorted(exact_registration_keys & baseline_keys)
    # Preserve the last read-only KPI preview; this is a projection only and
    # never writes data_quality_metrics_daily.
    kpi_path = R / "unverifiable_kpi_dryrun_20261107_baseline_dryrun.json"
    kpi = json.loads(kpi_path.read_text(encoding="utf-8")) if kpi_path.exists() else {}
    fixed_summary = kpi.get("scope_summaries", {}).get("일반·고정분모", {})
    projected_summary = {}
    for area, summary in fixed_summary.items():
        field_set = AREAS.get(area, set())
        n = sum(1 for k in fixed_scope_hits if k[4] in field_set)
        total = int(summary.get("total_cells", 0))
        confirmed = int(summary.get("confirmed", 0))
        projected_total = total - n
        projected_summary[area] = {
            "source_total": total,
            "source_confirmed": confirmed,
            "registration_ready_excluded": n,
            "projected_total": projected_total,
            "projected_confirm_rate_pct": round(100 * confirmed / projected_total, 6) if projected_total else None,
            "source_actual_remaining": int(summary.get("actual_remaining", 0)),
            "projected_actual_remaining": max(0, int(summary.get("actual_remaining", 0)) - n),
        }
    out = {
        "run_id": "unverifiable_category_v2_20261107",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "read_only": True,
        "db_writes": 0,
        "inputs": [str(R / "sessionA_isbs_final_v2_20261107.json"), str(R / "unverifiable_candidates_capex_20261107.json"), str(R / "sessionC_foreign_fx_v3_20261106.json"), str(R / "session1_1_35_20261107.json"), str(R / "dart_priority_fetch_20261107.jsonl")],
        "dedupe": {"input_records": len(all_rows), "unique_five_key_candidates": len(candidates), "duplicate_keys": len(duplicates)},
        "candidate_counts": {f"{a}/{b}": n for (a, b), n in sorted(counts.items())},
        "registration_ready_counts": {f"{a}/{b}": n for (a, b), n in sorted(reg_counts.items())},
        "dart_013": {"unique_report_candidates": sum(r["reason_code"] == "UNVERIFIABLE_DART_013" for r in candidates), "excluded": dart_excluded, "field_grain_ready": 0},
        "excluded": {"count": len(excluded), "by_reason": dict(Counter(x["reason"] for x in excluded)), "rows": excluded},
        "evidence_null_field_count": evidence_nulls,
        "ddl_plan": {"table": "financial_field_unverifiable", "apply": False, "sql": "CREATE TABLE financial_field_unverifiable (stock_code TEXT NOT NULL, year INT NOT NULL, quarter INT NOT NULL, report_type TEXT NOT NULL, field TEXT NOT NULL, reason_code TEXT NOT NULL, evidence JSONB NOT NULL, registered_run_id TEXT NOT NULL, approval_ref TEXT, recheck_after DATE, PRIMARY KEY (stock_code,year,quarter,report_type,field));"},
        "kpi_dry_run_projection": {"source": str(kpi_path), "fixed_baseline_key_file": str(baseline_path), "registration_ready_cells_excluded_from_denominator": len(fixed_scope_hits), "registration_ready_total": len(registration), "report_level_013_excluded_from_projection": True, "projected_by_area": projected_summary, "note": "현재 live schema에는 financial_field_unverifiable이 없어 실제 측정값은 0등록 기준; exact five-key candidates만 고정분모 투영에서 제외한다."},
        "candidates": candidates,
        "approval": {"registration": False, "reason": "DDL/등록은 합의 후", "required_evidence": "all candidate evidence fields non-null"},
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(OUT), "unique": len(candidates), "registration_ready": len(registration), "excluded": len(excluded), "evidence_nulls": evidence_nulls, "db_writes": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()

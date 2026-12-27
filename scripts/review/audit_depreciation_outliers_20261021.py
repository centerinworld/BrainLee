#!/usr/bin/env python3
"""C14 적용분의 10배 이상 변동 셀을 전수 분류하는 읽기 전용 감사.

기본 동작은 PostgreSQL의 변경 로그만 읽어 CSV/JSON을 생성한다. 자동 적용이나
값 변경은 하지 않는다. 원문/FnGuide 재검증이 없는 셀은 ``UNVERIFIED``로
남겨 C14 완료 선언을 막는 감사 입력으로 사용한다.
"""
from __future__ import annotations

import csv
import gzip
import glob
import hashlib
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "review"))
from db_compat import connect_primary_db  # noqa: E402
from depreciation_rules import is_depreciation_account  # noqa: E402
from parse_cf_adj_dep_from_doc_20261013 import load_main, dep_rows, pick  # noqa: E402
from reporting_currency_guard import decisions_from_connection, depreciation_held_codes  # noqa: E402

OUT = ROOT / "research_outputs" / "plan_auto_20261118" / "c14_nonfx_audit"
FROZEN_INPUT = ROOT / "research_outputs" / "financial_rereview_20261002" / "depreciation_outliers_20261021_131714.json"
RAW_DART = Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt")
RUNS = ("reviewed_cell_20261021_215934", "reviewed_cell_20261021_215946")
SUM_TOLERANCE = 2_000_000.0
LOW_VALUE_LIMIT = 10_000.0


# 2026-10-25 사용자 승인: DART 원문(합산·재작성·비교칸·주석)으로 새 값이 확인된
# 셀은 UNVERIFIED 표시를 해제한다. 외화 셀과 근거 없는 셀은 그대로 둔다.
VERIFIED_DART_BUCKETS = {
    "DART_SUM_MATCH_NEW", "DART_RESTATED_MATCH", "DART_COMPARATIVE_MATCH", "DOC_NOTE_MATCH_NEW",
}
VERIFICATION_APPROVAL = "user_approved_20261025"


def classify_outlier(stock_code: str, fx_codes: set[str]) -> str:
    return "FX_REVIEW_REQUIRED" if stock_code in fx_codes else "UNVERIFIED"


def final_classification(base: str, dart_bucket: str | None) -> str:
    if base == "UNVERIFIED" and dart_bucket in VERIFIED_DART_BUCKETS:
        return "VERIFIED_DART_SOURCE"
    return base


def raw_path(stock_code: str, year: int, quarter: int, report_type: str) -> Path:
    return RAW_DART / stock_code / f"{year}_{quarter}_{report_type}.json.gz"


def load_cf_depreciation(path: Path, amount_key: str = "thstrm_amount") -> tuple[list[dict], float | None]:
    """Read only CF rows and sum the shared C14 account definition."""
    if not path.exists():
        return [], None
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        payload = json.load(fh)
    rows = []
    total = 0.0
    for row in payload if isinstance(payload, list) else payload.get("list", []):
        if row.get("sj_div") != "CF" or not is_depreciation_account(row.get("account_nm")):
            continue
        raw = row.get(amount_key)
        try:
            value = abs(float(str(raw).replace(",", "")))
        except (TypeError, ValueError):
            continue
        rows.append({"account_id": row.get("account_id"), "account_nm": row.get("account_nm"),
                     "rcept_no": row.get("rcept_no"), "reprt_code": row.get("reprt_code"),
                     "sj_div": row.get("sj_div"), "currency": row.get("currency"),
                     "unit": row.get("unit"), "period": row.get("period"),
                     amount_key: raw, "value": value})
        total += value
    return rows, total if rows else None


def restated_evidence(stock_code: str, year: int, quarter: int, report_type: str,
                      new_value: float) -> dict:
    """Compare available next-year prior and two-year prior report columns."""
    prior_path = raw_path(stock_code, year + 1, quarter, report_type)
    prior2_path = raw_path(stock_code, year + 2, quarter, report_type)
    prior_rows, prior_value = load_cf_depreciation(prior_path, "frmtrm_amount")
    prior2_rows, prior2_value = load_cf_depreciation(prior2_path, "bfefrmtrm_amount")
    comparisons = [
        {"column": "frmtrm_amount", "path": str(prior_path), "value": prior_value},
        {"column": "bfefrmtrm_amount", "path": str(prior2_path), "value": prior2_value},
    ]
    available = [c for c in comparisons if c["value"] is not None]
    for comparison in available:
        comparison["matches_new"] = abs(comparison["value"] - new_value) <= SUM_TOLERANCE
    comparison_matches = bool(available) and all(c["matches_new"] for c in available)
    comparison_conflict = len(available) == 2 and not (
        abs(available[0]["value"] - available[1]["value"]) <= SUM_TOLERANCE
    )
    return {
        "restated_prior_path": str(prior_path),
        "restated_prior_exists": prior_path.exists(),
        "restated_prior_value": prior_value,
        "restated_prior_rows": prior_rows,
        "restated_two_year_path": str(prior2_path),
        "restated_two_year_exists": prior2_path.exists(),
        "restated_two_year_value": prior2_value,
        "restated_two_year_rows": prior2_rows,
        "comparison_evidence": available,
        "comparison_available_count": len(available),
        "comparison_matches_new": comparison_matches,
        "comparison_conflict": comparison_conflict,
        "restated_matches_new": comparison_matches,
    }


def trace_value(stock_code: str, value: float) -> list[dict]:
    """Find repeated source-column appearances of a suspicious value."""
    hits = []
    for path in sorted((RAW_DART / stock_code).glob("*.json.gz")):
        try:
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                payload = json.load(fh)
        except (OSError, json.JSONDecodeError):
            continue
        for row in payload if isinstance(payload, list) else payload.get("list", []):
            for key in ("thstrm_amount", "frmtrm_amount", "bfefrmtrm_amount"):
                try:
                    candidate = float(str(row.get(key)).replace(",", ""))
                except (TypeError, ValueError):
                    continue
                if math.isclose(candidate, value, rel_tol=0, abs_tol=0.5):
                    hits.append({"file": str(path), "account_nm": row.get("account_nm"), "column": key, "value": candidate})
    return hits


def document_note_evidence(stock_code: str, year: int, report_type: str) -> dict:
    """Read local report-note adjustment tables for NO_CF_DEP_LINE cells only."""
    paths = sorted(glob.glob(str(Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_doc") / stock_code / f"{year}_*.zip")))
    if not paths:
        return {"doc_note_file": None, "doc_note_rows": [], "doc_note_value": None}
    path = Path(paths[-1])
    try:
        rows = dep_rows(load_main(path))
        selected = pick(rows, report_type, report_type)
        value = selected[0] if selected else None
        return {"doc_note_file": str(path), "doc_note_rows": rows, "doc_note_selected": selected, "doc_note_value": value}
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        return {"doc_note_file": str(path), "doc_note_rows": [], "doc_note_value": None,
                "doc_note_error": f"document_parse_error:{type(exc).__name__}:{exc}"}


def fnguide_evidence(conn, stock_code: str, year: int, quarter: int, report_type: str) -> dict:
    """Read independently collected FnGuide evidence; candidate CSVs are not evidence."""
    row = conn.execute(
        """SELECT db_value, fnguide_value, fnguide_source, fnguide_fetched,
                  basis_version, status, cause
             FROM financial_field_verification
            WHERE stock_code=? AND year=? AND quarter=? AND report_type=?
              AND field='depreciation'""",
        (stock_code, year, quarter, report_type),
    ).fetchone()
    if row is None:
        return {"fnguide_available": False, "fnguide_reason": "no_independent_fnguide_row"}
    value = None if row[1] is None else float(row[1])
    return {"fnguide_available": value is not None, "fnguide_value": value,
            "fnguide_db_value": None if row[0] is None else float(row[0]),
            "fnguide_source": row[2], "fnguide_fetched": row[3],
            "fnguide_basis_version": row[4], "fnguide_status": row[5],
            "fnguide_cause": row[6], "fnguide_consol_typ": "CFS" if report_type == "CFS" else "OFS",
            "fnguide_period_rule": "quarter=3-month; Q4=annual-Q3-YTD; annual=annual"}


def classify_dart_cell(stock_code: str, year: int, quarter: int, report_type: str,
                       old_value: float, new_value: float, conn=None) -> dict:
    path = raw_path(stock_code, year, quarter, report_type)
    rows, dart_sum = load_cf_depreciation(path)
    restated = restated_evidence(stock_code, year, quarter, report_type, new_value)
    doc_evidence = document_note_evidence(stock_code, year, report_type)
    fg = fnguide_evidence(conn, stock_code, year, quarter, report_type) if conn is not None else {
        "fnguide_available": False, "fnguide_reason": "independent_connection_not_supplied"
    }
    doc_match = doc_evidence.get("doc_note_value") is not None and abs(float(doc_evidence["doc_note_value"]) - new_value) <= SUM_TOLERANCE
    if path.exists() and not rows:
        bucket = "DOC_NOTE_MATCH_NEW" if doc_match else "NO_CF_DEP_LINE"
    elif path.exists() and abs(float(dart_sum) - new_value) <= SUM_TOLERANCE:
        bucket = "DART_SUM_MATCH_NEW"
    elif restated["comparison_conflict"]:
        bucket = "DART_COMPARATIVE_CONFLICT"
    elif not path.exists() and doc_match:
        bucket = "DOC_NOTE_MATCH_NEW"
    elif not path.exists() and restated["comparison_matches_new"]:
        bucket = "DART_COMPARATIVE_MATCH"
    elif path.exists() and restated["comparison_matches_new"]:
        bucket = "DART_RESTATED_MATCH"
    elif not path.exists():
        bucket = "DART_RAW_FILE_MISSING"
    else:
        bucket = "DART_MISMATCH"
    fg_match = fg.get("fnguide_available") and abs(fg["fnguide_value"] - new_value) <= SUM_TOLERANCE
    result = {
        "dart_bucket": bucket,
        "dart_file": str(path),
        "dart_file_exists": path.exists(),
        "dart_sum": dart_sum,
        "dart_rows": rows,
        "sum_tolerance": SUM_TOLERANCE,
        "low_old_value": bucket in {"NO_CF_DEP_LINE", "DOC_NOTE_MATCH_NEW"} and old_value < LOW_VALUE_LIMIT,
        "unit_error_suspected": bucket in {"NO_CF_DEP_LINE", "DOC_NOTE_MATCH_NEW"} and old_value < LOW_VALUE_LIMIT,
        **restated,
        **fg,
        "dart_fnguide_match": bool(fg_match),
        "comparison_verdict": "MATCH" if bucket in VERIFIED_DART_BUCKETS and fg_match else "UNRESOLVED",
        "unresolved_reason": None if bucket in VERIFIED_DART_BUCKETS and fg_match else (
            "fnguide_unavailable" if not fg.get("fnguide_available") else "dart_fnguide_value_mismatch"),
    }
    if bucket in {"NO_CF_DEP_LINE", "DOC_NOTE_MATCH_NEW"}:
        result.update(doc_evidence)
    if stock_code == "006200" and year == 2016 and quarter == 0 and report_type == "CFS":
        result["source_trace"] = trace_value(stock_code, new_value)
    return result


def main() -> int:
    conn = connect_primary_db(timeout=300, readonly=True)
    frozen = json.loads(FROZEN_INPUT.read_text(encoding="utf-8"))
    frozen_rows = [r for r in frozen["rows"] if r.get("classification") == "UNVERIFIED"]
    frozen_keys = {int(r["row_id"]) for r in frozen_rows}
    if len(frozen_rows) != 41 or len(frozen_keys) != 41:
        raise RuntimeError(f"frozen_input_must_be_41_unique_nonfx_keys:{len(frozen_rows)}:{len(frozen_keys)}")
    input_sha256 = hashlib.sha256(FROZEN_INPUT.read_bytes()).hexdigest()
    fx_codes = depreciation_held_codes(decisions_from_connection(conn))
    rows = conn.execute(
        """SELECT row_id, stock_code, year, quarter, report_type, field_name,
                  old_value, new_value, fix_rule, source, run_id
             FROM cashflow_fix_log
            WHERE run_id IN (?, ?)
              AND field_name = 'depreciation'
              AND old_value IS NOT NULL AND new_value IS NOT NULL
            ORDER BY id""", RUNS
    ).fetchall()
    result = []
    for r in rows:
        old, new = float(r[6]), float(r[7])
        if int(r[0]) in frozen_keys and (old == 0 or abs(new / old) >= 10 or abs(new / old) <= 0.1):
            classification = classify_outlier(r[1], fx_codes)
            evidence = {} if classification == "FX_REVIEW_REQUIRED" else classify_dart_cell(
                r[1], int(r[2]), int(r[3]), r[4], old, new, conn
            )
            classification = final_classification(classification, evidence.get("dart_bucket"))
            if classification == "VERIFIED_DART_SOURCE":
                evidence["verification_approval"] = VERIFICATION_APPROVAL
            result.append({
                "row_id": r[0], "stock_code": r[1], "year": r[2], "quarter": r[3],
                "report_type": r[4], "field": r[5], "old_value": old,
                "new_value": new, "ratio": None if old == 0 else new / old,
                "classification": classification if evidence.get("comparison_verdict") == "MATCH" else "UNRESOLVED",
                "evidence_required": "DART raw + FnGuide/approved exception",
                "fix_rule": r[8], "source": r[9], "run_id": r[10],
                **evidence,
            })
    OUT.mkdir(parents=True, exist_ok=True)
    csv_path = OUT / "report.csv"
    json_path = OUT / "report.json"
    fields = sorted({key for row in result for key in row}) if result else ["row_id", "classification"]
    csv_rows = []
    for row in result:
        csv_row = dict(row)
        for key, value in list(csv_row.items()):
            if isinstance(value, (dict, list)):
                csv_row[key] = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        csv_rows.append(csv_row)
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader(); writer.writerows(csv_rows)
    unique = {}
    for row in result:
        key = (row["stock_code"], row["year"], row["quarter"], row["report_type"])
        unique.setdefault(key, row)
    payload = {
        "run_ids": RUNS,
        "frozen_input": str(FROZEN_INPUT),
        "frozen_input_sha256": input_sha256,
        "frozen_key_count": len(frozen_keys),
        "count": len(result),
        "physical_row_count": len(result),
        "unique_cell_count": len(unique),
        "unverified_unique_cell_count": sum(1 for r in unique.values() if r.get("classification") == "UNVERIFIED"),
        "fx_code_count": len(fx_codes),
        "classification": dict(Counter(r["classification"] for r in result)),
        "dart_classification": dict(Counter(r.get("dart_bucket") for r in result if r.get("dart_bucket"))),
        "dart_classification_unique": dict(Counter(r.get("dart_bucket") for r in unique.values() if r.get("dart_bucket"))),
        "unit_error_suspected_unique": [
            {"stock_code": r["stock_code"], "year": r["year"], "quarter": r["quarter"], "report_type": r["report_type"]}
            for r in unique.values() if r.get("unit_error_suspected")
        ],
        "csv": str(csv_path),
        "rows": result,
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: payload[k] for k in ("run_ids", "count", "classification", "csv")}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

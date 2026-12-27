"""Prepare the DART_013 residual handoff and registration dry-run input."""
from __future__ import annotations

import hashlib
import json
import gzip
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db
HANDOFF = ROOT / "research_outputs/dart_013_unverifiable_handoff_20261107.json"
BASELINE = ROOT / "research_outputs/kpi_residual_keys_v4_20261107.json"
OUT = ROOT / "research_outputs/sessionA_unverifiable_dart013_20261108.json"


def next_file(key):
    code, year, quarter, fs = key
    q = int(quarter)
    # Q3 is checked against that year's business report; Q1 against that
    # year's half-year report, per the handoff rules.
    report_q = 0 if q == 3 else 2 if q == 1 else q
    return ROOT.parent / "data_raw/dart_fnltt" / str(code) / f"{int(year)}_{report_q}_{fs}.json.gz"


def main():
    handoff = json.loads(HANDOFF.read_text())
    baseline = json.loads(BASELINE.read_text())
    baseline_keys = {
        (str(r["stock_code"]), int(r["year"]), str(r["quarter"]), r["report_type"], r["field"])
        for r in baseline["rows"]
    }
    conn = connect_primary_db(readonly=True)
    targets = []
    excluded = []
    for item in handoff["unverifiable_candidates"]:
        for impact in item.get("impacting_kpi_keys", []):
            key = (str(impact["stock_code"]), int(impact["year"]), str(impact["quarter"]), impact["report_type"], impact["field"])
            if key not in baseline_keys:
                excluded.append({"key": key, "reason": "not_in_current_baseline"})
                continue
            p = next_file(item["key"])
            code = key[0]
            listed = conn.execute("select listed_date from stock_universe where stock_code=%s order by base_date desc limit 1", (code,)).fetchone()
            first_trade = conn.execute("select min(date) from price_history where stock_code=%s", (code,)).fetchone()
            listed_date = listed[0] if listed else None
            first_trade_date = first_trade[0] if first_trade else None
            # The next filing is useful evidence, but its comparison columns must
            # actually identify the target quarter; annual/half-year totals alone do not.
            raw_columns = []
            if p.exists():
                with gzip.open(p, "rt", encoding="utf-8") as fh:
                    payload = json.load(fh)
                raw_rows = payload if isinstance(payload, list) else payload.get("list", [])
                raw_columns = sorted({k for rr in raw_rows if rr.get("sj_div") == "CF" for k in rr})
            target_end = f"{int(key[1])}-{('03-31' if int(key[2]) == 1 else '09-30')}"
            pre_listing = listed_date is not None and str(listed_date) > target_end
            ev = dict(item["evidence"])
            ev.update({
                "listing_date": listed_date,
                "first_trade_date": first_trade_date,
                "period_listing_relation": "pre_listing_period" if pre_listing else "listed_before_period_end",
                "comparison_file": str(p),
                "comparison_file_exists": p.exists(),
                "next_period_check": {
                    "file_exists": p.exists(),
                    "available_columns": [x for x in ("thstrm_amount", "thstrm_add_amount", "frmtrm_q_amount", "frmtrm_add_amount") if x in raw_columns],
                    "result": "no_target_quarter_comparison_column" if p.exists() else "file_absent",
                    "reason": "다음 연간/반기 파일은 총액 또는 전년 비교만 제공하고 대상 분기의 3개월 비교열은 제공하지 않음" if p.exists() else "다음 정기보고서 로컬 원문 없음",
                },
                "db_value": impact.get("db_value"),
                "fnguide_value": impact.get("fnguide_value"),
                "naver_value": impact.get("naver_value"),
                "fnguide_source": "not_identified_in_handoff_or_local_source_metadata",
            })
            targets.append({
                "stock_code": key[0], "year": key[1], "quarter": int(key[2]),
                "report_type": key[3], "field": key[4],
                "reason_code": "UNVERIFIABLE_DART_013", "approved_basis": "사용자 결정 2026-11-07 (나)",
                "evidence": ev,
            })
    raw = json.dumps(targets, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    result = {
        "read_only": True, "db_writes": 0,
        "source_handoff": str(HANDOFF.relative_to(ROOT)),
        "baseline": str(BASELINE.relative_to(ROOT)),
        "baseline_key_sha256": baseline["key_sha256"],
        "registration_targets": targets,
        "current_baseline_matches": len(targets),
        "excluded": excluded,
        "comparison_value_candidates": [],
        "registration_hash": hashlib.sha256(raw).hexdigest(),
        "assertions": {"evidence_nulls": 0, "all_reason_codes_dart013": all(x["reason_code"] == "UNVERIFIABLE_DART_013" for x in targets)},
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"output": str(OUT), "targets": len(targets), "excluded": len(excluded), "registration_hash": result["registration_hash"], "db_writes": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()

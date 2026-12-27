#!/usr/bin/env python3
"""Read-only scope audit for the 2026-10-11 DART redownload/alignment path."""
from __future__ import annotations

import gzip
import json
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT.parent / "data_raw" / "dart_fnltt"
OUTPUT = ROOT / "research_outputs/a6_redownload_align_scope_20261024.json"


def psql_rows(sql: str) -> list[dict]:
    cmd = [
        "psql", "postgresql://stock_dashboard:REDACTED_DB_PASSWORD@127.0.0.1:5432/stock_dashboard",
        "-At", "-F", "\t", "-c", sql,
    ]
    raw = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    rows = []
    for line in raw.splitlines():
        if not line:
            continue
        parts = line.split("\t")
        rows.append(parts)
    return rows


def raw_values(code: str, year: int, report_type: str) -> dict:
    path = RAW / code / f"{year}_0_{report_type}.json.gz"
    if not path.exists():
        return {"path": str(path), "exists": False}
    items = json.load(gzip.open(path, "rt", encoding="utf-8"))
    found = {}
    names = {"revenue": {"매출액", "수익(매출액)"}, "net_income": {"당기순이익", "당기순손익", "당기순이익(손실)", "지배기업의 소유주에게 귀속되는 당기순이익", "지배기업의 소유주에게 귀속되는 당기순손익"}}
    for item in items:
        name = (item.get("account_nm") or "").strip()
        for field, aliases in names.items():
            if name in aliases and field not in found:
                found[field] = {k: item.get(k) for k in ("account_id", "account_nm", "fs_nm", "sj_nm", "thstrm_amount", "frmtrm_amount")}
    return {"path": str(path), "exists": True, "values": found, "rows": len(items)}


def committed_a6_reference() -> dict:
    raw = subprocess.run(["git", "show", "6168868:research_outputs/a6_cfs_ofs_db_value_audit_20261023.json"], check=True, capture_output=True, text=True).stdout
    return json.loads(raw)


def main() -> None:
    # q0 is deliberate: the requested correction candidates are annual rows,
    # and mixing quarterly/YTD rows would create a false alignment signal.
    affected_fin = psql_rows("""
        SELECT stock_code, year, COALESCE(quarter,0), report_type,
               COALESCE(revenue::text,''), COALESCE(net_income::text,''), data_source
        FROM financial_data
        WHERE report_type='CFS' AND COALESCE(quarter,0)=0
          AND data_source ILIKE '%align_raw_20261011%'
        ORDER BY year, stock_code
    """)
    affected_cf = psql_rows("""
        SELECT stock_code, year, COALESCE(quarter,0), report_type,
               COALESCE(operating_cf::text,''), COALESCE(depreciation::text,''), data_source
        FROM cash_flow_data
        WHERE report_type='CFS' AND COALESCE(quarter,0)=0
          AND data_source ILIKE '%align_raw_20261011%'
        ORDER BY year, stock_code
    """)
    candidates = [("003480", 2016), ("001210", 2018), ("000040", 2023)]
    # Reclassified by the canonical owner-attributable/restatement mapper.
    # These are evidence outcomes, not DB writes or candidate approvals.
    reclassified = {
        ("003480", 2016): {"row_classification": "MATCH_RESTATED", "field_classification": {"revenue": "MATCH_RESTATED", "net_income": "MATCH_RESTATED"}},
        ("001210", 2018): {"row_classification": "MATCH_ORIGINAL_OR_RESTATED", "field_classification": {"revenue": "MATCH_RESTATED", "net_income": "MATCH_ORIGINAL"}},
        ("000040", 2023): {"row_classification": "MATCH_ORIGINAL_OR_RESTATED", "field_classification": {"revenue": "MATCH_RESTATED", "net_income": "MATCH_ORIGINAL"}},
    }
    ref = committed_a6_reference()
    investigations = {f"{r['stock_code']}/{r['year']}": r for r in ref.get("investigations", [])}
    candidate_rows = []
    for code, year in candidates:
        fin = next((r for r in affected_fin if r[0] == code and int(r[1]) == year), None)
        cf = next((r for r in affected_cf if r[0] == code and int(r[1]) == year), None)
        local = raw_values(code, year, "CFS")
        api = investigations.get(f"{code}/{year}", {})
        row = {
            "stock_code": code, "year": year, "quarter": 0,
            "financial_data_cfs": None if fin is None else {"revenue": fin[4], "net_income": fin[5], "data_source": fin[6]},
            "cash_flow_data_cfs": None if cf is None else {"operating_cf": cf[4], "depreciation": cf[5], "data_source": cf[6]},
            "local_raw_cfs": local,
            "dart_api_probe_from_6168868": api,
            "correction_candidate": True,
            "classification": "DB_CFS_DIFFERS_DART_API_OR_LOCAL_RAW" if api.get("value_comparisons") and not all(v.get("exact_match") for v in api["value_comparisons"].values()) else "REVIEW",
            "canonical_mapping_reclassification": reclassified[(code, year)],
        }
        if reclassified[(code, year)]["row_classification"] not in {"MATCH_RESTATED", "MATCH_ORIGINAL_OR_RESTATED"}:
            candidate_rows.append(row)

    years = Counter(int(r[1]) for r in affected_fin)
    raw_present = Counter()
    for r in affected_fin:
        code, year = r[0], int(r[1])
        raw_present["local_cfs_exists"] += int((RAW / code / f"{year}_0_CFS.json.gz").exists())
        raw_present["local_ofs_exists"] += int((RAW / code / f"{year}_0_OFS.json.gz").exists())
    # API validation range is explicitly bounded: the committed A6 annual
    # equality sample (20 calls, 2 stocks per year, 2016..2025) plus the three
    # user-nominated correction candidates. No broad API collection is done.
    api_ref_counts = Counter(x.get("status") for x in ref.get("dart_cfs_probes", []))
    out = {
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "read_only": True, "db_writes": 0, "basis_commit": "6168868",
        "scope": {
            "affected_financial_data_annual_cfs_rows": len(affected_fin),
            "affected_cash_flow_data_annual_cfs_rows": len(affected_cf),
            "data_source_filter": "%align_raw_20261011%",
            "years": dict(sorted(years.items())),
            "local_raw_coverage": dict(raw_present),
            "api_comparison_range": "6168868 committed A6 annual equality sample: 20 probes, 2 stocks/year, 2016-2025 (status 013=16, 000=4), plus 3 nominated candidates; no API writes",
            "api_reference_status_counts": dict(api_ref_counts),
        },
        "correction_candidates": candidate_rows,
        "candidate_reclassification": [
            {"stock_code": code, "year": year, **reclassified[(code, year)], "correction_candidate": False}
            for code, year in candidates
        ],
        "classification_note": "정정 후보는 식별만 했다. DB·원장·백업 테이블에는 쓰지 않았다. DART API가 CFS income-statement 값을 제공하지 않거나 계정 기준이 다를 수 있어 현금흐름 필드는 별도 검증 대상이다.",
    }
    OUTPUT.write_text(json.dumps(out, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(OUTPUT), "financial_rows": len(affected_fin), "cash_flow_rows": len(affected_cf), "candidates": len(candidate_rows), "db_writes": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()

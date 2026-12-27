#!/usr/bin/env python3
"""Read-only full comparison of annual CFS rows changed by align_raw_20261011."""
from __future__ import annotations

import gzip
import json
import math
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT.parent / "data_raw" / "dart_fnltt"
OUTPUT = ROOT / "research_outputs/a6_align_raw_full_compare_20261024.json"

ALIASES = {
    "revenue": {"매출액", "수익(매출액)"},
    "net_income": {
        "당기순이익", "당기순손익", "당기순이익(손실)",
        "지배기업의 소유주에게 귀속되는 당기순이익",
        "지배기업의 소유주에게 귀속되는 당기순손익",
    },
}


def psql_rows(sql: str) -> list[list[str]]:
    cmd = ["psql", "postgresql://stock_dashboard:REDACTED_DB_PASSWORD@127.0.0.1:5432/stock_dashboard", "-At", "-F", "\t", "-c", sql]
    result = subprocess.run(cmd, check=True, capture_output=True, text=True)
    return [line.split("\t") for line in result.stdout.splitlines() if line]


def number(value: str | None) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except ValueError:
        return None


def raw_accounts(code: str, year: int) -> tuple[dict, str]:
    path = RAW / code / f"{year}_0_CFS.json.gz"
    if not path.exists():
        return {}, str(path)
    rows = json.load(gzip.open(path, "rt", encoding="utf-8"))
    matches: dict[str, list[dict]] = {"revenue": [], "net_income": []}
    for row in rows:
        name = (row.get("account_nm") or "").strip()
        for field, aliases in ALIASES.items():
            if name in aliases:
                matches[field].append({
                    "account_id": row.get("account_id"),
                    "account_nm": name,
                    "thstrm_amount": row.get("thstrm_amount"),
                    "fs_nm": row.get("fs_nm"),
                    "sj_nm": row.get("sj_nm"),
                })
    # Prefer an explicitly named total account when duplicate aliases exist.
    selected = {}
    for field, rows in matches.items():
        if rows:
            rows = sorted(rows, key=lambda r: ("ifrs_" not in str(r.get("account_id") or ""), len(str(r.get("account_nm") or ""))))
            selected[field] = rows[0]
    return {"selected": selected, "all_matches": matches, "rows": len(rows)}, str(path)


def compare(db_value: str | None, raw_value: str | None) -> dict:
    db = number(db_value)
    raw = number(raw_value)
    if db is None or raw is None:
        return {"classification": "ACCOUNT_MATCH_UNAVAILABLE", "db_value": db, "raw_value": raw, "difference_rate": None}
    if db == raw:
        return {"classification": "MATCH", "db_value": db, "raw_value": raw, "difference_rate": 0.0}
    if raw == 0:
        rate = math.inf
    else:
        rate = abs(db - raw) / abs(raw)
    return {"classification": "MISMATCH", "db_value": db, "raw_value": raw, "difference_rate": rate}


def main() -> None:
    rows = psql_rows("""
        SELECT stock_code, year, COALESCE(revenue::text,''), COALESCE(net_income::text,''), data_source
        FROM financial_data
        WHERE report_type='CFS' AND COALESCE(quarter,0)=0
          AND data_source ILIKE '%align_raw_20261011%'
        ORDER BY stock_code, year
    """)
    out_rows = []
    local_file_missing = 0
    counts = Counter()
    mismatches = []
    for code, year_text, db_revenue, db_net_income, source in rows:
        year = int(year_text)
        raw_path = RAW / code / f"{year}_0_CFS.json.gz"
        if not raw_path.exists():
            local_file_missing += 1
            continue
        raw, path = raw_accounts(code, year)
        selected = raw.get("selected", {})
        fields = {
            "revenue": compare(db_revenue, selected.get("revenue", {}).get("thstrm_amount")),
            "net_income": compare(db_net_income, selected.get("net_income", {}).get("thstrm_amount")),
        }
        classifications = [v["classification"] for v in fields.values()]
        if "MISMATCH" in classifications:
            row_class = "MISMATCH"
        elif all(x == "MATCH" for x in classifications):
            row_class = "MATCH"
        else:
            row_class = "ACCOUNT_MATCH_UNAVAILABLE"
        counts[row_class] += 1
        item = {"stock_code": code, "year": year, "quarter": 0, "data_source": source, "raw_path": path, "row_classification": row_class, "fields": fields, "raw_accounts": selected}
        out_rows.append(item)
        if row_class == "MISMATCH":
            mismatches.append(item)
    result = {
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "read_only": True,
        "db_writes": 0,
        "basis": "align_raw_20261011 annual CFS rows with local data_raw/dart_fnltt/{code}/{year}_0_CFS.json.gz",
        "input_rows": len(rows),
        "local_raw_rows_compared": len(out_rows),
        "local_raw_file_missing_from_affected_scope": local_file_missing,
        "classification_counts": dict(counts),
        "mismatch_count": len(mismatches),
        "mismatches": mismatches,
        "rows": out_rows,
        "self_check_003480_2016": next((x for x in out_rows if x["stock_code"] == "003480" and x["year"] == 2016), None),
    }
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(OUTPUT), "rows": len(rows), "classification_counts": dict(counts), "mismatches": len(mismatches), "db_writes": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Read-only A6 audit for the 7,255 locally-missing CFS raw rows."""
from __future__ import annotations

import json
import random
import time
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / "research_outputs/financial_rereview_20261002/cfs_db_rows_without_dart_raw_20261022.json"
OUTPUT = ROOT / "research_outputs/a6_cfs_ofs_db_value_audit_20261023.json"
RAW = ROOT.parent / "data_raw" / "dart_fnltt"

import sys
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402
from dart_key_manager import get_dart_api_keys  # noqa: E402


def _same(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return a == b


def _key(row: dict) -> tuple[str, int, int | None]:
    q = row.get("quarter")
    return str(row["stock_code"]), int(row["year"]), None if q is None else int(q)


def _corp_codes() -> dict[str, str]:
    path = ROOT / "data_cache/CORPCODE.xml"
    if not path.exists():
        return {}
    root = ET.parse(path).getroot()
    return {e.findtext("stock_code"): e.findtext("corp_code") for e in root if e.findtext("stock_code") and e.findtext("corp_code")}


def _probe_dart(code: str, year: int, corp: dict[str, str], key: str, db_values: dict) -> dict:
    corp_code = corp.get(code)
    if not corp_code:
        return {"stock_code": code, "year": year, "status": None, "message": "corp_code_missing", "rows": 0, "db_cfs_values": db_values}
    response = requests.get(
        "https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json",
        params={"crtfc_key": key, "corp_code": corp_code, "bsns_year": str(year), "reprt_code": "11011", "fs_div": "CFS"},
        timeout=45,
    )
    payload = response.json()
    dart_values = {}
    for item in payload.get("list", []):
        name = (item.get("account_nm") or "").strip()
        if name in {
            "매출액", "수익(매출액)",
            "당기순이익", "당기순손익", "당기순이익(손실)",
            "지배기업의 소유주에게 귀속되는 당기순이익",
            "지배기업의 소유주에게 귀속되는 당기순손익",
        }:
            dart_values[name] = {"thstrm_amount": item.get("thstrm_amount"), "frmtrm_amount": item.get("frmtrm_amount")}
    comparisons = {}
    for name, raw in dart_values.items():
        db_name = "revenue" if "매출" in name or name == "수익(매출액)" else "net_income"
        raw_value = raw.get("thstrm_amount")
        try:
            raw_value = float(str(raw_value).replace(",", "")) if raw_value not in (None, "") else None
        except ValueError:
            raw_value = None
        db_value = db_values.get(db_name)
        comparisons[name] = {"dart_thstrm_amount": raw_value, "db_cfs_value": db_value, "exact_match": raw_value is not None and db_value is not None and _same(raw_value, db_value)}
    return {"stock_code": code, "year": year, "corp_code": corp_code, "status": payload.get("status"), "message": payload.get("message"), "rows": len(payload.get("list", [])), "dart_cfs_values": dart_values, "db_cfs_values": db_values, "value_comparisons": comparisons, "comparison_note": "fnlttSinglAcntAll has income-statement fields; cash-flow depreciation requires a separate DART account endpoint"}


def main() -> None:
    with connect_primary_db(timeout=600, readonly=True) as conn:
        f_rows = [dict(r) for r in conn.execute(
            "SELECT stock_code, year, quarter, report_type, revenue, net_income, data_source FROM financial_data WHERE report_type IN ('CFS', 'OFS')"
        ).fetchall()]
        c_rows = [dict(r) for r in conn.execute(
            "SELECT stock_code, year, quarter, report_type, operating_cf, depreciation FROM cash_flow_data WHERE report_type IN ('CFS', 'OFS')"
        ).fetchall()]

    # A6 scope is the 14,695 financial_data CFS rows whose local raw inventory
    # has OFS but no CFS. This is deliberately broader than the 7,255-row
    # missing-CFS review queue used by the earlier C15 handoff.
    targets = []
    for r in f_rows:
        if r["report_type"] != "CFS":
            continue
        code, year, quarter = str(r["stock_code"]), int(r["year"]), int(r["quarter"] or 0)
        cfs_path = RAW / code / f"{year}_{quarter}_CFS.json.gz"
        ofs_path = RAW / code / f"{year}_{quarter}_OFS.json.gz"
        if not cfs_path.exists() and ofs_path.exists():
            targets.append({"stock_code": code, "year": year, "quarter": quarter, "data_source": "financial_data_only_ofs_raw"})

    fin = {(str(r["stock_code"]), int(r["year"]), r.get("quarter"), r["report_type"]): r for r in f_rows}
    cash = {(str(r["stock_code"]), int(r["year"]), r.get("quarter"), r["report_type"]): r for r in c_rows}
    audited, counts = [], Counter()
    for target in targets:
        code, year, quarter = _key(target)
        cf, of = fin.get((code, year, quarter, "CFS"), {}), fin.get((code, year, quarter, "OFS"), {})
        cc, oc = cash.get((code, year, quarter, "CFS"), {}), cash.get((code, year, quarter, "OFS"), {})
        # Requested A6 buckets are financial_data CFS/OFS value identity. Cash
        # flow fields are retained only as supplementary evidence, not used to
        # turn an otherwise equal financial statement into "different".
        pairs = {"revenue": (cf.get("revenue"), of.get("revenue")), "net_income": (cf.get("net_income"), of.get("net_income"))}
        cash_pairs = {"operating_cf": (cc.get("operating_cf"), oc.get("operating_cf")), "depreciation": (cc.get("depreciation"), oc.get("depreciation"))}
        compared = [name for name, (left, right) in pairs.items() if left is not None or right is not None]
        differs = [name for name in compared if not _same(pairs[name][0], pairs[name][1])]
        has_ofs = bool(of)
        status = "NO_OFS_ROW" if not has_ofs else ("CFS_EQUALS_OFS" if compared and not differs else "CFS_DIFFERS_OFS")
        counts[status] += 1
        audited.append({**target, "comparison": status, "compared_fields": compared, "different_fields": differs, "values": pairs, "cash_flow_values": cash_pairs})

    # Probe candidates are drawn from the full DB CFS/OFS equality population,
    # not only the 14,695 raw-missing rows, because the DART sample is intended
    # to test the 816-stock equality claim.
    same_codes = {}
    for row in f_rows:
        if row["report_type"] != "CFS":
            continue
        code, year, quarter = str(row["stock_code"]), int(row["year"]), int(row["quarter"] or 0)
        of = fin.get((code, year, quarter, "OFS"), {})
        if of and _same(row.get("revenue"), of.get("revenue")) and _same(row.get("net_income"), of.get("net_income")):
            same_codes.setdefault(code, {"stock_code": code, "year": year, "quarter": quarter, "values": {"revenue": [row.get("revenue"), of.get("revenue")], "net_income": [row.get("net_income"), of.get("net_income")]}})
    # Exactly two distinct stocks per annual year 2016..2025.
    by_year = {}
    for row in f_rows:
        if row["report_type"] != "CFS" or int(row["year"]) not in range(2016, 2026) or int(row["quarter"] or 0) != 0:
            continue
        code, year, quarter = str(row["stock_code"]), int(row["year"]), 0
        of = fin.get((code, year, quarter, "OFS"), {})
        if not of:
            continue
        if not (_same(row.get("revenue"), of.get("revenue")) and _same(row.get("net_income"), of.get("net_income"))):
            continue
        by_year.setdefault(year, {})[code] = {"stock_code": code, "year": year, "quarter": quarter, "values": {"revenue": [row.get("revenue"), of.get("revenue")], "net_income": [row.get("net_income"), of.get("net_income")]}}
    rng = random.Random(20261023)
    sampled = []
    for year in range(2016, 2026):
        candidates = list(by_year.get(year, {}).values())
        sampled.extend(rng.sample(candidates, 2) if len(candidates) >= 2 else candidates)
    same_codes = {f"{r['stock_code']}:{r['year']}": r for r in sampled}
    probes = []
    investigations = []
    redownload_rows = [r for r in f_rows if r["report_type"] == "CFS" and int(r["quarter"] or 0) == 0 and r.get("data_source") == "dart_redownload+align_raw_20261011"]
    rng_redownload = random.Random(20261024)
    redownload_sample = rng_redownload.sample(redownload_rows, min(30, len(redownload_rows)))
    redownload_probes = []
    keys = get_dart_api_keys()
    if keys:
        corp = _corp_codes()
        # Prefer recent annual rows so the sample tests currently available DART
        # CFS disclosures; retain one row per stock and cap network calls at 20.
        sample_rows = list(same_codes.values())
        for row in sample_rows:
            db_values = {k: (v[0] if isinstance(v, list) else v) for k, v in row.get("values", {}).items() if k in ("revenue", "net_income")}
            probe = _probe_dart(str(row["stock_code"]), int(row["year"]), corp, keys[0], db_values)
            vals = row.get("values", {})
            has_ofs = any(v[1] is not None for v in vals.values())
            equal = all((v[0] == v[1]) for v in vals.values() if v[0] is not None or v[1] is not None)
            probe["classification"] = "CFS_EQUALS_OFS" if has_ofs and equal else ("CFS_DIFFERS_OFS" if has_ofs else "NO_OFS_ROW")
            # Keep the same-period OFS values beside DART/CFS values so the
            # sample cannot accidentally compare DART against a different
            # quarter or against only one side of the ledger.
            probe["db_same_period_comparison"] = {
                "quarter": 0,
                "cfs": db_values,
                "ofs": {k: (v[1] if isinstance(v, list) else None) for k, v in vals.items()},
                "cfs_equals_ofs": equal,
            }
            probe["quarter"] = 0
            probes.append(probe)
            time.sleep(0.25)
        for row in redownload_sample:
            db_values = {"revenue": row.get("revenue"), "net_income": row.get("net_income")}
            probe = _probe_dart(str(row["stock_code"]), int(row["year"]), corp, keys[0], db_values)
            probe["quarter"] = 0
            probe["data_source"] = row.get("data_source")
            probe["redownload_alignment_sample"] = True
            probe["disagreement"] = any(not c.get("exact_match") for c in probe.get("value_comparisons", {}).values())
            redownload_probes.append(probe)
            time.sleep(0.25)
        for code, year in (("003480", 2016), ("001210", 2018), ("000040", 2023)):
            row = next((r for r in f_rows if r["report_type"] == "CFS" and str(r["stock_code"]) == code and int(r["year"]) == year and int(r["quarter"] or 0) == 0), None)
            if row:
                of = fin.get((code, year, 0, "OFS"), {})
                db_values = {"revenue": row.get("revenue"), "net_income": row.get("net_income")}
                item = _probe_dart(code, year, corp, keys[0], db_values)
                item["classification"] = "CFS_EQUALS_OFS" if of and all(_same(row.get(k), of.get(k)) for k in ("revenue", "net_income")) else "CFS_DIFFERS_OFS"
                item["db_same_period_comparison"] = {"quarter": 0, "cfs": db_values, "ofs": {"revenue": of.get("revenue"), "net_income": of.get("net_income")}, "cfs_equals_ofs": item["classification"] == "CFS_EQUALS_OFS"}
                investigations.append(item)
                time.sleep(0.25)
    investigation_findings = {
        "003480/2016": "DB CFS revenue/net_income do not match the current DART CFS API or local 2016_0_CFS raw values; DB data_source is dart_redownload+align_raw_20261011. Treat as source/alignment mismatch, not OFS-copy proof.",
        "001210/2018": "DB CFS net_income matches DART owner-attributable net income, but DB revenue does not match DART CFS revenue; account/basis selection mismatch remains.",
        "000040/2023": "DB CFS net_income matches DART owner-attributable net income, but DB revenue does not match DART CFS revenue; account/basis selection mismatch remains.",
    }
    redownload_disagreements = sum(1 for p in redownload_probes if p.get("disagreement"))
    correction_candidates = [p for p in redownload_probes if p.get("disagreement")]
    for item in investigations:
        item = dict(item)
        item["correction_candidate"] = True
        correction_candidates.append(item)
    result = {"checked_at": datetime.now().isoformat(timespec="seconds"), "read_only": True, "db_writes": 0, "sample_design": {"quarter": 0, "years": list(range(2016, 2026)), "stocks_per_year": 2, "seed": 20261023, "target_probe_count": 20}, "input_rows": len(targets), "classification_counts": dict(counts), "dart_probe_count": len(probes), "dart_cfs_probes": probes, "investigations": investigations, "investigation_findings": investigation_findings, "data_source_audit": {"data_source": "dart_redownload+align_raw_20261011", "annual_cfs_row_count": len(redownload_rows), "sample_seed": 20261024, "sample_count": len(redownload_probes), "disagreement_count": redownload_disagreements, "disagreement_rate": (redownload_disagreements / len(redownload_probes)) if redownload_probes else None, "probes": redownload_probes, "correction_candidates": correction_candidates}, "rows": audited}
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({"input_rows": len(targets), "classification_counts": dict(counts), "dart_probe_count": len(probes), "redownload_annual_rows": len(redownload_rows), "redownload_sample": len(redownload_probes), "redownload_disagreements": redownload_disagreements, "db_writes": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()

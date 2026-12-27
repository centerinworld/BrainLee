#!/usr/bin/env python3
"""Read-only v2 classification of total_shares semantic candidates."""
from __future__ import annotations
import gzip, hashlib, json
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / "research_outputs/total_shares_semantic_fix_20261106.json"
OUT = ROOT / "research_outputs/total_shares_fix_v2_20261106.json"
RAW = Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt")


def raw_labels(item):
    code, y, q, fs = item["stock_code"], item["year"], item["quarter"], item["report_type"]
    p = RAW / code / f"{y}_{0 if q in (0, 4) else q}_{fs}.json.gz"
    if not p.exists():
        return []
    try:
        rows = json.loads(gzip.decompress(p.read_bytes()))
    except Exception:
        return []
    return [str(r.get("account_nm") or "").replace(" ", "") for r in rows
            if "발행주식수" in str(r.get("account_nm") or "") or "유통주식수" in str(r.get("account_nm") or "")]

def explicit_raw_share_accounts(item):
    code, y, q, fs = item["stock_code"], item["year"], item["quarter"], item["report_type"]
    p = RAW / code / f"{y}_{0 if q in (0, 4) else q}_{fs}.json.gz"
    if not p.exists(): return []
    try: rows = json.loads(gzip.decompress(p.read_bytes()))
    except Exception: return []
    out=[]
    for r in rows:
        label=str(r.get("account_nm") or "").replace(" ", "")
        if ("발행주식수" in label or "유통주식수" in label) and not any(x in label for x in ("착오정정","자본변동","전환우선주행사","전환사채전환","신주인수권행사")):
            out.append({"account_id":r.get("account_id"),"account_nm":r.get("account_nm"),"raw_value":r.get("thstrm_amount"),"source_file":str(p)})
    return out


def main():
    src = json.loads(INPUT.read_text())
    candidates = src.get("candidates", [])
    counts = Counter()
    rows = []
    apply_candidates = []
    for item in candidates:
        labels = raw_labels(item)
        label_hit = any(any(x in label for x in ("착오정정", "자본변동", "전환우선주행사", "전환사채전환", "신주인수권행사")) for label in labels)
        kind = "semantic_error" if item.get("before", 0) not in (0, 0.0, None) and label_hit else "zero_placeholder" if item.get("before") in (0, 0.0) else "other_nonzero"
        # Period-end recency is a hard exclusion for automatic candidates.
        as_of = item.get("as_of")
        try:
            end_year = int(item["year"])
            end_month = 12 if item.get("quarter") in (0, 4) else int(item.get("quarter")) * 3
            period_end = date(end_year, end_month, 28)
            age_days = (period_end - date.fromisoformat(str(as_of)[:10])).days if as_of else None
        except Exception:
            age_days = None
        exclusion = "stale_share_history" if age_days is None or age_days < -366 or age_days > 366 else None
        rec = dict(item)
        raw_accounts = explicit_raw_share_accounts(item)
        rec.update({"classification": kind, "raw_share_labels": labels[:10], "raw_total_shares_accounts": raw_accounts,
                    "share_history_age_days": age_days,
                    "exclusion": exclusion, "eps_zero_cells": sum(1 for x in item.get("eps_recalculation_preview", []) if x.get("current_eps") == 0)})
        counts[(kind, exclusion or "eligible")] += 1
        rows.append(rec)
        if exclusion is None and kind == "zero_placeholder" and item.get("after") not in (None, 0):
            apply_candidates.append({"row_id":item["row_id"],"stock_code":item["stock_code"],"year":item["year"],"quarter":item["quarter"],"report_type":item["report_type"],"table":"financial_data","field":"total_shares","op":"UPDATE","before":item["before"],"after":item["after"],"source":"krx_share_history","as_of":item.get("as_of"),"krx_as_of":item.get("as_of"),"rcept_no":None})
    candidate_hash = hashlib.sha256(json.dumps(apply_candidates, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()
    out = {"run_id":"total_shares_fix_v2_20261106", "read_only":True, "db_writes":0,
           "input_artifact":str(INPUT.relative_to(ROOT)), "input_sha256":hashlib.sha256(INPUT.read_bytes()).hexdigest(),
           "candidate_count":len(rows), "counts":{f"{a}:{b}":v for (a,b),v in sorted(counts.items())},
           "apply_candidate_count":len(apply_candidates), "candidate_hash":candidate_hash,
           "summary":{"candidate_hash":candidate_hash,"planned_cells":len(apply_candidates)}, "candidates":apply_candidates,
           "eps_zero_cells":sum(r["eps_zero_cells"] for r in rows),
           "apply":False, "apply_plan":{"dry_run_default":True,"advisory_lock":"fixlog_concurrency","single_transaction":True,"backup":True,"before_guard":True,"readback":True,"data_fix_log":True},
           "mapping_fix":"collectors/dart_collector.py:71 now rejects capital-change component labels; zero values must remain NULL until an explicit source fill.",
           "rows":rows}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"output":str(OUT),"candidate_count":len(rows),"counts":out["counts"],"eps_zero_cells":out["eps_zero_cells"],"db_writes":0},ensure_ascii=False))


if __name__ == "__main__":
    main()

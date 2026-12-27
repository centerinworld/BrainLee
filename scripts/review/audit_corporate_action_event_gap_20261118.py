#!/usr/bin/env python3
"""Read-only audit of DART corporate-action disclosure to ledger linkage."""
from __future__ import annotations

import argparse, json, sqlite3, sys
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

FAMILIES = ("correction_or_withdrawal", "cb", "bw", "eb", "rights", "bonus", "merger", "split_merger", "share_exchange", "irrelevant")

def classify_report_title(title: str) -> str:
    if not isinstance(title, str) or not title.strip():
        return "irrelevant"
    t = title.replace(" ", "")
    if any(x in t for x in ("정정", "철회", "취소")):
        return "correction_or_withdrawal"
    if "분할합병" in t:
        return "split_merger"
    if "주식교환" in t or "주식의포괄적교환" in t:
        return "share_exchange"
    if "합병" in t:
        return "merger"
    upper = title.upper()
    if "전환사채" in t or "CB" in upper:
        return "cb"
    if "신주인수권부사채" in t or "BW" in upper:
        return "bw"
    if "교환사채" in t or "EB" in upper:
        return "eb"
    if "유상증자" in t:
        return "rights"
    if "무상증자" in t:
        return "bonus"
    if not title or any(x in t for x in ("사업보고서", "분기보고서", "반기보고서", "감사보고서")):
        return "irrelevant"
    return "irrelevant"

def _table_names(conn):
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}

def _rows(conn, table, cols):
    names = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
    selected = [c for c in cols if c in names]
    if not selected:
        return []
    return [dict(zip(selected, r)) for r in conn.execute(f"SELECT {', '.join(selected)} FROM {table}")]

def _disclosure_day(value):
    """Parse the legacy DART receipt date without depending on DB ordering."""
    text = str(value or "").strip()
    for fmt in ("%Y%m%d", "%Y-%m-%d", "%Y%m%d%H%M%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None

def audit(conn, days: int, sample_limit: int = 10):
    tables = _table_names(conn)
    required = {"dart_disclosures", "dilution_events", "dart_equity_issue_events", "corporate_action_events"}
    if not required.issubset(tables):
        return {"status": "fail_closed", "error": "missing_required_table", "missing_tables": sorted(required - tables), "db_writes": 0, "write_proposals": 0}
    disclosures = _rows(conn, "dart_disclosures", ("rcept_no", "stock_code", "rcept_dt", "report_nm"))
    if days:
        if days < 1:
            raise ValueError("days must be positive")
        cutoff = date.today() - timedelta(days=days - 1)
        disclosures = [r for r in disclosures if (day := _disclosure_day(r.get("rcept_dt"))) is not None and day >= cutoff]
    linked = set()
    for table, refcol in (("dilution_events", "rcept_no"), ("dart_equity_issue_events", "rcept_no"), ("corporate_action_events", "evidence_rcept_no")):
        cols = ("rcept_no", "evidence_rcept_no", "stock_code")
        for r in _rows(conn, table, cols):
            value = r.get(refcol)
            if value and r.get("stock_code"):
                linked.add((value, r.get("stock_code")))
    counts, samples = Counter(), {f: [] for f in FAMILIES}
    for d in sorted(disclosures, key=lambda x: (x.get("rcept_no") or "", x.get("stock_code") or "")):
        fam = classify_report_title(d.get("report_nm", ""))
        if fam == "correction_or_withdrawal":
            cls = fam
        elif fam == "irrelevant":
            cls = "unsupported_family" if d.get("report_nm") else "unverifiable"
        else:
            key = (d.get("rcept_no"), d.get("stock_code"))
            cls = "recorded_linked" if key in linked else "disclosure_only"
        counts[cls] += 1
        if len(samples.setdefault(cls, [])) < sample_limit:
            samples[cls].append({"rcept_no": d.get("rcept_no"), "stock_code": d.get("stock_code"), "report_nm": d.get("report_nm"), "family": fam, "classification": cls})
    return {"status": "ok", "days": days, "counts": dict(sorted(counts.items())), "samples": samples, "db_writes": 0, "write_proposals": 0}

def main():
    p = argparse.ArgumentParser(); p.add_argument("--days", type=int, default=365); p.add_argument("--output", type=Path); p.add_argument("--db-path", type=Path)
    a = p.parse_args()
    if a.db_path:
        conn = sqlite3.connect(f"file:{a.db_path}?mode=ro", uri=True)
    else:
        from db_compat import connect_primary_db
        conn = connect_primary_db(readonly=True)
    try: result = audit(conn, a.days)
    finally: conn.close()
    payload = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if a.output: a.output.write_text(payload, encoding="utf-8")
    print(payload, end="")
    return 0 if result.get("status") == "ok" else 2
if __name__ == "__main__": raise SystemExit(main())

"""Read-only, deterministic audit for structured DART corporate actions."""
from __future__ import annotations

import argparse, csv, hashlib, json, re, sqlite3
from datetime import date
from pathlib import Path

SUPPORTED = {"bonus_issue", "rights_issue", "stock_split", "stock_merge_or_reduction", "capital_reduction", "company_split"}
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

def _reason(row, source):
    reasons = []
    if row["event_type"] not in SUPPORTED: reasons.append("unsupported_event_type")
    try:
        date.fromisoformat(str(row["event_date"]))
    except (TypeError, ValueError):
        reasons.append("malformed_event_date")
    evidence_fields = ("evidence_report_name", "evidence_rcept_no", "evidence_url")
    if any(not row[k] for k in evidence_fields):
        reasons.append("missing_evidence")
    if not source:
        reasons.append("missing_source_evidence")
    elif source["rcept_no"] != row["evidence_rcept_no"] or (
        source["report_nm"] and row["evidence_report_name"] != source["report_nm"]
    ):
        reasons.append("conflicting_evidence_identifier")
    old, new, ratio = row["old_shares"], row["new_shares"], row["share_ratio"]
    if old is None or new is None or old <= 0 or new <= 0:
        reasons.append("missing_share_counts")
    elif ratio is None or ratio <= 0 or abs(float(ratio) - float(new) / float(old)) > 1e-6:
        reasons.append("ambiguous_or_conflicting_ratio")
    if row["event_type"] in {"bonus_issue", "stock_split", "stock_merge_or_reduction", "capital_reduction"} and not reasons:
        if row["backward_price_factor"] is None or row["backward_price_factor"] <= 0:
            reasons.append("missing_adjustment_factor")
        elif abs(float(row["backward_price_factor"]) - 1.0 / float(ratio)) > 1e-6:
            reasons.append("conflicting_adjustment_factor")
    if row["adjustment_status"] == "factor_confirmed" and reasons:
        reasons.append("factor_promotion_not_allowed")
    return sorted(set(reasons))

def audit(db_path: str, fixture_dry_run: bool = False):
    conn = sqlite3.connect(db_path); conn.row_factory = sqlite3.Row
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "corporate_action_events" not in tables:
            raise SystemExit("missing table: corporate_action_events")
        has_source = "dart_equity_issue_events" in tables
        source_sql = "SELECT * FROM dart_equity_issue_events WHERE rcept_no=?" if has_source else ""
        rows = []
        raw = list(conn.execute("SELECT * FROM corporate_action_events ORDER BY stock_code,event_date,event_type,id"))
        conflicts = {(r["stock_code"], r["event_date"])
                     for r in raw if sum(x["stock_code"] == r["stock_code"] and x["event_date"] == r["event_date"] for x in raw) > 1}
        for row in raw:
            source = conn.execute(source_sql, (row["evidence_rcept_no"],)).fetchone() if has_source else None
            reasons = _reason(row, source)
            if (row["stock_code"], row["event_date"]) in conflicts:
                reasons.append("conflicting_events")
            reasons = sorted(set(reasons))
            rows.append({"id": row["id"], "stock_code": row["stock_code"], "event_date": row["event_date"],
                         "event_type": row["event_type"], "evidence_rcept_no": row["evidence_rcept_no"],
                         "evidence_report_name": row["evidence_report_name"], "evidence_url": row["evidence_url"],
                         "old_shares": row["old_shares"], "new_shares": row["new_shares"],
                         "share_ratio": row["share_ratio"], "backward_price_factor": row["backward_price_factor"],
                         "stored_status": row["adjustment_status"], "outcome": "review_required" if reasons else "verified",
                         "rejection_reasons": reasons, "promotable_factor": not reasons and row["backward_price_factor"] is not None})
        counts = {"total": len(rows), "verified": sum(r["outcome"] == "verified" for r in rows),
                  "review_required": sum(r["outcome"] == "review_required" for r in rows)}
        reasons = {}
        for r in rows:
            for reason in r["rejection_reasons"]: reasons[reason] = reasons.get(reason, 0) + 1
        return {"schema": "structured_dart_action_audit_v2", "mode": "fixture-dry-run" if fixture_dry_run else "database",
                "read_only": True, "db_writes": 0, "counts": counts,
                "rejection_reasons": dict(sorted(reasons.items())), "rows": rows}
    finally: conn.close()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True); ap.add_argument("--json", required=True); ap.add_argument("--csv", required=True)
    ap.add_argument("--fixture-dry-run", action="store_true", help="label this read-only fixture audit explicitly")
    a = ap.parse_args(); result = audit(a.db, a.fixture_dry_run)
    payload = json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    result["audit_sha256"] = hashlib.sha256(payload.encode()).hexdigest()
    Path(a.json).write_text(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    with open(a.csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["id","stock_code","event_date","event_type","evidence_rcept_no","evidence_report_name","evidence_url","old_shares","new_shares","share_ratio","backward_price_factor","stored_status","outcome","rejection_reasons","promotable_factor"]); w.writeheader()
        for r in result["rows"]: w.writerow({**r, "rejection_reasons": ";".join(r["rejection_reasons"])})
    print(json.dumps({"audit_sha256": result["audit_sha256"], "mode": result["mode"], "counts": result["counts"], "rejection_reasons": result["rejection_reasons"], "db_writes": 0}, sort_keys=True))
if __name__ == "__main__": main()

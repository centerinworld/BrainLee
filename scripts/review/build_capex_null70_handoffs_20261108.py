"""Emit read-only Session 1/Session B handoff queues from the A-95 breakdown."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BREAKDOWN = ROOT / "research_outputs/sessionA_capex_null70_breakdown_20261108.json"
FETCH_OUT = ROOT / "research_outputs/sessionA_capex_null70_fetch_queue_20261108.json"
XBRL_OUT = ROOT / "research_outputs/sessionA_capex_null70_xbrl_queue_20261108.json"

def main():
    d = json.loads(BREAKDOWN.read_text())
    rows = d["rows"]
    fetch = []
    xbrl = []
    for x in rows:
        if x["reason_code"] == "RAW_FILE_MISSING_QUEUE" or x["reason_code"] == "PRIOR_PERIOD_MISSING":
            fetch.append({"key": x["key"], "reason_code": x["reason_code"], "missing_files": x["evidence"].get("missing_files", []), "raw_paths": x["evidence"].get("raw_paths", []), "listed_date": x["evidence"].get("listed_date"), "rcept_nos": x["evidence"].get("rcept_nos", []), "request_to": "세션1"})
        elif x["reason_code"] == "XBRL_NOT_PROVIDED":
            xbrl.append({"key": x["key"], "reason_code": x["reason_code"], "rcept_nos": x["evidence"].get("rcept_nos", []), "document_paths": x["evidence"].get("document_paths", []), "checked_sections": x["evidence"].get("checked_sections"), "request_to": "세션B"})
    for target, payload, out in [("세션1", fetch, FETCH_OUT), ("세션B", xbrl, XBRL_OUT)]:
        out.write_text(json.dumps({"read_only": True, "db_writes": 0, "request_to": target, "count": len(payload), "rows": payload}, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"fetch_queue": len(fetch), "xbrl_queue": len(xbrl), "db_writes": 0}, ensure_ascii=False))

if __name__ == "__main__": main()

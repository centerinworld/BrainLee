#!/usr/bin/env python3
"""Read-only production report: unresolved exceptions vs unverifiable cells."""
import argparse, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
from unverifiable_field_contract import UNVERIFIABLE_CATEGORIES, KNOWN_UNVERIFIABLE_CATEGORIES

def main():
    p = argparse.ArgumentParser(); p.add_argument("--output", type=Path)
    a = p.parse_args(); conn = connect_primary_db(readonly=True, timeout=30)
    try:
        def count(table):
            try: return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            except Exception: return 0
        by = {}
        try:
            rows = conn.execute("SELECT reason_code, COUNT(*) FROM financial_field_unverifiable GROUP BY reason_code").fetchall()
            by = {str(r[0]): int(r[1]) for r in rows}
        except Exception: pass
        unknown = sorted(set(by) - KNOWN_UNVERIFIABLE_CATEGORIES)
        if unknown: raise SystemExit("UNKNOWN_UNVERIFIABLE_CATEGORY: " + ",".join(unknown))
        out = {"read_only": True, "db_writes": 0,
               "unverifiable_total": sum(by.values()),
               "unverifiable_by_category": {k: by.get(k, 0) for k in sorted(UNVERIFIABLE_CATEGORIES)},
               "legacy_unverifiable_total": sum(by.get(k, 0) for k in KNOWN_UNVERIFIABLE_CATEGORIES - UNVERIFIABLE_CATEGORIES),
               "resolved_exception_total": count("financial_field_exception"),
               "separate_from_resolved_exception": True}
        text = json.dumps(out, ensure_ascii=False, sort_keys=True) + "\n"
        if a.output: a.output.write_text(text, encoding="utf-8")
        print(text, end="")
    finally: conn.close()
if __name__ == "__main__": main()

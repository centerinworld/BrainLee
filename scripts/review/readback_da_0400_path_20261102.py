#!/usr/bin/env python3
"""Read back the D&A 04:00 wiring without touching the database.

This is intentionally a static/contract readback: the daily job remains a
candidate dry-run, while this artifact proves that the shared decision rules,
FnGuide gate, and correction-marker protection are all on the invoked path.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "research_outputs" / "c_da_0400_readback.json"


def main() -> int:
    wrapper = ROOT / "scripts/review/daily_da_candidates_wrapper_20261030.sh"
    recollect = ROOT / "scripts/review/daily_numeric_recollect.sh"
    plist = ROOT / "launchd/com.stock-dashboard.numeric-recollect-fnguide.plist"
    rules = ROOT / "scripts/review/depreciation_rules.py"
    write_protection = ROOT / "write_protection.py"

    wrapper_text = wrapper.read_text(encoding="utf-8")
    recollect_text = recollect.read_text(encoding="utf-8")
    plist_text = plist.read_text(encoding="utf-8")
    rules_text = rules.read_text(encoding="utf-8")
    protection_text = write_protection.read_text(encoding="utf-8")

    checks = {
        "daily_0400_schedule": "<key>Hour</key>\n\t\t<integer>4</integer>" in plist_text and "<key>Minute</key>\n\t\t<integer>0</integer>" in plist_text,
        "fnguide_write_gate_plist": "<key>FNGUIDE_WRITE_GATE</key>\n\t\t<string>1</string>" in plist_text,
        "fnguide_write_gate_shell": "export FNGUIDE_WRITE_GATE=1" in recollect_text,
        "daily_path_invokes_da_wrapper": "daily_da_candidates_wrapper_20261030.sh" in recollect_text,
        "common_decision_rules": "depreciation_rules" in (ROOT / "scripts/review/build_da_fnguide_quarterly_candidates_20261030.py").read_text(encoding="utf-8") and "is_depreciation_account" in rules_text,
        "fnguide_candidate_gate": "build_da_fnguide_quarterly_candidates_20261030.py" in wrapper_text and "apply_da_fnguide_quarterly_20261030.py" in wrapper_text,
        "dry_run_only": '\\"apply\\":false' in wrapper_text and "--apply" not in wrapper_text,
        "protected_correction_marker": "fnguide_direct" in protection_text and "def protected" in protection_text,
    }
    payload = {
        "artifact": "c_da_0400_readback",
        "source": "OPEN_ITEMS.md:30",
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "read_only": True,
        "db_writes": 0,
        "environment_fnguide_write_gate": os.environ.get("FNGUIDE_WRITE_GATE"),
        "checks": checks,
        "pass": all(checks.values()),
        "paths": {
            "schedule": str(plist.relative_to(ROOT)),
            "daily_recollect": str(recollect.relative_to(ROOT)),
            "wrapper": str(wrapper.relative_to(ROOT)),
            "decision_rules": str(rules.relative_to(ROOT)),
            "write_protection": str(write_protection.relative_to(ROOT)),
        },
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(OUT), "pass": payload["pass"], "db_writes": 0}, ensure_ascii=False))
    return 0 if payload["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

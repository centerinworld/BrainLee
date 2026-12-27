#!/usr/bin/env python3
"""Capture the exact read-only C15 NULL-restore list from the dry-run contract."""
from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "research_outputs" / "backlog_c15_null_restore_candidates_20261022.json"


def main() -> None:
    python = ROOT / "venv" / "bin" / "python"
    command = [str(python), "scripts/backfill_order_backlog_confidence_20260930.py", "--dry-run"]
    completed = subprocess.run(command, cwd=ROOT, text=True, capture_output=True, check=True)
    match = re.search(r"복원 예정 대상: (\[.*\])", completed.stdout)
    if not match:
        raise RuntimeError("dry-run output did not contain the candidate list")
    candidates = json.loads(match.group(1))
    for row in candidates:
        row["approval_status"] = "approval_pending"
        row["apply"] = False
    result = {
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "read_only": True,
        "db_writes": 0,
        "source_command": "venv/bin/python scripts/backfill_order_backlog_confidence_20260930.py --dry-run",
        "candidate_count": len(candidates),
        "approval_status": "approval_pending",
        "apply": False,
        "candidates": candidates,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"candidate_count": len(candidates), "db_writes": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Daily link-deduplicated DART raw backup and read-only integrity scan."""
from __future__ import annotations
import datetime as dt
import gzip
import json
import os
import shutil
from pathlib import Path

RAW = Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt")
ROOT = RAW.parents[1]
BACKUPS = ROOT / "backups" / "dart_fnltt_daily"
LOG = Path("/Volumes/Realtek_NVME/stock_dashboard/runtime/research_outputs/dart_raw_integrity.log")
KEEP_DAYS = 7


def payload_rows(payload):
    """Normalize legacy list and OpenDART ``{status,list}`` envelopes."""
    return payload.get("list") if isinstance(payload, dict) else payload


def main() -> int:
    day = dt.date.today().strftime("%Y%m%d")
    target = BACKUPS / day
    BACKUPS.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        previous = sorted(p for p in BACKUPS.iterdir() if p.is_dir())
        link = previous[-1] if previous else None
        shutil.copytree(RAW, target, copy_function=os.link if link else shutil.copy2,
                        dirs_exist_ok=False)
    bad = []
    total = 0
    for p in RAW.glob("*/*.json.gz"):
        total += 1
        try:
            with gzip.open(p, "rt", encoding="utf-8") as f:
                payload = json.load(f)
            rows = payload_rows(payload)
            if not isinstance(rows, list) or not rows or not any(isinstance(r, dict) and r.get("rcept_no") for r in rows):
                bad.append(str(p))
        except Exception:
            bad.append(str(p))
    candidates = []
    if bad:
        for name in bad:
            src = target / Path(name).relative_to(RAW)
            candidates.append({"path": name, "backup_candidate": str(src) if src.exists() else None})
    cutoff = dt.date.today() - dt.timedelta(days=KEEP_DAYS - 1)
    for p in sorted(BACKUPS.iterdir()):
        if p.is_dir():
            try:
                if dt.datetime.strptime(p.name, "%Y%m%d").date() < cutoff:
                    shutil.rmtree(p)
            except ValueError:
                pass
    payload = {"date": day, "files": total, "bad": len(bad), "restore_candidates": candidates}
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=False) + "\n")
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if not bad else 1

if __name__ == "__main__":
    raise SystemExit(main())

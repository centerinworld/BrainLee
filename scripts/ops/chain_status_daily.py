#!/usr/bin/env python3
"""Report the latest daily numeric chain from command/return markers."""
from __future__ import annotations
import argparse, json, re
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LOG = ROOT / "research_outputs/financial_rereview_20261002/daily_numeric_recollect.log"
STAMP = re.compile(r"^(?P<stamp>\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) (?P<body>.*)$")
COMMAND = re.compile(r"▶ (?P<command>.+)$")
RETURN = re.compile(r"◀ rc=(?P<rc>-?\d+)$")
REQUIRED = ("backup_and_verify_dart_raw_daily.py", "collect_fnguide_quarterly_snapshot_20260926.py", "apply_restated_quarterly_20261010.py", "build_field_verification_20261003.py", "daily_da_candidates_wrapper_20261030.sh")

def _name(command): return command.split("/")[-1].split()[0]

def _entries(text, day):
    entries, pending = [], None
    for line in text.splitlines():
        match = STAMP.match(line)
        if not match: continue
        at = datetime.strptime(match.group("stamp"), "%Y-%m-%d %H:%M:%S")
        if at.date() != day: continue
        body = match.group("body")
        command = COMMAND.search(body)
        if command:
            pending = {"command": command.group("command"), "start": at, "end": None, "rc": None}
            entries.append(pending); continue
        returned = RETURN.search(body)
        if returned and pending is not None and pending["end"] is None:
            pending["end"], pending["rc"] = at, int(returned.group("rc"))
    return entries

def find_latest_chain(text, day):
    entries, candidates = _entries(text, day), []
    for index, entry in enumerate(entries):
        if _name(entry["command"]) != REQUIRED[0]: continue
        window = [item for item in entries[index:] if item["start"] <= entry["start"] + timedelta(hours=8)]
        names = [_name(item["command"]) for item in window]
        positions = [names.index(name) if name in names else None for name in REQUIRED]
        if positions[0] == 0 and all(position is not None for position in positions):
            candidates.append(window[:positions[-1] + 1])
    if not candidates: return {"date": day.isoformat(), "observed": False, "steps": []}
    chain = candidates[-1]
    return {"date": day.isoformat(), "observed": True, "start": chain[0]["start"].isoformat(sep=" "), "end": (chain[-1]["end"] or chain[-1]["start"]).isoformat(sep=" "), "steps": [{"name": _name(item["command"]), "command": item["command"], "start": item["start"].isoformat(sep=" "), "end": item["end"].isoformat(sep=" ") if item["end"] else None, "rc": item["rc"]} for item in chain]}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=date.today().isoformat())
    parser.add_argument("--log", type=Path, default=DEFAULT_LOG)
    args = parser.parse_args()
    print(json.dumps(find_latest_chain(args.log.read_text(encoding="utf-8"), date.fromisoformat(args.date)), ensure_ascii=False))
    return 0

if __name__ == "__main__": raise SystemExit(main())

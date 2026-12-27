#!/usr/bin/env python3
"""The only way Claude starts a Codex job: refuse work that cannot end in an outcome.

Queue line:
  - [ ] ID title | 산출: 코드|적용|결정 | 효과: what changes for the user | 입력: path,path|없음 | 차단: 없음
When closed, append:  | 결과: 적용|코드|결정|무산

Usage: claude_codex_run.py ID prompt_file [--dry-run]
       claude_codex_run.py --report
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
QUEUE = ROOT / "research_outputs" / "WORK_QUEUE.md"
CODEX = "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex"
MARKER = "[claude-gate]"
MAX_RUNNING = 3
BREAKER = 3
OUTPUTS = ("코드", "적용", "결정")
RESULTS = ("적용", "코드", "결정", "무산")
# Each rule comes from a rework on 2026-12-05.
RULES = f"""
{MARKER} Mandatory verification rules:
- Before writing code that depends on column types or offsets, read the live schema (read-only) or say you could not.
- Any computed comparison must print 3 raw source rows next to the computed values.
- A detector or parser test must use real stored input (whole page/file as it arrives), not only a hand-made fragment.
- If a required input is missing, stop immediately and report it; do not substitute an estimate.
"""


def fields(line: str) -> dict[str, str]:
    parts = [p.strip() for p in line.split("|")[1:]]
    return {k.strip(): v.strip() for k, _, v in (p.partition(":") for p in parts)}


def results(text: str) -> list[str]:
    found = []
    for line in text.splitlines():
        if line.startswith("- [x] "):
            value = fields(line).get("결과", "")
            if value in RESULTS:
                found.append(value)
    return found


def refusals(text: str, key: str, running: int) -> list[str]:
    lines = [l for l in text.splitlines() if re.match(rf"- \[ \] {re.escape(key)} ", l)]
    if len(lines) != 1:
        return [f"queue needs exactly one open line for {key} (found {len(lines)})"]
    info = fields(lines[0])
    problems = []
    if info.get("산출") not in OUTPUTS:
        problems.append("산출 must be 코드, 적용 or 결정 (an investigation alone is not an output)")
    if len(info.get("효과", "")) < 8:
        problems.append("효과 must say what changes for the user")
    inputs = info.get("입력", "")
    if not inputs:
        problems.append("입력 is required (paths, or 없음)")
    elif inputs != "없음":
        problems += [f"입력 not found: {p.strip()}" for p in inputs.split(",") if not (ROOT / p.strip()).exists()]
    if info.get("차단") != "없음":
        problems.append("차단 must be 없음; if approval or data is missing, ask the user instead of researching around it")
    recent = results(text)[-BREAKER:]
    if len(recent) == BREAKER and set(recent) == {"무산"}:
        problems.append(f"last {BREAKER} results were 무산: stop and report to the user")
    if running >= MAX_RUNNING:
        problems.append(f"{running} gated Codex jobs already running")
    return problems


def running_jobs() -> int:
    out = subprocess.run(["pgrep", "-f", r"codex exec .*claude-gate"], capture_output=True, text=True).stdout
    return len(out.split())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("key", nargs="?")
    parser.add_argument("prompt", nargs="?")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--queue", type=Path, default=QUEUE)
    args = parser.parse_args()
    text = args.queue.read_text(encoding="utf-8")
    if args.report:
        found = results(text)
        print(" ".join(f"{name}={found.count(name)}" for name in RESULTS), f"tagged={len(found)}")
        return 0
    if not args.key or not args.prompt:
        parser.error("ID and prompt_file are required")
    body = Path(args.prompt).read_text(encoding="utf-8")
    problems = refusals(text, args.key, running_jobs())
    if problems:
        print("REFUSED " + args.key + "\n- " + "\n- ".join(problems))
        return 2
    if args.dry_run:
        print("OK " + args.key)
        return 0
    out = ROOT / "research_outputs" / "night" / f"out_{args.key}.md"
    with out.open("w") as handle:
        subprocess.Popen(
            [CODEX, "exec", "-m", "gpt-5.6-luna", "-c", "model_reasoning_effort=medium",
             "--sandbox", "workspace-write", body + "\n" + RULES],
            cwd=ROOT, stdin=subprocess.DEVNULL, stdout=handle, stderr=subprocess.STDOUT,
            env={**os.environ, "PGOPTIONS": "-c default_transaction_read_only=on"},
            start_new_session=True,
        )
    args.queue.write_text(re.sub(rf"(?m)^- \[ \] {re.escape(args.key)} ", f"- [~] {args.key} ", text), encoding="utf-8")
    print(f"STARTED {args.key} -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

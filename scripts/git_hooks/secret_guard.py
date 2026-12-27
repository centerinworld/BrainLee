#!/usr/bin/env python3
"""Block commits/pushes that carry secrets (2026-10-25).

Root cause of repeated key leaks: `.env` was committed in early history and
branches containing it kept being pushed to the GitHub remote. This guard
runs as both pre-commit and pre-push hook for every repo/worktree that sets
`core.hooksPath` to this directory.

Checks
- file names: `.env`, `.env.*` (except `.env.example`), private keys, `.ssh/`
- content: the actual secret values currently in runtime/.env (names only are
  printed, never values)

Bypassing with `--no-verify` is forbidden by AGENTS.md.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ENV_FILES = [
    Path("/Volumes/Realtek_NVME/stock_dashboard/runtime/.env"),
    Path("/Volumes/Realtek_NVME/stock_dashboard/.env"),
]
SECRET_NAME_RE = re.compile(r"(KEY|SECRET|TOKEN|PASS|PASSWORD|ACCOUNT)", re.I)
BLOCKED_PATH_RE = re.compile(
    r"(^|/)(\.env(\.(?!example$)[^/]*)?|id_rsa[^/]*|id_ed25519[^/]*|[^/]+\.pem|[^/]+\.p12)$|(^|/)\.ssh/"
)
ZERO = "0" * 40


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=False).stdout


def load_secrets() -> dict[str, str]:
    secrets: dict[str, str] = {}
    for env in ENV_FILES:
        if not env.exists():
            continue
        for line in env.read_text(errors="ignore").splitlines():
            if "=" not in line or line.lstrip().startswith("#"):
                continue
            name, value = line.split("=", 1)
            value = value.strip().strip('"').strip("'")
            if SECRET_NAME_RE.search(name) and len(value) >= 12:
                secrets[value] = name.strip()
    return secrets


def scan_text(text: str, secrets: dict[str, str]) -> set[str]:
    return {name for value, name in secrets.items() if value in text}


def report(problems: list[str], stage: str) -> int:
    if not problems:
        return 0
    print(f"\n[secret_guard] {stage} 차단: 비밀정보가 포함돼 있습니다.", file=sys.stderr)
    for p in problems[:20]:
        print(f"  - {p}", file=sys.stderr)
    print("  .env·키 파일은 커밋하지 말고, 값은 runtime/.env에만 두세요.", file=sys.stderr)
    return 1


def pre_commit() -> int:
    secrets = load_secrets()
    problems = []
    for path in git("diff", "--cached", "--name-only", "--diff-filter=ACMR").splitlines():
        if BLOCKED_PATH_RE.search(path):
            problems.append(f"금지 파일: {path}")
            continue
        blob = git("show", f":{path}")
        for name in scan_text(blob, secrets):
            problems.append(f"{path}: {name} 값 포함")
    return report(problems, "commit")


def pre_push() -> int:
    secrets = load_secrets()
    problems = []
    for line in sys.stdin.read().splitlines():
        parts = line.split()
        if len(parts) != 4:
            continue
        _local_ref, local_sha, remote_ref, remote_sha = parts
        if local_sha == ZERO:
            continue  # branch deletion
        rng = [local_sha, "--not", "--remotes"] if remote_sha == ZERO else [f"{remote_sha}..{local_sha}"]
        names = git("log", "--format=", "--name-only", *rng)
        for path in sorted(set(names.split())):
            if BLOCKED_PATH_RE.search(path):
                problems.append(f"{remote_ref}: 히스토리에 금지 파일 {path}")
        patch = git("log", "-p", "--no-color", "--format=", *rng)
        for name in scan_text(patch, secrets):
            problems.append(f"{remote_ref}: 히스토리에 {name} 값 포함")
    return report(problems, "push")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    sys.exit(pre_commit() if mode == "pre-commit" else pre_push() if mode == "pre-push" else 0)

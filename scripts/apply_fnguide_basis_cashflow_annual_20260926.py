#!/usr/bin/env python3
"""Retired read-only stub for the former FnGuide cash-flow applier."""
import sys

REASON = (
    "보호표식 검사 없음, fnguide_naver 출처 INSERT/UPDATE, "
    "이전 revert 이력(revert_cf_naver_writes_20260926.py)"
)


def main() -> None:
    if "--apply" in sys.argv:
        raise SystemExit(f"--apply 거부: {REASON}")
    print({"stub": True, "dry_run": True, "reason": REASON})


if __name__ == "__main__":
    main()

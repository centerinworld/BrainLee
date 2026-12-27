#!/usr/bin/env python3
"""전략 순위 수치(W5) 갱신 — 전 전략 재실행 → 분석 → 전부 성공했을 때만 새 라벨 `w5_<tag>`로 적재 (2026-12-27).

전략센터 순위는 strategy_w5_distribution의 가장 최근 라벨을 쓴다. 일부만 적재하면 순위가 어긋나므로, 전략·구간·
선택 순서 중 하나라도 빠지거나 실패하면 아무것도 적재하지 않고 종료 코드 1. 같은 tag로 다시 실행하면 이어서 돌고
실패한 것만 다시 시도한다. 매월 2일 01:00 launchd(com.stock-dashboard.cron.w5_refresh)가 실행한다.

사용: refresh_w5_rankings.py [--tag YYYYMMDD] [--workers 4] [--dry-run]
"""
from __future__ import annotations

import argparse
import fcntl
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUTPUTS = ROOT / "research_outputs"
LOGS = ROOT.parent / "logs" / "w5_refresh"
PERIODS = ("20.3~21.11", "21.12~22.10", "22.11~23.10", "23.11~24.12", "24.6~25.5", "25.6~26.3")
RUNNERS = {"a": "scripts/run_w5a_20261227.py", "b": "scripts/run_w5b_20261227.py"}
RANDOM_COUNT = 12


def _runner_targets() -> dict[str, tuple[str, bool]]:
    """전략 → (실행기 a|b, 순위 고정 여부). 대상 목록의 원본은 실행기 모듈이다."""
    import scripts.run_w5a_20261227 as a
    import scripts.run_w5b_20261227 as b
    return {s: (key, s in module.FIXED_RANK) for key, module in (("a", a), ("b", b)) for s in module.TARGETS}


def expected_orders(random_count: int = RANDOM_COUNT) -> dict[str, list[str]]:
    orders = ["code", "score"] + [f"random:{k}" for k in range(1, random_count + 1)]
    return {s: ["fixed"] if fixed else list(orders) for s, (_, fixed) in _runner_targets().items()}


def problems(raw: dict, expected: dict[str, list[str]], periods=PERIODS) -> list[str]:
    """빠지거나 실패한 결과 목록. 비어 있어야 적재할 수 있다."""
    found = []
    for strategy, orders in sorted(expected.items()):
        runs = (raw.get(strategy) or {}).get("runs") or {}
        bad = [f"{period}/{order}" for period in periods for order in orders
               if (runs.get(period, {}).get(order) or {}).get("status") != "done"
               or runs[period][order].get("ret") is None]
        if bad:
            found.append(f"{strategy} 미완료 {len(bad)}건 (예: {bad[0]})")
    return found


def drop_failed_runs(path: Path) -> None:
    """실행기는 결과가 있는 순서를 건너뛰므로, 실패한 것은 지워야 다시 시도한다."""
    data = json.loads(path.read_text())
    data["runs"] = {period: {order: run for order, run in runs.items() if run.get("status") == "done"}
                    for period, runs in data.get("runs", {}).items()}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1))


def run_script(script: str, *args: str, log: Path | None = None) -> int:
    handle = log.open("a") if log else None
    try:
        return subprocess.run([sys.executable, str(ROOT / script), *args], cwd=ROOT, stdout=handle,
                              stderr=subprocess.STDOUT if handle else None).returncode
    finally:
        if handle:
            handle.close()


def run_jobs(targets: dict, tag: str, workers: int) -> None:
    logs = LOGS / tag
    logs.mkdir(parents=True, exist_ok=True)

    def one(item):
        strategy, (key, _) = item
        code = run_script(RUNNERS[key], "--strategy", strategy, "--tag", tag, log=logs / f"{strategy}.log")
        print(f"{datetime.now():%H:%M:%S} {strategy} rc={code}", flush=True)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        list(pool.map(one, sorted(targets.items())))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tag", default=datetime.now().strftime("%Y%m%d"))
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--dry-run", action="store_true", help="대상만 출력하고 실행·적재하지 않는다")
    args = parser.parse_args(argv)
    targets = _runner_targets()
    if args.dry_run:
        print(f"tag {args.tag} · 전략 {len(targets)}개: {', '.join(sorted(targets))}")
        return 0

    OUTPUTS.mkdir(parents=True, exist_ok=True)
    with (OUTPUTS / ".w5_refresh.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("다른 W5 갱신이 실행 중이라 종료")
            return 1
        print(f"{datetime.now():%F %T} W5 갱신 시작 tag={args.tag}", flush=True)
        paths = {s: OUTPUTS / f"w5{key}_{args.tag}_{s}.json" for s, (key, _) in targets.items()}
        for path in paths.values():
            if path.exists():
                drop_failed_runs(path)
        run_jobs(targets, args.tag, args.workers)

        raw = {s: json.loads(path.read_text()) for s, path in paths.items() if path.exists()}
        found = problems(raw, expected_orders())
        if not found:
            for key in RUNNERS:
                if run_script("scripts/analyze_w5a_20261008.py", "--prefix", f"w5{key}_{args.tag}"):
                    found.append(f"분석 실패 w5{key}_{args.tag}")
        if found:
            print("적재하지 않음:", *found, sep="\n  ")
            return 1
        if run_script("scripts/ops/load_w5_distribution_20261227.py", "--tag", args.tag, "--label", f"w5_{args.tag}"):
            print("적재 실패")
            return 1
        print(f"{datetime.now():%F %T} 적재 완료 w5_{args.tag}")
        return 0


if __name__ == "__main__":
    sys.exit(main())

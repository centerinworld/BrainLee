#!/usr/bin/env python3
"""KOSPI 비교용 거래 원장·자산곡선을 전략별 연속 구간으로 만든다 (DB에 쓰지 않음).

`strategy_fresh_curves_20261227` 과 같은 방식이되 거래 목록까지 저장하고 v4·v12를 더한다(엔진 시장 규칙만).
실행: venv/bin/python research/beat_market_curves_20261227.py <sink_dir> [전략 ...]
결과: <sink_dir>/runs/<전략>.json  {"trades": [...], "curve": {날짜: 자산}}  — 있으면 다시 돌리지 않는다.
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research"))
import market_filter_variants_20261227 as mf  # noqa: E402  (sink 환경변수를 먼저 설정한다)


def prepare():
    """읽기 전용 실행 준비. (엔진 공용 모듈, 엔진이 DB에 쓰려던 결과, 엔진이 저장하려던 곡선)"""
    logging.disable(logging.CRITICAL)
    import db_compat

    init = db_compat.PostgresCompatConnection.__init__

    def patient(self, *a, **k):  # 연구용: 긴 시세 조회가 시간 초과되지 않게
        k["timeout"] = max(float(k.get("timeout") or 30), 900)
        init(self, *a, **k)

    db_compat.PostgresCompatConnection.__init__ = patient
    execute = db_compat.PostgresCompatConnection.execute

    class _NoRows:
        lastrowid, rowcount = 0, 0

        def fetchone(self):
            return None

        def fetchall(self):
            return []

    saved: dict[str, object] = {}

    def no_write(self, sql, params=(), *a, **k):
        # 일부 엔진은 파일 저장 모드를 안 따르고 backtest_runs에 쓴다. 쓰기는 건너뛰고 결과만 받는다.
        head = " ".join(str(sql).split()).upper()
        if head.startswith(("INSERT", "UPDATE", "DELETE", "CREATE", "ALTER")):
            if head.startswith("UPDATE BACKTEST_RUNS") and "TRADES_JSON" in head and params:
                payload = next((x for x in params if isinstance(x, str) and x.startswith(("{", "["))), None)
                if payload:
                    saved[str(params[-1])] = json.loads(payload)
            return _NoRows()
        return execute(self, sql, params, *a, **k)

    db_compat.PostgresCompatConnection.execute = no_write
    bc = mf.patch_engine()
    bc.__dict__["_research_rule"] = next(iter(mf.RULES.values()))
    import backtest  # noqa: F401  전략 모듈 로딩
    import backtest_equity

    curves_seen: dict[str, list] = {}
    backtest_equity.save_run_curve = lambda conn, run_id, result, *a, **k: curves_seen.update(
        {str(run_id): result.get("equity_curve") or []})
    return bc, saved, curves_seen


def collect(fn, kwargs, strategy, saved, curves_seen) -> dict:
    """전략 하나를 연속 구간으로 실행해 거래와 곡선을 돌려준다."""
    import db_compat
    import backtest_equity

    run_id = fn(mf.START, mf.END, run_name=f"RESEARCH_{strategy}", **kwargs)
    path = mf.SINK / f"result_{run_id}.json"
    data = json.loads(path.read_text()) if path.exists() else {"result": saved[str(run_id)]}
    result = data["result"]
    if isinstance(result, list):
        result = {"trades": result}
    trades = result.get("trades") or []
    curve = data.get("equity_curve_full") or result.get("equity_curve") or curves_seen.get(str(run_id)) or []
    source = "engine"
    if not curve and trades:  # 엔진이 곡선을 안 주면 거래+시세로 재구성
        conn = db_compat.connect_primary_db(timeout=900, readonly=True)
        try:
            curve = backtest_equity.mtm_curve_from_trades(conn, trades, mf.START, mf.END, 1e8, 1e7)
            source = "mtm_reconstructed"
        finally:
            conn.close()
    points = {str(p.get("date") if isinstance(p, dict) else p[0])[:10]:
              float((p.get("equity", p.get("value")) if isinstance(p, dict) else p[1])) for p in curve}
    return {"trades": trades, "curve": points, "source": source}


def main() -> int:
    bc, saved, curves_seen = prepare()
    import backtest
    from routes.trend import STRATEGY_CENTER_PAPER_ENGINES as ENGINES

    engines = dict(ENGINES)
    engines["v4"] = (backtest.run_backtest, {})
    engines["v12"] = (backtest.run_backtest_v12, {})

    out = mf.SINK / "runs"
    out.mkdir(parents=True, exist_ok=True)
    wanted = set(sys.argv[2:])
    for strategy, (fn, kwargs) in engines.items():
        target = out / f"{strategy}.json"
        if target.exists() or (wanted and strategy not in wanted):
            continue
        try:
            run = collect(fn, kwargs, strategy, saved, curves_seen)
            target.write_text(json.dumps(run, ensure_ascii=False, default=float))
            print(f"{strategy} | 거래 {len(run['trades'])} | 곡선 {len(run['curve'])}일 | {run['source']}", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"{strategy} | 실패 {type(exc).__name__}: {str(exc)[:200]}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""가상매매 대상 전략 전체를 같은 조건으로 다시 실행해 자산곡선을 만든다 (DB에 쓰지 않음).

시장 필터 세 가지(엔진/MA60/없음)도 함께 돌린다. 공용 판정 함수는 `market_filter_variants_20261227`.
실행: venv/bin/python research/strategy_fresh_curves_20261227.py <sink_dir>
결과: <sink_dir>/curves.json  {전략: {규칙: {stats, trades, curve}}}  — 끝난 것은 다시 돌리지 않는다.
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


def main() -> int:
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

    saved: dict[str, dict] = {}

    def no_write(self, sql, params=(), *a, **k):
        # 일부 엔진은 파일 저장 모드를 안 따르고 backtest_runs에 쓴다. DB는 읽기 전용이므로 건너뛰고 결과만 받는다.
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
    import backtest_equity

    curves_seen: dict[str, list] = {}
    backtest_equity.save_run_curve = lambda conn, run_id, result, *a, **k: curves_seen.update(
        {str(run_id): result.get("equity_curve") or []})
    from routes.trend import STRATEGY_CENTER_PAPER_ENGINES as ENGINES

    cache = mf.SINK / "curves.json"
    mf.SINK.mkdir(parents=True, exist_ok=True)
    out = json.loads(cache.read_text()) if cache.exists() else {}
    for rule_name, rule in mf.RULES.items():
        for strategy, (fn, kwargs) in ENGINES.items():
            if len((out.get(strategy, {}).get(rule_name) or {}).get("curve") or {}) > 300:
                continue
            if rule_name != next(iter(mf.RULES)) and strategy in ("golden_cross", "sector_focus", "contract_momentum",
                                                                 "earnings_conviction", "se_momentum", "v8"):
                continue  # 공용 시장 필터를 안 쓰는 엔진은 한 번만
            bc.__dict__["_research_rule"] = rule
            try:
                run_id = fn(mf.START, mf.END, run_name=f"RESEARCH_{strategy}", **kwargs)
                path = mf.SINK / f"result_{run_id}.json"
                data = json.loads(path.read_text()) if path.exists() else {"result": saved[str(run_id)]}
                result = data["result"]
                if isinstance(result, list):
                    result = data["result"] = {"trades": result, "total_trades": len(result)}
                curve = data.get("equity_curve_full") or result.get("equity_curve") or curves_seen.get(str(run_id)) or []
                source = "engine"
                if not curve and result.get("trades"):  # 엔진이 곡선을 안 주면 거래+시세로 재구성
                    conn = db_compat.connect_primary_db(timeout=900, readonly=True)
                    try:
                        curve = backtest_equity.mtm_curve_from_trades(conn, result["trades"], mf.START, mf.END, 1e8, 1e7)
                        source = "mtm_reconstructed"
                    finally:
                        conn.close()
                points = {str(p.get("date") if isinstance(p, dict) else p[0])[:10]:
                          float((p.get("equity", p.get("value")) if isinstance(p, dict) else p[1])) for p in curve}
                entry = {"trades": result.get("total_trades") or len(result.get("trades") or []), "curve": points, "source": source,
                         "stats": mf.stats(curve) if len(points) > 300 else None}
                print(f"{rule_name} | {strategy} | 거래 {entry['trades']} | 곡선 {len(points)}일 | {entry['stats']}", flush=True)
            except Exception as exc:  # noqa: BLE001
                print(f"{rule_name} | {strategy} | 실패 {type(exc).__name__}: {str(exc)[:150]}", flush=True)
                continue
            out.setdefault(strategy, {})[rule_name] = entry
            cache.write_text(json.dumps(out, ensure_ascii=False, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())

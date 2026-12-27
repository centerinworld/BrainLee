#!/usr/bin/env python3
"""시장 필터 세 가지를 백테스트 엔진으로 직접 비교 (DB에 쓰지 않음).

- 엔진: KOSPI가 MA60·MA120을 **둘 다** 밑돌면 신규매수 중단(현행 백테스트)
- MA60: MA60만 밑돌아도 중단(가상계좌 `VT_REGIME_FILTER`와 같은 규칙)
- 없음: 시장 필터 끔
`BT_FILE_SINK_DIR`을 설정하면 DB 연결은 읽기 전용이 되고 결과는 파일로만 남는다.
운영 코드는 바꾸지 않는다: 실행 중인 이 프로세스에서만 판정 한 줄을 바꿔 끼운다.
실행: venv/bin/python research/market_filter_variants_20261227.py <sink_dir>
"""
from __future__ import annotations

import inspect
import json
import logging
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SINK = Path(sys.argv[1]).resolve()
os.environ["BT_FILE_SINK_DIR"] = str(SINK)
OUT = ROOT / "research_outputs" / "market_filter_variants_20261227"
START, END, SPLIT = "2020-03-01", "2026-12-22", "2024-01-01"
RUNNERS = ["run_backtest_v2", "run_backtest_v5", "run_backtest_v10", "run_backtest_v11", "run_backtest_value",
           "run_backtest_minervini", "run_backtest_v1_value", "run_backtest_peg"]
RULES = {
    "엔진(MA60·120 동시이탈)": lambda a60, a120: a60 or a120,
    "MA60(가상계좌 규칙)": lambda a60, a120: a60,
    "필터 없음": lambda a60, a120: True,
}


def patch_engine():
    import backtest  # noqa: F401  전략 모듈 로딩
    import backtest_common as bc

    source = inspect.getsource(bc._run_generic_backtest)
    target = "bullish = above_ma60 or above_ma120"
    assert source.count(target) == 1, "엔진 코드가 바뀜: 판정 줄을 찾지 못함"
    original = bc._run_generic_backtest
    exec(compile(source.replace(target, "bullish = _research_rule(above_ma60, above_ma120)"), bc.__file__, "exec"), bc.__dict__)
    patched = bc.__dict__["_run_generic_backtest"]
    for module in list(sys.modules.values()):
        if getattr(module, "_run_generic_backtest", None) is original:
            module._run_generic_backtest = patched
    return bc


def stats(curve) -> dict:
    """curve=[{date, equity}] 또는 [[date, equity]] → 구간별 (CAGR%, MDD%)."""
    import numpy as np
    import pandas as pd

    rows = [(p.get("date"), p.get("equity", p.get("value"))) if isinstance(p, dict) else (p[0], p[1]) for p in curve]
    s = pd.Series({str(d)[:10]: float(v) for d, v in rows}).sort_index()
    out = {}
    for label, part in (("학습", s[s.index < SPLIT]), ("검증", s[s.index >= SPLIT]), ("전체", s)):
        days = (pd.Timestamp(part.index[-1]) - pd.Timestamp(part.index[0])).days
        out[label] = (((part.iloc[-1] / part.iloc[0]) ** (365 / days) - 1) * 100,
                      float((part / np.maximum.accumulate(part) - 1).min()) * 100)
    return out


def main() -> int:
    logging.disable(logging.CRITICAL)
    bc = patch_engine()
    import backtest

    cache = SINK / "summary.json"
    results, errors = (json.loads(cache.read_text()) if cache.exists() else {}), []
    for runner in RUNNERS:
        fn = getattr(backtest, runner, None)
        if fn is None or len(results.get(runner, {})) == len(RULES):
            continue
        for name, rule in RULES.items():
            bc.__dict__["_research_rule"] = rule
            before = set(SINK.glob("result_*.json"))
            try:
                run_id = fn(START, END, run_name=f"RESEARCH_{runner}_{len(results)}")
                path = SINK / f"result_{run_id}.json"
                if path not in before and path.exists():
                    data = json.loads(path.read_text())
                    curve = data.get("equity_curve_full") or data["result"].get("equity_curve")
                    results.setdefault(runner, {})[name] = dict(stats(curve), trades=data["result"].get("total_trades"))
                else:
                    errors.append(f"{runner}/{name}: 결과 파일 없음")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{runner}/{name}: {type(exc).__name__}: {str(exc)[:120]}")
        SINK.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(results, ensure_ascii=False, default=float))
        print(runner, {k: ([round(float(x), 1) for x in v["전체"]], v["trades"]) for k, v in results.get(runner, {}).items()}, flush=True)

    lines = ["# 시장 필터 비교 (2026-12-27)", "", f"{START}~{END}, 값은 CAGR% / MDD%. 투자 권유가 아니다.", ""]
    for period in ("학습", "검증", "전체"):
        lines += [f"## {period}", "", "| 전략 | " + " | ".join(RULES) + " |", "|---|" + "---:|" * len(RULES)]
        for runner, by_rule in results.items():
            lines.append(f"| {runner.replace('run_backtest_', '')} | " + " | ".join(
                f"{by_rule[r][period][0]:.1f} / {by_rule[r][period][1]:.1f}" if r in by_rule else "-" for r in RULES) + " |")
        import statistics as st
        medians = []
        for r in RULES:
            vals = [v[r][period] for v in results.values() if len(v) == len(RULES)]
            medians.append(f"{st.median(x[0] for x in vals):.1f} / {st.median(x[1] for x in vals):.1f}" if vals else "-")
        lines += ["| **중앙값** | " + " | ".join(medians) + " |", ""]
    if errors:
        lines += ["## 실행 못 한 것", ""] + [f"- {e}" for e in errors] + [""]
    OUT.parent.mkdir(exist_ok=True)
    Path(f"{OUT}.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())

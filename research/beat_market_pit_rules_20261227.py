#!/usr/bin/env python3
"""sector_focus 후보를 시점 기준 규칙으로 만들면 KOSPI를 넘는가 (읽기 전용 연구, 2026-12-27). 투자 권유가 아니다.

결과를 보고 고르지 않도록 규칙 세 개를 먼저 정했다. 모두 전월 말까지의 값만 쓰고 업종당 7종목이다.
  거래대금  업종 안 60거래일 평균 거래대금 상위
  6개월     업종 시총 상위 30종목 중 126거래일 수익률 상위
  12개월    업종 시총 상위 30종목 중 252거래일 수익률 상위
통과 = 2020-03~2023과 2024~ 두 구간 모두 CAGR > KOSPI.
업종 분류는 현재(stock_universe) 값이라 상장폐지 종목이 빠진다(후보에 유리한 쪽).

실행: venv/bin/python research/beat_market_pit_rules_20261227.py <sink_dir> <beat sink_dir> <시총상위 sink_dir>
"""
from __future__ import annotations

import inspect
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "research")]
from beat_market_pit_sector_20261227 import groups_before, usable_industries  # noqa: E402

TOP_N, POOL = 7, 30


def ranked_groups(rows, industry: dict[str, str], top_n: int = TOP_N, pool: int | None = None) -> dict:
    """(스냅샷일 YYYYMMDD, 종목, 시총, 점수) → {YYYY-MM-DD: {업종: 점수 상위 종목}}. pool이면 시총 상위 pool 안에서만."""
    grouped: dict[str, dict[str, list]] = {}
    for day, code, cap, score in rows:
        if code in industry and cap:
            iso = f"{day[:4]}-{day[4:6]}-{day[6:8]}"
            grouped.setdefault(iso, {}).setdefault(industry[code], []).append((float(cap), code, score))
    result: dict = {}
    for day, by in grouped.items():
        for name, members in by.items():
            members = sorted(members, key=lambda m: (-m[0], m[1]))[:pool]
            scored = [(float(s), code) for _, code, s in members if s is not None and s == s]
            if scored:
                result.setdefault(day, {})[name] = [code for _, code in sorted(scored, reverse=True)[:top_n]]
    return result


def main() -> int:
    sink, control, capsink = (Path(a).resolve() for a in sys.argv[1:4])
    sys.argv = [sys.argv[0], str(sink)]
    import beat_market_curves_20261227 as curves

    bc, saved, curves_seen = curves.prepare()
    import backtest_strategies.sector as sector
    import db_compat
    import numpy as np
    import pandas as pd

    conn = db_compat.connect_primary_db(timeout=900, readonly=True)
    try:
        def query(sql, params=()):
            return [tuple(r) for r in conn.execute(sql, params).fetchall()]

        industry = usable_industries(query("SELECT stock_code, sector_mid FROM stock_universe"))
        codes = sorted(industry)
        marks = ",".join("?" * len(codes))
        daily = pd.DataFrame(query(
            f"SELECT stock_code, bas_dt, change_pct, trade_amt, shares, close_price FROM stock_price_daily "
            f"WHERE bas_dt>='20181001' AND stock_code IN ({marks})", codes),
            columns=["code", "day", "chg", "amt", "shares", "close"]).drop_duplicates(["day", "code"])
        kospi = query("SELECT date::text, close FROM price_history WHERE stock_code='^KS11' AND close>0 "
                      "AND date::text>='2020-01-01' ORDER BY date")
    finally:
        conn.close()

    wide = {c: daily.pivot(index="day", columns="code", values=c).astype(float).sort_index()
            for c in ("chg", "amt", "shares", "close")}
    days = wide["chg"].index
    month_ends = [d for d, nxt in zip(days, list(days[1:]) + [None]) if d >= "20191101" and (nxt is None or nxt[:6] != d[:6])]
    print(f"일별 {len(daily):,}행 · 거래대금 있는 비율 {(daily['amt'] > 0).mean() * 100:.1f}% · 월말 {len(month_ends)}개", flush=True)
    # 등락률 누적(기업행위 단절 제외) — 상장 전 구간은 NaN으로 남겨 점수를 매기지 않는다
    chg = wide["chg"].where(wide["chg"].abs() <= 31) / 100
    listed = wide["close"].notna()
    level = np.log1p(chg.fillna(0)).cumsum().where(listed.cummax())
    cap = wide["shares"] * wide["close"]
    scores = {
        "거래대금": (wide["amt"].rolling(60, min_periods=40).mean(), None),
        "6개월": (level - level.shift(126), POOL),
        "12개월": (level - level.shift(252), POOL),
    }

    def snapshot_rows(score):
        for day in month_ends:
            for code, value in cap.loc[day].dropna().items():
                yield day, code, value, score.at[day, code]

    rules = {name: ranked_groups(snapshot_rows(score), industry, pool=pool) for name, (score, pool) in scores.items()}

    groups = bc._SECTOR_GROUPS
    original = dict(groups)

    def set_groups(by_industry: dict) -> None:
        groups.clear()
        groups.update({name: {"codes": list(c)} for name, c in by_industry.items()})

    source = inspect.getsource(sector.run_backtest_sector)
    loop = "        for i, trade_date in enumerate(trade_dates):\n"
    assert source.count(loop) == 1, "엔진 코드가 바뀜: 매매 루프를 찾지 못함"
    current: dict = {}
    sector.__dict__["_research_groups"] = lambda day: set_groups(groups_before(current, day))
    exec(compile(source.replace(loop, loop + "            _research_groups(trade_date)\n"), sector.__file__, "exec"),
         sector.__dict__)

    out = sink / "runs"
    out.mkdir(parents=True, exist_ok=True)
    for name, snapshots in rules.items():
        target = out / f"{name}.json"
        if not target.exists():
            current.clear()
            current.update(snapshots)
            names = {n for by in snapshots.values() for n in by}
            set_groups({n: sorted({c for by in snapshots.values() for c in by.get(n, [])}) for n in names})
            run = curves.collect(sector.__dict__["run_backtest_sector"], {}, name, saved, curves_seen)
            target.write_text(json.dumps(run, ensure_ascii=False, default=float))
        print(name, "완료", flush=True)
    groups.clear()
    groups.update(original)

    import backtest_equity
    import idle_cash_index_overlay_20261227 as ic
    from beat_market_trades_20261227 import round_trips

    k = pd.Series({pd.Timestamp(d): float(v) for d, v in kospi}).sort_index()

    def cagr(c: pd.Series) -> float:
        return ((c.iloc[-1] / c.iloc[0]) ** (365 / (c.index[-1] - c.index[0]).days) - 1) * 100

    spans = (("2020-03-02", "2023-12-31"), ("2024-01-01", "2026-12-22"), ("2020-03-02", "2026-12-22"))

    def line(label: str, curve: pd.Series) -> str:
        cells = [f"{cagr(curve.loc[a:b]):.1f} / {((curve.loc[a:b] / curve.loc[a:b].cummax() - 1).min()) * 100:.0f}"
                 for a, b in spans]
        years = sum((curve[str(y)].iloc[-1] / curve[str(y)].iloc[0]) > (k[str(y)].iloc[-1] / k[str(y)].iloc[0])
                    for y in range(2020, 2027))
        both = all(cagr(curve.loc[a:b]) > cagr(k.loc[a:b]) for a, b in spans[:2])
        return f"| {label} | " + " | ".join(cells) + f" | {years}/7 | {'통과' if both else '-'} |"

    lines = ["# 시점 기준 후보 규칙 (2026-12-27)", "", "CAGR% / MDD%. 투자 권유가 아니다.", "",
             "| 대상 | 2020-03~2023 | 2024~ | 전체 | KOSPI 넘은 해 | 두 구간 |", "|---|---:|---:|---:|---:|---|",
             line("KOSPI", k)]
    files = [("손으로 고른 목록(비교용, 사후 선정)", control / "runs" / "sector_focus.json"),
             ("시총 상위 7", capsink / "runs" / "sector_focus_pit.json")]
    files += [(name, out / f"{name}.json") for name in rules]
    excess = []
    conn = db_compat.connect_primary_db(timeout=900, readonly=True)
    try:
        for label, path in files:
            run = json.loads(path.read_text())
            trades = round_trips(run["trades"])
            curve = run["curve"]
            if len(curve) < 1000:  # sector 엔진은 곡선을 주지 않는다 — 거래+시세로 재구성
                curve = dict(backtest_equity.mtm_curve_from_trades(conn, trades, "2020-03-01", "2026-12-22", 1e8, 1e7))
            eq = pd.Series({pd.Timestamp(d): float(v) for d, v in curve.items()}).sort_index()
            eq = eq[eq.index.isin(k.index)]
            held = sorted({t["stock_code"] for t in trades})
            px = pd.DataFrame([tuple(r) for r in conn.execute(
                f"SELECT stock_code, date::text, close FROM price_history WHERE close>0 AND date::text>='2020-01-01' "
                f"AND stock_code IN ({','.join('?' * len(held))})", held).fetchall()], columns=["code", "date", "close"])
            px["date"] = pd.to_datetime(px["date"].str[:10])
            px = px.drop_duplicates(["date", "code"]).pivot(index="date", columns="code", values="close")
            overlay = pd.Series(ic.overlay(eq.to_numpy(float), ic.invested_series(trades, eq.index, px),
                                           k.reindex(eq.index).to_numpy(float), np.ones(len(eq), bool)), index=eq.index)
            lines += [line(label, eq), line(label + " + 남는 돈 KOSPI", overlay)]
            cells = []
            for part in (lambda d: d < "2024-01-01", lambda d: d >= "2024-01-01"):
                values = [t["profit_pct"] - (k.asof(pd.Timestamp(t["exit_date"])) / k.asof(pd.Timestamp(t["entry_date"])) - 1) * 100
                          for t in trades if part(t["entry_date"])]
                cells.append(f"{np.mean(values):+.2f} ({len(values)}건)" if values else "-")
            excess.append(f"| {label} | " + " | ".join(cells) + " |")
    finally:
        conn.close()
    lines += ["", "## 거래당 KOSPI 대비 초과(%p)", "", "| 대상 | 2020-03~2023 | 2024~ |", "|---|---:|---:|"] + excess
    text = "\n".join(lines) + "\n"
    (sink / "pit_rules.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())

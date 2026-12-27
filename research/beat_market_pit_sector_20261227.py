#!/usr/bin/env python3
"""sector_focus·golden_cross 의 '손으로 고른 종목 목록' 영향을 잰다 (읽기 전용 연구, 2026-12-27).

두 엔진은 `_SECTOR_GROUPS`(현재 시점에 사람이 고른 10테마 약 70종목)를 쓴다. 이 스크립트는
  · sector_focus : 후보를 '매월 말 업종별 시총 상위 7종목'으로 바꿔 다시 실행
  · golden_cross : 목록을 비우고(가점·섹터 필터 없음) 다시 실행
운영 코드는 바꾸지 않는다(이 프로세스에서만 바꿔 끼운다).
한계: 업종 분류는 현재(stock_universe) 값이고 상장폐지 종목은 분류가 없어 빠진다(후보에 유리한 쪽).

실행: venv/bin/python research/beat_market_pit_sector_20261227.py <sink_dir> <비교용 beat sink_dir>
"""
from __future__ import annotations

import inspect
import json
import os
import sys
from bisect import bisect_left
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "research")]
TOP_N = int(os.environ.get("PIT_TOP_N", "7"))  # 업종별 후보 수(민감도 확인용)
MIN_MEMBERS = 10


def usable_industries(rows, min_members: int = MIN_MEMBERS) -> dict[str, str]:
    """(종목코드, 업종) → 보통주만, 시장 소속부 표시·결측·종목이 적은 업종은 제외."""
    kept = {code: name for code, name in rows
            if name and name != "nan" and not name.endswith(("부", ")")) and code.endswith("0")}
    size: dict[str, int] = {}
    for name in kept.values():
        size[name] = size.get(name, 0) + 1
    return {code: name for code, name in kept.items() if size[name] >= min_members}


def pit_groups(rows, industry: dict[str, str], top_n: int = TOP_N) -> dict[str, dict[str, list[str]]]:
    """(스냅샷일 YYYYMMDD, 종목, 시총) → {YYYY-MM-DD: {업종: 시총 상위 종목}}."""
    grouped: dict[str, dict[str, list]] = {}
    for day, code, cap in rows:
        if code in industry and cap:
            iso = f"{day[:4]}-{day[4:6]}-{day[6:8]}"
            grouped.setdefault(iso, {}).setdefault(industry[code], []).append((float(cap), code))
    return {day: {name: [c for _, c in sorted(members, reverse=True)[:top_n]] for name, members in by.items()}
            for day, by in grouped.items()}


def groups_before(snapshots: dict, trade_date: str) -> dict:
    """거래일 '이전' 날짜의 가장 최근 스냅샷(당일 것은 쓰지 않는다)."""
    days = sorted(snapshots)
    k = bisect_left(days, trade_date)
    return snapshots[days[k - 1]] if k else {}


def main() -> int:
    sink, control = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    sys.argv = [sys.argv[0], str(sink)]
    import beat_market_curves_20261227 as curves

    bc, saved, curves_seen = curves.prepare()
    import backtest
    import backtest_strategies.sector as sector
    import db_compat
    import numpy as np
    import pandas as pd

    conn = db_compat.connect_primary_db(timeout=900, readonly=True)
    try:
        def query(sql, params=()):
            return [tuple(r) for r in conn.execute(sql, params).fetchall()]

        industry = usable_industries(query("SELECT stock_code, sector_mid FROM stock_universe"))
        month_ends = [r[0] for r in query("SELECT MAX(bas_dt) FROM stock_price_daily WHERE bas_dt>='20191101' "
                                          "GROUP BY substr(bas_dt,1,6) ORDER BY 1")]
        marks = ",".join("?" * len(month_ends))
        caps = query(f"SELECT bas_dt, stock_code, shares*close_price FROM stock_price_daily "
                     f"WHERE bas_dt IN ({marks}) AND shares>0 AND close_price>0", month_ends)
        kospi = query("SELECT date::text, close FROM price_history WHERE stock_code='^KS11' AND close>0 "
                      "AND date::text>='2020-01-01' ORDER BY date")
        snapshots = pit_groups(caps, industry)
        union = sorted({c for by in snapshots.values() for members in by.values() for c in members})
        marks = ",".join("?" * len(union))
        chg = query(f"SELECT stock_code, bas_dt, change_pct FROM stock_price_daily WHERE bas_dt>='20200101' "
                    f"AND stock_code IN ({marks})", union)
    finally:
        conn.close()

    groups = bc._SECTOR_GROUPS  # sector.py·golden_cross.py 가 같은 객체를 본다
    original = dict(groups)

    def set_groups(by_industry: dict) -> None:
        groups.clear()
        groups.update({name: {"codes": list(codes)} for name, codes in by_industry.items()})

    names = sorted({name for by in snapshots.values() for name in by})
    everyone = {name: sorted({c for by in snapshots.values() for c in by.get(name, [])}) for name in names}

    source = inspect.getsource(sector.run_backtest_sector)
    loop = "        for i, trade_date in enumerate(trade_dates):\n"
    assert source.count(loop) == 1, "엔진 코드가 바뀜: 매매 루프를 찾지 못함"
    patched_source = source.replace(loop, loop + "            _research_groups(trade_date)\n")
    sector.__dict__["_research_groups"] = lambda day: set_groups(groups_before(snapshots, day))
    exec(compile(patched_source, sector.__file__, "exec"), sector.__dict__)

    out = sink / "runs"
    out.mkdir(parents=True, exist_ok=True)
    jobs = [("sector_focus_pit", sector.__dict__["run_backtest_sector"], everyone),  # 시작 시 가격은 후보 전체를 읽는다
            ("golden_cross_nolist", backtest.run_backtest_golden_cross, {})]
    for name, fn, initial in jobs:
        target = out / f"{name}.json"
        if not target.exists():
            set_groups(initial)
            run = curves.collect(fn, {}, name, saved, curves_seen)
            target.write_text(json.dumps(run, ensure_ascii=False, default=float))
        print(name, "완료", flush=True)
    groups.clear()
    groups.update(original)

    # ---- 비교 ----
    import idle_cash_index_overlay_20261227 as ic
    from beat_market_trades_20261227 import round_trips

    k = pd.Series({pd.Timestamp(d): float(v) for d, v in kospi}).sort_index()
    ret = pd.DataFrame(chg, columns=["c", "d", "r"])
    ret["d"] = pd.to_datetime(ret["d"], format="%Y%m%d")
    ret = ret.drop_duplicates(["d", "c"]).pivot(index="d", columns="c", values="r").astype(float) / 100
    ret = ret.where(ret.abs() <= 0.31).reindex(k.index)
    weight = pd.DataFrame(False, index=ret.index, columns=ret.columns)
    for day in ret.index:
        members = [c for v in groups_before(snapshots, str(day.date())).values() for c in v]
        weight.loc[day, weight.columns.intersection(members)] = True
    basket = (1 + ret.where(weight).mean(axis=1).fillna(0)).cumprod()

    def line(label: str, curve: pd.Series) -> str:
        cells = []
        for a, b in (("2020-03-02", "2023-12-31"), ("2024-01-01", "2026-12-22"), ("2020-03-02", "2026-12-22")):
            c = curve.loc[a:b]
            years = (c.index[-1] - c.index[0]).days / 365
            cells.append(f"{((c.iloc[-1] / c.iloc[0]) ** (1 / years) - 1) * 100:.1f} / {((c / c.cummax() - 1).min()) * 100:.0f}")
        return f"| {label} | " + " | ".join(cells) + " |"

    lines = ["# 종목 목록의 영향 (2026-12-27)", "", "CAGR% / MDD%. 투자 권유가 아니다.", "",
             f"업종 {len(names)}개, 업종별 상위 {TOP_N}종목, 시점별 후보 연인원 {len(union)}종목.", "",
             "| 대상 | 2020-03~2023 | 2024~ | 전체 |", "|---|---:|---:|---:|",
             line("KOSPI", k), line("업종별 시총상위 바구니(동일비중, 보유만)", basket)]
    files = [("sector_focus · 손으로 고른 목록", control / "runs" / "sector_focus.json"),
             ("sector_focus · 시점별 업종 상위", out / "sector_focus_pit.json"),
             ("golden_cross · 목록 사용", control / "runs" / "golden_cross.json"),
             ("golden_cross · 목록 없음", out / "golden_cross_nolist.json")]
    conn = db_compat.connect_primary_db(timeout=900, readonly=True)
    try:
        import backtest_equity

        excess = []
        for label, path in files:
            run = json.loads(path.read_text())
            trades = round_trips(run["trades"])
            curve = run["curve"]
            if len(curve) < 1000:
                curve = dict(backtest_equity.mtm_curve_from_trades(conn, trades, "2020-03-01", "2026-12-22", 1e8, 1e7))
            eq = pd.Series({pd.Timestamp(d): float(v) for d, v in curve.items()}).sort_index()
            eq = eq[eq.index.isin(k.index)]
            codes = sorted({t["stock_code"] for t in trades})
            px = pd.DataFrame([tuple(r) for r in conn.execute(
                f"SELECT stock_code, date::text, close FROM price_history WHERE close>0 AND date::text>='2020-01-01' "
                f"AND stock_code IN ({','.join('?' * len(codes))})", codes).fetchall()], columns=["code", "date", "close"])
            px["date"] = pd.to_datetime(px["date"].str[:10])
            px = px.drop_duplicates(["date", "code"]).pivot(index="date", columns="code", values="close")
            invested = ic.invested_series(trades, eq.index, px)
            overlay = pd.Series(ic.overlay(eq.to_numpy(float), invested, k.reindex(eq.index).to_numpy(float),
                                           np.ones(len(eq), bool)), index=eq.index)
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
    (sink / "pit_sector.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())

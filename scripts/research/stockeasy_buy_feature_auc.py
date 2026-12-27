"""스탁이지 Peak·Momentum 매수 — 필요조건 후보 안에서 '실제로 산 종목'을 가르는 특징 탐색 (2026-10-27, 세션S).

매수일마다 필요조건 후보를 만들고(아래), 후보 각각의 특징을 그날까지의 데이터로 계산한다.
특징별로 '실제 매수 종목의 그날 후보 내 백분위'(100 = 최상위)를 모아 평균·중앙값·상위 25% 비율을 낸다.
50 근처면 구별력 없음. 순위 규칙 후보와 추가 필터 후보를 찾기 위한 탐색이며 규칙 확정이 아니다.

필요조건 후보(docs/STOCKEASY_RECONCILIATION_20261027.md 'Claude 검증 원장' 3절):
  공통: 보통주(stock_type='보통주'), 보유 중이 아님, 연동 ETF 후보(스탁이지 거래 ETF 48개 중 그 종목을 담은 ETF — 최신 구성
        스냅샷 ∪ 거래 매핑) 중 하나라도 종가 > 20일선(당일 포함)
  momentum: 종가 ≥ 20일선 × 0.97
  peak    : 종가 ≥ 직전 252거래일 최고 장중 고가(52주 신고가)
실적 특징은 보수적 공시 지연을 둔다: 1Q→5/20, 2Q→8/20, 3Q→11/20, 4Q→다음 해 3/31 이후에만 사용.
읽기 전용. 결과는 --out JSON.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from bisect import bisect_right
from collections import defaultdict
from datetime import date
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from db_compat import connect_primary_db  # noqa: E402
from ledger_reader import read_financials  # noqa: E402

ETF_DB = ROOT / "ETF_check" / "etf_check.db"
AVAIL = {1: (5, 20), 2: (8, 20), 3: (11, 20), 4: (3, 31)}


def available_on(y: int, q: int) -> str:
    m, d = AVAIL[q]
    return date(y + 1 if q == 4 else y, m, d).isoformat()


def pct_rank(vals: dict) -> dict:
    order = sorted(vals, key=vals.get)
    n = len(order)
    return {c: 100 * (k + 1) / n for k, c in enumerate(order)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--strategy", choices=["momentum", "peak", "momentum_v2"], required=True)
    ap.add_argument("--start", default="2025-07-01")
    ap.add_argument("--end", default="2026-10-23")
    ap.add_argument("--out", required=True)
    ap.add_argument("--dump", help="후보 행(date, code, hit, 특징)을 JSONL로 저장 — 기준값 조합 탐색용")
    a = ap.parse_args()
    dump = open(a.dump, "w", encoding="utf-8") if a.dump else None
    conn = connect_primary_db(readonly=True, timeout=300)
    try:
        trades = [json.loads(r[0]) for r in conn.execute(
            "SELECT raw_json FROM stockeasy_trade_history WHERE strategy=?", (a.strategy,)).fetchall()]
        all_trades = [json.loads(r[0]) for r in conn.execute("SELECT raw_json FROM stockeasy_trade_history").fetchall()]
        common = {r[0]: r[1] or "" for r in conn.execute(
            """SELECT stock_code, stock_name FROM stock_universe WHERE stock_type='보통주' AND stock_code ~ '^[0-9]{6}$'
               AND market IN ('KOSPI','KOSDAQ','유가증권','코스닥')""").fetchall()}
        cap = {r[0]: float(r[1] or 0) for r in conn.execute("SELECT stock_code, market_cap FROM stock_universe").fetchall()}
        sector = {r[0]: r[1] for r in conn.execute(
            "SELECT stock_code, sector_name FROM stockeasy_sector_membership WHERE sector_level='middle'").fetchall()}
        etfs = sorted({t["etf_code"] for t in all_trades if t.get("etf_code")})
        codes = sorted(set(common) | set(etfs))
        px = defaultdict(list)
        for k in range(0, len(codes), 100):
            chunk = codes[k:k + 100]
            for row in conn.execute(
                    f"SELECT stock_code, date, close, high, low, volume, inst_net_buy_amt, frn_net_buy_amt FROM price_history "
                    f"WHERE stock_code IN ({','.join('?' * len(chunk))}) AND close>0 AND date>='2024-05-01' ORDER BY stock_code, date",
                    chunk).fetchall():
                px[row[0]].append((str(row[1])[:10], float(row[2]), float(row[3] or row[2]), float(row[4] or row[2]),
                                   float(row[5] or 0), float(row[6] or 0), float(row[7] or 0)))
        fin = defaultdict(list)  # code -> [(avail, y, q, rev, op)]
        for r in read_financials(conn, year=2023, annual=False):
            code, y, q, rev, op = r[0], r[1], r[2], r[3], r[4]
            fin[code].append((available_on(int(y), int(q)), int(y), int(q), rev, op))
        for v in fin.values():
            v.sort()
    finally:
        conn.close()

    e = sqlite3.connect(f"file:{ETF_DB}?mode=ro", uri=True)
    stock_etfs = defaultdict(set)
    for etf in etfs:
        snap = e.execute("SELECT max(base_date) FROM etf_pdf_daily WHERE etf_ticker=?", (etf,)).fetchone()[0]
        if snap:
            for (code,) in e.execute("SELECT stock_ticker FROM etf_pdf_daily WHERE etf_ticker=? AND base_date=?", (etf, snap)):
                if code and len(code) == 6:
                    stock_etfs[code].add(etf)
    for t in all_trades:
        if t.get("etf_code"):
            stock_etfs[t["stock_code"]].add(t["etf_code"])
    dates = {c: [x[0] for x in s] for c, s in px.items()}

    def at(c, d):
        ds = dates.get(c)
        if not ds:
            return None
        i = bisect_right(ds, d) - 1
        return i if i >= 0 and ds[i] == d else None

    def sma(c, i, n=20):
        s = px[c]
        return sum(x[1] for x in s[i - n + 1:i + 1]) / n if i >= n - 1 else None

    held = defaultdict(list)
    buys = defaultdict(set)
    for t in trades:
        held[t["stock_code"]].append((t["buy_date"], t["transaction_date"][:10]))
        if a.start <= t["buy_date"] <= a.end:
            buys[t["buy_date"]].add(t["stock_code"])

    def fin_feats(c, d):
        rows = [r for r in fin.get(c, []) if r[0] <= d]
        if not rows:
            return {}
        _, y, q, rev, op = rows[-1]
        prev = {(r[1], r[2]): r for r in fin[c]}
        yo = prev.get((y - 1, q))
        pq = prev.get((y, q - 1) if q > 1 else (y - 1, 4))
        out = {}
        if yo and rev and yo[3]:
            out["rev_yoy"] = rev / yo[3] - 1
        if yo and op is not None and yo[4] is not None:
            out["op_yoy_diff"] = (op - yo[4]) / (abs(yo[4]) or 1)
            out["op_turnaround"] = float(op > 0 and yo[4] <= 0)
        if pq and op is not None and pq[4] is not None:
            out["op_qoq_diff"] = (op - pq[4]) / (abs(pq[4]) or 1)
        if rev and op is not None:
            out["op_margin"] = op / rev
        return out

    stats = defaultdict(list)   # feature -> 실제 매수의 후보 내 백분위
    n_cands, n_hit, n_miss_nc = [], 0, 0
    for d in sorted(buys):
        # 전 종목 RS 백분위(1·3·6·12개월)와 섹터 평균 ret20 순위
        rets = {k: {} for k in ("rs1", "rs3", "rs6", "rs12")}
        ret20 = {}
        for c in common:
            i = at(c, d)
            if i is None:
                continue
            cl = px[c][i][1]
            for k, n in (("rs1", 21), ("rs3", 63), ("rs6", 126), ("rs12", 252)):
                if i >= n:
                    rets[k][c] = cl / px[c][i - n][1] - 1
            if i >= 20:
                ret20[c] = cl / px[c][i - 20][1] - 1
        rsp = {k: pct_rank(v) for k, v in rets.items()}
        by_sec = defaultdict(list)
        for c, v in ret20.items():
            if sector.get(c):
                by_sec[sector[c]].append(v)
        sec_avg = {s: mean(v) for s, v in by_sec.items() if len(v) >= 3}
        sec_rank = pct_rank(sec_avg)
        etf_ret20 = {}
        for x in etfs:
            j = at(x, d)
            if j is not None and j >= 20:
                etf_ret20[x] = px[x][j][1] / px[x][j - 20][1] - 1
        etf_rank = pct_rank(etf_ret20)
        cands = {}
        for c in common:
            i = at(c, d)
            if i is None or i < 252 or any(b < d <= s for b, s in held[c]):
                continue
            s = px[c]
            m20 = sma(c, i)
            ok_etf = [x for x in stock_etfs.get(c, ()) if (j := at(x, d)) is not None and j >= 19 and px[x][j][1] > sma(x, j)]
            if not ok_etf:
                continue
            if a.strategy.startswith("momentum"):
                if s[i][1] < m20 * 0.97:
                    continue
            else:
                if s[i][1] < max(x[2] for x in s[i - 252:i]):
                    continue
            vols = [x[4] for x in s]
            f = {"rs1": rsp["rs1"].get(c), "rs3": rsp["rs3"].get(c), "rs6": rsp["rs6"].get(c), "rs12": rsp["rs12"].get(c),
                 "sector_ret20_rank": sec_rank.get(sector.get(c)), "etf_ret20_rank_best": max(etf_rank.get(x, 0) for x in ok_etf),
                 "n_etf_ok": len(ok_etf), "cap": cap.get(c), "tv": s[i][1] * vols[i],
                 "tv20": sum(s[k][1] * vols[k] for k in range(i - 19, i + 1)) / 20,
                 "vol_ratio": vols[i] / (sum(vols[i - 20:i]) / 20 or 1),
                 "ret1": s[i][1] / s[i - 1][1] - 1, "ret5": s[i][1] / s[i - 5][1] - 1,
                 "near_52w": s[i][1] / max(x[2] for x in s[i - 252:i]),
                 "above_ma20": s[i][1] / m20 - 1, "ma5_gt_ma20": float(sma(c, i, 5) > m20),
                 "ma20_gt_ma60": float(m20 > sma(c, i, 60)),
                 "inst5": sum(x[5] for x in s[i - 4:i + 1]), "frn5": sum(x[6] for x in s[i - 4:i + 1]),
                 "inst_frn5": sum(x[5] + x[6] for x in s[i - 4:i + 1]),
                 "close_pos_in_day": (s[i][1] - s[i][3]) / ((s[i][2] - s[i][3]) or 1)}
            f.update(fin_feats(c, d))
            cands[c] = f
        hit = buys[d] & set(cands)
        if dump:
            for c, f in cands.items():
                dump.write(json.dumps({"date": d, "code": c, "hit": c in hit, **f}, ensure_ascii=False) + "\n")
        n_miss_nc += len(buys[d] - set(cands))
        n_hit += len(hit)
        n_cands.append(len(cands))
        if not hit:
            continue
        keys = {k for f in cands.values() for k in f}
        for k in keys:
            vals = {c: f[k] for c, f in cands.items() if f.get(k) is not None}
            if len(vals) < 3:
                continue
            pr = pct_rank(vals)
            for c in hit:
                if c in pr:
                    stats[k].append(pr[c])
    res = {"strategy": a.strategy, "buy_days": len(buys), "hits_in_candidates": n_hit, "buys_failing_necessary": n_miss_nc,
           "candidates_per_buy_day_median": median(n_cands) if n_cands else None,
           "features": {k: {"n": len(v), "mean_pct": round(mean(v), 1), "median_pct": round(median(v), 1),
                            "share_top25": round(100 * sum(x >= 75 for x in v) / len(v), 1),
                            "share_bottom25": round(100 * sum(x <= 25 for x in v) / len(v), 1)}
                        for k, v in sorted(stats.items(), key=lambda kv: -abs(mean(kv[1]) - 50))}}
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    if dump:
        dump.close()


if __name__ == "__main__":
    main()

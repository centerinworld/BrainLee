"""스탁이지와 같은 정의의 시장 지표 — RS(종합·섹터·지수), 시장신호(브레드스·ADR·신고저), 52주 신고가, 분산일·FTD 상태 (2026-10-28, 세션S).

정의 출처: 스탁이지 공식 가이드(research_outputs/stockeasy_guides/guide_*_20261028.txt), 운영자 블로그·카페(docs/TREND_FOLLOWING_PLAYBOOK_KKANGTO.md),
그리고 사이트 원본(research_outputs/stockeasy_site_daily/<날짜>/)과의 숫자 대조(scripts/research/validate_stockeasy_metrics.py).
  RS(12개월): 12개월을 분기(63거래일)로 끊어 수익률 계산, 최근 분기 2배 가중 합 → 전 종목 대비 백분위 0~99.99
  RS_1M·2M·3M·6M: 오늘 종가 / 21·42·63·126거래일 전 종가 → 백분위
  섹터·지수 RS: 구성 종목 수익률을 시총 가중 평균한 값을 같은 '전 종목 분포'에 놓은 백분위
  52주 신고가: 종가가 최근 1년(252거래일) 종가 최고치 이상(종가 기준). 저변동성 횡보(60일 ATR% < 2 AND 일수익률 σ < 1%) 제외, 유효 봉 40개 미만이면 미적용
  분산일·FTD: 오닐/IBD(운영자 블로그 224450652708·224369300389)
가격은 price_history + 확정 주식 수 변동 계수(stockeasy_rules.adjust_prices — 원가격 끊김이 있을 때만)로 수정주가화한다.
운영 DB 읽기 전용.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict

import stockeasy_rules as R

Q = 63            # 분기 = 63거래일
WINDOWS = {"rs_1m": 21, "rs_2m": 42, "rs_3m": 63, "rs_6m": 126}


def load_universe(conn) -> dict[str, dict]:
    """KOSPI·KOSDAQ 상장 주권(ETF·ETN·리츠·스팩 제외). 사이트 종합 RS 모집단(2026-10-28 2,585종목)에 맞춘다."""
    rows = conn.execute(
        """SELECT stock_code, stock_name, market, market_cap, COALESCE(secugrp_nm,''), COALESCE(stock_type,'')
           FROM stock_universe WHERE stock_code ~ '^[0-9]{5}[0-9A-Z]$' AND market IN ('KOSPI','KOSDAQ','유가증권','코스닥')""").fetchall()
    out = {}
    for code, name, mkt, cap, grp, typ in rows:
        name = name or ""
        if grp and grp not in ("주권", "외국주권", "주식예탁증권"):
            continue
        if "스팩" in name or name.endswith("리츠"):
            continue
        out[code] = {"name": name, "market": "KOSPI" if mkt in ("KOSPI", "유가증권") else "KOSDAQ",
                     "cap": float(cap or 0), "type": typ}
    return out


def load_prices(conn, codes, since: str) -> dict[str, list[tuple]]:
    """{code: [(date, open, high, low, close, volume)]} 수정주가."""
    codes = list(codes)
    raw = defaultdict(list)
    for k in range(0, len(codes), 100):
        chunk = codes[k:k + 100]
        for row in conn.execute(
                f"""SELECT stock_code, date, open, high, low, close, volume FROM price_history
                    WHERE stock_code IN ({','.join('?' * len(chunk))}) AND close>0 AND date>=? ORDER BY stock_code, date""",
                chunk + [since]).fetchall():
            raw[row[0]].append((str(row[1])[:10], *(float(x or row[5]) for x in row[2:6]), float(row[6] or 0)))
    factors = R.load_price_factors(conn, raw.keys(), True)
    out = {}
    for code, s in raw.items():
        dedup = {x[0]: x for x in s}
        s = [dedup[d] for d in sorted(dedup)]
        f = factors.get(code)
        if f:
            ds = [x[0] for x in s]
            closes = [x[4] for x in s]
            cols = [R.adjust_prices(ds, [x[j] for x in s], f, ref=closes) for j in (1, 2, 3, 4)]
            s = [(s[i][0], cols[0][i], cols[1][i], cols[2][i], cols[3][i], s[i][5]) for i in range(len(s))]
        out[code] = s
    return out


def _idx(dates: list[str], day: str) -> int | None:
    i = bisect_right(dates, day) - 1
    return i if i >= 0 and dates[i] == day else None


def percentile(values: dict[str, float]) -> dict[str, float]:
    """전 종목 분포 백분위 0~99.99 (같은 값은 같은 점수)."""
    base = sorted(values.values())
    n = len(base)
    if n < 2:
        return {k: 50.0 for k in values}
    return {k: round(99.99 * bisect_left(base, v) / (n - 1), 2) for k, v in values.items()}


def place(base_sorted: list[float], v: float) -> float:
    return round(99.99 * bisect_left(base_sorted, v) / (len(base_sorted) - 1), 2)


def returns_at(s: list[tuple], i: int) -> dict[str, float]:
    cl = [x[4] for x in s]
    out = {}
    for k, n in WINDOWS.items():
        if i >= n and cl[i - n]:
            out[k] = cl[i] / cl[i - n] - 1
    if i >= 4 * Q:
        qs = [cl[i - Q * k] / cl[i - Q * (k + 1)] - 1 for k in range(4)]
        out["rs"] = 2 * qs[0] + qs[1] + qs[2] + qs[3]
    return out


def rs_table(prices: dict, universe: dict, day: str, sectors: dict[str, str] | None = None,
             indices: dict[str, list[tuple]] | None = None) -> dict:
    """day 기준 종합 RS. sectors={code: 섹터명}이면 섹터 RS(시총 가중), indices={'KOSPI': 지수 일봉}이면 지수 RS."""
    raw = defaultdict(dict)
    for code in universe:
        s = prices.get(code)
        if not s:
            continue
        i = _idx([x[0] for x in s], day)
        if i is None:
            continue
        for k, v in returns_at(s, i).items():
            raw[k][code] = v
    pct = {k: percentile(v) for k, v in raw.items()}
    stocks = {}
    for code in universe:
        if code in raw.get("rs", {}) or code in raw.get("rs_1m", {}):
            stocks[code] = {k: pct[k].get(code) for k in ("rs", "rs_1m", "rs_2m", "rs_3m", "rs_6m")}
    bases = {k: sorted(v.values()) for k, v in raw.items()}
    out = {"date": day, "count": len(stocks), "stocks": stocks}
    if sectors:
        groups = defaultdict(list)
        for code, sec in sectors.items():
            if code in stocks and universe.get(code, {}).get("cap"):
                groups[sec].append(code)
        sec_out = {}
        for sec, codes in groups.items():
            w = sum(universe[c]["cap"] for c in codes)
            row = {"stock_count": len(codes)}
            for k in ("rs", "rs_1m", "rs_2m", "rs_3m", "rs_6m"):
                vs = [(raw[k][c], universe[c]["cap"]) for c in codes if c in raw.get(k, {})]
                if vs and w:
                    ret = sum(v * cap for v, cap in vs) / sum(cap for _, cap in vs)
                    row[k] = place(bases[k], ret)
                    row["return_" + k.replace("rs_", "").replace("rs", "12m")] = round(ret, 4)
            sec_out[sec] = row
        out["sectors"] = sec_out
    if indices:
        ix_out = {}
        for name, s in indices.items():
            i = _idx([x[0] for x in s], day)
            if i is None:
                continue
            ix_out[name] = {k: place(bases[k], v) for k, v in returns_at(s, i).items() if k in bases}
        out["indices"] = ix_out
    return out


def market_monitor(prices: dict, universe: dict, day: str) -> dict:
    """시장신호: 20/200일선 아래 비율, 52주 신고가·신저가(종가 기준) 수·비율, Breadth, ADR(20일 상승/하락 종목 수 비)."""
    n = below20 = below200 = hi = lo = 0
    n20 = n200 = 0
    adv = defaultdict(lambda: [0, 0])
    for code, meta in universe.items():
        s = prices.get(code)
        if not s:
            continue
        ds = [x[0] for x in s]
        i = _idx(ds, day)
        if i is None:
            continue
        cl = [x[4] for x in s]
        n += 1
        if i >= 19:
            n20 += 1
            below20 += cl[i] < sum(cl[i - 19:i + 1]) / 20
        if i >= 199:
            n200 += 1
            below200 += cl[i] < sum(cl[i - 199:i + 1]) / 200
        if i >= 252:
            # 2026-11-29 실측(validate_stockeasy_metrics.py): 저변동성 횡보 제외 없이는
            # 51건(사이트 15건)으로 과대집계됐다. new_highs()가 이미 쓰는 같은 제외 규칙을
            # 여기도 적용하니 17건으로 좁혀짐(사이트와 동일 정의로 통일). 신저가 쪽은
            # 공식 가이드가 이 제외를 "52주 신고가"에만 적용한다고 명시해 그대로 둔다.
            if cl[i] >= max(cl[i - 252:i]) and not low_volatility(s, i):
                hi += 1
            lo += cl[i] <= min(cl[i - 252:i])
        for k in range(max(1, i - 19), i + 1):
            a = adv[meta["market"]]
            if cl[k] > cl[k - 1]:
                a[0] += 1
            elif cl[k] < cl[k - 1]:
                a[1] += 1
    return {"date": day, "count": n,
            "20down_ratio": round(below20 / n20, 4) if n20 else None,
            "200down_ratio": round(below200 / n200, 4) if n200 else None,
            "52W_High_count": hi, "52W_High_ratio": round(hi / n, 3) if n else None,
            "52W_Low_count": lo, "52W_Low_ratio": round(lo / n, 3) if n else None,
            "52W_Breadth": hi - lo,
            "ADR(KOSPI)": round(100 * adv["KOSPI"][0] / adv["KOSPI"][1], 2) if adv["KOSPI"][1] else None,
            "ADR(KOSDAQ)": round(100 * adv["KOSDAQ"][0] / adv["KOSDAQ"][1], 2) if adv["KOSDAQ"][1] else None}


def low_volatility(s: list[tuple], i: int) -> bool:
    """공식 가이드 저변동성 횡보 제외: 60거래일 ATR% < 2 AND 일수익률 표준편차 < 1%. 유효 봉 40개 미만이면 False."""
    lo_i = max(1, i - 59)
    if i - lo_i + 1 < 40:
        return False
    trs, rets = [], []
    for k in range(lo_i, i + 1):
        _, o, h, l_, c, _v = s[k]
        pc = s[k - 1][4]
        trs.append(max(h - l_, abs(h - pc), abs(l_ - pc)) / c * 100)
        rets.append(c / pc - 1)
    m = sum(rets) / len(rets)
    sd = (sum((x - m) ** 2 for x in rets) / (len(rets) - 1)) ** 0.5 * 100
    return sum(trs) / len(trs) < 2 and sd < 1


def new_highs(prices: dict, universe: dict, day: str, rs: dict | None = None) -> list[dict]:
    """종가 기준 52주 신고가(저변동성 제외). 당일 등락률 내림차순."""
    out = []
    for code, meta in universe.items():
        s = prices.get(code)
        if not s:
            continue
        i = _idx([x[0] for x in s], day)
        if i is None or i < 252:
            continue
        cl = [x[4] for x in s]
        if cl[i] < max(cl[i - 252:i]) or low_volatility(s, i):
            continue
        _, o, h, l_, c, v = s[i]
        out.append({"stock_code": code, "stock_name": meta["name"], "market": meta["market"], "close": c,
                    "change_pct": round(100 * (c / cl[i - 1] - 1), 2), "market_cap": meta["cap"],
                    "trade_value_eok": round(c * v / 1e8, 1), "open": o, "high": h, "low": l_,
                    "rs": (rs or {}).get(code, {}).get("rs"), "above_prior_high": c >= max(x[2] for x in s[i - 252:i])})
    out.sort(key=lambda r: -r["change_pct"])
    return out


def ftd_state(index_series: list[tuple], dist_n: int = 5, dd_pct: float = 99, ftd_pct: float = 1.25,
              ftd_vol: bool = True, ftd_min_day: int = 4) -> dict[str, dict]:
    """지수 일봉 [(date, close, volume)] → {date: {state, dist_count, rally_day}} (IBD 규칙).
    분산일: 지수 −0.2% 초과 하락 + 거래량 증가, 25거래일 경과 또는 그날 종가 대비 +5% 반등 시 소멸, FTD 시 0.
    조정 진입: 유효 분산일 ≥ dist_n 또는 고점 대비 ≤ −dd_pct%. FTD: 조정 저점 이후 Day ≥ ftd_min_day에 +ftd_pct% 이상(ftd_vol이면 거래량 증가).
    FTD 이후 조정 저점을 다시 깨면 조정 복귀."""
    state, out, dist, high = "UP", {}, [], index_series[0][1]
    low_i = day1 = corr_low = None
    for i in range(1, len(index_series)):
        d, c, v = index_series[i]
        pc, pv = index_series[i - 1][1], index_series[i - 1][2]
        r = c / pc - 1
        if state == "UP":
            if corr_low is not None and c < corr_low:
                state, low_i, day1, dist = "CORR", i, None, []
            else:
                high = max(high, c)
                if r < -0.002 and v > pv:
                    dist.append((i, c))
                dist = [(k, kc) for k, kc in dist if i - k < 25 and c / kc - 1 < 0.05]
                if len(dist) >= dist_n or c / high - 1 <= -dd_pct / 100:
                    state, low_i, day1, dist, corr_low = "CORR", i, None, [], None
        else:
            if c < index_series[low_i][1]:
                low_i, day1 = i, None
            else:
                if day1 is None and r > 0:
                    day1 = i
                if day1 is not None and i - day1 + 1 >= ftd_min_day and r >= ftd_pct / 100 and (not ftd_vol or v > pv):
                    state, high, dist, corr_low = "UP", c, [], index_series[low_i][1]
        out[d] = {"state": state, "dist_count": len(dist),
                  "rally_day": (i - day1 + 1) if state == "CORR" and day1 is not None else None}
    return out


def breakout_watch(prices: dict, universe: dict, day: str, rs: dict, min_rs: float = 70, min_tv_eok: float = 70,
                   max_gap_pct: float = 15.0, max_breakout_pct: float = 3.5) -> list[dict]:
    """돌파워치(신고가 후보) — 사이트 화면(2026-10-28 '신고가 후보') 역산 정의.
    기준가 = 직전 252거래일 장중 고가 최고치. 거리 = 현재가 대비 비율((기준가−현재가)/현재가, 돌파 시 (현재가−기준가)/현재가).
    상태: 돌파성공(종가 > 기준가) / 터치 후 밀림(장중 고가 ≥ 기준가, 종가 < 기준가) / 임박(≤1.5%) / 근접(≤6%) / 관찰(≤max_gap_pct).
    10/28 대조: 사이트 13종목 중 12종목 같은 상태로 포함(HMM은 RS 차이로 누락).
    대상: RS(12개월) ≥ min_rs, 당일 거래대금 ≥ min_tv_eok억(사이트 13종목의 최저값 RS 70·거래대금 71억에서 추정 — 일별 원본으로 계속 보정)."""
    out = []
    for code, meta in universe.items():
        s = prices.get(code)
        r = (rs or {}).get(code) or {}
        if not s or (r.get("rs") or 0) < min_rs:
            continue
        i = _idx([x[0] for x in s], day)
        if i is None or i < 252:
            continue
        _, o, h, l_, c, v = s[i]
        tv = c * v / 1e8
        if tv < min_tv_eok:
            continue
        ref = max(x[2] for x in s[i - 252:i])
        if c > ref:
            state, gap = "돌파성공", (c - ref) / c * 100
            if gap > max_breakout_pct:
                continue  # 이미 멀리 달아난 종목은 후보가 아니라 52주 신고가 목록 쪽(사이트 돌파성공 최대 2.93%, 2026-10-28)
        else:
            gap = (ref - c) / c * 100
            if h >= ref:
                state = "터치 후 밀림"
            elif gap <= 1.5:
                state = "임박"
            elif gap <= 6:
                state = "근접"
            elif gap <= max_gap_pct:
                state = "관찰"
            else:
                continue
        vols = [x[5] * x[4] for x in s[i - 20:i]]
        atr = sum(max(s[k][2] - s[k][3], abs(s[k][2] - s[k - 1][4]), abs(s[k][3] - s[k - 1][4])) / s[k][4]
                  for k in range(i - 19, i + 1)) / 20 * 100
        out.append({"stock_code": code, "stock_name": meta["name"], "market": meta["market"], "state": state,
                    "gap_pct": round(gap, 2), "close": c, "ref_high": ref, "change_pct": round(100 * (c / s[i - 1][4] - 1), 2),
                    "trade_value_eok": round(tv, 1), "tv_vs_20d": round(c * v / (sum(vols) / 20 or 1), 2),
                    "atr_pct": round(atr, 2), "rs": r.get("rs"), "rs_1m": r.get("rs_1m")})
    order = {"돌파성공": 0, "터치 후 밀림": 1, "임박": 2, "근접": 3, "관찰": 4}
    out.sort(key=lambda x: (order[x["state"]], x["gap_pct"]))
    return out


def etf_signals(etf_prices: dict[str, list[tuple]], names: dict[str, str], day: str, stock_rs_bases: dict | None = None) -> list[dict]:
    """ETF 섹터 신호 — 사이트 'ETF 섹터' 화면의 포지션(유지/이탈 n일) = 종가가 당일 포함 20일선 위/아래에 연속 머문 일수,
    이격률 = 종가/20일선 − 1 (2026-10-28 KODEX AI반도체TOP2플러스 사이트 '이탈 14일' = 계산 '이탈 14일' 일치)."""
    out = []
    for code, s in etf_prices.items():
        i = _idx([x[0] for x in s], day)
        if i is None or i < 39:
            continue
        cl = [x[4] for x in s]
        above = [cl[k] > sum(cl[k - 19:k + 1]) / 20 for k in range(19, i + 1)]
        cur, n = above[-1], 0
        for a in reversed(above):
            if a != cur:
                break
            n += 1
        ma = sum(cl[i - 19:i + 1]) / 20
        row = {"etf_code": code, "etf_name": names.get(code, code), "signal": "유지" if cur else "이탈", "days": n,
               "gap_pct": round(100 * (cl[i] / ma - 1), 2), "change_pct": round(100 * (cl[i] / cl[i - 1] - 1), 2)}
        if stock_rs_bases:
            r = returns_at(s, i)
            row.update({k: place(stock_rs_bases[k], v) for k, v in r.items() if k in stock_rs_bases})
        out.append(row)
    out.sort(key=lambda x: -x["change_pct"])
    return out

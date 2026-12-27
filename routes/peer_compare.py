"""
routes/peer_compare.py — 동종기업(유사기업) 비교 API

  GET /api/peer-compare/compare?codes=290550,094970,054040
      → 종목별 기본정보/밸류에이션/재무추이/매출구성비 + 상대 저평가 판정

데이터 소스:
  - stock_universe        : 시가총액/PER/PBR/ROE/ROA
  - financial_data(연간)   : 매출/영업이익/순이익/자산/자본 추이(최근 5개년)
  - company_product_mix    : DART 사업보고서 '매출 및 수주상황' 기반 품목별 매출구성비
                              (collectors/dart_product_mix_collector.py로 수집)
"""
from __future__ import annotations

import logging
import re
import statistics
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Query, HTTPException

from db_compat import connect_primary_db

logger = logging.getLogger(__name__)
router = APIRouter()

MAX_PEERS = 6


# ── 비교 지표 카탈로그 ───────────────────────────────────────────────
# better: 'low'(낮을수록 유리) / 'high'(높을수록 유리) / None(정보성, 우열 표시 안 함)
METRIC_CATALOG: list[dict] = [
    {"key": 'per', "label": 'PER (KRX 공시)', "group": '밸류에이션', "unit": 'x', "better": 'low', "default": True, "desc": "KRX 제공 PER(직전 사업연도 EPS 기준). 최근 4분기 기준은 'TTM PER'. 적자(음수)는 제외"},
    {"key": 'pbr', "label": 'PBR', "group": '밸류에이션', "unit": 'x', "better": 'low', "default": True, "desc": '주가 ÷ 주당순자산'},
    {"key": 'ttm_per', "label": 'TTM PER', "group": '밸류에이션', "unit": 'x', "better": 'low', "default": False, "desc": '시가총액 ÷ 최근 4분기 순이익 (적자는 제외)'},
    {"key": 'fwd_per', "label": '선행 PER (추정실적)', "group": '밸류에이션', "unit": 'x', "better": 'low', "default": False, "desc": '현재가 ÷ 가장 가까운 추정연도 EPS (KIS 종목추정실적, 커버 종목만)'},
    {"key": 'ev_ebitda', "label": 'EV/EBITDA (추정, KIS)', "group": '밸류에이션', "unit": 'x', "better": 'low', "default": False, "desc": 'KIS 추정실적 제공값 (KIS 기준 시점의 주가 사용)'},
    {"key": 'psr', "label": 'PSR (시총/매출)', "group": '밸류에이션', "unit": 'x', "better": 'low', "default": False, "desc": '시가총액 ÷ 최근 연간 매출'},
    {"key": 'ttm_psr', "label": 'TTM PSR', "group": '밸류에이션', "unit": 'x', "better": 'low', "default": False, "desc": '시가총액 ÷ 최근 4분기 매출'},
    {"key": 'div_yield', "label": '배당수익률', "group": '밸류에이션', "unit": '%', "better": 'high', "default": False, "desc": '최근 연간 주당배당금 ÷ 현재가'},
    {"key": 'tp_upside', "label": '목표주가 대비 상승여력', "group": '컨센서스', "unit": '%', "better": 'high', "default": True, "desc": "(최근 90일 증권사별 최신 목표주가 평균 ÷ 현재가 − 1). 한경컨센서스 기준, 리포트 없으면 '-'"},
    {"key": 'tp_avg', "label": '평균 목표주가', "group": '컨센서스', "unit": '원', "better": None, "default": False, "desc": '최근 90일 증권사별 최신 목표주가 평균'},
    {"key": 'tp_high', "label": '최고 목표주가', "group": '컨센서스', "unit": '원', "better": None, "default": False, "desc": ''},
    {"key": 'tp_low', "label": '최저 목표주가', "group": '컨센서스', "unit": '원', "better": None, "default": False, "desc": ''},
    {"key": 'tp_latest_date', "label": '최근 목표주가 보고서 날짜', "group": '컨센서스', "unit": 'text', "better": None, "default": False, "desc": '반영된 가장 최근 증권사 보고서 날짜 (오래됐으면 상승여력 해석 주의)'},
    {"key": 'tp_count', "label": '목표주가 제시 증권사 수', "group": '컨센서스', "unit": '곳', "better": None, "default": False, "desc": '많을수록 컨센서스 신뢰도가 높음'},
    {"key": 'op_margin', "label": '영업이익률 (연간)', "group": '수익성·이익률', "unit": '%', "better": 'high', "default": True, "desc": '최근 연간 영업이익 ÷ 매출'},
    {"key": 'net_margin', "label": '순이익률 (연간)', "group": '수익성·이익률', "unit": '%', "better": 'high', "default": True, "desc": '최근 연간 순이익 ÷ 매출'},
    {"key": 'ttm_opm', "label": 'TTM 영업이익률', "group": '수익성·이익률', "unit": '%', "better": 'high', "default": True, "desc": '최근 연속 4분기 영업이익 ÷ 매출'},
    {"key": 'ttm_net_margin', "label": 'TTM 순이익률', "group": '수익성·이익률', "unit": '%', "better": 'high', "default": False, "desc": ''},
    {"key": 'op_margin_chg', "label": '영업이익률 변화 (전년 대비)', "group": '수익성·이익률', "unit": '%p', "better": 'high', "default": False, "desc": '최근 연간 영업이익률 − 직전 연도 영업이익률 (%p)'},
    {"key": 'roe', "label": 'ROE', "group": '수익성·이익률', "unit": '%', "better": 'high', "default": True, "desc": ''},
    {"key": 'roa', "label": 'ROA', "group": '수익성·이익률', "unit": '%', "better": 'high', "default": False, "desc": ''},
    {"key": 'rev_growth', "label": '매출 성장률 (연간 YoY)', "group": '성장성·이익증가율', "unit": '%', "better": 'high', "default": True, "desc": ''},
    {"key": 'op_growth', "label": '영업이익 증가율 (연간 YoY)', "group": '성장성·이익증가율', "unit": '%', "better": 'high', "default": True, "desc": '직전 연도 영업이익이 흑자일 때만 계산'},
    {"key": 'ni_growth', "label": '순이익 증가율 (연간 YoY)', "group": '성장성·이익증가율', "unit": '%', "better": 'high', "default": True, "desc": '직전 연도 순이익이 흑자일 때만 계산'},
    {"key": 'ttm_rev_growth', "label": 'TTM 매출 성장률', "group": '성장성·이익증가율', "unit": '%', "better": 'high', "default": True, "desc": '최근 4분기 매출 ÷ 직전 4분기 − 1'},
    {"key": 'ttm_op_growth', "label": 'TTM 영업이익 증가율', "group": '성장성·이익증가율', "unit": '%', "better": 'high', "default": True, "desc": '직전 4분기 영업이익이 흑자일 때만 계산'},
    {"key": 'ttm_ni_growth', "label": 'TTM 순이익 증가율', "group": '성장성·이익증가율', "unit": '%', "better": 'high', "default": False, "desc": '직전 4분기 순이익이 흑자일 때만 계산'},
    {"key": 'q_rev_yoy', "label": '최근 분기 매출 YoY', "group": '성장성·이익증가율', "unit": '%', "better": 'high', "default": False, "desc": '가장 최근 분기 vs 전년 동기'},
    {"key": 'q_op_yoy', "label": '최근 분기 영업이익 YoY', "group": '성장성·이익증가율', "unit": '%', "better": 'high', "default": False, "desc": '전년 동기가 흑자일 때만 계산'},
    {"key": 'q_ni_yoy', "label": '최근 분기 순이익 YoY', "group": '성장성·이익증가율', "unit": '%', "better": 'high', "default": False, "desc": '전년 동기가 흑자일 때만 계산'},
    {"key": 'rev_cagr_3y', "label": '매출 3년 CAGR', "group": '성장성·이익증가율', "unit": '%', "better": 'high', "default": False, "desc": '연간 매출의 3개 연도 연평균 성장률'},
    {"key": 'op_cagr_3y', "label": '영업이익 3년 CAGR', "group": '성장성·이익증가율', "unit": '%', "better": 'high', "default": False, "desc": '양(+)의 영업이익일 때만'},
    {"key": 'ni_cagr_3y', "label": '순이익 3년 CAGR', "group": '성장성·이익증가율', "unit": '%', "better": 'high', "default": False, "desc": '양(+)의 순이익일 때만'},
    {"key": 'fwd_rev_growth', "label": '추정 매출 성장률', "group": '성장성·이익증가율', "unit": '%', "better": 'high', "default": False, "desc": 'KIS 추정실적 (가장 가까운 추정연도)'},
    {"key": 'fwd_op_growth', "label": '추정 영업이익 증가율', "group": '성장성·이익증가율', "unit": '%', "better": 'high', "default": False, "desc": 'KIS 추정실적 (가장 가까운 추정연도)'},
    {"key": 'fwd_ni_growth', "label": '추정 순이익 증가율', "group": '성장성·이익증가율', "unit": '%', "better": 'high', "default": False, "desc": 'KIS 추정실적 (가장 가까운 추정연도)'},
    {"key": 'fwd_eps_growth', "label": '추정 EPS 증가율', "group": '성장성·이익증가율', "unit": '%', "better": 'high', "default": False, "desc": 'KIS 추정실적 (가장 가까운 추정연도)'},
    {"key": 'ttm_revenue', "label": 'TTM 매출', "group": 'TTM(최근 4분기)', "unit": '억', "better": None, "default": False, "desc": '최근 연속 4개 분기 매출 합 (종목 상세 화면과 같은 연결 우선 기준)'},
    {"key": 'ttm_op', "label": 'TTM 영업이익', "group": 'TTM(최근 4분기)', "unit": '억', "better": None, "default": False, "desc": ''},
    {"key": 'ttm_ni', "label": 'TTM 순이익', "group": 'TTM(최근 4분기)', "unit": '억', "better": None, "default": False, "desc": ''},
    {"key": 'ttm_period', "label": 'TTM 기준 기간', "group": 'TTM(최근 4분기)', "unit": 'text', "better": None, "default": False, "desc": '종목 간 기준 분기가 다를 수 있음'},
    {"key": 'debt_ratio', "label": '부채비율', "group": '안정성', "unit": '%', "better": 'low', "default": False, "desc": '총부채 ÷ 자본총계 (최근 연간)'},
    {"key": 'ret_1m', "label": '1개월 수익률', "group": '주가 흐름', "unit": '%', "better": None, "default": False, "desc": ''},
    {"key": 'ret_3m', "label": '3개월 수익률', "group": '주가 흐름', "unit": '%', "better": None, "default": False, "desc": ''},
    {"key": 'ret_6m', "label": '6개월 수익률', "group": '주가 흐름', "unit": '%', "better": None, "default": False, "desc": ''},
    {"key": 'ret_12m', "label": '12개월 수익률', "group": '주가 흐름', "unit": '%', "better": None, "default": False, "desc": ''},
    {"key": 'hi52_gap', "label": '52주 고점 대비', "group": '주가 흐름', "unit": '%', "better": None, "default": False, "desc": '현재가 ÷ 52주 최고 종가 − 1 (0에 가까울수록 고점 근처)'},
    {"key": 'market_cap', "label": '시가총액', "group": '규모', "unit": '억', "better": None, "default": False, "desc": ''},
    {"key": 'current_price', "label": '현재가', "group": '규모', "unit": '원', "better": None, "default": False, "desc": ''},
]
TARGET_WINDOW_DAYS = 90


def _pct(a, b):
    """a/b - 1 in percent, None if not computable."""
    if a is None or b in (None, 0):
        return None
    return round((a / b - 1.0) * 100.0, 2)


def _ratio(a, b, scale=1.0):
    if a is None or b in (None, 0):
        return None
    return round(a / b * scale, 2)


def _cagr(cur, base, years) -> Optional[float]:
    """연평균 성장률(%). 시작·끝 모두 양수일 때만."""
    if cur is None or base is None or years <= 0 or cur <= 0 or base <= 0:
        return None
    return round(((cur / base) ** (1.0 / years) - 1.0) * 100.0, 2)


def quarter_yoy(quarters: list[dict]) -> dict:
    """가장 최근 분기 vs 전년 동일 분기(같은 보고 기준 행에서). 전년 값이 양수일 때만 영업·순이익 증가율 계산."""
    out = {"q_rev_yoy": None, "q_op_yoy": None, "q_ni_yoy": None}
    if not quarters:
        return out
    cur = quarters[0]
    prev = next((r for r in quarters[1:] if int(r["year"]) == int(cur["year"]) - 1
                 and int(r["quarter"]) == int(cur["quarter"])), None)
    if not prev:
        return out
    for key, col in (("q_rev_yoy", "revenue"), ("q_op_yoy", "operating_profit"), ("q_ni_yoy", "net_income")):
        c, p = cur.get(col), prev.get(col)
        if c is not None and p is not None and p > 0:
            out[key] = _pct(float(c), float(p))
    return out


def consensus_target_stats(rows: list[tuple], price: Optional[float], today: Optional[date] = None,
                           window_days: int = TARGET_WINDOW_DAYS) -> dict:
    """rows: (securities_firm, report_date 'YYYY-MM-DD', target_price). 증권사별 최신 날짜 1건, 최근 window_days일.

    · 증권사명이 빈 행은 서로 다른 증권사를 구분할 수 없어 제외한다.
    · 같은 증권사·같은 날짜에 여러 건이면 평균(조회 순서와 무관하게 결정적).
    · tp_latest_date: 반영된 가장 최근 보고서 날짜(오래된 목표주가를 눈으로 알아보도록 함).
    """
    today = today or date.today()
    cutoff = (today - timedelta(days=window_days)).isoformat()
    by_firm_day: dict[tuple[str, str], list[float]] = defaultdict(list)
    for firm, rdate, tp in rows:
        key = re.sub(r"\s+", "", str(firm or ""))
        rd = str(rdate)[:10]
        if not key or tp is None or float(tp) <= 0 or rd < cutoff:
            continue
        by_firm_day[(key, rd)].append(float(tp))
    latest: dict[str, tuple[str, float]] = {}
    for (key, rd), vals in sorted(by_firm_day.items()):
        latest[key] = (rd, sum(vals) / len(vals))                     # 날짜 오름차순이라 마지막이 최신
    tps = [v[1] for v in latest.values()]
    if not tps:
        return {"tp_avg": None, "tp_high": None, "tp_low": None, "tp_count": 0, "tp_upside": None,
                "tp_latest_date": None}
    avg = sum(tps) / len(tps)
    return {"tp_avg": round(avg), "tp_high": round(max(tps)), "tp_low": round(min(tps)), "tp_count": len(tps),
            "tp_upside": _pct(avg, price) if price else None,
            "tp_latest_date": max(v[0] for v in latest.values())}


def price_flow_metrics(series: list[tuple], price: Optional[float]) -> dict:
    """series: (date 'YYYY-MM-DD', close) ascending. 거래일 오프셋이 아닌 달력일 기준(가장 가까운 과거 종가)."""
    out = {"ret_1m": None, "ret_3m": None, "ret_6m": None, "ret_12m": None, "hi52_gap": None}
    if not series or not price:
        return out
    last_d = datetime.strptime(str(series[-1][0])[:10], "%Y-%m-%d").date()

    def close_on_or_before(days: int):
        target = (last_d - timedelta(days=days)).isoformat()
        prev = None
        for d, c in series:
            if str(d)[:10] <= target:
                prev = c
            else:
                break
        return prev

    for key, days in (("ret_1m", 30), ("ret_3m", 91), ("ret_6m", 182), ("ret_12m", 365)):
        out[key] = _pct(price, close_on_or_before(days))
    w52 = [c for d, c in series if str(d)[:10] >= (last_d - timedelta(days=365)).isoformat() and c]
    out["hi52_gap"] = _pct(price, max(w52)) if w52 else None
    return out


def ttm_metrics(quarters: list[dict], market_cap_억: Optional[float]) -> dict:
    """quarters: 최신순 분기 행(year, quarter, revenue, operating_profit, net_income; 원 단위).

    연속 4분기가 아니거나 값이 비면 해당 TTM은 None(다른 기준을 섞지 않는다). 직전 4분기(5~8번째)와 비교해 성장률 계산.
    """
    keys = ("ttm_revenue", "ttm_op", "ttm_ni", "ttm_opm", "ttm_net_margin", "ttm_per", "ttm_psr",
            "ttm_rev_growth", "ttm_op_growth", "ttm_ni_growth", "ttm_period")
    out = {k: None for k in keys}

    def window(rows):
        if len(rows) != 4:
            return None
        idx = [int(r["year"]) * 4 + int(r["quarter"]) for r in rows]
        if idx != [idx[0] - i for i in range(4)]:            # 최신순 연속 4분기
            return None
        if any(r.get(k) is None for r in rows for k in ("revenue", "operating_profit", "net_income")):
            return None
        return {"rev": sum(float(r["revenue"]) for r in rows),
                "op": sum(float(r["operating_profit"]) for r in rows),
                "ni": sum(float(r["net_income"]) for r in rows)}

    cur = window(quarters[:4])
    if not cur:
        return out
    prev = window(quarters[4:8])
    first, last = quarters[3], quarters[0]
    out["ttm_period"] = f"{int(first['year'])}Q{int(first['quarter'])}~{int(last['year'])}Q{int(last['quarter'])}"
    out["ttm_revenue"] = round(cur["rev"] / 1e8, 1)
    out["ttm_op"] = round(cur["op"] / 1e8, 1)
    out["ttm_ni"] = round(cur["ni"] / 1e8, 1)
    out["ttm_opm"] = _ratio(cur["op"], cur["rev"], 100.0) if cur["rev"] > 0 else None
    out["ttm_net_margin"] = _ratio(cur["ni"], cur["rev"], 100.0) if cur["rev"] > 0 else None
    mc = (market_cap_억 or 0) * 1e8
    out["ttm_per"] = round(mc / cur["ni"], 2) if mc and cur["ni"] > 0 else None
    out["ttm_psr"] = round(mc / cur["rev"], 2) if mc and cur["rev"] > 0 else None
    if prev:
        out["ttm_rev_growth"] = _pct(cur["rev"], prev["rev"]) if prev["rev"] > 0 else None
        out["ttm_op_growth"] = _pct(cur["op"], prev["op"]) if prev["op"] > 0 else None
        out["ttm_ni_growth"] = _pct(cur["ni"], prev["ni"]) if prev["ni"] > 0 else None
    return out


def compute_metrics(*, price, uni: dict, annual: list[dict], fwd_rows: list[dict],
                    targets: list[tuple], series: list[tuple], today: Optional[date] = None,
                    quarters: Optional[list[dict]] = None) -> dict:
    """한 종목의 비교 지표 전체. 값 없으면 None. annual: 최신 연도 마지막(오름차순)."""
    m: dict = {k["key"]: None for k in METRIC_CATALOG}
    per, pbr = uni.get("per"), uni.get("pbr")
    m["per"] = per if per is not None and per > 0 else None
    m["pbr"] = pbr if pbr is not None and pbr > 0 else None
    m["roe"], m["roa"] = uni.get("roe"), uni.get("roa")
    m["market_cap"], m["current_price"] = uni.get("market_cap"), price

    cur = annual[-1] if annual else None
    prev = annual[-2] if len(annual) >= 2 else None
    consecutive = bool(cur and prev and cur.get("year") is not None and prev.get("year") is not None
                       and int(cur["year"]) == int(prev["year"]) + 1)
    if cur:
        rev, op, ni = cur.get("revenue"), cur.get("operating_profit"), cur.get("net_income")
        pos_rev = rev is not None and rev > 0
        m["op_margin"] = _ratio(op, rev, 100.0) if pos_rev and op is not None else None
        m["net_margin"] = _ratio(ni, rev, 100.0) if pos_rev and ni is not None else None
        eq, liab, assets = cur.get("total_equity"), cur.get("total_liabilities"), cur.get("total_assets")
        m["debt_ratio"] = _ratio(liab, eq, 100.0) if eq and eq > 0 and liab is not None else None
        # ROE/ROA: 선택된 연간 재무(최신 연도) 기준. 자본·자산이 양수일 때만, 없으면 KRX 제공값으로 대체
        roe_a = _ratio(ni, eq, 100.0) if ni is not None and eq and eq > 0 else None
        roa_a = _ratio(ni, assets, 100.0) if ni is not None and assets and assets > 0 else None
        m["roe"] = roe_a            # 연간 재무로 계산 불가면 비움 — KRX 값으로 조용히 대체하지 않는다(기준·시점 불명)
        m["roa"] = roa_a
        mc_won = (uni.get("market_cap") or 0) * 1e8
        m["psr"] = _ratio(mc_won, rev) if pos_rev and mc_won else None
        dps = cur.get("dps")
        m["div_yield"] = _ratio(dps, price, 100.0) if dps is not None and dps >= 0 and price else None
    if consecutive:
        if prev.get("revenue") and prev["revenue"] > 0 and cur.get("revenue") is not None:
            m["rev_growth"] = _pct(cur["revenue"], prev["revenue"])
        if prev.get("operating_profit") and prev["operating_profit"] > 0 and cur.get("operating_profit") is not None:
            m["op_growth"] = _pct(cur["operating_profit"], prev["operating_profit"])
        if prev.get("net_income") and prev["net_income"] > 0 and cur.get("net_income") is not None:
            m["ni_growth"] = _pct(cur["net_income"], prev["net_income"])
        if prev.get("revenue") and prev["revenue"] > 0 and prev.get("operating_profit") is not None \
                and cur.get("revenue") and cur["revenue"] > 0 and cur.get("operating_profit") is not None:
            m["op_margin_chg"] = round(cur["operating_profit"] / cur["revenue"] * 100.0
                                       - prev["operating_profit"] / prev["revenue"] * 100.0, 2)
    if len(annual) >= 4 and cur and annual[-4].get("year") is not None and cur.get("year") is not None \
            and int(cur["year"]) - int(annual[-4]["year"]) == 3:
        base = annual[-4]
        m["rev_cagr_3y"] = _cagr(cur.get("revenue"), base.get("revenue"), 3)
        m["op_cagr_3y"] = _cagr(cur.get("operating_profit"), base.get("operating_profit"), 3)
        m["ni_cagr_3y"] = _cagr(cur.get("net_income"), base.get("net_income"), 3)

    this_year = (today or date.today()).year
    est = [r for r in fwd_rows if r.get("is_estimate") and re.match(r"^\d{4}", str(r.get("period") or ""))
           and int(str(r["period"])[:4]) >= this_year]            # 이미 지난 연도의 추정치는 선행지표에 쓰지 않는다
    if est:
        f = sorted(est, key=lambda r: str(r.get("period")))[0]
        eps = f.get("eps_원")
        m["fwd_per"] = round(price / eps, 2) if price and eps and eps > 0 else None
        m["ev_ebitda"] = f.get("ev_ebitda") if f.get("ev_ebitda") and f["ev_ebitda"] > 0 else None
        m["fwd_rev_growth"] = f.get("revenue_growth_pct")
        m["fwd_op_growth"] = f.get("operating_profit_growth_pct")
        m["fwd_ni_growth"] = f.get("net_income_growth_pct")
        m["fwd_eps_growth"] = f.get("eps_growth_pct")

    m.update(ttm_metrics(quarters or [], uni.get("market_cap")))
    m.update(quarter_yoy(quarters or []))
    m.update(consensus_target_stats(targets, price, today))
    m.update(price_flow_metrics(series, price))
    return m


def _num(v):
    return None if v is None else round(float(v), 4)


@router.get("/compare")
def compare_peers(codes: str = Query(..., description="쉼표구분 종목코드 (2~6개)")):
    stock_codes = [c.strip() for c in codes.split(",") if c.strip()]
    if len(stock_codes) < 2:
        raise HTTPException(status_code=400, detail="비교할 종목을 2개 이상 입력해주세요.")
    if len(stock_codes) > MAX_PEERS:
        raise HTTPException(status_code=400, detail=f"최대 {MAX_PEERS}개까지 비교할 수 있습니다.")

    conn = connect_primary_db(readonly=True)
    conn.row_factory = None
    import sqlite3
    conn.row_factory = sqlite3.Row

    companies = []
    for code in stock_codes:
        row = conn.execute(
            """SELECT stock_code, stock_name, market, sector_large, sector_mid,
                      market_cap, per, pbr, roe, roa, shares_issued
               FROM stock_universe WHERE stock_code=?
               ORDER BY updated_at DESC, id DESC LIMIT 1""",
            (code,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"종목코드 {code}를 찾을 수 없습니다.")

        # 가격은 품질 게이트(canonical_price_history_v, return_usable=1)를 통과한 행만 쓴다(격리·정지·잠정 행 제외).
        px_since = (date.today() - timedelta(days=380)).isoformat()
        try:
            from signal_data_gate import read_prices_failclosed
            gate = read_prices_failclosed(conn, code, px_since, date.today().isoformat(), fields=("date", "close"))
            series = [(str(r[0])[:10], float(r[1])) for r in gate.rows if r[1] and float(r[1]) > 0]
        except Exception as exc:  # 게이트를 못 읽으면 가격 지표를 비운다(원본 가격으로 대체하지 않음)
            logger.warning("[peer-compare] %s 가격 게이트 조회 실패: %s", code, exc)
            series = []
        price_row = {"close": series[-1][1], "date": series[-1][0]} if series else None

        # 최근 5개년 연간 재무 추이 — 연도별로 한 기준(연결 우선)을 고르되, 기준이 MIXED 이면 성장·변화 지표를 비운다.
        annual_basis = "CFS"
        try:
            from signal_data_gate import read_series_preferred
            annual_basis, _ann = read_series_preferred(
                conn, code, is_annual=True, limit=6,
                columns=("revenue", "operating_profit", "net_income", "total_assets", "total_equity",
                         "total_liabilities", "dps", "eps", "bps", "roe"))
            fin_rows = list(_ann)[:5]   # 최신 연도 값이 비어 있어도 그대로 노출(None) — 오래된 연도로 대체하지 않는다
        except Exception as exc:
            logger.warning("[peer-compare] %s 연간 재무 조회 실패: %s", code, exc)
            fin_rows = []
        def _eok(v):
            return None if v is None else _num(float(v) / 1e8)

        shown_rows = fin_rows[:1] if str(annual_basis).upper() == "MIXED" else fin_rows   # 기준이 섞이면 최신 연도만 노출
        trend = [
            {
                "year": r["year"],
                "revenue_억": _eok(r["revenue"]),
                "operating_profit_억": _eok(r["operating_profit"]),
                "net_income_억": _eok(r["net_income"]),
                "total_assets_억": _eok(r["total_assets"]),
                "total_equity_억": _eok(r["total_equity"]),
            }
            for r in reversed(shown_rows)
        ]
        latest = trend[-1] if trend else None
        annual = [
            {"year": r["year"], "revenue": r["revenue"], "operating_profit": r["operating_profit"],
             "net_income": r["net_income"], "total_equity": r["total_equity"], "total_assets": r["total_assets"],
             "total_liabilities": r["total_liabilities"], "dps": r["dps"], "roe": r["roe"]}
            for r in reversed(fin_rows)
        ]
        if str(annual_basis).upper() == "MIXED":
            annual = annual[-1:]     # 연결/별도가 섞인 연간 계열: 최신 연도 값만 쓰고 성장·변화·CAGR 은 비운다

        # 비교 지표용 추가 데이터: 추정실적(KIS) / 한경 컨센서스 목표주가 / 최근 1년 종가
        fwd_rows = [dict(r) for r in conn.execute(
            """SELECT period, is_estimate, revenue_growth_pct, operating_profit_growth_pct,
                      net_income_growth_pct, eps_growth_pct, eps_원, ev_ebitda
               FROM forward_estimates WHERE stock_code=? ORDER BY period""", (code,)).fetchall()]
        tp_since = (date.today() - timedelta(days=TARGET_WINDOW_DAYS + 5)).isoformat()
        targets = [(r["securities_firm"], r["report_date"], r["target_price"]) for r in conn.execute(
            """SELECT securities_firm, report_date, target_price FROM consensus_targets
               WHERE stock_code=? AND target_price>0 AND report_date>=?""", (code, tp_since)).fetchall()]
        quarters: list[dict] = []
        quarter_basis = None
        try:
            from signal_data_gate import read_series_preferred
            _basis, quarters = read_series_preferred(
                conn, code, is_annual=False, limit=8, columns=("revenue", "operating_profit", "net_income"))
            quarter_basis = str(_basis).upper()
            if str(_basis).upper() == "MIXED":
                quarters = []   # 연결/별도가 섞인 분기 계열은 TTM·YoY에 쓰지 않는다(기준 혼합 방지)
        except Exception as exc:  # TTM 없이도 나머지 지표는 보여준다
            logger.warning("[peer-compare] %s TTM 분기 조회 실패: %s", code, exc)
        metrics = compute_metrics(
            price=price_row["close"] if price_row else None,
            uni={"per": row["per"], "pbr": row["pbr"], "roe": row["roe"], "roa": row["roa"],
                 "market_cap": row["market_cap"]},
            annual=annual, fwd_rows=fwd_rows, targets=targets, series=series, quarters=quarters)

        # 매출 구성비 (최신 연도)
        mix_year_row = conn.execute(
            "SELECT MAX(year) AS y FROM company_product_mix WHERE stock_code=?", (code,)
        ).fetchone()
        mix_year = mix_year_row["y"] if mix_year_row else None
        product_mix = []
        if mix_year:
            mix_rows = conn.execute(
                """SELECT category, product_name, revenue_krw, revenue_pct
                   FROM company_product_mix
                   WHERE stock_code=? AND year=?
                   ORDER BY revenue_pct DESC""",
                (code, mix_year),
            ).fetchall()
            product_mix = [
                {
                    "category": r["category"],
                    "product_name": r["product_name"],
                    "revenue_억": (None if r["revenue_krw"] is None else _num(r["revenue_krw"] / 1e8)),
                    "revenue_pct": _num(r["revenue_pct"]),
                }
                for r in mix_rows
            ]

        companies.append({
            "stock_code": row["stock_code"],
            "stock_name": row["stock_name"],
            "market": row["market"],
            "sector_large": row["sector_large"],
            "sector_mid": row["sector_mid"],
            "market_cap_억": _num(row["market_cap"]),
            "per": _num(row["per"]),
            "pbr": _num(row["pbr"]),
            "roe": _num(metrics.get("roe")),          # 연간 재무 기준으로 계산한 값(없으면 KRX 값) — metrics 와 동일
            "roa": _num(metrics.get("roa")),
            "current_price": price_row["close"] if price_row else None,
            "price_date": price_row["date"] if price_row else None,
            "financial_trend": trend,
            "latest_annual": latest,
            "annual_basis": str(annual_basis).upper(),
            "quarter_basis": quarter_basis,                 # TTM·분기 YoY 에 쓰인 재무 기준(CFS/OFS/MIXED=TTM 제외)
            "product_mix_year": mix_year,
            "product_mix": product_mix,
            "metrics": metrics,
        })

    conn.close()

    _attach_valuation_verdict(companies)

    return {"companies": companies, "metric_catalog": METRIC_CATALOG}


@router.get("/metric-catalog")
def metric_catalog():
    """비교 가능한 지표 목록(기본 선택 포함)."""
    return {"metric_catalog": METRIC_CATALOG}


def _attach_valuation_verdict(companies: list[dict]) -> None:
    """PER/PBR/ROE 상대비교로 간단한 저평가/고평가 판정 부여 (참고용, 투자권유 아님)."""
    valid = [c for c in companies if c["per"] is not None and c["pbr"] is not None and c["per"] > 0 and c["pbr"] > 0]
    if len(valid) < 2:
        for c in companies:
            c["valuation_verdict"] = None
            c["valuation_score"] = None
        return

    pers = sorted(c["per"] for c in valid)
    pbrs = sorted(c["pbr"] for c in valid)
    roes = [c["roe"] for c in valid if c["roe"] is not None]

    def _rank_pct(sorted_vals, v):
        # 값이 작을수록(저PER/저PBR) 좋은 순위 → 0(가장 저평가)~1(가장 고평가)
        n = len(sorted_vals)
        if n <= 1:
            return 0.5
        idx = sorted_vals.index(v)
        return idx / (n - 1)

    for c in companies:
        if c not in valid:
            c["valuation_verdict"] = "밸류에이션 데이터 부족"
            c["valuation_score"] = None
            continue
        per_rank = _rank_pct(pers, c["per"])       # 낮을수록 저평가
        pbr_rank = _rank_pct(pbrs, c["pbr"])        # 낮을수록 저평가
        roe_avg = sum(roes) / len(roes) if roes else 0
        roe_bonus = 0.0
        if c["roe"] is not None and roes:
            # ROE가 평균보다 높으면 저평가 판정에 가산점(수익성 대비 저평가 가능성)
            roe_bonus = max(-0.15, min(0.15, (c["roe"] - roe_avg) / max(abs(roe_avg), 1) * 0.15))
        score = (1 - ((per_rank + pbr_rank) / 2)) + roe_bonus  # 높을수록 상대적 저평가
        score = round(max(0.0, min(1.0, score)), 3)
        c["valuation_score"] = score
        if score >= 0.66:
            c["valuation_verdict"] = "peer 대비 상대적 저평가"
        elif score <= 0.34:
            c["valuation_verdict"] = "peer 대비 상대적 고평가"
        else:
            c["valuation_verdict"] = "peer 대비 중간 수준"

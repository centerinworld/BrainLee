"""스탁이지 정의 시장 지표 API — scripts/ops/build_stockeasy_metrics.py 사전계산 파일 제공 (2026-10-28, 세션S).

GET /api/se-metrics/summary          기준일·지수 RS·FTD 상태·최근 시장신호 1일
GET /api/se-metrics/rs               종목 RS 목록 (q=종목명/코드, sector=대섹터, mid=중섹터, min_rs, min_cap(억), limit)
GET /api/se-metrics/sectors          대섹터·중섹터 RS (시총 가중)
GET /api/se-metrics/market-monitor   최근 30거래일 시장신호(20/200일선 아래 비율·52주 신고/신저·Breadth·ADR)
GET /api/se-metrics/new-high         종가 52주 신고가(저변동성 제외)
GET /api/se-metrics/breakout-watch   돌파워치(신고가 후보: 돌파성공·터치 후 밀림·임박·근접·관찰)
GET /api/se-metrics/etf-signals      ETF 20일선 유지/이탈 일수·이격률·RS
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query

router = APIRouter()
DIR = Path(__file__).resolve().parents[1] / "data_cache" / "se_metrics"


@lru_cache(maxsize=4)
def _load(day: str, mtime: float) -> dict:
    return json.loads((DIR / f"{day}.json").read_text(encoding="utf-8"))


def _latest(date: str | None = None) -> dict:
    try:
        day = date or json.loads((DIR / "latest.json").read_text())["date"]
        f = DIR / f"{day}.json"
        return _load(day, f.stat().st_mtime)
    except FileNotFoundError:
        raise HTTPException(404, "스탁이지 지표 사전계산 파일 없음 — scripts/ops/build_stockeasy_metrics.py 실행 필요")


@router.get("/summary")
def summary(date: str | None = None):
    d = _latest(date)
    return {"date": d["date"], "built_at": d["built_at"], "definition": d["definition"],
            "index_rs": d["rs"].get("indices"), "ftd": d.get("ftd"),
            "market_monitor": (d.get("market_monitor") or [None])[-1], "stock_count": d["rs"]["count"],
            "new_high_count": len(d.get("new_high") or [])}


@router.get("/rs")
def rs(q: str = "", sector: str = "", mid: str = "", min_rs: float = 0, min_cap: float = 0,
       limit: int = Query(300, le=3000), date: str | None = None):
    d = _latest(date)
    rows = d["rs"]["stocks"]
    if q:
        rows = [r for r in rows if q in r["stock_name"] or q in r["stock_code"]]
    if sector:
        rows = [r for r in rows if r.get("major") == sector]
    if mid:
        rows = [r for r in rows if r.get("mid") == mid]
    rows = [r for r in rows if (r.get("rs") or 0) >= min_rs and (r.get("market_cap") or 0) >= min_cap]
    return {"date": d["date"], "count": len(rows), "index_rs": d["rs"].get("indices"), "rows": rows[:limit]}


@router.get("/sectors")
def sectors(date: str | None = None):
    d = _latest(date)
    def rows(m):
        return sorted(({"sector_name": k, **v} for k, v in (m or {}).items()), key=lambda r: -(r.get("rs") or 0))
    return {"date": d["date"], "major": rows(d.get("sector_rs_major")), "mid": rows(d.get("sector_rs_mid"))}


@router.get("/market-monitor")
def market_monitor(date: str | None = None):
    d = _latest(date)
    return {"date": d["date"], "ftd": d.get("ftd"), "rows": d.get("market_monitor") or []}


@router.get("/new-high")
def new_high(min_cap: float = 0, date: str | None = None):
    d = _latest(date)
    rows = [r for r in (d.get("new_high") or []) if (r.get("market_cap") or 0) >= min_cap]
    return {"date": d["date"], "count": len(rows), "rows": rows}


@router.get("/breakout-watch")
def breakout_watch(state: str = "", date: str | None = None):
    d = _latest(date)
    rows = [r for r in (d.get("breakout_watch") or []) if not state or r["state"] == state]
    return {"date": d["date"], "count": len(rows), "rows": rows}


@router.get("/etf-signals")
def etf_signals(signal: str = "", q: str = "", date: str | None = None):
    d = _latest(date)
    rows = [r for r in (d.get("etf_signals") or []) if (not signal or r["signal"] == signal) and (not q or q in r["etf_name"])]
    return {"date": d["date"], "count": len(rows), "rows": rows}

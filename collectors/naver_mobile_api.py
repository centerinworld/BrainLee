"""collectors/naver_mobile_api.py — 네이버 증권 모바일 JSON API (2026-11-21)

2026-11 네이버가 finance.naver.com 의 정적 HTML(sise_market_sum, item/main, frgn, investorDealTrendDay 등)을
stock.naver.com 클라이언트 렌더링으로 바꿔 HTML 스크래퍼가 모두 빈 결과를 냈다. 같은 데이터를 m.stock.naver.com JSON API 로 받는다.

  get_integration(code)            종목 PER/EPS/PBR/BPS/추정PER/배당수익률/시총/52주 고저/외인소진율
  get_market_value_page(market,..) 시가총액순 종목 목록(종가·등락률·거래량·거래대금(백만원)·시총(억원))
  get_all_market_value(market)     위 목록 전 페이지
  get_stock_trend(code, n)         종목 일별 외국인/기관/개인 순매수 수량·외인보유율
  get_index_trend(index_code)      지수(KOSPI/KOSDAQ) 최근 거래일 개인/외국인/기관 순매수(억원)

모든 함수는 실패 시 빈 값(None/[])을 돌려주고 호출자가 폴백을 이어가게 한다(예외를 밖으로 내지 않음).
"""
from __future__ import annotations

import logging
import random
import re
import time
from typing import Optional

import requests

logger = logging.getLogger(__name__)

BASE = "https://m.stock.naver.com/api"
HEADERS = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"}
TIMEOUT = 15
PAGE_SIZE = 100          # API 상한 100 초과 시 400
_NUM = re.compile(r"[-+]?\d[\d,]*\.?\d*")
_HANGUL_UNIT = {"조": 1e12, "억": 1e8, "만": 1e4}


def to_num(s) -> Optional[float]:
    """'5.69배' '31,809원' '+15,381' '-2.5%' 'N/A' → float/None."""
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return float(s)
    t = str(s).strip()
    if not t or t.upper() in ("N/A", "-", "--"):
        return None
    m = _NUM.search(t.replace(" ", ""))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


def hangul_to_eok(s) -> Optional[float]:
    """'1,057조 5,918억' → 10,575,918 (억원)."""
    if not s:
        return None
    total = 0.0
    found = False
    for num, unit in re.findall(r"([\d,]+(?:\.\d+)?)\s*([조억만])", str(s)):
        total += float(num.replace(",", "")) * _HANGUL_UNIT[unit]
        found = True
    return round(total / 1e8, 1) if found else None


def _get(path: str, params: Optional[dict] = None, retries: int = 2):
    last = None
    for i in range(retries + 1):
        try:
            r = requests.get(BASE + path, params=params, headers=HEADERS, timeout=TIMEOUT)
            if r.status_code == 200:
                return r.json()
            last = f"HTTP {r.status_code}"
            if r.status_code in (400, 404):
                break
            if r.status_code == 429:
                try:
                    time.sleep(min(float(r.headers.get("Retry-After", "2")), 10.0))
                except ValueError:
                    time.sleep(2.0)
        except Exception as exc:  # noqa: BLE001
            last = repr(exc)[:120]
        time.sleep(0.4 * (i + 1) + random.random() * 0.2)
    logger.warning("[naver-mobile] %s 실패: %s", path, last)
    return None


def parse_integration(d: dict) -> dict:
    d = d if isinstance(d, dict) else {}
    infos = d.get("totalInfos")
    info = {x.get("code"): x.get("value") for x in (infos if isinstance(infos, list) else []) if isinstance(x, dict)}
    return {
        "code": d.get("itemCode"), "name": d.get("stockName"),
        "per": to_num(info.get("per")), "eps": to_num(info.get("eps")),
        "pbr": to_num(info.get("pbr")), "bps": to_num(info.get("bps")),
        "cns_per": to_num(info.get("cnsPer")), "cns_eps": to_num(info.get("cnsEps")),
        "dividend_yield": to_num(info.get("dividendYieldRatio")), "dps": to_num(info.get("dividend")),
        "market_cap_억": hangul_to_eok(info.get("marketValue")),
        "foreign_rate": to_num(info.get("foreignRate")),
        "high52": to_num(info.get("highPriceOf52Weeks")), "low52": to_num(info.get("lowPriceOf52Weeks")),
    }


def get_integration(code: str) -> Optional[dict]:
    if not (code and re.fullmatch(r"[0-9A-Z]{6}", code)):
        return None
    d = _get(f"/stock/{code}/integration")
    return parse_integration(d) if isinstance(d, dict) else None


def parse_market_value_stocks(stocks: list) -> list[dict]:
    out = []
    for s in stocks if isinstance(stocks, list) else []:
        if not isinstance(s, dict):
            continue
        code = s.get("itemCode")
        if not code:
            continue
        out.append({
            "code": code, "name": s.get("stockName"),
            "close": to_num(s.get("closePriceRaw") if s.get("closePriceRaw") is not None else s.get("closePrice")),
            "change_rate": to_num(s.get("fluctuationsRatio")),
            "volume": to_num(s.get("accumulatedTradingVolumeRaw") if s.get("accumulatedTradingVolumeRaw") is not None
                             else s.get("accumulatedTradingVolume")),
            "trading_value": to_num(s.get("accumulatedTradingValue")),      # 백만원
            "market_cap": to_num(s.get("marketValue")),                    # 억원
            "stop_type": (s.get("tradeStopType") or {}).get("name") if isinstance(s.get("tradeStopType"), dict) else None,
        })
    return out


def get_market_value_page(market: str, page: int = 1, page_size: int = PAGE_SIZE) -> tuple[list[dict], int]:
    """(rows, totalCount). market: KOSPI|KOSDAQ."""
    d = _get(f"/stocks/marketValue/{market}", {"page": page, "pageSize": min(page_size, PAGE_SIZE)})
    if not isinstance(d, dict):
        return [], 0
    try:
        total = int(d.get("totalCount") or 0)
    except (TypeError, ValueError):
        total = 0
    return parse_market_value_stocks(d.get("stocks")), total


def get_all_market_value(market: str, sleep: float = 0.12) -> list[dict]:
    """시총순 전 종목. 모든 페이지를 받아 totalCount 와 일치(중복 제거 후)할 때만 돌려주고, 부분 결과는 빈 목록으로 거부한다."""
    rows, total = get_market_value_page(market, 1)
    if not rows or total <= 0:
        return []
    pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
    for p in range(2, pages + 1):
        time.sleep(sleep)
        more, _ = get_market_value_page(market, p)
        if not more:
            logger.warning("[naver-mobile] %s %d/%d 페이지 비어 있음 — 부분 결과 거부", market, p, pages)
            return []
        rows.extend(more)
    uniq = {r["code"]: r for r in rows}
    if len(uniq) != total:
        logger.warning("[naver-mobile] %s 종목 수 불일치 %d != totalCount %d — 부분 결과 거부", market, len(uniq), total)
        return []
    return list(uniq.values())


def parse_trend(items: list) -> list[dict]:
    out = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        biz = str(it.get("bizdate") or "")
        if not re.fullmatch(r"\d{8}", biz):
            continue
        out.append({
            "date": f"{biz[:4]}-{biz[4:6]}-{biz[6:]}",
            "frn_net_qty": to_num(it.get("foreignerPureBuyQuant")), "inst_net_qty": to_num(it.get("organPureBuyQuant")),
            "ind_net_qty": to_num(it.get("individualPureBuyQuant")), "frn_hold_ratio": to_num(it.get("foreignerHoldRatio")),
            "close": to_num(it.get("closePrice")),
        })
    return out


def get_stock_trend(code: str, page_size: int = 20) -> list[dict]:
    if not (code and re.fullmatch(r"[0-9A-Z]{6}", code)):
        return []
    d = _get(f"/stock/{code}/trend", {"pageSize": page_size})
    return parse_trend(d) if isinstance(d, list) else []


def get_index_trend(index_code: str = "KOSPI") -> Optional[dict]:
    d = _get(f"/index/{index_code}/trend")
    if not isinstance(d, dict) or not re.fullmatch(r"\d{8}", str(d.get("bizdate") or "")):
        return None
    b = d["bizdate"]
    return {"date": f"{b[:4]}-{b[4:6]}-{b[6:]}", "ind_억": to_num(d.get("personalValue")),
            "frn_억": to_num(d.get("foreignValue")), "inst_억": to_num(d.get("institutionalValue"))}

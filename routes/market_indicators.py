"""
routes/market_indicators.py — 시장 지표 API

  GET  /api/market-indicators/investor-top      투자자별 순매수 상위종목 (6개 테이블)
  GET  /api/market-indicators/turnover-top      회전율 상위 20종목
  GET  /api/market-indicators/investor-trend    투자자별 매매동향 추이 (지수, 멀티일)
  GET  /api/market-indicators/market-summary    KOSPI/KOSDAQ 현황 요약
  GET  /api/market-indicators/index-investor    오늘의 지수 투자자 순매수 (KOSPI/KOSDAQ)
  GET  /api/market-indicators/short-rank        대차종목순위 (일별, 잔여주식수 상위)
  GET  /api/market-indicators/short-history     종목별 대차거래현황 추이
  GET  /api/market-indicators/short-foreign     내외국인 대차잔고비교 + 거래량 추이
  GET  /api/market-indicators/short-monthly     월별대차거래현황 (집계)
  GET  /api/market-indicators/short-dates       대차종목순위 수집 날짜 목록
"""

from __future__ import annotations

from db_compat import connect_primary_db
import logging
import sqlite3 as _sl
import time
import os
from datetime import date, datetime, timedelta
from typing import Literal, List, Optional
import re

import requests
from bs4 import BeautifulSoup

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from database import get_db
from db_utils import STOCK_DB_PATH, connect_stock_db
from trading_calendar import is_kr_trading_day as _tc_is_kr_trading_day
from endpoint_swr_cache import BoundedTTLMap

# 단순 메모리 캐시 (key: (date_str, limit), value: (timestamp, data))
# date/limit is request-derived. The result contains many enriched stock rows,
# so cap both variants and aggregate retained payload size.
_indicator_cache_v5 = BoundedTTLMap(
    max_entries=128,
    max_bytes=16 * 1024 * 1024,
    max_entry_bytes=2 * 1024 * 1024,
)
CACHE_TTL = 3600  # 1시간
_deposit_cache = {"ts": 0.0, "data": None}
_deposit_cache_naver = {"ts": 0.0, "data": None}
DEPOSIT_CACHE_TTL = 6 * 3600  # 6시간

logger = logging.getLogger(__name__)
router = APIRouter()

DB_PATH = str(STOCK_DB_PATH)

# ── 거래일 판정 — trading_calendar 모듈 위임 (holidays 라이브러리 자동 연도 처리) ──
# 하드코딩된 _KR_HOLIDAYS set 제거: trading_calendar.py에서 일원화 관리


def _is_kr_market_open_now(now: datetime | None = None) -> bool:
    """한국 주식 정규장(09:00~15:30, 영업일) 여부."""
    now = now or datetime.now()
    if not _tc_is_kr_trading_day(now.date()):
        return False
    hhmm = now.hour * 100 + now.minute
    return 900 <= hhmm <= 1530


def _is_kr_trading_day(d: str) -> bool:
    """주말 및 공휴일 제외 → 영업일 여부 (trading_calendar 위임)."""
    try:
        dt = date.fromisoformat(d[:10])
    except Exception:
        return False
    return _tc_is_kr_trading_day(dt)


def _pick_supply_amount(amount, quantity):
    """지수 수급 표시값 선택 — 금액(억원) 우선, 없으면 수량, **둘 다 NULL 이면 None(결측)**.

    2026-09-25 결함 A: 종전 `round(amt or qty or 0)` 은 SQL 의 `COALESCE(...)` 와 겹쳐
    "수급 없음"(NULL)을 0 으로 마스킹했다(`or 0` 때문에 NULL 로 복원해도 다시 0 으로 보임).
    NULL(결측)과 실제 0(순매수 0주/0억)은 다른 사실이므로 구분해 돌려준다.
    """
    if amount is not None and amount != 0:
        return round(amount)
    if quantity is not None and quantity != 0:
        return round(quantity)
    if amount is None and quantity is None:
        return None
    return 0


def _db():
    conn = connect_stock_db(timeout=30)
    conn.row_factory = _sl.Row
    return conn


class AttentionEventIn(BaseModel):
    """Aggregated attention metadata from an approved/licensed connector.

    This intentionally stores no discussion-board post bodies.  Attention is a
    context/risk input, never a standalone trading signal.
    """

    source: str = Field(min_length=2, max_length=80)
    source_url: str = Field(min_length=8, max_length=1000)
    source_event_id: str = Field(min_length=1, max_length=160)
    observed_at: str = Field(min_length=10, max_length=40)
    event_type: str = Field(pattern="^(forum_rank|news_rank|sector_news|channel_attention)$")
    stock_code: str | None = Field(default=None, max_length=20)
    stock_name: str | None = Field(default=None, max_length=100)
    sector_name: str | None = Field(default=None, max_length=120)
    rank: int | None = Field(default=None, ge=1, le=10000)
    previous_rank: int | None = Field(default=None, ge=1, le=10000)
    mention_count: int | None = Field(default=None, ge=0)
    sentiment_score: float | None = Field(default=None, ge=-1, le=1)
    headline: str | None = Field(default=None, max_length=500)


class AttentionEventsIn(BaseModel):
    items: list[AttentionEventIn] = Field(min_length=1, max_length=1000)


def _ensure_attention_event_table(conn) -> None:
    """Create the source-attributed, aggregate-only attention event store."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS market_attention_event (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            source_url TEXT NOT NULL,
            source_event_id TEXT NOT NULL,
            observed_at TEXT NOT NULL,
            event_type TEXT NOT NULL,
            stock_code TEXT,
            stock_name TEXT,
            sector_name TEXT,
            rank INTEGER,
            previous_rank INTEGER,
            mention_count INTEGER,
            sentiment_score REAL,
            headline TEXT,
            ingested_at TEXT NOT NULL,
            UNIQUE(source, source_event_id)
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_market_attention_event_observed "
        "ON market_attention_event(observed_at DESC)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_market_attention_event_stock "
        "ON market_attention_event(stock_code, observed_at DESC)"
    )
    conn.commit()


def _materialize_channel_attention(conn, days: int = 7, limit: int = 100) -> int:
    """Turn existing curated Telegram mention aggregates into attributed events.

    This is not social sentiment.  It only preserves the already-collected
    channel-level aggregate and lets the confirmation endpoint decide whether
    market data supports it.
    """
    _ensure_attention_event_table(conn)
    cutoff = (datetime.now() - timedelta(days=days - 1)).strftime("%Y-%m-%d")
    try:
        rows = conn.execute(
            """
            WITH ranked_mentions AS (
                SELECT stock_name,
                       SUM(mention_count) AS mention_count,
                       MAX(mention_date) AS latest_date,
                       ROW_NUMBER() OVER (ORDER BY SUM(mention_count) DESC, stock_name) AS rank_no
                FROM tg_daily_mentions
                WHERE mention_date >= ?
                GROUP BY stock_name
            ), latest_universe AS (
                SELECT stock_code, stock_name, sector_large,
                       ROW_NUMBER() OVER (PARTITION BY stock_code ORDER BY updated_at DESC) AS rn
                FROM stock_universe
            )
            SELECT rm.stock_name, rm.mention_count, rm.latest_date, rm.rank_no,
                   lu.stock_code, lu.sector_large
            FROM ranked_mentions rm
            LEFT JOIN latest_universe lu ON lu.stock_name=rm.stock_name AND lu.rn=1
            ORDER BY rm.rank_no
            LIMIT ?
            """,
            (cutoff, limit),
        ).fetchall()
    except Exception as exc:
        logger.info("[시장관심도] 채널 관심도 원천 미준비: %s", exc)
        return 0

    now = datetime.now().isoformat(timespec="seconds")
    for row in rows:
        item = dict(row)
        name = str(item.get("stock_name") or "").strip()
        latest_date = str(item.get("latest_date") or "")
        if not name or not latest_date:
            continue
        conn.execute(
            """
            INSERT INTO market_attention_event (
                source, source_url, source_event_id, observed_at, event_type,
                stock_code, stock_name, sector_name, rank, mention_count, headline, ingested_at
            ) VALUES (?, ?, ?, ?, 'channel_attention', ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(source, source_event_id) DO UPDATE SET
                observed_at=excluded.observed_at,
                stock_code=excluded.stock_code,
                sector_name=excluded.sector_name,
                rank=excluded.rank,
                mention_count=excluded.mention_count,
                headline=excluded.headline,
                ingested_at=excluded.ingested_at
            """,
            (
                "curated_telegram_channels", "/api/telegram/mentions/weekly",
                f"telegram-mentions:{name}:{latest_date}", f"{latest_date}T23:59:59",
                item.get("stock_code"), name, item.get("sector_large"), item.get("rank_no"),
                item.get("mention_count"), f"최근 {days}일 채널 언급 집계", now,
            ),
        )
    conn.commit()
    return len(rows)


_TURNOVER_TABLES_READY = False
import threading

_TURNOVER_TABLES_READY_LOCK = threading.Lock()


def _ensure_turnover_signal_tables(conn: _sl.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS turnover_breakout_live_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_ts TEXT NOT NULL,
            trade_date TEXT NOT NULL,
            market TEXT NOT NULL,
            stock_code TEXT NOT NULL,
            stock_name TEXT,
            score REAL,
            last_price REAL,
            turnover_pct REAL,
            body_pct REAL,
            vol_ratio_20d REAL,
            inst_net_buy_amt_억 REAL,
            frn_net_buy_amt_억 REAL,
            flow_sum_억 REAL,
            tp_price_10pct REAL,
            sl_price_5pct REAL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tb_live_run_ts ON turnover_breakout_live_log(run_ts)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tb_live_code_date ON turnover_breakout_live_log(stock_code, trade_date)")
    conn.commit()


def _ensure_turnover_signal_tables_once(conn: _sl.Connection) -> None:
    global _TURNOVER_TABLES_READY
    if _TURNOVER_TABLES_READY:
        return
    with _TURNOVER_TABLES_READY_LOCK:
        if _TURNOVER_TABLES_READY:
            return
        _ensure_turnover_signal_tables(conn)
        _TURNOVER_TABLES_READY = True


def _to_num(s: str) -> float:
    s = (s or "").strip().replace(",", "")
    if not s:
        return 0.0
    try:
        return float(s)
    except Exception:
        return 0.0


def _parse_yy_mm_dd(s: str) -> str:
    m = re.match(r"^(\d{2})\.(\d{2})\.(\d{2})$", (s or "").strip())
    if not m:
        return ""
    yy, mm, dd = m.groups()
    yyyy = 2000 + int(yy)
    return f"{yyyy:04d}-{int(mm):02d}-{int(dd):02d}"


def _fetch_market_cash_3y() -> dict:
    """고객예탁금/신용잔고 3년치 수집.
    우선순위:
      1) 한국은행 ECOS (공식 통계)
      2) 네이버 증시자금동향 (fallback)
    """
    now_ts = time.time()
    if _deposit_cache.get("data") and now_ts - float(_deposit_cache.get("ts") or 0) < DEPOSIT_CACHE_TTL:
        return _deposit_cache["data"]

    def _ecos_key() -> str:
        key = (os.getenv("ECOS_API_KEY", "") or os.getenv("BOK_ECOS_API_KEY", "")).strip()
        if key:
            return key
        # 사용자가 전달한 기본 키 파일 fallback
        for p in [
            "/Users/brainlee/Downloads/한국은행ECOS.txt",
            "/Volumes/Realtek_NVME/stock_dashboard/runtime/한국은행ECOS.txt",
        ]:
            try:
                if os.path.exists(p):
                    v = open(p, "r", encoding="utf-8").read().strip()
                    if v:
                        return v
            except Exception:
                pass
        return ""

    def _ecos_fetch_monthly_series(key: str, stat_code: str, item_code: str, start_ym: str, end_ym: str) -> dict[str, float]:
        url = f"https://ecos.bok.or.kr/api/StatisticSearch/{key}/json/kr/1/10000/{stat_code}/M/{start_ym}/{end_ym}/{item_code}"
        r = requests.get(url, timeout=15)
        if r.status_code != 200:
            return {}
        j = r.json()
        rows = (j.get("StatisticSearch") or {}).get("row") or []
        out: dict[str, float] = {}
        for row in rows:
            ym = str(row.get("TIME") or "")
            if len(ym) != 6:
                continue
            d = f"{ym[:4]}-{ym[4:6]}-01"
            try:
                v = float(str(row.get("DATA_VALUE") or "0").replace(",", ""))
            except Exception:
                v = 0.0
            out[d] = v
        return out

    # ── 1) ECOS 우선 ──────────────────────────────────────────
    try:
        key = _ecos_key()
        if key:
            end = date.today()
            start = end - timedelta(days=365 * 3 + 31)
            start_ym = start.strftime("%Y%m")
            end_ym = end.strftime("%Y%m")

            # 901Y056: 증시주변자금동향
            dep = _ecos_fetch_monthly_series(key, "901Y056", "S23A", start_ym, end_ym)  # 투자자 예탁금
            crd = _ecos_fetch_monthly_series(key, "901Y056", "S23E", start_ym, end_ym)  # 신용융자 잔고
            # 901Y014: 주식시장(월,년) — 시장별 거래대금 (코스피/코스닥 분리)
            kospi_tv = _ecos_fetch_monthly_series(key, "901Y014", "1060000", start_ym, end_ym)
            kosdaq_tv = _ecos_fetch_monthly_series(key, "901Y014", "2060000", start_ym, end_ym)

            keys = sorted(set(dep.keys()) | set(crd.keys()) | set(kospi_tv.keys()) | set(kosdaq_tv.keys()))
            rows = []
            for d in keys:
                dep_won = dep.get(d, 0.0)
                crd_won = crd.get(d, 0.0)
                # 원 → 억원
                rows.append({
                    "date": d,
                    "customer_deposit_100m": round(dep_won / 100_000_000.0, 2),
                    "credit_balance_100m": round(crd_won / 100_000_000.0, 2),
                    "kospi_trade_value_100m": round(kospi_tv.get(d, 0.0) / 100_000_000.0, 2),
                    "kosdaq_trade_value_100m": round(kosdaq_tv.get(d, 0.0) / 100_000_000.0, 2),
                })

            if rows:
                payload = {
                    "source": "ecos_901Y056_901Y014",
                    "unit": "억원",
                    "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "latest_date": rows[-1]["date"],
                    "rows": rows,
                }
                _deposit_cache["ts"] = now_ts
                _deposit_cache["data"] = payload
                return payload
    except Exception as e:
        logger.warning("[market-cash] ECOS fetch failed, fallback to naver: %s", e)

    # ── 2) 네이버 fallback ─────────────────────────────────────
    return _fetch_market_cash_3y_naver()


NAVER_TREND_DEPOSIT_URL = "https://stock.naver.com/api/domestic/market/trendDeposit"


def _parse_naver_trend_deposit(content: list) -> list[dict]:
    """JSON rows of stock.naver.com trendDeposit -> [{date, customer_deposit_100m, credit_balance_100m}] (억원)."""
    out = []
    for it in content or []:
        biz = str(it.get("bizdate") or "")
        if not re.fullmatch(r"\d{8}", biz):
            continue
        try:
            dep = float(str(it.get("customerDeposit")).replace(",", ""))
            cred = float(str(it.get("creditLoan")).replace(",", ""))
        except (TypeError, ValueError):
            continue
        out.append({"date": f"{biz[:4]}-{biz[4:6]}-{biz[6:]}",
                    "customer_deposit_100m": dep, "credit_balance_100m": cred})
    return out


def _fetch_market_cash_3y_naver() -> dict:
    """네이버 증시자금동향(stock.naver.com JSON API) 기준 일별 고객예탁금/신용잔고 3년치.

    2026-11 네이버가 finance.naver.com/sise/sise_deposit 정적 HTML을 stock.naver.com 클라이언트 렌더링으로
    바꿔 기존 HTML 파싱이 0행을 반환했고(그 빈 결과가 6시간 캐시돼 화면이 비었음), JSON API로 교체했다.
    빈 결과·실패는 캐시하지 않는다.
    """
    now_ts = time.time()
    if _deposit_cache_naver.get("data") and now_ts - float(_deposit_cache_naver.get("ts") or 0) < DEPOSIT_CACHE_TTL:
        return _deposit_cache_naver["data"]

    cutoff = (date.today() - timedelta(days=365 * 3 + 14)).strftime("%Y-%m-%d")
    headers = {"User-Agent": "Mozilla/5.0", "Referer": "https://stock.naver.com/market/stock/kr/deposit"}
    all_rows: list[dict] = []
    page_size = 200  # API 상한 200
    try:
        for page in range(0, 12):
            r = requests.get(NAVER_TREND_DEPOSIT_URL, params={"startIdx": page * page_size, "pageSize": page_size},
                             headers=headers, timeout=15)
            if r.status_code != 200:
                logger.warning("[market-cash] naver trendDeposit HTTP %s", r.status_code)
                break
            page_rows = _parse_naver_trend_deposit((r.json() or {}).get("content"))
            if not page_rows:
                break
            all_rows.extend(page_rows)
            if min(x["date"] for x in page_rows) <= cutoff:
                break
    except Exception as e:  # noqa: BLE001 - network/JSON failure must not poison the cache
        logger.warning("[market-cash] naver trendDeposit failed: %s", e)

    uniq = {r["date"]: r for r in all_rows}
    rows = [uniq[k] for k in sorted(uniq) if k >= cutoff]
    payload = {
        "source": "naver_stock_trend_deposit",
        "unit": "억원",
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "latest_date": rows[-1]["date"] if rows else "",
        "rows": rows,
    }
    if rows:  # never cache an empty/failed result
        _deposit_cache_naver["ts"] = now_ts
        _deposit_cache_naver["data"] = payload
    return payload


_LATEST_TRADE_DATE_CACHE: dict = {"date": None, "at": 0.0}
_LATEST_TRADE_DATE_TTL = 300  # 5분 — 하루 중 여러 번 호출되므로 짧은 캐시로 재계산 방지


def _day_bounds(day: str) -> tuple[str, str]:
    """'YYYY-MM-DD' 하루 키의 [당일, 익일) 범위 바운드.

    price_history.date는 TEXT이고 레거시 SQLite 저장소에는 'YYYY-MM-DD HH:MM:SS'
    행이 드물게 섞여 있어 이 모듈은 오랫동안 date 컬럼에 substr(...,1,10)을 씌운
    등가/비교 술어를 써 왔다.
    그런데 이 술어는 sargable하지 않다 — PostgreSQL은 ix_price_history_6755ae263c(date)
    / ix_price_history_0b57a1f65a(stock_code,date)를 전혀 쓰지 못하고 1,024만행(2.9GB)
    전체를 seq scan하며, 30초 statement_timeout을 넘겨 HTTP 500을 냈다
    (/investor-top·/turnover-top·/available-dates에서 실측 재현).
    raw 컬럼에 대한 반개구간 범위 비교는 정확히 같은 행을 고르면서 인덱스 탐색을 유지한다.
    """
    d = (day or "")[:10]
    try:
        nxt = (datetime.strptime(d, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
    except Exception:
        return d, d + " 99"
    return d, nxt


def _count_codes_on_day(conn: _sl.Connection, day: str) -> int:
    """day(YYYY-MM-DD) 하루치 종목수. date 컬럼에 드물게 섞인 타임스탬프 행도
    범위 비교(>=day AND <next_day)로 포함하되 date 인덱스 탐색만 사용한다."""
    next_day = (datetime.strptime(day, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
    row = conn.execute(
        "SELECT COUNT(DISTINCT stock_code) FROM price_history "
        "WHERE date>=? AND date<? AND close>0",
        (day, next_day),
    ).fetchone()
    return row[0] if row else 0


def _latest_trade_date(conn: _sl.Connection) -> str:
    """가장 최근 거래일 찾기 (데이터가 충분히 있는 날을 선호).

    2026-07-17 최적화: 기존 구현은 price_history(8.1M행) 전체를
    substr(date,1,10) 기준 GROUP BY + COUNT(DISTINCT)로 스캔해 호출 1회에
    ~2.6초(TEMP B-TREE 2회) 소요했다. date 컬럼에 드물게(7건) 순수 날짜가
    아닌 타임스탬프 행이 섞여 있어 substr()이 필요했던 것인데, 그 이유만으로
    전체스캔을 감수할 필요는 없다 — MAX(date)에서 시작해 인덱스 범위탐색으로
    하루씩 역방향 이동하면 통상 1~2회 만에 해결되고(실측 0.02초),
    타임스탬프 오염 행도 범위비교(>=day AND <next_day)로 그대로 포함된다.
    """
    now = time.time()
    cached = _LATEST_TRADE_DATE_CACHE
    if cached["date"] and (now - cached["at"]) < _LATEST_TRADE_DATE_TTL:
        return cached["date"]

    def _walk_back(min_codes: int, max_hops: int) -> Optional[str]:
        row = conn.execute("SELECT MAX(date) FROM price_history WHERE close>0").fetchone()
        d = row[0][:10] if row and row[0] else None
        for _ in range(max_hops):
            if not d:
                return None
            if _count_codes_on_day(conn, d) >= min_codes:
                return d
            prev = conn.execute(
                "SELECT MAX(date) FROM price_history WHERE close>0 AND date<?", (d,)
            ).fetchone()
            d = prev[0][:10] if prev and prev[0] else None
        return None

    result = _walk_back(2000, 30) or _walk_back(500, 60) or datetime.now().strftime("%Y-%m-%d")
    _LATEST_TRADE_DATE_CACHE["date"] = result
    _LATEST_TRADE_DATE_CACHE["at"] = now
    return result


# ── GET /api/market-indicators/investor-top ────────────────────
@router.get("/investor-top")
def get_investor_top(
    date_str: str = Query(default="", alias="date"),
    limit: int = Query(default=20, ge=5, le=50),
):
    """
    투자자별(기관/외국인/개인) × 시장별(KOSPI/KOSDAQ) 순매수 상위 종목.
    """
    cache_key = (date_str, limit)
    now = time.time()
    if cache_key in _indicator_cache_v5:
        ts, data = _indicator_cache_v5[cache_key]
        if now - ts < CACHE_TTL:
            if isinstance(data, dict) and "market_open" not in data:
                _indicator_cache_v5.pop(cache_key, None)
            else:
                return data

    conn = _db()
    try:
        trade_date = date_str if date_str else _latest_trade_date(conn)

        # KOSPI 시장명 다양성 대응: '유가증권', 'KOSPI', 'kospi' 포함
        sql = """
            WITH ranked AS (
              SELECT
                ph.stock_code,
                COALESCE(su.stock_name, ph.stock_code) AS stock_name,
                COALESCE(su.market, '') AS market,
                CASE
                    WHEN ph.close > 0 THEN ph.close
                    ELSE (SELECT close FROM price_history WHERE stock_code=ph.stock_code AND close > 0 ORDER BY date DESC LIMIT 1)
                END AS close,
                ph.volume,
                ROUND(CAST(ph.inst_net_buy_amt / 100.0 AS NUMERIC), 1) AS inst_amt,   -- 백만원→억원
                ROUND(CAST(ph.frn_net_buy_amt  / 100.0 AS NUMERIC), 1) AS frn_amt,
                ROUND(CAST(ph.ind_net_buy_amt  / 100.0 AS NUMERIC), 1) AS ind_amt,
                ROUND(CAST((COALESCE(ph.inst_net_buy_amt, 0) + COALESCE(ph.frn_net_buy_amt, 0)) / 100.0 AS NUMERIC), 1) AS both_amt,
                ROUND(COALESCE(ph.inst_net_buy, (ph.inst_net_buy_amt * 1000000.0 / NULLIF(ph.close, 0)))) AS inst_qty,
                ROUND(COALESCE(ph.frn_net_buy, (ph.frn_net_buy_amt * 1000000.0 / NULLIF(ph.close, 0))))   AS frn_qty,
                ROUND(COALESCE(ph.ind_net_buy, (ph.ind_net_buy_amt * 1000000.0 / NULLIF(ph.close, 0))))   AS ind_qty,
                ROUND((COALESCE(ph.inst_net_buy, 0) + COALESCE(ph.frn_net_buy, 0))) AS both_qty,
                ph.date,
                ROW_NUMBER() OVER (
                    PARTITION BY ph.stock_code ORDER BY ph.date DESC, ph.id DESC
                ) AS dedup_rn
              FROM price_history ph
              LEFT JOIN (
                  SELECT stock_code, stock_name, market, shares_issued, stock_type,
                         ROW_NUMBER() OVER(PARTITION BY stock_code ORDER BY updated_at DESC) as rn
                  FROM stock_universe
              ) su ON ph.stock_code = su.stock_code AND su.rn = 1
              WHERE ph.date >= ? AND ph.date < ?
                AND COALESCE(su.stock_type, '보통주') = '보통주'
                AND COALESCE(su.stock_name, '') NOT LIKE '%ETF%'
                AND COALESCE(su.stock_name, '') NOT LIKE '%ETN%'
                AND (
                    COALESCE(su.stock_name, '') NOT LIKE '%KODEX%' AND
                    COALESCE(su.stock_name, '') NOT LIKE '%TIGER%' AND
                    COALESCE(su.stock_name, '') NOT LIKE '%KBSTAR%' AND
                    COALESCE(su.stock_name, '') NOT LIKE '%ACE%' AND
                    COALESCE(su.stock_name, '') NOT LIKE '%SOL%' AND
                    COALESCE(su.stock_name, '') NOT LIKE '%HANARO%' AND
                    COALESCE(su.stock_name, '') NOT LIKE '%KOSEF%' AND
                    COALESCE(su.stock_name, '') NOT LIKE '%ARIRANG%' AND
                    COALESCE(su.stock_name, '') NOT LIKE '%레버리지%' AND
                    COALESCE(su.stock_name, '') NOT LIKE '%인버스%' AND
                    COALESCE(su.stock_name, '') NOT LIKE '%2X%'
                )
                AND ph.stock_code NOT LIKE '%^%'
                AND ph.stock_code NOT LIKE '%-F'
                AND ph.stock_code NOT LIKE '%=%'
                AND ph.stock_code NOT LIKE 'GC%'
                AND ph.stock_code NOT LIKE 'CL%'
                AND ph.stock_code NOT LIKE 'ES%'
                AND ph.stock_code NOT LIKE 'NQ%'
            )
            SELECT * FROM ranked WHERE dedup_rn=1
        """
        rows = conn.execute(sql, _day_bounds(trade_date)).fetchall()

        # 당일 주가는 "장중에만" 표시
        market_open = _is_kr_market_open_now()
        today_price_map: dict = {}
        if rows and market_open:
            codes_in = ",".join(f"'{dict(r)['stock_code']}'" for r in rows)
            today_rows = conn.execute(f"""
                SELECT stock_code, close AS today_close, substr(date,1,10) AS today_date
                FROM (
                    SELECT stock_code, close, date,
                           ROW_NUMBER() OVER (
                               PARTITION BY stock_code ORDER BY date DESC
                           ) AS rn
                    FROM price_history
                    WHERE stock_code IN ({codes_in})
                      AND close > 0
                      AND date >= ? AND date < ?
                ) latest
                WHERE rn=1
            """, _day_bounds(datetime.now().strftime("%Y-%m-%d"))).fetchall()
            for tr in today_rows:
                today_price_map[tr["stock_code"]] = {
                    "today_close": tr["today_close"],
                    "today_date":  tr["today_date"],
                }

        # 시장 분류
        def _mkt(m: str) -> str:
            m = str(m).lower()
            if "유가" in m or "kospi" in m or "코스피" in m:
                return "KOSPI"
            if "코스닥" in m or "kosdaq" in m:
                return "KOSDAQ"
            return "기타"

        kospi_rows  = [r for r in rows if _mkt(r["market"]) == "KOSPI"]
        kosdaq_rows = [r for r in rows if _mkt(r["market"]) == "KOSDAQ"]

        def _enrich(d: dict) -> dict:
            """당일 최신 주가 + 수급기준일 대비 변동률 추가."""
            code = d.get("stock_code", "")
            tp = today_price_map.get(code)
            if tp:
                d["today_close"] = tp["today_close"]
                d["today_date"]  = tp["today_date"]
                base = d.get("close") or 0
                if base > 0:
                    d["today_chg_pct"] = round((tp["today_close"] - base) / base * 100, 2)
                else:
                    d["today_chg_pct"] = None
            else:
                d["today_close"]   = None
                d["today_date"]    = None
                d["today_chg_pct"] = None
            return d

        def _top_buy(lst, col, n=limit):
            """양수(순매수) 상위 N종목 — 내림차순."""
            filtered = [r for r in lst if (r[col] or 0) > 0]
            return [_enrich(dict(r)) for r in sorted(filtered, key=lambda x: x[col], reverse=True)[:n]]

        def _top_sell(lst, col, n=limit):
            """음수(순매도) 상위 N종목 — 절대값 내림차순(가장 많이 판 순)."""
            filtered = [r for r in lst if (r[col] or 0) < 0]
            return [_enrich(dict(r)) for r in sorted(filtered, key=lambda x: x[col])[:n]]

        result = {
            "trade_date": trade_date,
            "market_open": market_open,
            "kospi": {
                "both_buy":  _top_buy(kospi_rows, "both_amt"),
                "inst_buy":  _top_buy(kospi_rows, "inst_amt"),
                "frn_buy":   _top_buy(kospi_rows, "frn_amt"),
                "ind_buy":   _top_buy(kospi_rows, "ind_amt"),
                "both_sell": _top_sell(kospi_rows, "both_amt"),
                "inst_sell": _top_sell(kospi_rows, "inst_amt"),
                "frn_sell":  _top_sell(kospi_rows, "frn_amt"),
                "ind_sell":  _top_sell(kospi_rows, "ind_amt"),
            },
            "kosdaq": {
                "both_buy":  _top_buy(kosdaq_rows, "both_amt"),
                "inst_buy":  _top_buy(kosdaq_rows, "inst_amt"),
                "frn_buy":   _top_buy(kosdaq_rows, "frn_amt"),
                "ind_buy":   _top_buy(kosdaq_rows, "ind_amt"),
                "both_sell": _top_sell(kosdaq_rows, "both_amt"),
                "inst_sell": _top_sell(kosdaq_rows, "inst_amt"),
                "frn_sell":  _top_sell(kosdaq_rows, "frn_amt"),
                "ind_sell":  _top_sell(kosdaq_rows, "ind_amt"),
            },
        }
        
        # 결과 캐싱
        _indicator_cache_v5[cache_key] = (now, result)

        return result
    finally:
        conn.close()


def precompute_indicator_cache():
    """스케줄러에서 호출 — 최신 거래일 investor-top/turnover-top 사전계산."""
    try:
        conn = _db()
        trade_date = _latest_trade_date(conn)
        conn.close()
        # investor-top (캐시 TTL 무시하고 강제 재계산)
        _indicator_cache_v5.pop((trade_date, 20), None)
        _indicator_cache_v5.pop(("", 20), None)
        get_investor_top(date_str=trade_date, limit=20)
        get_turnover_top(date_str=trade_date, market="ALL", limit=20)
        logger.info(f"[시장지표캐시] 사전계산 완료 — 기준일: {trade_date}")
    except Exception as e:
        logger.error(f"[시장지표캐시] 사전계산 실패: {e}")


@router.get("/turnover-top")
def get_turnover_top(
    date_str: str = Query(default="", alias="date"),
    market: str = Query(default="ALL"),
    limit: int = Query(default=20, ge=5, le=50),
):
    """회전율 상위 종목. 회전율 = 거래량 / 상장주식수 × 100"""
    date_str = date_str if isinstance(date_str, str) else ""
    market = market if isinstance(market, str) else "ALL"
    limit = limit if isinstance(limit, int) else 20
    conn = _db()
    try:
        trade_date = date_str if date_str else _latest_trade_date(conn)

        mkt_filter = ""
        params: list = list(_day_bounds(trade_date))
        if market.upper() == "KOSPI":
            mkt_filter = "AND (su.market LIKE '%유가%' OR su.market LIKE '%KOSPI%' OR su.market LIKE '%코스피%')"
        elif market.upper() == "KOSDAQ":
            mkt_filter = "AND (su.market LIKE '%코스닥%' OR su.market LIKE '%KOSDAQ%')"

        sql = f"""
            SELECT * FROM (
            SELECT DISTINCT ON (ph.stock_code)
              ph.stock_code,
              COALESCE(su.stock_name, ph.stock_code) AS stock_name,
              COALESCE(su.market, '') AS market,
              ph.open,
              ph.high,
              ph.low,
              ph.close,
              ph.volume,
              su.shares_issued,
              CASE WHEN su.shares_issued > 0 THEN ROUND(CAST(ph.volume * 100.0 / su.shares_issued AS NUMERIC), 4) ELSE 0 END AS turnover_pct,
              ROUND(ph.inst_net_buy_amt / 100.0) AS inst_net_buy_amt,  -- 백만원→억원
              ROUND(ph.frn_net_buy_amt  / 100.0) AS frn_net_buy_amt,
              COALESCE(su.sector_large, '') AS sector,
              ph.date,
              CASE WHEN ph.trade_amount > 0 THEN ROUND(CAST(ph.trade_amount / 1e8 AS NUMERIC), 1)
                   ELSE ROUND(CAST(ph.volume * ph.close / 1e8 AS NUMERIC), 1) END AS trade_amount_억,
              COALESCE(su.sector_type, '') AS sector_type
            FROM price_history ph
            LEFT JOIN (
                SELECT stock_code, stock_name, market, shares_issued, sector_large, stock_type, sector_type,
                       ROW_NUMBER() OVER(PARTITION BY stock_code ORDER BY updated_at DESC) as rn
                FROM stock_universe
            ) su ON ph.stock_code = su.stock_code AND su.rn = 1
            WHERE ph.date >= ? AND ph.date < ?
              AND ph.volume > 0
              AND su.shares_issued > 0
              AND COALESCE(su.stock_type, '보통주') = '보통주'
              AND COALESCE(su.stock_name, '') NOT LIKE '%ETF%'
              AND COALESCE(su.stock_name, '') NOT LIKE '%ETN%'
              AND (
                  COALESCE(su.stock_name, '') NOT LIKE '%KODEX%' AND
                  COALESCE(su.stock_name, '') NOT LIKE '%TIGER%' AND
                  COALESCE(su.stock_name, '') NOT LIKE '%KBSTAR%' AND
                  COALESCE(su.stock_name, '') NOT LIKE '%ACE%' AND
                  COALESCE(su.stock_name, '') NOT LIKE '%SOL%' AND
                  COALESCE(su.stock_name, '') NOT LIKE '%HANARO%' AND
                  COALESCE(su.stock_name, '') NOT LIKE '%KOSEF%' AND
                  COALESCE(su.stock_name, '') NOT LIKE '%ARIRANG%' AND
                  COALESCE(su.stock_name, '') NOT LIKE '%레버리지%' AND
                  COALESCE(su.stock_name, '') NOT LIKE '%인버스%' AND
                  COALESCE(su.stock_name, '') NOT LIKE '%2X%'
              )
              {mkt_filter}
            ORDER BY ph.stock_code, ph.date DESC, ph.id DESC
            ) ranked
            ORDER BY turnover_pct DESC
            LIMIT ?
        """
        params.append(limit)
        rows = conn.execute(sql, params).fetchall()

        # 전일 종가 & 등락률 추가 — DISTINCT ON + date DESC 로 직전 거래일 종가를 얻는다.
        # (기존에는 동일 목적의 `ph.date = (SELECT MAX(ph2.date) ...)` 상관 서브쿼리를 함께
        #  걸었는데, 후보 행마다 MAX 를 재평가해 20종목에 1.19초가 들었다. 실측 결과
        #  DISTINCT ON 만으로 결과가 완전히 동일(ma==mb)하면서 0.17초로 줄어든다.)
        if rows:
            codes = [r["stock_code"] for r in rows]
            codes_ph = ','.join('?' * len(codes))
            prev_rows = conn.execute(
                f"""SELECT c.code AS stock_code, lp.close AS prev_close
                    FROM (VALUES {",".join("(?)" for _ in codes)}) AS c(code)
                    CROSS JOIN LATERAL (
                        SELECT ph.close
                        FROM price_history ph
                        WHERE ph.stock_code = c.code
                          AND ph.close > 0
                          AND ph.date < ?
                        ORDER BY ph.date DESC, ph.id DESC
                        LIMIT 1
                    ) lp""",
                codes + [trade_date],
            ).fetchall()
            prev_map = {r["stock_code"]: r["prev_close"] for r in prev_rows}
        else:
            prev_map = {}

        data = []
        for r in rows:
            d = dict(r)
            prev = prev_map.get(d["stock_code"])
            d["prev_close"] = prev
            if prev and prev > 0 and d.get("close"):
                d["chg_pct"] = round((d["close"] - prev) / prev * 100, 2)
            else:
                d["chg_pct"] = None
            data.append(d)

        return {
            "trade_date": trade_date,
            "market":     market,
            "data":       data,
        }
    finally:
        conn.close()


@router.get("/rank-events")
def get_rank_events(
    date_str: str = Query(default="", alias="date"),
    limit: int = Query(default=15, ge=5, le=30),
):
    """Unified, date-addressable market ranking events for the supply dashboard.

    Rankings are derived from the same point-in-time daily snapshots used by the
    dashboard.  This avoids presenting a later recalculation as if it had been
    available during the selected session.
    """
    conn = _db()
    try:
        trade_date = date_str or _latest_trade_date(conn)
    finally:
        conn.close()

    events: list[dict] = []
    turnover = get_turnover_top(date_str=trade_date, market="ALL", limit=limit).get("data", [])
    for rank, row in enumerate(turnover, 1):
        events.append({
            "event_type": "turnover",
            "label": "회전율 상위",
            "rank": rank,
            "stock_code": row.get("stock_code"),
            "stock_name": row.get("stock_name"),
            "market": row.get("market"),
            "sector": row.get("sector"),
            "metric": row.get("turnover_pct"),
            "metric_label": "회전율(%)",
            "date": trade_date,
        })

    investor = get_investor_top(date_str=trade_date, limit=limit)
    for market_key, market_label in (("kospi", "KOSPI"), ("kosdaq", "KOSDAQ")):
        for rank, row in enumerate((investor.get(market_key, {}).get("both_buy") or []), 1):
            events.append({
                "event_type": "supply",
                "label": f"{market_label} 기관·외국인 순매수",
                "rank": rank,
                "stock_code": row.get("stock_code"),
                "stock_name": row.get("stock_name"),
                "market": row.get("market"),
                "sector": None,
                "metric": row.get("both_amt"),
                "metric_label": "순매수(억원)",
                "date": trade_date,
            })

    try:
        short = get_short_rank(date=trade_date.replace("-", ""), limit=limit)
        for rank, row in enumerate(short.get("rows") or [], 1):
            events.append({
                "event_type": "borrow",
                "label": "대차잔고 상위",
                "rank": rank,
                "stock_code": row.get("stock_code"),
                "stock_name": row.get("stock_name"),
                "market": row.get("market"),
                "sector": row.get("sector"),
                "metric": row.get("lnb_bal"),
                "metric_label": "대차잔액(원)",
                "date": trade_date,
            })
    except Exception:
        # Public short data can be published after price/supply snapshots.
        pass

    return {
        "date": trade_date,
        "events": events,
        "notice": "선택 기준일 당시의 거래회전·기관/외국인 수급·대차 상위 이벤트입니다. 단독 매수 신호가 아닙니다.",
    }


@router.post("/attention-events")
def ingest_attention_events(payload: AttentionEventsIn):
    """Persist source-attributed aggregate news/forum attention observations.

    A licensed connector may submit ranking/count metadata here.  Raw forum
    bodies are deliberately excluded, and these records cannot create an order
    or alter a live-trading strategy.
    """
    conn = _db()
    try:
        _ensure_attention_event_table(conn)
        now = datetime.now().isoformat(timespec="seconds")
        for item in payload.items:
            conn.execute(
                """
                INSERT INTO market_attention_event (
                    source, source_url, source_event_id, observed_at, event_type,
                    stock_code, stock_name, sector_name, rank, previous_rank,
                    mention_count, sentiment_score, headline, ingested_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source, source_event_id) DO UPDATE SET
                    source_url=excluded.source_url,
                    observed_at=excluded.observed_at,
                    event_type=excluded.event_type,
                    stock_code=excluded.stock_code,
                    stock_name=excluded.stock_name,
                    sector_name=excluded.sector_name,
                    rank=excluded.rank,
                    previous_rank=excluded.previous_rank,
                    mention_count=excluded.mention_count,
                    sentiment_score=excluded.sentiment_score,
                    headline=excluded.headline,
                    ingested_at=excluded.ingested_at
                """,
                (
                    item.source.strip(), item.source_url.strip(), item.source_event_id.strip(),
                    item.observed_at, item.event_type, (item.stock_code or "").strip() or None,
                    (item.stock_name or "").strip() or None, (item.sector_name or "").strip() or None,
                    item.rank, item.previous_rank, item.mention_count, item.sentiment_score,
                    (item.headline or "").strip() or None, now,
                ),
            )
        conn.commit()
        return {
            "ok": True,
            "saved": len(payload.items),
            "decision_mode": "research_paper_only",
            "notice": "관심도는 수급·섹터·공시 교차검증용입니다. 단독 매수·주문 신호로 사용되지 않습니다.",
        }
    except Exception as exc:
        conn.rollback()
        logger.exception("[시장관심도] 적재 실패")
        raise HTTPException(status_code=500, detail="관심도 이벤트 저장에 실패했습니다.") from exc
    finally:
        conn.close()


@router.post("/attention-events/materialize-channel")
def materialize_channel_attention(days: int = Query(default=7, ge=2, le=30)):
    """Refresh the existing curated-channel attention feed without scraping."""
    conn = _db()
    try:
        saved = _materialize_channel_attention(conn, days=days)
        return {
            "ok": True,
            "saved": saved,
            "source": "curated_telegram_channels",
            "decision_mode": "research_paper_only",
        }
    finally:
        conn.close()


@router.get("/attention-confirmation")
def get_attention_confirmation(limit: int = Query(default=50, ge=5, le=200)):
    """Cross-check external attention against point-in-time market evidence.

    Attention adds no positive alpha by itself.  A row is only marked
    ``confirmed_for_paper_review`` when it has independent flow confirmation
    plus a sector-breadth or official-disclosure catalyst confirmation.
    """
    conn = _db()
    try:
        _ensure_attention_event_table(conn)
        rows = conn.execute(
            """
            SELECT * FROM market_attention_event
            WHERE observed_at >= ?
            ORDER BY observed_at DESC, id DESC
            LIMIT ?
            """,
            ((datetime.now() - timedelta(days=7)).isoformat(timespec="seconds"), limit),
        ).fetchall()
        events = [dict(row) for row in rows]
        codes = sorted({str(row["stock_code"]) for row in events if row.get("stock_code")})
        if not events:
            # 2026-09-27: 빈 화면의 진짜 이유를 알린다. 원천(tg_daily_mentions ← telegram_monitor.py)은 비용 절감을 위해 비활성화돼 마지막 적재일에서 멈춰 있다.
            try:
                last_mention = conn.execute("SELECT MAX(mention_date) FROM tg_daily_mentions").fetchone()[0]
            except Exception:
                last_mention = None
            return {
                "items": [],
                "decision_mode": "research_paper_only",
                "notice": "키움·KIS·KRX 구조화 시장 데이터가 우선입니다. 뉴스·토론·채널 관심도는 명시적으로 적재한 출처·링크 기반 집계만 후순위 보조 문맥으로 표시합니다.",
                "source_status": {
                    "source": "텔레그램 채널 언급 집계(tg_daily_mentions)",
                    "last_data_date": str(last_mention) if last_mention else None,
                    "reason": "telegram_monitor_disabled",
                    "message": "이 탭의 원천인 텔레그램 모니터링(telegram_monitor.py)이 비용 절감을 위해 비활성화되어 새 집계가 쌓이지 않습니다.",
                },
            }

        flow_by_code: dict[str, float] = {}
        if codes:
            marks = ",".join("?" for _ in codes)
            flow_rows = conn.execute(
                f"""
                WITH recent_dates AS (
                    SELECT DISTINCT substr(date, 1, 10) AS trade_date
                    FROM price_history
                    WHERE close > 0
                    ORDER BY trade_date DESC
                    LIMIT 5
                )
                SELECT stock_code,
                       ROUND(SUM(COALESCE(inst_net_buy_amt, 0) + COALESCE(frn_net_buy_amt, 0)) / 100.0, 1) AS flow_5d_억
                FROM price_history
                WHERE stock_code IN ({marks})
                  AND substr(date, 1, 10) IN (SELECT trade_date FROM recent_dates)
                GROUP BY stock_code
                """,
                codes,
            ).fetchall()
            flow_by_code = {str(row["stock_code"]): float(row["flow_5d_억"] or 0) for row in flow_rows}

        # A sector must attract at least two independently ranked/mentioned names
        # before it can count as breadth confirmation.
        sector_codes: dict[str, set[str]] = {}
        sector_news: set[str] = set()
        for event in events:
            sector = (event.get("sector_name") or "").strip()
            if sector and event.get("stock_code"):
                sector_codes.setdefault(sector, set()).add(str(event["stock_code"]))
            if sector and event.get("event_type") == "sector_news":
                sector_news.add(sector)

        disclosure_codes: set[str] = set()
        if codes:
            try:
                marks = ",".join("?" for _ in codes)
                disclosure_rows = conn.execute(
                    f"""
                    SELECT DISTINCT stock_code
                    FROM dart_rd_patent_signals
                    WHERE stock_code IN ({marks})
                      AND exclude_reason IS NULL
                      AND rcept_dt >= ?
                    """,
                    # rcept_dt는 'YYYY-MM-DD' — 예전 '%Y%m%d'는 같은 해 구간이 항상 0건이었다(2026-09-24)
                    codes + [(datetime.now() - timedelta(days=45)).strftime("%Y-%m-%d")],
                ).fetchall()
                disclosure_codes = {str(row["stock_code"]) for row in disclosure_rows}
            except Exception:
                # Optional table: a missing DART enrichment must not invalidate
                # verified flow or sector data.
                pass

        items = []
        for event in events:
            code = str(event.get("stock_code") or "")
            sector = (event.get("sector_name") or "").strip()
            flow_5d = flow_by_code.get(code)
            flow_confirmed = flow_5d is not None and flow_5d >= 10.0
            breadth_confirmed = bool(sector and len(sector_codes.get(sector, set())) >= 2)
            catalyst_confirmed = bool(code and code in disclosure_codes) or bool(sector and sector in sector_news)
            rank_improving = bool(
                event.get("rank") is not None
                and event.get("previous_rank") is not None
                and event["rank"] < event["previous_rank"]
            )
            confirmations = sum((flow_confirmed, breadth_confirmed, catalyst_confirmed))
            confirmed = flow_confirmed and (breadth_confirmed or catalyst_confirmed)
            warnings = []
            if event.get("event_type") == "forum_rank":
                warnings.append("토론 순위는 관심·과열 지표이며 매수 근거가 아닙니다.")
            if event.get("event_type") == "channel_attention":
                warnings.append("채널 언급량은 분석 우선순위용이며 매수 근거가 아닙니다.")
            if event.get("rank") and event["rank"] <= 10 and not flow_confirmed:
                warnings.append("상위 관심도 대비 기관·외국인 5일 수급 확인이 없어 과열 가능성을 점검하세요.")
            if not code:
                warnings.append("종목 코드가 없는 섹터 이벤트는 개별 종목 후보로 승격하지 않습니다.")
            reasons = []
            if flow_confirmed:
                reasons.append(f"기관·외국인 5일 합산 순매수 {flow_5d:,.1f}억원")
            if breadth_confirmed:
                reasons.append(f"같은 섹터 관심 종목 {len(sector_codes[sector])}개")
            if catalyst_confirmed:
                reasons.append("최근 공시 또는 출처가 명시된 섹터 촉매")
            if rank_improving:
                reasons.append("관심도 순위 개선(참고용)")
            items.append({
                **event,
                "flow_5d_억": flow_5d,
                "flow_confirmed": flow_confirmed,
                "sector_breadth_confirmed": breadth_confirmed,
                "catalyst_confirmed": catalyst_confirmed,
                "confirmation_count": confirmations,
                "status": "confirmed_for_paper_review" if confirmed else "context_or_risk_only",
                "strategy_eligibility": "research_paper_only",
                "reasons": reasons,
                "warnings": warnings,
            })
        items.sort(key=lambda item: (item["status"] != "confirmed_for_paper_review", -item["confirmation_count"], item.get("rank") or 99999))
        return {
            "items": items,
            "decision_mode": "research_paper_only",
            "notice": "뉴스·토론 관심도는 단독 알파가 아닙니다. 기관·외국인 수급과 섹터 확산 또는 공시 촉매가 함께 확인된 경우만 가상매매 검토 대상으로 표시합니다.",
        }
    finally:
        conn.close()


@router.get("/turnover-breakout-signals")
def get_turnover_breakout_signals(
    date_str: str = Query(default="", alias="date"),
    market: str = Query(default="ALL"),
    scan_limit: int = Query(default=200, ge=50, le=1000),
    top_n: int = Query(default=30, ge=5, le=100),
    min_turnover_pct: float = Query(default=8.0, ge=1.0, le=60.0),
    min_body_pct: float = Query(default=5.0, ge=1.0, le=30.0),
    min_vol_ratio: float = Query(default=1.8, ge=1.0, le=10.0),
    require_dual_flow: bool = Query(default=True),
):
    """
    회전율 기반 단기 브레이크아웃 전략 후보.

    기본 아이디어:
    - 회전율 상위에서 유동성 확보
    - 장대양봉 + 거래량 폭발로 수급 집중 구간 포착
    - (선택) 기관/외국인 동반 순매수 필터 적용
    - 기본 리스크룰: 익절 +10%, 손절 -5%
    """
    date_str = date_str if isinstance(date_str, str) else ""
    market = market if isinstance(market, str) else "ALL"
    scan_limit = scan_limit if isinstance(scan_limit, int) else 200
    top_n = top_n if isinstance(top_n, int) else 30
    min_turnover_pct = min_turnover_pct if isinstance(min_turnover_pct, (int, float)) else 8.0
    min_body_pct = min_body_pct if isinstance(min_body_pct, (int, float)) else 5.0
    min_vol_ratio = min_vol_ratio if isinstance(min_vol_ratio, (int, float)) else 1.8
    require_dual_flow = require_dual_flow if isinstance(require_dual_flow, bool) else True
    conn = _db()
    try:
        trade_date = date_str if date_str else _latest_trade_date(conn)

        # 1) 회전율 상위 스캔 풀
        base = get_turnover_top(date_str=trade_date, market=market, limit=scan_limit)
        pool = base.get("data") or []
        if not pool:
            return {
                "trade_date": trade_date,
                "market": market,
                "params": {
                    "scan_limit": scan_limit,
                    "top_n": top_n,
                    "min_turnover_pct": min_turnover_pct,
                    "min_body_pct": min_body_pct,
                    "min_vol_ratio": min_vol_ratio,
                    "require_dual_flow": require_dual_flow,
                },
                "strategy": {
                    "name": "turnover_breakout_v1",
                    "entry_rule": "회전율 + 장대양봉 + 거래량폭발(+수급필터)",
                    "exit_rule": "익절 +10%, 손절 -5%, 또는 3거래일 타임스탑",
                },
                "data_health": {},
                "candidates": [],
            }

        codes = [str(r.get("stock_code") or "").zfill(6) for r in pool if r.get("stock_code")]
        codes = [c for c in codes if c and c != "000000"]
        ph = ",".join("?" for _ in codes)

        # 2) 최근 20거래일 평균 거래량(당일 제외)
        vol_rows = conn.execute(
            f"""
            SELECT c.code AS stock_code, AVG(h.volume) AS avg20_volume
            FROM (VALUES {",".join("(?)" for _ in codes)}) AS c(code)
            CROSS JOIN LATERAL (
              SELECT p.volume
              FROM price_history p
              WHERE p.stock_code = c.code
                AND p.volume > 0
                AND p.date < ?
              ORDER BY p.date DESC
              LIMIT 20
            ) h
            GROUP BY c.code
            """,
            codes + [trade_date],
        ).fetchall()
        vol_map = {r["stock_code"]: float(r["avg20_volume"] or 0.0) for r in vol_rows}

        # 3) 티커별 최근 틱/분봉 커버리지 체크 (전략 가용성 판단용)
        tick_cov_rows = conn.execute(
            f"""
            SELECT stock_code, COUNT(*) AS cnt
            FROM kiwoom_tick_history
            WHERE stock_code IN ({ph})
              AND substr(event_ts,1,10) = ?
            GROUP BY stock_code
            """,
            codes + [trade_date],
        ).fetchall()
        tick_cov = {r["stock_code"]: int(r["cnt"] or 0) for r in tick_cov_rows}

        min_cov_rows = conn.execute(
            f"""
            SELECT stock_code, COUNT(*) AS cnt
            FROM kiwoom_minute_snapshot
            WHERE stock_code IN ({ph})
              AND substr(minute_ts,1,10) = ?
            GROUP BY stock_code
            """,
            codes + [trade_date],
        ).fetchall()
        min_cov = {r["stock_code"]: int(r["cnt"] or 0) for r in min_cov_rows}

        candidates = []
        for row in pool:
            code = str(row.get("stock_code") or "").zfill(6)
            if not code or code == "000000":
                continue

            o = float(row.get("open") or 0.0)
            h = float(row.get("high") or 0.0)
            l = float(row.get("low") or 0.0)
            c = float(row.get("close") or 0.0)
            v = float(row.get("volume") or 0.0)
            turnover = float(row.get("turnover_pct") or 0.0)
            inst_amt = float(row.get("inst_net_buy_amt") or 0.0)
            frn_amt = float(row.get("frn_net_buy_amt") or 0.0)

            if o <= 0 or h <= 0 or l <= 0 or c <= 0 or v <= 0:
                continue

            avg20 = float(vol_map.get(code) or 0.0)
            vol_ratio = (v / avg20) if avg20 > 0 else 0.0
            body_pct = ((c - o) / o) * 100.0
            wick_up_ratio = ((h - c) / max(h - l, 1e-6)) if h > l else 1.0

            dual_flow_ok = (inst_amt > 0 and frn_amt > 0)
            flow_ok = dual_flow_ok if require_dual_flow else ((inst_amt + frn_amt) > 0)
            candle_ok = (body_pct >= min_body_pct and c >= o and wick_up_ratio <= 0.35)
            vol_ok = (vol_ratio >= min_vol_ratio)
            turnover_ok = (turnover >= min_turnover_pct)

            if not (candle_ok and vol_ok and turnover_ok and flow_ok):
                continue

            # 점수: 회전율/거래량배수/양봉강도/수급합(억원)
            flow_sum = inst_amt + frn_amt
            score = 0.0
            score += min(turnover / 2.0, 30.0)
            score += min(vol_ratio * 10.0, 35.0)
            score += min(body_pct * 3.0, 25.0)
            score += min(max(flow_sum, 0.0) / 5.0, 10.0)

            entry = c
            take_profit = round(entry * 1.10, 2)
            stop_loss = round(entry * 0.95, 2)

            candidates.append({
                "stock_code": code,
                "stock_name": row.get("stock_name"),
                "market": row.get("market"),
                "sector": row.get("sector"),
                "close": c,
                "turnover_pct": round(turnover, 2),
                "body_pct": round(body_pct, 2),
                "vol_ratio_20d": round(vol_ratio, 2),
                "inst_net_buy_amt_억": round(inst_amt, 1),
                "frn_net_buy_amt_억": round(frn_amt, 1),
                "flow_sum_억": round(flow_sum, 1),
                "tick_rows_today": int(tick_cov.get(code, 0)),
                "minute_rows_today": int(min_cov.get(code, 0)),
                "entry_price": round(entry, 2),
                "tp_price_10pct": take_profit,
                "sl_price_5pct": stop_loss,
                "time_stop_days": 3,
                "score": round(score, 2),
            })

        candidates.sort(key=lambda x: (x["score"], x["turnover_pct"]), reverse=True)
        candidates = candidates[:top_n]

        data_health = {
            "trade_date": trade_date,
            "scan_pool_count": len(pool),
            "tick_covered_count": sum(1 for c in codes if tick_cov.get(c, 0) > 0),
            "minute_covered_count": sum(1 for c in codes if min_cov.get(c, 0) > 0),
            "avg20_volume_covered_count": sum(1 for c in codes if (vol_map.get(c, 0) > 0)),
            "note": "틱/분봉은 장중 트리거 정밀도 향상용. 일봉 조건만으로도 후보 산출 가능.",
        }

        return {
            "trade_date": trade_date,
            "market": market,
            "params": {
                "scan_limit": scan_limit,
                "top_n": top_n,
                "min_turnover_pct": min_turnover_pct,
                "min_body_pct": min_body_pct,
                "min_vol_ratio": min_vol_ratio,
                "require_dual_flow": require_dual_flow,
            },
            "strategy": {
                "name": "turnover_breakout_v1",
                "entry_rule": "회전율 상위 + 장대양봉 + 거래량폭발 + 수급필터",
                "exit_rule": "익절 +10%, 손절 -5%, 3거래일 타임스탑",
            },
            "data_health": data_health,
            "candidates": candidates,
        }
    finally:
        conn.close()


@router.get("/turnover-breakout-live")
def get_turnover_breakout_live(
    date_str: str = Query(default="", alias="date"),
    market: str = Query(default="ALL"),
    top_n: int = Query(default=30, ge=5, le=100),
    min_turnover_pct: float = Query(default=5.0, ge=0.5, le=60.0),
    min_body_pct: float = Query(default=2.0, ge=0.5, le=30.0),
    min_vol_ratio: float = Query(default=1.5, ge=1.0, le=10.0),
    require_dual_flow: bool = Query(default=False),
    persist: bool = Query(default=False),
):
    """
    장중 실시간 회전율 브레이크아웃 스캔.
    - 실시간 거래량: kiwoom_realtime_quote.trade_volume
    - 분봉 양봉강도: 최신 minute close vs 해당 분 open
    - 평균거래량: price_history 최근 20거래일
    - 수급: price_history 당일 누적(inst/frn_net_buy_amt)
    """
    conn = _db()
    try:
        _ensure_turnover_signal_tables_once(conn)
        today = date_str if date_str else datetime.now().strftime("%Y-%m-%d")
        day_start, day_end = _day_bounds(today)
        run_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        mkt_filter = ""
        if market.upper() == "KOSPI":
            mkt_filter = "AND (su.market LIKE '%유가%' OR su.market LIKE '%KOSPI%' OR su.market LIKE '%코스피%')"
        elif market.upper() == "KOSDAQ":
            mkt_filter = "AND (su.market LIKE '%코스닥%' OR su.market LIKE '%KOSDAQ%')"

        # 당일 수급(있으면 사용, 없으면 0)
        flow_rows = conn.execute(
            """
            SELECT stock_code,
                   ROUND(CAST(SUM(COALESCE(inst_net_buy_amt,0))/100.0 AS NUMERIC),1) AS inst_amt,
                   ROUND(CAST(SUM(COALESCE(frn_net_buy_amt,0))/100.0 AS NUMERIC),1)  AS frn_amt
            FROM price_history
            WHERE date >= ? AND date < ?
            GROUP BY stock_code
            """,
            _day_bounds(today),
        ).fetchall()
        flow_map = {r["stock_code"]: (float(r["inst_amt"] or 0), float(r["frn_amt"] or 0)) for r in flow_rows}

        rows = conn.execute(
            f"""
            WITH su_latest AS (
              SELECT DISTINCT ON (stock_code)
                     stock_code, stock_name, market, shares_issued, stock_type, sector_large
              FROM stock_universe
              ORDER BY stock_code, updated_at DESC
            )
            SELECT
              q.stock_code,
              su.stock_name,
              su.market,
              su.sector_large AS sector,
              su.shares_issued,
              q.last_price,
              q.trade_volume,
              mq.open_price AS minute_open,
              mq.close_price AS minute_close,
              mq.sum_volume AS minute_volume,
              mq.minute_ts
            FROM kiwoom_realtime_quote q
            JOIN su_latest su ON su.stock_code=q.stock_code
            LEFT JOIN LATERAL (
              SELECT m.minute_ts, m.open_price, m.close_price, m.sum_volume
              FROM kiwoom_minute_snapshot m
              WHERE m.stock_code=q.stock_code
                AND m.minute_ts >= ? AND m.minute_ts < ?
              ORDER BY m.minute_ts DESC
              LIMIT 1
            ) mq ON TRUE
            WHERE su.shares_issued > 0
              AND COALESCE(su.stock_type,'보통주')='보통주'
              AND COALESCE(su.stock_name,'') NOT LIKE '%ETF%'
              AND COALESCE(su.stock_name,'') NOT LIKE '%ETN%'
              {mkt_filter}
            """,
            (day_start, day_end),
        ).fetchall()

        # tick 기반 fallback 집계 (실시간/분봉 필드가 비어 있을 때 사용)
        tick_rows = conn.execute(
            """
            WITH tday AS MATERIALIZED (
              SELECT stock_code, event_ts, last_price, trade_volume, substr(event_ts,1,16) AS mkey
              FROM kiwoom_tick_history
              WHERE event_ts >= ? AND event_ts < ?
                AND stock_code IS NOT NULL
            ),
            day_vol AS (
              SELECT stock_code, SUM(COALESCE(trade_volume,0)) AS day_vol
              FROM tday
              GROUP BY stock_code
            ),
            day_last AS (
              SELECT DISTINCT ON (stock_code)
                     stock_code, event_ts AS max_ts, last_price AS day_last_price
              FROM tday
              ORDER BY stock_code, event_ts DESC, (COALESCE(last_price,0) > 0) DESC, last_price DESC NULLS LAST
            ),
            last_min AS (
              SELECT stock_code, MAX(mkey) AS mkey
              FROM tday
              GROUP BY stock_code
            ),
            last_min_ticks AS (
              SELECT t.*
              FROM tday t
              JOIN last_min l ON l.stock_code=t.stock_code AND l.mkey=t.mkey
            ),
            m_first AS (
              SELECT DISTINCT ON (stock_code)
                     stock_code, event_ts AS min_ts, last_price AS m_open
              FROM last_min_ticks
              ORDER BY stock_code, event_ts ASC, (COALESCE(last_price,0) > 0) DESC, last_price DESC NULLS LAST
            ),
            m_last AS (
              SELECT DISTINCT ON (stock_code)
                     stock_code, last_price AS m_close
              FROM last_min_ticks
              ORDER BY stock_code, event_ts DESC, (COALESCE(last_price,0) > 0) DESC, last_price DESC NULLS LAST
            ),
            m_vol AS (
              SELECT stock_code, SUM(COALESCE(trade_volume,0)) AS min_vol
              FROM last_min_ticks
              GROUP BY stock_code
            )
            SELECT
              f.stock_code,
              f.m_open,
              l.m_close,
              v.min_vol,
              d.day_vol,
              dl.day_last_price,
              dl.max_ts
            FROM m_first f
            JOIN m_last l ON l.stock_code=f.stock_code
            JOIN m_vol v ON v.stock_code=f.stock_code
            LEFT JOIN day_vol d ON d.stock_code=f.stock_code
            LEFT JOIN day_last dl ON dl.stock_code=f.stock_code
            """,
            (day_start, day_end),
        ).fetchall()
        tick_map = {
            str(r["stock_code"]).zfill(6): {
                "m_open": float(r["m_open"] or 0.0),
                "m_close": float(r["m_close"] or 0.0),
                "m_vol": float(r["min_vol"] or 0.0),
                "day_vol": float(r["day_vol"] or 0.0),
                "day_last_price": float(r["day_last_price"] or 0.0),
                "max_ts": r["max_ts"],
            }
            for r in tick_rows if r["stock_code"]
        }

        codes = [str(r["stock_code"]).zfill(6) for r in rows if r["stock_code"]]
        ph = ",".join("?" for _ in codes) if codes else "''"
        avg20_map = {}
        if codes:
            # 종목별 최근 20개 거래량(>0, date<today) 평균. 전체 이력 ROW_NUMBER 윈도우 대신
            # (stock_code,date) 인덱스를 쓰는 LATERAL로 종목당 20행만 읽는다(500종목 청크).
            uniq_codes = list(dict.fromkeys(codes))
            for k in range(0, len(uniq_codes), 500):
                chunk = uniq_codes[k:k + 500]
                vals = ",".join(["(?)"] * len(chunk))
                vrows = conn.execute(
                    f"""
                    SELECT v.code AS stock_code, AVG(x.volume) AS avg20
                    FROM (VALUES {vals}) AS v(code)
                    CROSS JOIN LATERAL (
                      SELECT volume FROM price_history
                      WHERE stock_code = v.code AND volume > 0 AND date < ?
                      ORDER BY date DESC LIMIT 20
                    ) x
                    GROUP BY v.code
                    """,
                    tuple(chunk) + (today,),
                ).fetchall()
                for r in vrows:
                    avg20_map[r["stock_code"]] = float(r["avg20"] or 0.0)

        cands = []
        for r in rows:
            code = str(r["stock_code"]).zfill(6)
            px = float(r["last_price"] or 0.0)
            vol = float(r["trade_volume"] or 0.0)
            if vol <= 0:
                vol = float(r["minute_volume"] or 0.0)
            t = tick_map.get(code) or {}
            if vol <= 0:
                vol = float(t.get("day_vol") or 0.0)
            shares = float(r["shares_issued"] or 0.0)
            m_open = float(r["minute_open"] or 0.0)
            m_close = float(r["minute_close"] or 0.0)
            if m_open <= 0:
                m_open = float(t.get("m_open") or 0.0)
            if m_close <= 0:
                m_close = float(t.get("m_close") or 0.0)
            if px <= 0:
                px = m_close
            if px <= 0:
                px = float(t.get("day_last_price") or 0.0)
            inst_amt, frn_amt = flow_map.get(code, (0.0, 0.0))
            flow_sum = inst_amt + frn_amt

            if px <= 0 or vol <= 0 or shares <= 0:
                continue
            turnover = (vol * 100.0 / shares)
            body_pct = ((m_close - m_open) / m_open * 100.0) if m_open > 0 else 0.0
            avg20 = float(avg20_map.get(code) or 0.0)
            vol_ratio = (vol / avg20) if avg20 > 0 else 0.0

            flow_ok = (inst_amt > 0 and frn_amt > 0) if require_dual_flow else (flow_sum > 0)
            if not (turnover >= min_turnover_pct and body_pct >= min_body_pct and vol_ratio >= min_vol_ratio and flow_ok):
                continue

            score = min(turnover * 4.0, 35.0) + min(body_pct * 5.0, 30.0) + min(vol_ratio * 10.0, 25.0) + min(max(flow_sum, 0)/5.0, 10.0)
            cands.append({
                "stock_code": code,
                "stock_name": r["stock_name"],
                "market": r["market"],
                "sector": r["sector"],
                "last_price": round(px, 2),
                "turnover_pct": round(turnover, 2),
                "body_pct": round(body_pct, 2),
                "vol_ratio_20d": round(vol_ratio, 2),
                "inst_net_buy_amt_억": round(inst_amt, 1),
                "frn_net_buy_amt_억": round(frn_amt, 1),
                "flow_sum_억": round(flow_sum, 1),
                "minute_ts": r["minute_ts"],
                "entry_price": round(px, 2),
                "tp_price_10pct": round(px * 1.10, 2),
                "sl_price_5pct": round(px * 0.95, 2),
                "time_stop_days": 3,
                "score": round(score, 2),
            })

        cands.sort(key=lambda x: (x["score"], x["turnover_pct"]), reverse=True)
        cands = cands[:top_n]

        if persist and cands:
            for c in cands:
                conn.execute(
                    """
                    INSERT INTO turnover_breakout_live_log
                    (run_ts, trade_date, market, stock_code, stock_name, score, last_price, turnover_pct, body_pct, vol_ratio_20d,
                     inst_net_buy_amt_억, frn_net_buy_amt_억, flow_sum_억, tp_price_10pct, sl_price_5pct)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        run_ts, today, market, c["stock_code"], c["stock_name"], c["score"], c["last_price"], c["turnover_pct"],
                        c["body_pct"], c["vol_ratio_20d"], c["inst_net_buy_amt_억"], c["frn_net_buy_amt_억"], c["flow_sum_억"],
                        c["tp_price_10pct"], c["sl_price_5pct"]
                    ),
                )
            conn.commit()

        return {
            "run_ts": run_ts,
            "trade_date": today,
            "market": market,
            "params": {
                "top_n": top_n,
                "min_turnover_pct": min_turnover_pct,
                "min_body_pct": min_body_pct,
                "min_vol_ratio": min_vol_ratio,
                "require_dual_flow": require_dual_flow,
                "persist": persist,
            },
            "data_health": {
                "realtime_quote_count": len(rows),
                "has_avg20_count": sum(1 for code in codes if (avg20_map.get(code, 0) > 0)),
                "has_flow_today_count": len(flow_map),
            },
            "strategy": {
                "name": "turnover_breakout_live_v1",
                "entry_rule": "실시간 회전율 + 최근 분봉 양봉 + 평균거래량 대비 거래량 배수 + 수급필터",
                "exit_rule": "익절 +10%, 손절 -5%, 3거래일 타임스탑",
            },
            "candidates": cands,
        }
    finally:
        conn.close()


# ── GET /api/market-indicators/investor-trend ──────────────────
@router.get("/investor-trend")
def get_investor_trend(
    market: str  = Query(default="kospi"),
    days:   int  = Query(default=60, ge=5, le=3650),
):
    """
    시장별(KOSPI/KOSDAQ) 기관/외국인/개인 순매수 추이.
    개별 종목 price_history를 stock_universe.market 기준으로 집계.
    지수 종가는 ^KS11 / ^KQ11 에서 별도 조회.
    """
    conn = _db()
    try:
        is_kospi = "kospi" in market.lower()
        market_aliases = ("KOSPI", "유가증권", "코스피") if is_kospi else ("KOSDAQ", "코스닥")
        idx_code = "^KS11"   if is_kospi else "^KQ11"
        since = (date.today() - timedelta(days=days)).strftime("%Y-%m-%d")

        # 1. 개별 종목 집계 — 수급 데이터가 실제로 있는 날만 포함
        market_placeholders = ",".join("?" for _ in market_aliases)
        inv_rows = conn.execute(
            f"""WITH su_latest AS (
                 SELECT stock_code, market,
                        ROW_NUMBER() OVER (PARTITION BY stock_code ORDER BY updated_at DESC) AS rn
                 FROM stock_universe
               ),
               ph_daily AS (
                 SELECT stock_code,
                        substr(date,1,10) AS d,
                        inst_net_buy_amt, frn_net_buy_amt, ind_net_buy_amt,
                        inst_net_buy, frn_net_buy, ind_net_buy,
                        ROW_NUMBER() OVER (
                          PARTITION BY stock_code, substr(date,1,10)
                          ORDER BY date DESC, id DESC
                        ) AS rn
                 FROM price_history
                 WHERE date >= ?
               )
               SELECT ph.d AS d,
                      SUM(COALESCE(ph.inst_net_buy_amt, 0)) / 100.0 AS inst_amt,
                      SUM(COALESCE(ph.frn_net_buy_amt,  0)) / 100.0 AS frn_amt,
                      SUM(COALESCE(ph.ind_net_buy_amt,  0)) / 100.0 AS ind_amt,
                      SUM(COALESCE(ph.inst_net_buy, 0))              AS inst_qty,
                      SUM(COALESCE(ph.frn_net_buy,  0))              AS frn_qty,
                      SUM(COALESCE(ph.ind_net_buy,  0))              AS ind_qty
               FROM ph_daily ph
               JOIN su_latest su ON ph.stock_code = su.stock_code AND su.rn = 1
               WHERE ph.rn = 1
                 AND su.market IN ({market_placeholders})
                 AND strftime('%w', ph.d) NOT IN ('0', '6')
                 AND (ph.inst_net_buy_amt != 0 OR ph.frn_net_buy_amt != 0
                      OR ph.inst_net_buy != 0  OR ph.frn_net_buy != 0)
               GROUP BY ph.d
               ORDER BY ph.d ASC""",
            (since, *market_aliases),
        ).fetchall()

        # 2. 지수 종가 — ^KS11 / ^KQ11
        idx_rows = conn.execute(
            """SELECT substr(date,1,10) AS d, MAX(close) AS close, MAX(volume) AS volume
               FROM price_history
               WHERE stock_code = ? AND date >= ? AND close > 0
                 AND strftime('%w', date) NOT IN ('0', '6')
               GROUP BY d
               ORDER BY d ASC""",
            (idx_code, since),
        ).fetchall()
        idx_map = {r[0]: (r[1], r[2]) for r in idx_rows}

        data = []
        for r in inv_rows:
            d = str(r[0])[:10]
            # 공휴일 필터링 (Python side)
            if not _is_kr_trading_day(d):
                continue
            close, volume = idx_map.get(d, (None, None))
            inst_val = round(r[1])
            frn_val  = round(r[2])
            ind_val  = round(r[3])
            has_supply = (abs(inst_val) > 0 or abs(frn_val) > 0)
            data.append({
                "date":       d,
                "close":      close,
                "volume":     volume,
                "inst_qty":   r[4],
                "frn_qty":    r[5],
                "ind_qty":    r[6],
                "inst_amt":   inst_val if has_supply else None,
                "frn_amt":    frn_val  if has_supply else None,
                "ind_amt":    ind_val  if has_supply else None,
                "has_supply": has_supply,
            })

        # 누적 데이터 추가
        cumulative_inst = 0.0
        cumulative_frn  = 0.0
        for item in data:
            cumulative_inst += (item["inst_amt"] or 0)
            cumulative_frn  += (item["frn_amt"]  or 0)
            item["cum_inst"] = round(cumulative_inst)
            item["cum_frn"]  = round(cumulative_frn)

        return {"market": market.upper(), "days": days, "data": data}
    finally:
        conn.close()


# ── GET /api/market-indicators/market-summary ──────────────────
def _market_investor_totals(conn, market_aliases: tuple, day: str) -> Optional[dict]:
    """해당 일자의 시장별 기관/외국인/개인 순매수(억원)를 종목별 price_history 합으로 구한다.

    지수 행(^KS11/^KQ11)의 수급 컬럼은 수집되지 않아(0/NULL) 요약 카드의 '오늘 수급'이 0으로 나왔다.
    investor-trend와 같은 집계(stock_universe.market 기준, 종목·일자 1행)를 단일 일자로 사용한다.
    수급 데이터가 없는 날이면 None.
    """
    start, end = _day_bounds(day)
    ph = ",".join("?" for _ in market_aliases)
    row = conn.execute(
        f"""WITH su_latest AS (
              SELECT stock_code, market,
                     ROW_NUMBER() OVER (PARTITION BY stock_code ORDER BY updated_at DESC) AS rn
              FROM stock_universe
            ),
            ph_day AS (
              SELECT stock_code, inst_net_buy_amt, frn_net_buy_amt, ind_net_buy_amt, inst_net_buy, frn_net_buy,
                     ROW_NUMBER() OVER (PARTITION BY stock_code ORDER BY date DESC, id DESC) AS rn
              FROM price_history WHERE date >= ? AND date < ?
            )
            SELECT SUM(COALESCE(p.inst_net_buy_amt,0))/100.0, SUM(COALESCE(p.frn_net_buy_amt,0))/100.0,
                   SUM(COALESCE(p.ind_net_buy_amt,0))/100.0,
                   SUM(CASE WHEN p.inst_net_buy_amt != 0 OR p.frn_net_buy_amt != 0
                             OR p.inst_net_buy != 0 OR p.frn_net_buy != 0 THEN 1 ELSE 0 END)
            FROM ph_day p JOIN su_latest su ON su.stock_code = p.stock_code AND su.rn = 1
            WHERE p.rn = 1 AND su.market IN ({ph})""",
        (start, end, *market_aliases),
    ).fetchone()
    if not row or not row[3]:
        return None
    return {"inst": round(row[0] or 0), "frn": round(row[1] or 0), "ind": round(row[2] or 0)}


@router.get("/market-summary")
def get_market_summary():
    """KOSPI / KOSDAQ 시장 요약 (최근 2일 기준)."""
    conn = _db()
    try:
        result = {}
        since = (date.today() - timedelta(days=400)).strftime("%Y-%m-%d")
        for mkt_label, code in [("KOSPI", "^KS11"), ("KOSDAQ", "^KQ11")]:
            # close row와 investor row가 날짜별로 분리되어 있으므로 GROUP BY
            rows = conn.execute(
                """SELECT substr(date,1,10) AS d,
                          MAX(close)                                AS close,
                          SUM(COALESCE(inst_net_buy,0))             AS inst_qty,
                          SUM(COALESCE(frn_net_buy,0))              AS frn_qty,
                          SUM(COALESCE(inst_net_buy_amt,0)/100)     AS inst_amt,
                          SUM(COALESCE(frn_net_buy_amt, 0)/100)     AS frn_amt,
                          SUM(COALESCE(ind_net_buy_amt, 0)/100)     AS ind_amt
                   FROM price_history
                   WHERE stock_code=? AND date >= ?
                   GROUP BY d
                   HAVING MAX(close) > 0
                   ORDER BY d DESC LIMIT 2""",
                (code, since),
            ).fetchall()
            if rows:
                t     = rows[0]
                p     = rows[1] if len(rows) > 1 else None
                chg   = round(t[1] - p[1], 2)         if p and p[1] else 0
                chg_r = round(chg / p[1] * 100, 2)    if p and p[1] else 0
                # inst: prefer _amt column (index 4), fallback to qty (index 2)
                aliases = ("KOSPI", "유가증권", "코스피") if mkt_label == "KOSPI" else ("KOSDAQ", "코스닥")
                totals = _market_investor_totals(conn, aliases, str(t[0])[:10])
                result[mkt_label] = {
                    "close":        t[1],
                    "change":       chg,
                    "change_rate":  chg_r,
                    "date":         str(t[0])[:10],
                    # 지수 행 수급은 비어 있어(0) 종목 합산을 우선, 없으면 기존 컬럼 폴백
                    "inst_net_amt": totals["inst"] if totals else round(t[4] or t[2] or 0),
                    "frn_net_amt":  totals["frn"] if totals else round(t[5] or t[3] or 0),
                    "ind_net_amt":  totals["ind"] if totals else round(t[6] or 0),
                }
            else:
                result[mkt_label] = None
        return result
    finally:
        conn.close()


# ── GET /api/market-indicators/index-investor ──────────────────
@router.get("/index-investor")
def get_index_investor(days: int = Query(default=20, ge=1, le=250)):
    """KOSPI + KOSDAQ 지수의 최근 N일 투자자 순매수 일별 데이터."""
    conn = _db()
    try:
        since = (date.today() - timedelta(days=days + 5)).strftime("%Y-%m-%d")
        result = {}
        for mkt_label, code in [("KOSPI", "^KS11"), ("KOSDAQ", "^KQ11")]:
            rows = conn.execute(
                """SELECT substr(date,1,10) AS d,
                          MAX(close) AS close,
                          SUM(inst_net_buy)           AS inst_qty,
                          SUM(frn_net_buy)            AS frn_qty,
                          SUM(inst_net_buy_amt)/100.0 AS inst_amt,
                          SUM(frn_net_buy_amt)/100.0  AS frn_amt
                   FROM price_history
                   WHERE stock_code=? AND date >= ?
                     AND strftime('%w', date) NOT IN ('0', '6')
                   GROUP BY d ORDER BY d ASC LIMIT ?""",
                (code, since, days),
            ).fetchall()
            result[mkt_label] = [
                {
                    "date":     str(r[0])[:10],
                    "close":    r[1],
                    "inst_amt": _pick_supply_amount(r[4], r[2]),
                    "frn_amt":  _pick_supply_amount(r[5], r[3]),
                }
                for r in rows
                if _is_kr_trading_day(str(r[0])[:10])  # 공휴일 제외
            ]
        return result
    finally:
        conn.close()


# ── GET /api/market-indicators/available-dates ─────────────────
@router.get("/available-dates")
def get_available_dates(limit: int = Query(default=30, ge=5, le=250)):
    """회전율/수급 데이터가 있는 최근 영업일 목록.
    주말(토/일)은 제외하며, 1종목 이상 수급 데이터가 있는 날짜 포함."""
    conn = _db()
    try:
        # 인덱스 탐색 범위 제한 — 요청 limit보다 넉넉히(주말·휴일 감안) 뒤쪽만 스캔하고,
        # 요일/휴일 판정은 파이썬(_is_kr_trading_day)에서 한다. 기존 substr(date,1,10)
        # + strftime('%w', date) 술어는 1,024만행 전체 seq scan을 유발해
        # 30초 statement_timeout → HTTP 500을 냈다(실측 재현).
        sql_limit = min(limit + 40, 290)
        lower = (date.today() - timedelta(days=sql_limit * 2 + 30)).strftime("%Y-%m-%d")
        rows = conn.execute(
            """SELECT substr(date,1,10) AS d, count(*) AS cnt
               FROM price_history
               WHERE date >= ?
                 AND stock_code NOT LIKE '%^%'
                 AND stock_code NOT LIKE 'GC%'
                 AND stock_code NOT LIKE 'CL%'
                 AND stock_code NOT LIKE 'ES%'
                 AND stock_code NOT LIKE 'NQ%'
                 AND stock_code NOT LIKE '%-F'
                 AND stock_code NOT LIKE '%=%'
                 AND (inst_net_buy_amt != 0 OR frn_net_buy_amt != 0)
               GROUP BY d
               HAVING count(*) >= 20
               ORDER BY d DESC LIMIT ?""",
            (lower, sql_limit),
        ).fetchall()
        # 20건 미만인 날도 fallback으로 포함 (주말은 여전히 제외)
        if not rows:
            rows = conn.execute(
                """SELECT substr(date,1,10) AS d, count(*) AS cnt
                   FROM price_history
                   WHERE date >= ?
                     AND stock_code NOT LIKE '%^%'
                     AND (COALESCE(inst_net_buy_amt, 0) != 0 OR COALESCE(frn_net_buy_amt, 0) != 0)
                   GROUP BY d
                   HAVING count(*) >= 1
                   ORDER BY d DESC LIMIT ?""",
                (lower, sql_limit),
            ).fetchall()
        
        all_dates = [r[0] for r in rows if _is_kr_trading_day(r[0])][:limit]
        logger.info(f"Available dates found: {all_dates}")
        return all_dates
    finally:
        conn.close()


@router.get("/volume-surge")
def get_volume_surge(
    market: str = Query(default="ALL", description="KR | US | ALL"),
    limit: int = Query(default=50, ge=5, le=200),
):
    """거래량 급등 랭킹. 최신 거래량을 직전 20거래일 평균과 비교한다."""
    market = (market or "ALL").upper()
    conn = _db()
    try:
        # 전체 price_history를 GROUP BY하면 statement timeout이 나므로, 최신일 기준 7일 하한을 먼저 적용해 스캔 범위를 줄인다.
        _mx = conn.execute("SELECT MAX(date) FROM price_history").fetchone()
        _lower = (
            (datetime.strptime(str(_mx[0])[:10], "%Y-%m-%d") - timedelta(days=7)).strftime("%Y-%m-%d")
            if _mx and _mx[0] else "1900-01-01"
        )
        rows = conn.execute(
            """
            WITH latest AS (
                SELECT stock_code, MAX(date) AS trade_ts
                FROM price_history
                WHERE date >= ?
                  AND stock_code NOT LIKE '%^%'
                  AND stock_code NOT LIKE 'GC%'
                  AND stock_code NOT LIKE 'CL%'
                  AND stock_code NOT LIKE 'ES%'
                  AND stock_code NOT LIKE 'NQ%'
                  AND stock_code NOT LIKE '%-F'
                  AND stock_code NOT LIKE '%=%'
                  AND (
                    stock_code !~ '^[0-9]{6}$'
                    OR EXISTS (
                        SELECT 1 FROM stock_universe u
                        WHERE u.stock_code = price_history.stock_code
                    )
                  )
                  AND close > 0
                  AND volume > 0
                GROUP BY stock_code
                HAVING MAX(date) >= (
                    (SELECT MAX(date)::date FROM price_history) - INTERVAL '7 days'
                )::text
            ),
            volume_stats AS (
                SELECT l.stock_code, substr(l.trade_ts,1,10) AS trade_date,
                       t.volume AS today_volume, t.close AS today_close,
                       a.avg_vol20
                FROM latest l
                JOIN price_history t
                  ON t.stock_code = l.stock_code AND t.date = l.trade_ts
                JOIN LATERAL (
                    SELECT AVG(h.volume) AS avg_vol20, COUNT(*) AS sample_count
                    FROM (
                        SELECT p.volume
                        FROM price_history p
                        WHERE p.stock_code = l.stock_code
                          AND p.date < l.trade_ts
                          AND p.close > 0 AND p.volume > 0
                        ORDER BY p.date DESC
                        LIMIT 20
                    ) h
                ) a ON a.sample_count >= 10
            )
            SELECT stock_code, trade_date, today_volume, today_close, avg_vol20,
                   CAST(today_volume AS REAL) / avg_vol20 AS vr20
            FROM volume_stats
            ORDER BY vr20 DESC
            LIMIT ?
            """,
            (_lower, limit * 4),
        ).fetchall()

        codes = [r[0] for r in rows]
        name_map = {}
        if codes:
            placeholders = ",".join("?" * len(codes))
            name_rows = conn.execute(
                f"SELECT stock_code, stock_name FROM stock_universe WHERE stock_code IN ({placeholders})",
                codes,
            ).fetchall()
            name_map = {r[0]: r[1] for r in name_rows}

        result = []
        for r in rows:
            code = r[0]
            is_kr = code.isdigit() and len(code) == 6
            if market == "KR" and not is_kr:
                continue
            if market == "US" and is_kr:
                continue
            result.append({
                "stock_code": code,
                "stock_name": name_map.get(code, code),
                "trade_date": r[1],
                "today_volume": r[2],
                "today_close": r[3],
                "avg_vol20": round(r[4]) if r[4] else None,
                "vr20": round(r[5], 2) if r[5] else None,
                "market": "KR" if is_kr else "US",
            })
            if len(result) >= limit:
                break
        return result
    finally:
        conn.close()


# ══════════════════════════════════════════════════════════════════
# 대차정보 API (short_rank_daily, short_monthly_stat, short_foreign_*)
# ══════════════════════════════════════════════════════════════════

@router.get("/short-dates")
def get_short_dates(limit: int = 30):
    """대차종목순위 수집된 날짜 목록."""
    conn = connect_primary_db(timeout=30)
    try:
        rows = conn.execute(
            "SELECT DISTINCT bas_dt FROM short_rank_daily ORDER BY bas_dt DESC LIMIT ?",
            (limit,)
        ).fetchall()
        return [r[0] for r in rows]
    finally:
        conn.close()


@router.get("/short-rank")
def get_short_rank(date: str = "", limit: int = 50, sort_by: str = "lnb_rman_stck_cnt"):
    """일별 대차종목순위 (잔여주식수/잔액 상위).

    sort_by: lnb_rman_stck_cnt(잔여주식수) | lnb_bal(잔액) | lnb_ccl_stck_cnt(체결주식수)
    """
    conn = connect_primary_db(timeout=30)
    conn.row_factory = _sl.Row
    try:
        # 날짜 결정
        if not date:
            row = conn.execute("SELECT MAX(bas_dt) FROM short_rank_daily").fetchone()
            date = row[0] if row and row[0] else ""
        if not date:
            return {"date": "", "rows": []}

        valid_cols = {"lnb_rman_stck_cnt", "lnb_bal", "lnb_ccl_stck_cnt"}
        order_col  = sort_by if sort_by in valid_cols else "lnb_rman_stck_cnt"

        rows = conn.execute(f"""
            SELECT s.bas_dt, s.isin_cd, s.stock_code, s.stock_name,
                   s.lnb_ccl_stck_cnt, s.rcal_rdpt_stck_cnt, s.rdpt_stck_cnt,
                   s.lnb_rman_stck_cnt, s.lnb_bal, s.lnb_scrt_dcd,
                   u.market, u.sector_small as sector
            FROM short_rank_daily s
            LEFT JOIN stock_universe u ON s.stock_code = u.stock_code
            WHERE s.bas_dt = ?
              AND s.lnb_scrt_dcd IN ('21','')  -- 주식만 (채권 제외)
            ORDER BY s.{order_col} DESC NULLS LAST
            LIMIT ?
        """, (date, limit)).fetchall()

        return {"date": date, "rows": [dict(r) for r in rows]}
    finally:
        conn.close()


@router.get("/short-history")
def get_short_history(code: str = "", name: str = "", days: int = 60):
    """종목별 대차거래현황 추이 (short_sell_daily 기반)."""
    conn = connect_primary_db(timeout=30)
    conn.row_factory = _sl.Row
    try:
        # 종목코드/이름 해결
        stock_code = code
        stock_name = name
        if not stock_code and name:
            row = conn.execute(
                "SELECT stock_code, stock_name FROM stock_universe WHERE stock_name=? LIMIT 1",
                (name,)
            ).fetchone()
            if row:
                stock_code = row["stock_code"]
                stock_name = row["stock_name"]
        if not stock_code:
            return {"history": [], "stock_name": ""}

        if not stock_name:
            row = conn.execute("SELECT stock_name FROM stock_universe WHERE stock_code=?", (stock_code,)).fetchone()
            stock_name = row["stock_name"] if row else stock_code

        cutoff = (datetime.today() - timedelta(days=days)).strftime("%Y%m%d")
        rows = conn.execute("""
            SELECT bas_dt, borrow_bal_qty, short_qty
            FROM short_sell_daily
            WHERE stock_code = ? AND bas_dt >= ?
              AND stock_code != '000000'
            ORDER BY bas_dt ASC
        """, (stock_code, cutoff)).fetchall()

        history = [{"date": r["bas_dt"], "borrow_bal_qty": r["borrow_bal_qty"], "short_qty": r["short_qty"]} for r in rows]
        return {"stock_code": stock_code, "stock_name": stock_name, "history": history}
    finally:
        conn.close()


@router.get("/short-foreign")
def get_short_foreign(days: int = 120):
    """내외국인 대차잔고비교 + 거래량 추이 (최근 N일)."""
    conn = connect_primary_db(timeout=30)
    conn.row_factory = _sl.Row
    try:
        cutoff = (datetime.today() - timedelta(days=days)).strftime("%Y%m%d")

        bal_rows = conn.execute("""
            SELECT bas_dt, ntiv_brw_bal, forg_brw_bal, brw_bal_forg_rto,
                   ntiv_lndn_bal, forg_lndn_bal, lndn_bal_forg_rto
            FROM short_foreign_balance WHERE bas_dt >= ? ORDER BY bas_dt ASC
        """, (cutoff,)).fetchall()

        trad_rows = conn.execute("""
            SELECT bas_dt, forg_lnb_ccl_stck_cnt, forg_lnb_ccl_amt,
                   ntiv_lnb_ccl_stck_cnt, ntiv_lnb_ccl_amt,
                   sum_lnb_ccl_stck_cnt, sum_lnb_ccl_amt
            FROM short_foreign_trade WHERE bas_dt >= ? ORDER BY bas_dt ASC
        """, (cutoff,)).fetchall()

        latest_balance_date = bal_rows[-1]["bas_dt"] if bal_rows else ""
        latest_trade_date = trad_rows[-1]["bas_dt"] if trad_rows else ""
        return {
            "balance": [dict(r) for r in bal_rows],
            "trade": [dict(r) for r in trad_rows],
            "latest_balance_date": latest_balance_date,
            "latest_trade_date": latest_trade_date,
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
    finally:
        conn.close()


@router.get("/short-monthly")
def get_short_monthly(months: int = 24):
    """월별 대차거래현황 집계 (최근 N개월)."""
    conn = connect_primary_db(timeout=30)
    conn.row_factory = _sl.Row
    try:
        rows = conn.execute("""
            SELECT bas_dt, lnb_expr_itms_cnt, lnb_ccl_stck_cnt, lnb_ccl_amt,
                   lnb_rdpt_stck_cnt, lnb_rdpt_amt, lnb_rman_stck_cnt, lnb_bal
            FROM short_monthly_stat ORDER BY bas_dt DESC LIMIT ?
        """, (months,)).fetchall()
        return {"rows": [dict(r) for r in reversed(rows)]}
    finally:
        conn.close()


@router.get("/market-cash")
def get_market_cash(days: int = Query(default=365 * 3, ge=30, le=365 * 5)):
    """국내 증시 고객예탁금/신용잔고 추이.

    source: 네이버 금융 증시자금동향(sise_deposit)
    unit: 억원
    """
    # 단기 구간(<=1년)은 일별 해상도 확보를 위해 네이버 우선 사용.
    # 장기 구간(>1년)은 ECOS(공식) 우선 사용.
    payload = _fetch_market_cash_3y_naver() if days <= 365 else _fetch_market_cash_3y()
    if days <= 365 and not payload.get("rows"):
        payload = _fetch_market_cash_3y()  # daily source down -> monthly ECOS instead of an empty chart
    rows = payload.get("rows", [])
    if not rows:
        return {**payload, "rows": []}

    cutoff = (date.today() - timedelta(days=days)).strftime("%Y-%m-%d")
    trimmed = [r for r in rows if r["date"] >= cutoff]
    # 월간 계열(ECOS)에서는 단기 구간에 1포인트만 걸리는 경우가 있어
    # 차트가 비어 보이지 않도록 최소 2포인트를 보장한다.
    if len(trimmed) < 2 and rows:
        older = [r for r in rows if r["date"] < cutoff]
        need = 2 - len(trimmed)
        if need > 0 and older:
            trimmed = older[-need:] + trimmed

    return {
        **payload,
        "days": days,
        "rows": trimmed,
    }

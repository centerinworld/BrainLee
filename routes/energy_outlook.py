"""routes/energy_outlook.py — Stock Lab「에너지 투자 가이드」 데이터 (2026-10-17)

GET /api/energy-outlook/summary  원자재(브렌트·WTI·천연가스·미국 원유재고) 스냅샷 + 국내·미국 에너지 종목 묶음별 수익률
                                 + 트릴리온 채널 에너지 글 월별 건수
GET /api/energy-outlook/posts    트릴리온 채널 에너지 글 최신순(주제 필터, 발췌 500자 + 원문 링크)

원문: telegram_channel_posts(channel_id='Trillion_labs', 08:30 telegram_collector가 매일 수집). 주제 분류는 energy_outlook.classify.
수익률은 국내 원주가(price_history)·미국 수정주가(us_price_history) 기준이며 분할·무상증자 보정은 하지 않는다.
읽기 전용·공개 조회. 10분 캐시.
"""
from __future__ import annotations

import time
import logging
import threading
from collections import Counter, defaultdict

from fastapi import APIRouter, Query

from db_compat import connect_primary_db
from energy_outlook import CHANNEL_ID, TOPICS, GENERAL_TOPICS, classify, classify_all
from endpoint_swr_cache import BoundedTTLMap

router = APIRouter()
logger = logging.getLogger(__name__)

WAR_START = "2026-02-27"   # 2026-02-28 이스라엘의 이란 공습 직전 거래일(호르무즈 위기 기준점)
YEAR_START = "2025-12-31"
TTL = 600.0
# Company responses contain charts, financial tables and report text. The key
# includes caller-controlled stock codes, so a plain dict grows for every code
# visited by the stock bundle. Keep the tuple(timestamp, payload) shape below
# so stale-while-refreshing behavior remains unchanged.
_CACHE = BoundedTTLMap(
    max_entries=128,
    max_bytes=32 * 1024 * 1024,
    max_entry_bytes=4 * 1024 * 1024,
)
_REFRESHING: set[str] = set()
_REFRESH_LOCK = threading.Lock()

KR_GROUPS = [
    ("refining", "정유", [("010950", "S-Oil"), ("096770", "SK이노베이션"), ("078930", "GS"), ("267250", "HD현대")]),
    ("gas", "가스·LPG", [("036460", "한국가스공사"), ("018670", "SK가스"), ("017940", "E1"), ("004690", "삼천리")]),
    ("ship", "조선·LNG선 기자재", [("009540", "HD한국조선해양"), ("042660", "한화오션"), ("010140", "삼성중공업"),
                                ("033500", "동성화인텍"), ("017960", "한국카본")]),
    ("pipe", "에너지 강관·플랜트", [("306200", "세아제강"), ("005010", "휴스틸"), ("014620", "성광벤드"),
                                 ("023160", "태광"), ("028050", "삼성E&A")]),
    ("nuclear", "원전", [("034020", "두산에너빌리티"), ("052690", "한전기술"), ("051600", "한전KPS"),
                        ("105840", "우진"), ("083650", "비에이치아이")]),
    ("grid", "전력기기·전선", [("267260", "HD현대일렉트릭"), ("298040", "효성중공업"), ("010120", "LS ELECTRIC"),
                           ("001440", "대한전선")]),
    ("utility", "전력·트레이딩", [("015760", "한국전력"), ("047050", "포스코인터내셔널")]),
]

US_GROUPS = [
    ("refining", "미국 정유", ["VLO", "MPC", "PSX", "PBF", "DINO"]),
    ("tanker", "탱커(유조선)", ["FRO", "ECO", "DHT", "INSW", "TNK", "STNG"]),
    ("drilling", "해양시추·서비스", ["RIG", "NE", "VAL", "TDW", "SLB", "HAL", "BKR"]),
    ("major", "메이저·생산", ["XOM", "CVX", "SHEL", "TTE", "BP", "COP", "OXY", "CNQ", "SU"]),
    ("gas", "천연가스·LNG", ["LNG", "VG", "EQT", "AR", "RRC", "KMI", "WMB", "ET"]),
    ("coal", "석탄", ["BTU", "AMR", "HCC", "ARLP"]),
    ("nuclear", "원자력·우라늄", ["CCJ", "LEU", "UEC", "NXE", "CEG", "TLN", "SMR", "OKLO"]),
    ("power", "전력·가스발전", ["VST", "NRG", "GEV", "BE"]),
    ("etf", "ETF", ["XLE", "XOP", "OIH", "URA"]),
]

COMMODITIES = [
    ("COMM_OIL_BRENT", "브렌트유", "$/bbl"), ("COMM_OIL_WTI", "WTI", "$/bbl"),
    ("COMM_NATURAL_GAS", "천연가스(헨리허브)", "$/MMBtu"), ("OIL_STOCKS_EX_SPR", "미국 상업 원유재고", "천 배럴"),
]


def _pct(a, b):
    return round((a / b - 1) * 100, 1) if a and b else None


def _stats(series: list[tuple[str, float]]) -> dict | None:
    """series: (date, close) 오름차순."""
    s = [(d, v) for d, v in series if v]
    if not s:
        return None
    last_d, last = s[-1]

    def back(n):
        return s[-1 - n][1] if len(s) > n else None

    def on_or_before(day):
        prev = [v for d, v in s if d <= day]
        return prev[-1] if prev else None

    return {
        "date": last_d, "last": round(last, 2),
        "r1m": _pct(last, back(21)), "r3m": _pct(last, back(63)),
        "ytd": _pct(last, on_or_before(YEAR_START)), "war": _pct(last, on_or_before(WAR_START)),
    }


def _avg(rows, key):
    vals = [r[key] for r in rows if r.get(key) is not None]
    return round(sum(vals) / len(vals), 1) if vals else None


def _build_summary() -> dict:
    conn = connect_primary_db(timeout=30)
    try:
        comm = []
        for code, label, unit in COMMODITIES:
            rows = conn.execute(
                "SELECT date, value FROM global_macro_data WHERE indicator_code=? AND date>='2025-06-01' ORDER BY date",
                (code,)).fetchall()
            st = _stats([(r[0], float(r[1]) if r[1] is not None else None) for r in rows])
            if st:
                if code == "OIL_STOCKS_EX_SPR":   # 주간 지표 — 거래일 기준 1M/3M 대신 4주/13주
                    s = [(r[0], float(r[1])) for r in rows if r[1] is not None]
                    st["r1m"] = _pct(s[-1][1], s[-5][1]) if len(s) > 4 else None
                    st["r3m"] = _pct(s[-1][1], s[-14][1]) if len(s) > 13 else None
                comm.append({"code": code, "label": label, "unit": unit, **st})

        # 국내는 공용 조정 가격 로더(확정 기업행위 계수로 후진 조정, 잠정 가격 제외) — 원주가로 계산하면
        # LS ELECTRIC 2026-04-13 5:1 주식 수 증가가 -77% 가짜 하락으로 잡힌다.
        from backtest_common import load_adjusted_prices
        adj = load_adjusted_prices(conn, [c for _, _, it in KR_GROUPS for c, _ in it],
                                   "2025-06-01", time.strftime("%Y-%m-%d"))
        kr = []
        for key, label, items in KR_GROUPS:
            stocks = []
            for code, name in items:
                a = adj.get(code)
                if not a or not a["dates"]:
                    continue
                st = _stats(list(zip(a["dates"], a["close"])))
                if not st:
                    continue
                # 계수 미확정 단절이 걸친 기간의 수익률은 표시하지 않는다(근거 없는 값 금지).
                for k, since in (("r1m", a["dates"][max(0, len(a["dates"]) - 22)]),
                                 ("r3m", a["dates"][max(0, len(a["dates"]) - 64)]),
                                 ("ytd", YEAR_START), ("war", WAR_START)):
                    if any(b > since for b in a["breaks"]):
                        st[k] = None
                stocks.append({"code": code, "name": name, **st})
            kr.append({"key": key, "label": label, "stocks": stocks,
                       "avg_war": _avg(stocks, "war"), "avg_1m": _avg(stocks, "r1m")})

        us = []
        names = {r[0]: r[1] for r in conn.execute(
            "SELECT ticker, company_name FROM us_stock_meta WHERE ticker = ANY(%s)",
            ([t for _, _, ts in US_GROUPS for t in ts],)).fetchall()}
        for key, label, tickers in US_GROUPS:
            stocks = []
            for t in tickers:
                rows = conn.execute(
                    "SELECT date, close FROM us_price_history WHERE ticker=? AND date>='2025-06-01' ORDER BY date",
                    (t,)).fetchall()
                st = _stats([(r[0], float(r[1]) if r[1] is not None else None) for r in rows])
                if st:
                    stocks.append({"ticker": t, "name": names.get(t) or t, **st})
            us.append({"key": key, "label": label, "stocks": stocks,
                       "avg_war": _avg(stocks, "war"), "avg_1m": _avg(stocks, "r1m")})

        bench = []
        for label, sql, code in (("코스피", "price_history", "^KS11"), ("코스닥", "price_history", "^KQ11"),
                                 ("S&P500(SPY)", "us_price_history", "SPY")):
            col = "stock_code" if sql == "price_history" else "ticker"
            rows = conn.execute(f"SELECT date, close FROM {sql} WHERE {col}=? AND date>='2025-06-01' ORDER BY date",
                                (code,)).fetchall()
            st = _stats([(r[0], float(r[1]) if r[1] is not None else None) for r in rows])
            if st:
                bench.append({"label": label, **st})

        posts = conn.execute(
            "SELECT msg_date, text FROM telegram_channel_posts WHERE channel_id=? ORDER BY message_id",
            (CHANNEL_ID,)).fetchall()
        by_month: dict = defaultdict(Counter)
        total = 0
        for d, t in posts:
            tp = classify(t)
            if tp:
                total += 1
                for k in tp:
                    by_month[(d or "")[:7]][k] += 1
        return {
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "war_start": WAR_START,
            "commodities": comm, "benchmarks": bench, "kr": kr, "us": us,
            "trillion": {
                "posts_total": len(posts), "energy_posts": total,
                "latest": posts[-1][0] if posts else None,
                "topics": {**{k: v["label"] for k, v in TOPICS.items()}, **{k: v["label"] for k, v in GENERAL_TOPICS.items()}},
                "by_month": [{"month": m, **dict(c)} for m, c in sorted(by_month.items()) if m],
            },
        }
    finally:
        conn.close()


@router.get("/summary")
def energy_summary():
    hit = _CACHE.get("summary")
    if hit and time.time() - hit["at"] < TTL:
        return hit["data"]
    if hit:
        _start_refresh("summary", _build_summary)
        return hit["data"]
    return _refresh_sync("summary", _build_summary)


@router.get("/posts")
def energy_posts(topic: str = Query("all"), limit: int = Query(40, ge=1, le=200)):
    key = f"posts:{topic}:{limit}"
    hit = _CACHE.get(key)
    if hit and time.time() - hit["at"] < TTL:
        return hit["data"]
    conn = connect_primary_db(timeout=30)
    try:
        rows = conn.execute(
            "SELECT message_id, msg_date, text, views FROM telegram_channel_posts "
            "WHERE channel_id=? AND msg_date >= to_char(now() - interval '120 days', 'YYYY-MM-DD') "
            "ORDER BY message_id DESC", (CHANNEL_ID,)).fetchall()
    finally:
        conn.close()
    out = []
    for mid, d, t, v in rows:
        tp = classify_all(t)
        if not tp or (topic != "all" and topic not in tp):
            continue
        out.append({"id": mid, "date": d, "topics": tp, "views": v,
                    "excerpt": t[:500] + ("…" if len(t) > 500 else ""),
                    "url": f"https://t.me/{CHANNEL_ID}/{mid}"})
        if len(out) >= limit:
            break
    data = {"topic": topic, "count": len(out), "posts": out}
    _CACHE[key] = {"at": time.time(), "data": data}
    return data


def _stock_mentions(conn, texts: list[str]) -> dict[int, list[dict]]:
    """게시물 본문에서 정식 종목명/미국 회사명을 보수적으로 연결한다."""
    names = conn.execute("SELECT stock_code, stock_name FROM stock_universe WHERE stock_name IS NOT NULL").fetchall()
    us = conn.execute("SELECT ticker, company_name, sector, industry FROM us_stock_meta WHERE company_name IS NOT NULL").fetchall()
    catalog = [(str(r[0]), str(r[1]), "kr", None) for r in names if len(str(r[1])) >= 2]
    catalog += [(str(r[0]), str(r[1]), "us", (r[2] or r[3] or "")) for r in us if len(str(r[1])) >= 3]
    out = {}
    for idx, text in enumerate(texts):
        hits = []
        for code, name, market, sector in catalog:
            if name in text:
                source = "stock_info"
                if market == "us" and any(x in (sector or "").lower() for x in ("biotech", "biotechnology", "pharmaceutical")):
                    source = "stock_info_biotech"
                hits.append({"code": code, "name": name, "market": market, "source": source})
        out[idx] = hits[:20]
    return out


@router.get("/topics")
def trillion_topics(limit: int = Query(120, ge=1, le=500)):
    """트릴리온 전체 글을 주제별로 묶고, 본문에 직접 등장한 종목을 표시한다."""
    key = f"topics:{limit}"
    hit = _CACHE.get(key)
    if hit and time.time() - hit["at"] < TTL:
        return hit["data"]
    if hit:
        _start_refresh(key, lambda: _build_topics(limit))
        return hit["data"]
    return _refresh_sync(key, lambda: _build_topics(limit))


def _refresh_sync(key: str, builder):
    data = builder()
    _CACHE[key] = {"at": time.time(), "data": data}
    return data


def _start_refresh(key: str, builder) -> None:
    """Refresh one expired entry in the background while serving its stale value."""
    with _REFRESH_LOCK:
        if key in _REFRESHING:
            return
        _REFRESHING.add(key)

    def _run() -> None:
        try:
            _refresh_sync(key, builder)
        except Exception:
            logger.exception("energy outlook background refresh failed (key=%s)", key)
        finally:
            with _REFRESH_LOCK:
                _REFRESHING.discard(key)

    threading.Thread(target=_run, daemon=True, name=f"EnergyOutlookRefresh-{key}").start()


def _build_topics(limit: int) -> dict:
    conn = connect_primary_db(timeout=30)
    try:
        rows = conn.execute(
            "SELECT message_id, msg_date, text, views FROM telegram_channel_posts "
            "WHERE channel_id=? AND msg_date >= to_char(now() - interval '120 days', 'YYYY-MM-DD') "
            "ORDER BY message_id DESC", (CHANNEL_ID,)).fetchall()
        texts = [r[2] or "" for r in rows]
        mentioned = _stock_mentions(conn, texts)
    finally:
        conn.close()
    labels = {**{k: v["label"] for k, v in TOPICS.items()}, **{k: v["label"] for k, v in GENERAL_TOPICS.items()}}
    cats = {k: {"key": k, "label": label, "post_count": 0, "stocks": Counter()} for k, label in labels.items()}
    posts = []
    for i, row in enumerate(rows):
        mid, d, text, views = row
        topics = classify_all(text)
        if not topics:
            continue
        stocks = mentioned.get(i, [])
        for topic in topics:
            cats[topic]["post_count"] += 1
            for stock in stocks:
                cats[topic]["stocks"][stock["code"]] += 1
        if len(posts) < limit:
            posts.append({"id": mid, "date": d, "topics": topics, "views": views,
                          "stocks": stocks, "excerpt": text[:500] + ("…" if len(text) > 500 else ""),
                          "url": f"https://t.me/{CHANNEL_ID}/{mid}"})
    category_rows = []
    for key, item in cats.items():
        stock_rows = [{"code": code, "mentions": count} for code, count in item["stocks"].most_common(20)]
        category_rows.append({"key": key, "label": item["label"], "post_count": item["post_count"], "stocks": stock_rows})
    return {"channel": CHANNEL_ID, "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "post_count": len(posts), "categories": [x for x in category_rows if x["post_count"]], "posts": posts}


# ── 종목 분석 창 (2026-10-17) ─────────────────────────────────────────────
_KR_NAMES = {c: n for _, _, it in KR_GROUPS for c, n in it}


def _kr_bucket(code):
    return next((label for _, label, it in KR_GROUPS if any(c == code for c, _ in it)), None)


def _us_bucket(t):
    return next((label for _, label, ts in US_GROUPS if t in ts), None)


@router.get("/company/{code}")
async def energy_company(code: str):
    """종목명 클릭 시 분석 창. 국내(6자리)는 국내종목 화면과 같은 API를 호출해 같은 숫자를 쓴다."""
    import asyncio
    import httpx
    from energy_outlook_notes import NOTES
    import theme_company as tc

    code = code.strip().upper()
    key = f"company:{code}"
    hit = _CACHE.get(key)
    if hit and time.time() - hit["at"] < TTL:
        return hit["data"]
    base = "http://127.0.0.1:8000"
    is_kr = code.isdigit() and len(code) == 6

    async def get(client, url):
        try:
            r = await client.get(base + url, timeout=20.0)
            return r.json() if r.status_code == 200 else None
        except Exception:
            return None

    async with httpx.AsyncClient() as client:
        if is_kr:
            fin, fq, fund, mix, cons, chart = await asyncio.gather(
                get(client, f"/api/dashboard/financial-table/{code}?type=annual&report_type=CFS"),
                get(client, f"/api/dashboard/financial-table/{code}?type=quarter&report_type=CFS"),
                get(client, f"/api/dashboard/fundamentals/{code}"),
                get(client, f"/api/dashboard/revenue-mix/{code}"),
                get(client, f"/api/consensus/{code}"),
                get(client, f"/api/dashboard/chart/{code}?days=400"),
            )
        else:
            det, chart = await asyncio.gather(get(client, f"/api/us/stocks/detail/{code}"),
                                              get(client, f"/api/us/stocks/chart/{code}?days=400"))

    note = NOTES.get(code)
    if is_kr:
        fin = [r for r in (fin or []) if r.get("revenue") is not None][-6:]
        rev_by_year = {int(str(r["period"])[:4]): r["revenue"] * 1e8 for r in fin if str(r["period"])[:4].isdigit()}  # 억원 → 원
        conn = connect_primary_db(timeout=30)
        try:
            u = conn.execute("SELECT stock_name, market, sector_large, market_cap FROM stock_universe WHERE stock_code=?", (code,)).fetchone()
            seg_year, segs = tc.latest_valid_segments(conn, code, rev_by_year)
        finally:
            conn.close()
        import asyncio as _a
        overview = await _a.to_thread(tc.dart_overview, code)
        cons_s = (cons or {}).get("summary") or {}
        data = {
            "market": "KR", "code": code, "name": (u[0] if u else _KR_NAMES.get(code, code)),
            "exchange": u[1] if u else None, "sector": u[2] if u else None, "bucket": _kr_bucket(code),
            "market_cap_억": float(u[3]) if u and u[3] is not None else None,
            "note": note, "overview": overview,
            "valuation": {k: (fund or {}).get(k) for k in ("per", "pbr", "roe", "forward_per", "forward_period", "high52", "low52")} | {
                "ttm_per": ((fund or {}).get("ttm") or {}).get("per"), "ttm_opm": ((fund or {}).get("ttm") or {}).get("opm"),
                "major_holder": (fund or {}).get("major_holder_name")},
            "annual": [{"period": r["period"], "revenue": r["revenue"], "op_profit": r["op_profit"], "net_income": r["net_income"],
                        "opm": r.get("opm")} for r in fin],
            "quarters": [{"period": r["period"], "revenue": r["revenue"], "op_profit": r["op_profit"], "net_income": r["net_income"],
                          "opm": r.get("opm")} for r in [r for r in (fq or []) if r.get("revenue") is not None][-6:]],
            "unit": "억원",
            "segments": segs, "segment_year": seg_year,
            "segment_note": None if segs else "검증(파서 판정 ok·ok_gross)을 통과한 사업부문 표가 없음",
            "products": ((mix or {}).get("product_mix") or [])[:8], "product_year": (mix or {}).get("product_mix_year"),
            "geography": ((mix or {}).get("geography") or [None])[0],
            "dividend": ((mix or {}).get("dividends") or [None])[0],
            "consensus": {k: cons_s.get(k) for k in ("avg_target", "max_target", "min_target", "count", "buy_count", "hold_count", "sell_count", "latest_date")},
            "recent_reports": [{"date": r.get("report_date"), "firm": r.get("securities_firm"), "title": r.get("report_title"),
                                "target": r.get("target_price"), "opinion": r.get("opinion")} for r in ((cons or {}).get("records") or [])[:5]],
            "chart": [{"date": r["date"], "close": r["close"]} for r in (chart or [])][-260:],
            "full_page": {"tab": "analysis", "label": "국내종목 상세 분석 열기"},
        }
    else:
        det = det or {}
        conn = connect_primary_db(timeout=30)
        try:
            prof = await __import__("asyncio").to_thread(tc.us_profile, conn, code)
        finally:
            conn.close()
        fa = sorted(det.get("financial_annual") or [], key=lambda r: r["period"])[-5:]
        fq = sorted(det.get("financial_quarter") or [], key=lambda r: r["period"])[-6:]
        rec = (det.get("recommendations_summary") or [{}])[0]
        data = {
            "market": "US", "code": code, "name": det.get("name") or (prof or {}).get("long_name") or code,
            "exchange": det.get("exchange"), "sector": det.get("industry") or det.get("sector"), "bucket": _us_bucket(code),
            "market_cap_usd": det.get("market_cap"), "price": det.get("price"), "as_of": det.get("as_of"),
            "note": note, "overview": ({"text": prof.get("summary"), "source": "yfinance(영문)", "url": prof.get("website")} if prof and prof.get("summary") else None),
            "valuation": {"per": det.get("per"), "pbr": det.get("pbr"), "roe": det.get("roe"), "fcf_yield": det.get("fcf_yield"),
                          "debt_to_equity": det.get("debt_to_equity"), "high52": det.get("high_52w"), "low52": det.get("low_52w"),
                          "dividend_yield": det.get("dividend_yield"), "system_label": det.get("system_label")},
            "annual": [{"period": r["period"][:4], "revenue": r.get("revenue"), "op_profit": r.get("operating_income"),
                        "net_income": r.get("net_income"), "opm": r.get("opm")} for r in fa],
            "quarters": [{"period": r["period"][:7], "revenue": r.get("revenue"), "op_profit": r.get("operating_income"),
                          "net_income": r.get("net_income"), "opm": r.get("opm")} for r in fq],
            "unit": "USD",
            "analyst": {k: rec.get(k) for k in ("strongBuy", "buy", "hold", "sell", "strongSell")} if rec else None,
            "next_earnings": det.get("next_earnings_date"),
            "chart": [{"date": r["date"], "close": r["close"]} for r in (chart or [])][-260:],
            "full_page": {"tab": "us_stocks", "label": "미국주식 화면 열기"},
        }
    _CACHE[key] = {"at": time.time(), "data": data}
    return data


@router.get("/research")
def energy_research(limit: int = Query(6, ge=1, le=24)):
    """구독형 Gemini Deep Research 보고서(보름마다, scripts/ops/theme_deep_research.py). 최신 완료본 + 실행 이력."""
    conn = connect_primary_db(timeout=30)
    try:
        exists = conn.execute("SELECT to_regclass('public.theme_research_reports')").fetchone()[0]
        if not exists:
            return {"latest": None, "runs": [], "schedule": "매월 1일·16일 05:30"}
        latest = conn.execute(
            "SELECT id, finished_at, account, chat_url, report_text, source_posts, window_from, window_to FROM theme_research_reports "
            "WHERE theme='energy' AND status='done' ORDER BY id DESC LIMIT 1").fetchone()
        runs = conn.execute(
            "SELECT id, status, started_at, finished_at, error, source_posts FROM theme_research_reports WHERE theme='energy' ORDER BY id DESC LIMIT ?",
            (limit,)).fetchall()
    finally:
        conn.close()
    return {
        "schedule": "매월 1일·16일 05:30 (구독형 Gemini Deep Research)",
        "latest": dict(zip(["id", "finished_at", "account", "chat_url", "report_text", "source_posts", "window_from", "window_to"], latest)) if latest else None,
        "runs": [dict(zip(["id", "status", "started_at", "finished_at", "error", "source_posts"], r)) for r in runs],
    }

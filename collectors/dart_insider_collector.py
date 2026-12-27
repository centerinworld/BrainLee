#!/usr/bin/env python3
"""
DART 임원·주요주주 특정증권 소유상황 수집기
API: elestock (임원·주요주주특정증권등소유상황보고서)
테이블: dart_insider_holdings
"""
from __future__ import annotations
from db_compat import connect_primary_db
import logging, os, re, requests, sqlite3, sys, time, zipfile, io, json, xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from dart_key_manager import get_dart_api_keys

logger = logging.getLogger(__name__)
DB_PATH = "/Volumes/Realtek_NVME/stock_dashboard/runtime/stock.db"
DART_BASE = "https://opendart.fss.or.kr/api"

KEYS = get_dart_api_keys()
_ki = 0
_exhausted: set = set()
PARSER_VERSION = "insider_v2_raw_semantics"
MAJOR_HOLDER_ROTATION_LIMIT = 1000


def _iso_date(value: object) -> str | None:
    """Normalize DART YYYYMMDD/ISO receipt dates for the DATE column."""
    digits = re.sub(r"[^0-9]", "", str(value or ""))
    return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}" if len(digits) == 8 else (str(value).strip() or None)


def _clean_num(value: object):
    """DART는 숫자를 '2,857' 처럼 쉼표 문자열로 주기도 한다 — 숫자 컬럼에는 쉼표를 제거해 저장."""
    if value in (None, "", "-"):
        return None
    text = str(value).replace(",", "").replace("%", "").strip()
    try:
        return float(text)
    except ValueError:
        return None


def parse_insider_item(item: dict) -> dict:
    """Preserve DART strings and expose unambiguous holdings/change fields."""
    def num(name):
        raw = item.get(name)
        try: return float(str(raw).replace(',', '').replace('%', '')) if raw not in (None, '', '-') else None
        except (TypeError, ValueError): return None
    before = num('sp_stock_lmp_cnt')
    delta = num('sp_stock_lmp_irds_cnt')
    after = before + delta if before is not None and delta is not None else None
    return {
        'raw_sp_stock_lmp_cnt': item.get('sp_stock_lmp_cnt'),
        'raw_sp_stock_lmp_irds_cnt': item.get('sp_stock_lmp_irds_cnt'),
        'raw_sp_stock_lmp_irds_rate': item.get('sp_stock_lmp_irds_rate'),
        'holding_before': before, 'holding_change': delta, 'holding_after': after,
        'change_rate_pct': (delta / before * 100.0) if before not in (None, 0) and delta is not None else None,
        'raw_schema_version': 'dart_elestock_v1', 'parser_version': PARSER_VERSION,
        'source_text_hash': __import__('hashlib').sha256(json.dumps(item, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
    }

def _next_key() -> Optional[str]:
    global _ki
    for _ in range(len(KEYS)):
        k = KEYS[_ki % len(KEYS)]
        _ki += 1
        if k not in _exhausted:
            return k
    return None

def _get_corp_map() -> dict[str, str]:
    """stock_code → corp_code 맵 (캐시 7일)"""
    cache = "/tmp/CORPCODE_map.xml"
    try:
        if Path(cache).exists() and (datetime.now() - datetime.fromtimestamp(Path(cache).stat().st_mtime)).days < 7:
            tree = ET.parse(cache)
        else:
            key = _next_key()
            r = requests.get(f"{DART_BASE}/corpCode.xml", params={"crtfc_key": key}, timeout=30)
            zf = zipfile.ZipFile(io.BytesIO(r.content))
            with open(cache, "wb") as f:
                f.write(zf.read("CORPCODE.xml"))
            tree = ET.parse(cache)
        return {e.findtext("stock_code","").strip(): e.findtext("corp_code","").strip()
                for e in tree.getroot().iter("list")
                if e.findtext("stock_code","").strip()}
    except Exception as e:
        logger.warning("corpCode.xml 로드 실패, 로컬 DB corp_code 맵으로 fallback: %s", e)
        conn = connect_primary_db()
        rows = conn.execute(
            """
            SELECT stock_code, corp_code FROM dart_insider_holdings
            WHERE stock_code <> '' AND corp_code <> ''
            """
        ).fetchall()
        conn.close()
        return {stock_code: corp_code for stock_code, corp_code in rows}

def collect_insider_holdings(
    bgn_de: str = None,
    end_de: str = None,
    limit: int = 0,
    dry_run: bool = False,
) -> dict:
    """
    임원·주요주주 특정증권 소유상황 수집
    bgn_de / end_de: YYYYMMDD (None이면 최근 1년)
    """
    if not bgn_de:
        bgn_de = (datetime.now() - timedelta(days=365)).strftime("%Y%m%d")
    if not end_de:
        end_de = datetime.now().strftime("%Y%m%d")

    conn = connect_primary_db()
    conn.row_factory = sqlite3.Row

    # Do not advance an explicit window from the global table watermark.
    # That made per-stock gaps impossible to backfill once another stock had a
    # newer row (172670 was the concrete example).
    logger.info("임원매매 수집 기간: %s ~ %s", bgn_de, end_de)

    inserted = updated = errors = 0
    page = 1

    while True:
        key = _next_key()
        if not key:
            logger.error("DART API 키 모두 소진")
            break

        try:
            r = requests.get(f"{DART_BASE}/elestock.json", params={
                "crtfc_key": key,
                "bgn_de": bgn_de, "end_de": end_de,
                "page_no": page, "page_count": 100,
            }, timeout=20)
            data = r.json()
        except Exception as e:
            logger.warning("API 오류: %s", e)
            errors += 1
            time.sleep(2)
            continue

        if data.get("status") == "020":
            _exhausted.add(key)
            logger.warning("키 %s 한도초과, 다음 키로 전환", key[:8])
            continue

        if data.get("status") != "000":
            logger.info("status=%s, 종료", data.get("status"))
            break

        items = data.get("list", [])
        if not items:
            break

        for item in items:
            corp_code = item.get("corp_code","")
            # stock_code 찾기 (corp_code로)
            sc_row = conn.execute(
                "SELECT su.stock_code FROM stock_universe su WHERE su.stock_code IN "
                "(SELECT stock_code FROM dart_disclosures WHERE corp_code=? LIMIT 1)",
                (corp_code,)
            ).fetchone()
            stock_code = sc_row[0] if sc_row else ""

            # dart_disclosures에서 stock_code 조회
            if not stock_code:
                dd = conn.execute(
                    "SELECT stock_code FROM dart_disclosures WHERE rcept_no=? LIMIT 1",
                    (item.get("rcept_no",""),)
                ).fetchone()
                stock_code = dd[0] if dd else ""

            try:
                parsed = parse_insider_item(item)
                change = parsed['holding_change']

                if dry_run:
                    continue
                conn.execute("""
                    INSERT OR REPLACE INTO dart_insider_holdings
                    (rcept_no, rcept_dt, stock_code, corp_code, corp_name,
                     repror, isu_exctv_rgist, isu_exctv_ofcps, isu_main_shrholdr,
                     sp_stock_lmp_cnt, sp_stock_lmp_irds_cnt, sp_stock_lmp_irds_rate,
                     change_amount, raw_json, created_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,datetime('now'))
                """, (
                    item.get("rcept_no"), _iso_date(item.get("rcept_dt")), stock_code,
                    corp_code, item.get("corp_name"),
                    item.get("repror"), item.get("isu_exctv_rgist"),
                    item.get("isu_exctv_ofcps"), item.get("isu_main_shrholdr"),
                    _clean_num(item.get("sp_stock_lmp_cnt")), _clean_num(item.get("sp_stock_lmp_irds_cnt")),
                    _clean_num(item.get("sp_stock_lmp_irds_rate")),
                    change, str(item),
                ))
                inserted += 1
            except Exception as e:
                errors += 1

        conn.commit()
        logger.info("페이지 %d: %d건 처리 (누적 %d)", page, len(items), inserted)

        total_count = int(data.get("total_count", 0))
        if limit and inserted >= limit:
            break
        if page * 100 >= total_count:
            break
        page += 1
        time.sleep(0.3)
        if limit and inserted >= limit:
            break

    conn.commit()
    conn.close()
    return {"inserted": inserted, "updated": updated, "errors": errors}


def collect_major_holders(
    bgn_de: str = None,
    end_de: str = None,
    stock_codes: Optional[list[str]] = None,
    limit: int = 0,
) -> dict:
    """주요주주 지분공시(5% 이상)를 corp_code별로 수집한다."""
    if not bgn_de:
        bgn_de = (datetime.now() - timedelta(days=365*3)).strftime("%Y%m%d")
    if not end_de:
        end_de = datetime.now().strftime("%Y%m%d")

    conn = connect_primary_db()
    conn.row_factory = sqlite3.Row
    corp_map = _get_corp_map()
    if stock_codes is None:
        recent_rows = conn.execute(
            """
            SELECT DISTINCT stock_code
            FROM dart_disclosures
            WHERE REPLACE(rcept_dt,'-','') BETWEEN ? AND ?
              AND report_nm LIKE '%대량보유상황보고서%'
              AND stock_code <> ''
            ORDER BY stock_code
            """,
            (bgn_de, end_de),
        ).fetchall()
        stock_codes = [row[0] for row in recent_rows]
    stock_codes = [code for code in stock_codes if code in corp_map]
    if limit:
        stock_codes = stock_codes[:limit]
    inserted = errors = requested = 0

    def _to_int(value):
        text = str(value or "").replace(",", "").strip()
        if not text or text == "-":
            return None
        try:
            return int(float(text))
        except Exception:
            return None

    def _to_float(value):
        text = str(value or "").replace(",", "").replace("%", "").strip()
        if not text or text == "-":
            return None
        try:
            return float(text)
        except Exception:
            return None

    for stock_code in stock_codes:
        corp_code = corp_map.get(stock_code)
        if not corp_code:
            continue
        page = 1
        while True:
            key = _next_key()
            if not key:
                errors += 1
                break
            try:
                r = requests.get(f"{DART_BASE}/majorstock.json", params={
                    "crtfc_key": key,
                    "corp_code": corp_code,
                    "bgn_de": bgn_de, "end_de": end_de,
                    "page_no": page, "page_count": 100,
                }, timeout=20)
                requested += 1
                data = r.json()
            except Exception:
                errors += 1
                break

            if data.get("status") == "020":
                _exhausted.add(key)
                continue
            if data.get("status") == "013":
                break
            if data.get("status") != "000":
                errors += 1
                logger.warning(
                    "majorstock %s status=%s message=%s",
                    stock_code, data.get("status"), data.get("message"),
                )
                break

            items = data.get("list", [])
            for item in items:
                item_date = str(item.get("rcept_dt") or "").replace("-", "")
                if bgn_de and item_date and item_date < bgn_de:
                    continue
                if end_de and item_date and item_date > end_de:
                    continue
                try:
                    conn.execute("""
                        INSERT INTO dart_major_holders
                        (rcept_no, rcept_dt, stock_code, corp_code, corp_name,
                         repror, stkqy, stkrt, ctr_stkqy, ctr_stkrt, report_tp,
                         stk_diff, rt_diff, raw_json, created_at)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,datetime('now'))
                        ON CONFLICT DO NOTHING
                    """, (
                        item.get("rcept_no"), item.get("rcept_dt"), stock_code,
                        corp_code, item.get("corp_name"), item.get("repror"),
                        _to_int(item.get("stkqy")), _to_float(item.get("stkrt")),
                        _to_int(item.get("ctr_stkqy")), _to_float(item.get("ctr_stkrt")),
                        item.get("report_tp"), _to_int(item.get("stkqy_irds")),
                        _to_float(item.get("stkrt_irds")), str(item),
                    ))
                    inserted += 1
                except Exception:
                    errors += 1
            conn.commit()
            total_count = int(data.get("total_count", 0) or 0)
            if page * 100 >= total_count:
                break
            page += 1
            time.sleep(0.05)

        if requested and requested % 100 == 0:
            logger.info("majorstock 요청 %d건, 저장 %d건, 오류 %d건", requested, inserted, errors)

    conn.commit()
    conn.close()
    return {
        "stocks": len(stock_codes),
        "requested": requested,
        "inserted": inserted,
        "errors": errors,
    }


def collect_major_holders_bulk(
    limit: int = 0,
    bgn_de: str = None,
    end_de: str = None,
) -> dict:
    """전 종목 주요주주 5% 보고를 주간 또는 초기 백필로 수집한다."""
    global _ki, _exhausted
    _ki = 0
    _exhausted = set()
    if not bgn_de:
        bgn_de = (datetime.now() - timedelta(days=365 * 6)).strftime("%Y%m%d")
    if not end_de:
        end_de = datetime.now().strftime("%Y%m%d")
    corp_map = _get_corp_map()
    conn = connect_primary_db(timeout=60)
    stocks = _select_major_holder_codes(conn, corp_map, limit or MAJOR_HOLDER_ROTATION_LIMIT)
    conn.close()
    stocks = [code for code in stocks if code in corp_map]
    # limit=0 historically meant “all”, but an unbounded market-cap walk
    # repeatedly spent the DART budget before reaching lower-cap stocks.
    # The weekly scheduler uses a bounded stale-first rotation; explicit
    # callers can still request a different limit.
    return collect_major_holders(bgn_de, end_de, stock_codes=stocks, limit=0)


def _select_major_holder_codes(conn, corp_map: dict[str, str], limit: int) -> list[str]:
    """Return a bounded, priority-first, stale-first major-holder queue.

    DART's per-key quota makes a market-cap ordered full-universe scan a
    starvation bug: once the first page of large issuers consumes the budget,
    the same lower-ranked issuers never get a request.  Watched/viewed codes
    are always included, then the oldest stored major-holder observation wins.
    """
    rows = conn.execute(
        """
        SELECT stock_code, MAX(market_cap) AS market_cap
          FROM stock_universe
         WHERE market IN ('유가증권','코스닥','KOSPI','KOSDAQ')
           AND LENGTH(stock_code)=6
         GROUP BY stock_code
        """
    ).fetchall()
    universe = {
        str(row[0]).upper(): float(row[1] or 0)
        for row in rows
        if row and re.fullmatch(r"[0-9A-Z]{6}", str(row[0] or "").upper())
        and str(row[0]).upper() in corp_map
    }
    if not universe:
        return []

    latest: dict[str, str] = {}
    try:
        holder_rows = conn.execute(
            "SELECT stock_code, MAX(rcept_dt) FROM dart_major_holders GROUP BY stock_code"
        ).fetchall()
        latest = {str(row[0]).upper(): re.sub(r"[^0-9]", "", str(row[1] or ""))[:8]
                  for row in holder_rows}
    except Exception:
        # Fresh installations may not have the table before the first run.
        pass

    priority: list[str] = []
    for table in ("watchlist", "portfolio", "buy_candidates"):
        try:
            table_rows = conn.execute(
                f"SELECT DISTINCT stock_code FROM {table} WHERE stock_code IS NOT NULL"
            ).fetchall()
        except Exception:
            continue
        for row in table_rows:
            code = str(row[0] or "").upper()
            if code in universe and code not in priority:
                priority.append(code)
    try:
        view_rows = conn.execute(
            "SELECT stock_code FROM stock_page_views ORDER BY last_viewed_at DESC"
        ).fetchall()
    except Exception:
        view_rows = []
    for row in view_rows:
        code = str(row[0] or "").upper()
        if code in universe and code not in priority:
            priority.append(code)

    rotation = sorted(
        (code for code in universe if code not in priority),
        key=lambda code: (latest.get(code, "00000000"), -universe[code], code),
    )
    return (priority + rotation)[:max(1, int(limit))]


def collect_recent_disclosures(days: int = 2) -> dict:
    """최근 N일 임원·주요주주 공시 수집 (스케줄러에서 호출)"""
    bgn = (datetime.now() - timedelta(days=days)).strftime("%Y%m%d")
    end = datetime.now().strftime("%Y%m%d")
    conn = connect_primary_db()
    recent_codes = [row[0] for row in conn.execute(
        """
        SELECT DISTINCT stock_code
        FROM dart_disclosures
        WHERE REPLACE(rcept_dt, '-', '') BETWEEN ? AND ?
          AND report_nm LIKE '%특정증권등소유상황보고서%'
          AND stock_code <> ''
        ORDER BY stock_code
        """,
        (bgn, end),
    ).fetchall()]
    conn.close()
    r_insider = collect_insider_holdings_bulk(
        limit=0,
        stock_codes=recent_codes,
        bgn_de=bgn,
        end_de=end,
    )
    r_major = collect_major_holders(bgn, end)
    return {
        "insider": r_insider.get("inserted", 0),
        "major": r_major.get("inserted", 0),
        "errors": r_insider.get("errors", 0) + r_major.get("errors", 0),
    }


def collect_insider_holdings_bulk(
    limit: int = 2200,
    stock_codes: Optional[list[str]] = None,
    bgn_de: str = None,
    end_de: str = None,
    dry_run: bool = False,
) -> dict:
    """
    corp_code 기반 종목별 elestock 전량 수집 (주간 bulk용).
    시총 상위 limit 종목을 순서대로 수집하며, 3-key 라운드로빈으로 한도 초과 회피.
    """
    global _ki, _exhausted
    _ki = 0; _exhausted = set()

    corp_map = _get_corp_map()
    conn = connect_primary_db(timeout=60)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")

    if stock_codes is None:
        query_limit = limit if limit else 100000
        rows = conn.execute("""
            SELECT stock_code FROM stock_universe
            WHERE market IN ('유가증권','코스닥','KOSPI','KOSDAQ')
              AND LENGTH(stock_code)=6
              AND market_cap IS NOT NULL
            ORDER BY market_cap DESC LIMIT ?
        """, (query_limit,)).fetchall()
        stocks = [str(r[0]).upper() for r in rows
                  if r and re.fullmatch(r"[0-9A-Z]{6}", str(r[0] or "").upper())]
    else:
        stocks = list(dict.fromkeys(stock_codes))
        if limit:
            stocks = stocks[:limit]

    total_inserted = 0; errors = 0; candidates = 0; pages = 0
    for i, sc in enumerate(stocks):
        corp_code = corp_map.get(sc)
        if not corp_code:
            continue
        key = _next_key()
        if not key:
            logger.error("[임원매매bulk] API 키 모두 소진")
            break
        try:
            params = {
                "crtfc_key": key,
                "corp_code": corp_code,
                "page_no": 1,
                "page_count": 100,
            }
            if bgn_de:
                params["bgn_de"] = bgn_de
            if end_de:
                params["end_de"] = end_de
            r = requests.get(f"{DART_BASE}/elestock.json", params=params, timeout=15)
            d = r.json()
            if d.get("status") == "020":
                _exhausted.add(key)
                key2 = _next_key()
                if key2:
                    params["crtfc_key"] = key2
                    r = requests.get(f"{DART_BASE}/elestock.json", params=params, timeout=15)
                    d = r.json()
            if d.get("status") != "000":
                time.sleep(0.3); continue
            while True:
                items = d.get("list") or []
                pages += 1
                for item in items:
                    candidates += 1
                    item_date = re.sub(r"[^0-9]", "", str(item.get("rcept_dt") or ""))
                    # elestock can ignore date parameters; re-check every row.
                    if bgn_de and item_date and item_date < bgn_de:
                        continue
                    if end_de and item_date and item_date > end_de:
                        continue
                    parsed = parse_insider_item(item)
                    change = parsed["holding_change"]
                    is_ceo = 1 if "대표" in str(item.get("isu_exctv_ofcps", "")) else 0
                    if dry_run:
                        continue
                    try:
                        conn.execute("""
                        INSERT OR REPLACE INTO dart_insider_holdings
                        (rcept_no, rcept_dt, stock_code, corp_code, corp_name,
                         repror, isu_exctv_rgist, isu_exctv_ofcps, isu_main_shrholdr,
                         sp_stock_lmp_cnt, sp_stock_lmp_irds_cnt, sp_stock_lmp_irds_rate,
                         is_ceo, change_amount, raw_json, created_at)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,datetime('now'))
                        """, (
                            item.get("rcept_no"), _iso_date(item.get("rcept_dt")), sc,
                            corp_code, item.get("corp_name"), item.get("repror"),
                            item.get("isu_exctv_rgist") or item.get("isu_exctv_rgist_at"),
                            item.get("isu_exctv_ofcps"), item.get("isu_main_shrholdr"),
                            _clean_num(item.get("sp_stock_lmp_cnt")), _clean_num(item.get("sp_stock_lmp_irds_cnt")),
                            _clean_num(item.get("sp_stock_lmp_irds_rate") or item.get("sp_stock_lmp_rate")),
                            is_ceo, change, json.dumps(item, ensure_ascii=False),
                        ))
                        total_inserted += 1
                    except Exception as exc:
                        errors += 1
                        logger.warning("[임원매매bulk] %s row %s 저장 실패: %s", sc, item.get("rcept_no"), exc)
                total_count = int(d.get("total_count") or 0)
                page_no = int(d.get("page_no") or params["page_no"])
                page_count = int(d.get("page_count") or params["page_count"])
                if not items or page_no * page_count >= total_count:
                    break
                params["page_no"] = page_no + 1
                r = requests.get(f"{DART_BASE}/elestock.json", params=params, timeout=15)
                d = r.json()
                if d.get("status") != "000":
                    errors += 1
                    logger.warning("[임원매매bulk] %s page %s status=%s", sc, params["page_no"], d.get("status"))
                    break
            if i % 100 == 0 and not dry_run:
                conn.commit()
                logger.info(f"[임원매매bulk] {i+1}/{len(stocks)} {sc}: 누적 {total_inserted}건")
            time.sleep(0.3)
        except Exception as e:
            logger.warning(f"[임원매매bulk] {sc} 오류: {e}")
            errors += 1
            time.sleep(1)

    if not dry_run:
        conn.commit()
    row = conn.execute("SELECT COUNT(*), COUNT(DISTINCT stock_code) FROM dart_insider_holdings").fetchone()
    conn.close()
    return {"inserted": total_inserted, "candidates": candidates, "pages": pages,
            "errors": errors, "dry_run": dry_run, "total_rows": row[0], "stocks": row[1]}


if __name__ == "__main__":
    import argparse
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--bgn-de", default=None)
    ap.add_argument("--end-de", default=None)
    ap.add_argument("--mode", choices=["insider","major","all"], default="all")
    ap.add_argument("--limit", type=int, default=0, help="maximum stocks for --bulk, or rows for single endpoint")
    ap.add_argument("--bulk", action="store_true", help="use corp_code per-stock collector with pagination")
    ap.add_argument("--dry-run", action="store_true", help="fetch/validate only; never write")
    args = ap.parse_args()
    if args.mode in ("insider","all"):
        r = (collect_insider_holdings_bulk(limit=args.limit, bgn_de=args.bgn_de,
                                           end_de=args.end_de, dry_run=args.dry_run)
             if args.bulk else
             collect_insider_holdings(args.bgn_de, args.end_de, limit=args.limit,
                                      dry_run=args.dry_run))
        print("임원매매:", r)
    if args.mode in ("major","all"):
        r = collect_major_holders(args.bgn_de, args.end_de)
        print("주요주주:", r)

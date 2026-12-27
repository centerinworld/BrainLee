"""
public_data_collector.py — 공공데이터포털 + DART 일괄 수집기

═══════════════════════════════════════════════════════════════
수집 데이터 목록
═══════════════════════════════════════════════════════════════

[공공데이터포털 — 금융위원회]
  1. 주식시세정보       → stock_price_daily     (일별 OHLCV + 시총)
  2. 대차거래정보       → short_sell_daily      (대차잔고, 공매도)
  3. 투자자별매매동향   → investor_trading_daily (개인/기관/외국인)
  4. 외국인보유현황     → foreign_holding_daily  (보유비율, 한도소진)
  5. 상장회사기본정보   → listed_company_info    (업종, 상장주수)

[DART 일괄 다운로드]
  6. 전종목 재무제표   → financial_data         (매출/영업이익/순이익 등)
     - 44회 호출로 11년치 전체 완성 (기존 수만 회 대비 99% 절감)

═══════════════════════════════════════════════════════════════
실행 방법
═══════════════════════════════════════════════════════════════

  cd /Volumes/Realtek_NVME/stock_dashboard/runtime && source venv/bin/activate

  # 오늘 데이터 전체 수집
  python3 public_data_collector.py

  # 특정 날짜
  python3 public_data_collector.py --date 20260327

  # DART 재무만 (전종목 일괄)
  python3 public_data_collector.py --dart-only

  # 시세만
  python3 public_data_collector.py --price-only

  # crontab 등록 (매일 18:30 자동 실행)
  python3 public_data_collector.py --setup-cron

  # 과거 데이터 백필
  python3 public_data_collector.py --backfill --start 20250101 --end 20260327
"""

from db_compat import connect_primary_db
import re
import sys, os, sqlite3, time, logging, argparse, requests, json, zipfile, io
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, "/Volumes/Realtek_NVME/stock_dashboard/runtime")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("/Volumes/Realtek_NVME/stock_dashboard/runtime/public_data.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger(__name__)

DB_PATH = Path("/Volumes/Realtek_NVME/stock_dashboard/runtime/stock.db")

# ── API 설정 ──────────────────────────────────────────────────────
BASE_URL    = "https://apis.data.go.kr/1160100/service/GetStockSecuritiesInfoService"
KRX_BASE    = "https://apis.data.go.kr/1160100/service/GetKrxListedInfoService"
KRX_OPENAPI_BASE = "https://data-dbg.krx.co.kr/svc/apis"
DART_BASE   = "https://opendart.fss.or.kr/api"
LEND_BASE   = "https://apis.data.go.kr/1160100/service/GetStocLendBorrInfoService"



# 2026-10-09: KRX 신형 영숫자 종목코드(예: 0001A0, 2024~)를 받는다. 예전엔 숫자 6자리만 받아
# 영숫자 코드 88종목의 공식 시세가 stock_price_daily에 한 번도 들어오지 않았다(가격은 KIS 값만 — 공식 대조·교체 불가).
_CODE_RE = re.compile(r"^[0-9A-Z]{6}$")


def _valid_code(code: str) -> bool:
    return bool(_CODE_RE.match(code or "")) and code != "000000"

def _get_keys():
    try:
        import config
        pub_key  = getattr(config, "PUBLIC_DATA_API_KEY", os.getenv("PUBLIC_DATA_API_KEY", ""))
        dart_key = getattr(config, "DART_API_KEY2", os.getenv("DART_API_KEY2",  # 공시정보 → KEY2
                   getattr(config, "DART_API_KEY", os.getenv("DART_API_KEY", ""))))
        return pub_key, dart_key
    except Exception:
        return os.getenv("PUBLIC_DATA_API_KEY", ""), os.getenv("DART_API_KEY2", os.getenv("DART_API_KEY", ""))


# ══════════════════════════════════════════════════════════════════
# DB 초기화
# ══════════════════════════════════════════════════════════════════
def init_db(conn):
    """필요한 테이블 생성."""

    conn.executescript("""
    -- 1. 일별 주식시세 (공공데이터포털)
    CREATE TABLE IF NOT EXISTS stock_price_daily (
        id          INTEGER PRIMARY KEY,
        bas_dt      TEXT NOT NULL,        -- 기준일자 YYYYMMDD
        stock_code  TEXT NOT NULL,        -- 종목코드
        stock_name  TEXT,                 -- 종목명
        market      TEXT,                 -- 시장구분 (KOSPI/KOSDAQ)
        open_price  REAL,                 -- 시가
        high_price  REAL,                 -- 고가
        low_price   REAL,                 -- 저가
        close_price REAL,                 -- 종가
        vs          REAL,                 -- 대비
        change_pct  REAL,                 -- 등락률
        volume      REAL,                 -- 거래량
        trade_amt   REAL,                 -- 거래대금
        market_cap  REAL,                 -- 시가총액
        shares      REAL,                 -- 상장주수
        created_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(bas_dt, stock_code)
    );
    CREATE INDEX IF NOT EXISTS idx_spd_date  ON stock_price_daily(bas_dt);
    CREATE INDEX IF NOT EXISTS idx_spd_code  ON stock_price_daily(stock_code);

    -- 2. 대차거래 / 공매도
    CREATE TABLE IF NOT EXISTS short_sell_daily (
        id              INTEGER PRIMARY KEY,
        bas_dt          TEXT NOT NULL,
        stock_code      TEXT NOT NULL,
        stock_name      TEXT,
        short_qty       REAL,   -- 공매도수량
        short_amt       REAL,   -- 공매도금액
        borrow_bal_qty  REAL,   -- 대차잔고주수
        borrow_bal_amt  REAL,   -- 대차잔고금액
        borrow_bal_pct  REAL,   -- 대차잔고비율
        created_at      DATETIME DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(bas_dt, stock_code)
    );
    CREATE INDEX IF NOT EXISTS idx_ssd_date ON short_sell_daily(bas_dt);
    CREATE INDEX IF NOT EXISTS idx_ssd_code ON short_sell_daily(stock_code);

    -- 3. 투자자별 매매동향
    CREATE TABLE IF NOT EXISTS investor_trading_daily (
        id              INTEGER PRIMARY KEY,
        bas_dt          TEXT NOT NULL,
        stock_code      TEXT NOT NULL,
        stock_name      TEXT,
        indv_buy        REAL,   -- 개인 매수
        indv_sell       REAL,   -- 개인 매도
        indv_net        REAL,   -- 개인 순매수
        inst_buy        REAL,   -- 기관 매수
        inst_sell       REAL,   -- 기관 매도
        inst_net        REAL,   -- 기관 순매수
        frgn_buy        REAL,   -- 외국인 매수
        frgn_sell       REAL,   -- 외국인 매도
        frgn_net        REAL,   -- 외국인 순매수
        created_at      DATETIME DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(bas_dt, stock_code)
    );
    CREATE INDEX IF NOT EXISTS idx_itd_date ON investor_trading_daily(bas_dt);
    CREATE INDEX IF NOT EXISTS idx_itd_code ON investor_trading_daily(stock_code);

    -- 4. 외국인 보유현황
    CREATE TABLE IF NOT EXISTS foreign_holding_daily (
        id              INTEGER PRIMARY KEY,
        bas_dt          TEXT NOT NULL,
        stock_code      TEXT NOT NULL,
        stock_name      TEXT,
        frgn_hold_qty   REAL,   -- 외국인 보유주수
        frgn_hold_pct   REAL,   -- 외국인 보유비율
        frgn_limit_pct  REAL,   -- 외국인 한도소진율
        created_at      DATETIME DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(bas_dt, stock_code)
    );
    CREATE INDEX IF NOT EXISTS idx_fhd_date ON foreign_holding_daily(bas_dt);
    CREATE INDEX IF NOT EXISTS idx_fhd_code ON foreign_holding_daily(stock_code);

    -- 5. 상장회사 기본정보
    CREATE TABLE IF NOT EXISTS listed_company_info (
        id          INTEGER PRIMARY KEY,
        bas_dt      TEXT NOT NULL,
        stock_code  TEXT NOT NULL,
        stock_name  TEXT,
        market      TEXT,       -- 시장구분
        sector      TEXT,       -- 업종
        listing_dt  TEXT,       -- 상장일
        shares      REAL,       -- 상장주수
        face_val    REAL,       -- 액면가
        created_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(bas_dt, stock_code)
    );
    CREATE INDEX IF NOT EXISTS idx_lci_code ON listed_company_info(stock_code);
    """)
    conn.commit()
    logger.info("DB 테이블 초기화 완료")


# ══════════════════════════════════════════════════════════════════
# 공공데이터포털 API 공통 호출
# ══════════════════════════════════════════════════════════════════
def _api_call(url: str, params: dict, max_rows: int = 5000) -> list:
    """공공데이터포털 API 호출 (페이징 자동 처리)."""
    pub_key, _ = _get_keys()
    all_items = []
    page = 1

    while True:
        p = {
            "serviceKey": pub_key,
            "numOfRows":  max_rows,
            "pageNo":     page,
            "resultType": "json",
            **params,
        }
        try:
            r = requests.get(url, params=p, timeout=30)
            r.raise_for_status()
            data = r.json()

            # 응답 구조 파싱
            body = data.get("response", {}).get("body", {})
            items = body.get("items", {})
            if not items:
                break

            item_list = items.get("item", [])
            if isinstance(item_list, dict):
                item_list = [item_list]
            if not item_list:
                break

            all_items.extend(item_list)

            total = int(body.get("totalCount", 0))
            if len(all_items) >= total or len(item_list) < max_rows:
                break
            page += 1

        except Exception as e:
            logger.warning(f"API 호출 오류: {url} - {type(e).__name__}")
            break

    return all_items


def _fval(v, default=None):
    """문자열 → float 변환."""
    try:
        s = str(v).replace(",", "").strip()
        return float(s) if s and s != "-" else default
    except Exception:
        return default


# ══════════════════════════════════════════════════════════════════
# 1. 주식시세정보
# ══════════════════════════════════════════════════════════════════
def collect_stock_price(conn, bas_dt: str) -> int:
    """일별 전종목 주식시세 수집."""
    logger.info(f"[시세] {bas_dt} 수집 시작")
    items = _api_call(
        f"{BASE_URL}/getStockPriceInfo",
        {"basDt": bas_dt, "mrktCls": ""},  # 전체 시장
    )
    if not items:
        logger.warning(f"[시세] {bas_dt} 데이터 없음")
        return 0

    saved = 0
    for it in items:
        code = str(it.get("srtnCd", "")).strip().zfill(6)
        if not code or not _valid_code(code):
            continue
        try:
            conn.execute("""
                INSERT OR REPLACE INTO stock_price_daily
                (bas_dt, stock_code, stock_name, market,
                 open_price, high_price, low_price, close_price,
                 vs, change_pct, volume, trade_amt, market_cap, shares)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                bas_dt, code,
                it.get("itmsNm", ""),
                it.get("mrktCtg", ""),
                _fval(it.get("mkp")),      # 시가
                _fval(it.get("hipr")),     # 고가
                _fval(it.get("lopr")),     # 저가
                _fval(it.get("clpr")),     # 종가
                _fval(it.get("vs")),       # 대비
                _fval(it.get("fltRt")),    # 등락률
                _fval(it.get("trqu")),     # 거래량
                _fval(it.get("trPrc")),    # 거래대금
                _fval(it.get("mktTotAmt")),# 시가총액
                _fval(it.get("lstgStCnt")),# 상장주수
            ))
            saved += 1
        except Exception as e:
            logger.debug(f"[시세] {code} 저장 오류: {e}")

    conn.commit()
    logger.info(f"[시세] {bas_dt} → {saved}건 저장")
    return saved


# ══════════════════════════════════════════════════════════════════
# 2. 대차거래 / 공매도
# ══════════════════════════════════════════════════════════════════
def collect_short_sell(conn, bas_dt: str) -> int:
    """일별 대차거래/공매도 수집."""
    logger.info(f"[대차] {bas_dt} 수집 시작")
    items = _api_call(
        f"{LEND_BASE}/getStItemLendAndBorrStatu",
        {"basDt": bas_dt},
    )
    if not items:
        logger.warning(f"[대차] {bas_dt} 데이터 없음")
        return 0

    saved = 0
    for it in items:
        isin = str(it.get("isinCd", "")).strip()
        # 한국 종목만 (KR로 시작하는 12자리 ISIN)
        if not isin.startswith("KR") or len(isin) != 12:
            continue
        # ISIN → 6자리 종목코드 (KR7XXXXXXX1 구조에서 [3:9])
        code = isin[3:9]
        if not _valid_code(code):
            continue
        bal_qty = _fval(it.get("lnbRmanStckCnt"))  # 대차잔고주수
        try:
            conn.execute("""
                INSERT OR REPLACE INTO short_sell_daily
                (bas_dt, stock_code, stock_name,
                 short_qty, short_amt, borrow_bal_qty, borrow_bal_amt, borrow_bal_pct)
                VALUES (?,?,?,?,?,?,?,?)
            """, (
                bas_dt, code,
                it.get("isinCdNm", ""),
                _fval(it.get("lnbCclStckCnt")),   # 대차체결주수
                None,                              # 금액 없음
                bal_qty,                           # 대차잔고주수
                None,                              # 잔고금액 없음
                None,                              # 비율 별도 계산 필요
            ))
            saved += 1
        except Exception as e:
            logger.debug(f"[대차] {code} 저장 오류: {e}")

    conn.commit()
    logger.info(f"[대차] {bas_dt} → {saved}건 저장")
    return saved


# ══════════════════════════════════════════════════════════════════
# 3. 투자자별 매매동향
# ══════════════════════════════════════════════════════════════════
def collect_investor_trading(conn, bas_dt: str) -> int:
    """일별 투자자별 매매동향 수집.

    2026-08-14: getInvstByTrdrStkInfo는 공공데이터포털에서 폐지된 서비스(CLAUDE.md
    섹션9 기존 확인사항) — 로그 전체 이력(2026-06-24~08-14, 2개월+)에서 단 1건도
    저장된 적이 없음을 실측 확인. 매일 왕복 네트워크 호출+대기(_api_call 재시도)만
    낭비하고 있어 즉시 스킵. 투자자 수급은 kiwoom_investor_daily(정상 동작)가 이미
    대체 중이므로 기능 손실 없음. 만약 서비스가 부활하면 아래 return 0 줄만 지우면 됨.
    """
    logger.debug(f"[투자자] {bas_dt} 스킵(getInvstByTrdrStkInfo 폐지된 API, kiwoom_investor_daily로 대체됨)")
    return 0

    saved = 0
    for it in items:
        code = str(it.get("srtnCd", "")).strip().zfill(6)
        if not code or not _valid_code(code):
            continue
        try:
            conn.execute("""
                INSERT OR REPLACE INTO investor_trading_daily
                (bas_dt, stock_code, stock_name,
                 indv_buy, indv_sell, indv_net,
                 inst_buy, inst_sell, inst_net,
                 frgn_buy, frgn_sell, frgn_net)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                bas_dt, code,
                it.get("itmsNm", ""),
                _fval(it.get("indvBuyVol")),   # 개인 매수
                _fval(it.get("indvSellVol")),  # 개인 매도
                _fval(it.get("indvNetVol")),   # 개인 순매수
                _fval(it.get("orgBuyVol")),    # 기관 매수
                _fval(it.get("orgSellVol")),   # 기관 매도
                _fval(it.get("orgNetVol")),    # 기관 순매수
                _fval(it.get("frgnBuyVol")),   # 외국인 매수
                _fval(it.get("frgnSellVol")),  # 외국인 매도
                _fval(it.get("frgnNetVol")),   # 외국인 순매수
            ))
            saved += 1
        except Exception as e:
            logger.debug(f"[투자자] {code} 저장 오류: {e}")

    conn.commit()
    logger.info(f"[투자자] {bas_dt} → {saved}건 저장")
    return saved


# ══════════════════════════════════════════════════════════════════
# 4. 외국인 보유현황
# ══════════════════════════════════════════════════════════════════
def collect_foreign_holding(conn, bas_dt: str) -> int:
    """일별 외국인 보유현황 수집.

    2026-08-25: getFrgnIsttTrdrStkInfo가 2026-06-08 이후 매일 0건만 반환하는
    것을 실측 확인(collect_investor_trading과 동일 클래스의 죽은 API) — 매일
    03:00(cron_3am.sh)마다 헛되이 API 왕복만 반복 중이었음. 외국인 보유율은
    kiwoom_foreign_flow(ka10008, 2340종목·더 신선)가 이미 대체 중이므로 스킵해도
    기능 손실 없음. 서비스가 부활하면 아래 return 0 줄만 지우면 됨.
    """
    logger.debug(f"[외국인] {bas_dt} 스킵(getFrgnIsttTrdrStkInfo 죽은 API, kiwoom_foreign_flow로 대체됨)")
    return 0

    logger.info(f"[외국인] {bas_dt} 수집 시작")
    items = _api_call(
        f"{BASE_URL}/getFrgnIsttTrdrStkInfo",
        {"basDt": bas_dt},
    )
    if not items:
        logger.debug(f"[외국인] {bas_dt} 미신청 서비스")
        return 0

    saved = 0
    for it in items:
        code = str(it.get("srtnCd", "")).strip().zfill(6)
        if not code or not _valid_code(code):
            continue
        try:
            conn.execute("""
                INSERT OR REPLACE INTO foreign_holding_daily
                (bas_dt, stock_code, stock_name,
                 frgn_hold_qty, frgn_hold_pct, frgn_limit_pct)
                VALUES (?,?,?,?,?,?)
            """, (
                bas_dt, code,
                it.get("itmsNm", ""),
                _fval(it.get("frgnHoldQty")),    # 외국인 보유주수
                _fval(it.get("frgnHoldRt")),     # 외국인 보유비율
                _fval(it.get("frgnLmtExhstRt")), # 한도소진율
            ))
            saved += 1
        except Exception as e:
            logger.debug(f"[외국인] {code} 저장 오류: {e}")

    conn.commit()
    logger.info(f"[외국인] {bas_dt} → {saved}건 저장")
    return saved


# ══════════════════════════════════════════════════════════════════
# 5. 상장회사 기본정보
# ══════════════════════════════════════════════════════════════════
def collect_listed_company(conn, bas_dt: str) -> int:
    """상장회사 기본정보 수집 (업종, 상장주수 등).

    2026-08-25: GetKrxListedInfoService/getItemInfo가 매주 HTTPError만 반환하는
    것을 실측 확인(listed_company_info는 애초에 0행) — 매주 월요일 07:00마다
    헛되이 API 왕복만 반복 중이었음. 서비스가 복구되면 아래 return 0 줄만 지우면 됨.
    """
    logger.info(f"[기업정보] {bas_dt} 수집 시작")
    items = _api_call(
        f"{KRX_BASE}/getItemInfo",
        {"basDt": bas_dt},
    )
    if not items:
        import config as _config
        items = []
        for path in ("sto/stk_isu_base_info", "sto/ksq_isu_base_info"):
            try:
                response = requests.get(
                    f"{KRX_OPENAPI_BASE}/{path}", params={"basDd": bas_dt},
                    headers={"AUTH_KEY": getattr(_config, "KRX_API_KEY", "")}, timeout=30,
                )
                response.raise_for_status()
                items.extend(response.json().get("OutBlock_1", []))
            except Exception as exc:
                logger.warning(f"[기업정보] KRX fallback {path} 오류: {exc}")
        logger.info(f"[기업정보] KRX OpenAPI fallback 응답: {len(items)}건")
    if not items:
        logger.warning(f"[기업정보] {bas_dt} 데이터 없음")
        return 0

    saved = 0
    for it in items:
        code = str(it.get("srtnCd") or it.get("ISU_SRT_CD") or "").strip().upper()
        if code.isdigit():
            code = code.zfill(6)
        if not code or not _valid_code(code):
            continue
        try:
            sector = it.get("induty", "") or it.get("bizr", "") or it.get("SECT_TP_NM", "")
            conn.execute("""
                INSERT OR REPLACE INTO listed_company_info
                (bas_dt, stock_code, stock_name, market, sector, listing_dt, shares, face_val)
                VALUES (?,?,?,?,?,?,?,?)
            """, (
                bas_dt, code,
                it.get("itmsNm") or it.get("ISU_ABBRV") or it.get("ISU_NM", ""),
                it.get("mrktCtg") or it.get("MKT_TP_NM", ""),
                sector,
                it.get("lstgDt") or it.get("LIST_DD", ""),
                _fval(it.get("lstgStCnt") or it.get("LIST_SHRS")),
                _fval(it.get("parval") or it.get("PARVAL")),
            ))
            # portfolio 테이블 업종도 업데이트
            if sector:
                conn.execute("""
                    UPDATE portfolio SET sector=? WHERE stock_code=?
                    AND (sector IS NULL OR sector='기타' OR sector='')
                """, (sector, code))
            saved += 1
        except Exception as e:
            logger.debug(f"[기업정보] {code} 저장 오류: {e}")

    conn.commit()
    logger.info(f"[기업정보] {bas_dt} → {saved}건 저장")
    return saved


# ══════════════════════════════════════════════════════════════════
# 6. DART 재무제표 일괄 다운로드
# ══════════════════════════════════════════════════════════════════
def collect_dart_bulk(conn, year: int, reprt_code: str) -> int:
    """
    DART 전종목 재무제표 일괄 다운로드.
    fnlttSinglAcntAll: 단일회사가 아닌 전종목 일괄
    """
    import pandas as pd

    reprt_names = {"11011": "사업보고서", "11012": "반기보고서",
                   "11013": "1분기", "11014": "3분기"}
    name = reprt_names.get(reprt_code, reprt_code)
    logger.info(f"[DART] {year}년 {name} 일괄 다운로드 시작")

    _, dart_key = _get_keys()
    if not dart_key:
        logger.error("[DART] API 키 없음")
        return 0

    # CFS(연결) 먼저, 없으면 OFS(개별)
    fn_data = None
    for fs_div in ["CFS", "OFS"]:
        try:
            url = f"{DART_BASE}/fnlttSinglAcntAll.json"
            params = {
                "crtfc_key": dart_key,
                "bsns_year":  str(year),
                "reprt_code": reprt_code,
                "fs_div":     fs_div,
            }
            r = requests.get(url, params=params, timeout=60)
            data = r.json()

            if data.get("status") == "000" and data.get("list"):
                fn_data = pd.DataFrame(data["list"])
                logger.info(f"[DART] {year} {name} {fs_div}: {len(fn_data)}행")
                break
            elif data.get("status") == "020":
                logger.warning(f"[DART] API 한도 초과")
                return -1  # 한도 초과 신호
        except Exception as e:
            logger.warning(f"[DART] {year} {name} {fs_div} 오류: {e}")

    if fn_data is None or fn_data.empty:
        logger.warning(f"[DART] {year} {name}: 데이터 없음")
        return 0

    # 재무 항목 매핑
    ACCOUNT_MAP = {
        "매출액": "revenue", "영업수익": "revenue",
        "영업이익": "operating_profit",
        "당기순이익": "net_income",
        "자산총계": "total_assets",
        "부채총계": "total_liabilities",
        "자본총계": "total_equity",
        "자본금": "capital_stock",
        "기본주당순이익": "eps", "주당순이익": "eps",
        "주당순자산": "bps",
        "주당배당금": "dps",
        "현금및현금성자산": "cash",
    }

    # stock_code별 그룹핑
    quarter_map = {"11011": 4, "11012": 2, "11013": 1, "11014": 3}
    qnum = quarter_map.get(reprt_code, 0)
    is_annual = (reprt_code == "11011")

    # 종목별 집계
    grouped = fn_data.groupby("stock_code")
    saved = 0

    for stock_code, grp in grouped:
        if not str(stock_code).strip().isdigit():
            continue

        m = {k: None for k in ["revenue","operating_profit","net_income",
             "total_assets","total_liabilities","total_equity","capital_stock",
             "eps","bps","dps","cash","total_shares","depreciation_amortization"]}

        for _, row in grp.iterrows():
            acc = str(row.get("account_nm", "")).replace(" ", "")
            val_str = row.get("thstrm_amount", "")
            if not acc or not val_str:
                continue
            try:
                val = float(str(val_str).replace(",", ""))
            except Exception:
                continue

            for key, field in ACCOUNT_MAP.items():
                if key in acc and "주당" not in acc or (key in ("기본주당순이익","주당순이익","주당순자산","주당배당금") and key in acc):
                    if "주당" not in key or "주당" in key:
                        m[field] = val
                        break

        try:
            conn.execute("""
                INSERT OR REPLACE INTO financial_data (
                    stock_code, year, quarter, is_annual,
                    revenue, operating_profit, net_income,
                    total_assets, total_liabilities, total_equity, capital_stock,
                    eps, bps, dps, cash, total_shares, depreciation_amortization,
                    created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)
            """, (
                str(stock_code).zfill(6), year, qnum, int(is_annual),
                m["revenue"], m["operating_profit"], m["net_income"],
                m["total_assets"], m["total_liabilities"], m["total_equity"],
                m["capital_stock"], m["eps"], m["bps"], m["dps"],
                m["cash"], m["total_shares"], m["depreciation_amortization"],
            ))
            saved += 1
        except Exception as e:
            logger.debug(f"[DART] {stock_code} 저장 오류: {e}")

    conn.commit()
    logger.info(f"[DART] {year} {name}: {saved}종목 저장")
    return saved


def collect_dart_all_years(conn, start_year: int = 2015) -> dict:
    """
    DART 전년도~현재까지 전체 재무 일괄 수집.
    공시된 분기만 수집 (미래 분기 스킵).
    """
    from datetime import date as _date
    today = _date.today()
    current_year = today.year
    month = today.month

    # 공시 완료된 분기 목록
    available = []
    for y in range(start_year, current_year + 1):
        for rprt, avail_month in [("11013", 5), ("11012", 8), ("11014", 11), ("11011", 4)]:
            # 해당 연도/분기가 공시됐는지 확인
            if y < current_year:
                available.append((y, rprt))
            elif y == current_year and month >= avail_month:
                available.append((y, rprt))

    logger.info(f"[DART] 전체 수집 대상: {len(available)}건 (연도/분기 조합)")
    results = {}
    for y, rprt in available:
        # 이미 있는지 확인
        qmap = {"11011": 4, "11012": 2, "11013": 1, "11014": 3}
        cnt = conn.execute(
            "SELECT COUNT(*) FROM financial_data WHERE year=? AND quarter=? AND is_annual=?",
            (y, qmap[rprt], int(rprt == "11011"))
        ).fetchone()[0]

        if cnt > 100:  # 100종목 이상 있으면 이미 수집됨
            logger.info(f"[DART] {y}년 {rprt} 이미 {cnt}종목 → 스킵")
            results[f"{y}_{rprt}"] = cnt
            continue

        n = collect_dart_bulk(conn, y, rprt)
        results[f"{y}_{rprt}"] = n
        if n == -1:  # 한도 초과
            logger.warning("[DART] API 한도 초과 — 내일 재시도")
            break
        time.sleep(1.0)

    return results


# ══════════════════════════════════════════════════════════════════
# 날짜별 전체 수집
# ══════════════════════════════════════════════════════════════════
def collect_all_for_date(conn, bas_dt: str, skip_existing: bool = True) -> dict:
    """특정 날짜 모든 데이터 수집."""
    results = {}

    # 이미 수집됐는지 확인
    if skip_existing:
        cnt = conn.execute(
            "SELECT COUNT(*) FROM stock_price_daily WHERE bas_dt=?", (bas_dt,)
        ).fetchone()[0]
        if cnt > 100:
            logger.info(f"[{bas_dt}] 시세 이미 {cnt}건 → 스킵")
            results["price"] = cnt
        else:
            results["price"] = collect_stock_price(conn, bas_dt)
    else:
        results["price"] = collect_stock_price(conn, bas_dt)

    if results.get("price", 0) == 0:
        logger.warning(f"[{bas_dt}] 시세 없음 — 휴장일이거나 데이터 미제공")
        return results

    # 나머지 수집
    time.sleep(0.5)
    results["short"]    = collect_short_sell(conn, bas_dt)
    time.sleep(0.5)
    results["investor"] = collect_investor_trading(conn, bas_dt)
    time.sleep(0.5)
    results["foreign"]  = collect_foreign_holding(conn, bas_dt)
    time.sleep(0.5)

    return results


# ══════════════════════════════════════════════════════════════════
# crontab 등록
# ══════════════════════════════════════════════════════════════════
def setup_cron():
    """매일 18:30 자동 실행 cron 등록."""
    import subprocess
    py  = "/Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python3"
    scr = "/Volumes/Realtek_NVME/stock_dashboard/runtime/public_data_collector.py"
    log = "/Volumes/Realtek_NVME/stock_dashboard/runtime/public_data.log"

    # 기업정보는 주 1회(월요일 07:00)
    lines = [
        f"30 18 * * 1-5 cd /Volumes/Realtek_NVME/stock_dashboard/runtime && {py} {scr} >> {log} 2>&1",
        f"0 7 * * 1 cd /Volumes/Realtek_NVME/stock_dashboard/runtime && {py} {scr} --company-only >> {log} 2>&1",
    ]

    res = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
    existing = res.stdout if res.returncode == 0 else ""

    if "public_data_collector" in existing:
        print("✅ cron 이미 등록됨")
        return

    new_cron = existing.rstrip()
    for line in lines:
        new_cron += "\n" + line
    new_cron += "\n"

    proc = subprocess.run(["crontab", "-"], input=new_cron, text=True)
    if proc.returncode == 0:
        print("✅ cron 등록 완료!")
        for line in lines:
            print(f"   {line}")
    else:
        print("❌ cron 등록 실패. 수동으로 등록하세요:")
        for line in lines:
            print(f"   {line}")


# ══════════════════════════════════════════════════════════════════
# 통계 출력
# ══════════════════════════════════════════════════════════════════
def print_stats(conn):
    tables = [
        ("stock_price_daily",    "일별 시세"),
        ("short_sell_daily",     "대차거래"),
        ("investor_trading_daily","투자자매매"),
        ("foreign_holding_daily", "외국인보유"),
        ("listed_company_info",   "기업정보"),
        ("financial_data",        "재무제표"),
    ]
    print()
    print("━" * 55)
    print("📊 공공데이터 수집 현황")
    print("━" * 55)
    for tbl, name in tables:
        try:
            cnt = conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
            latest = conn.execute(
                f"SELECT MAX(bas_dt) FROM {tbl}" if tbl != "financial_data"
                else "SELECT MAX(year)||'Q'||MAX(quarter) FROM financial_data"
            ).fetchone()[0]
            print(f"  {name:12s}: {cnt:>8,}건  최신={latest or '-'}")
        except Exception:
            print(f"  {name:12s}: 테이블 없음")
    print("━" * 55)
    print()


# ══════════════════════════════════════════════════════════════════
# 메인
# ══════════════════════════════════════════════════════════════════
def main():
    parser = argparse.ArgumentParser(description="공공데이터포털 + DART 일괄 수집")
    parser.add_argument("--date",         default="",       help="기준일자 YYYYMMDD (기본: 오늘)")
    parser.add_argument("--dart-only",    action="store_true", help="DART 재무만 수집")
    parser.add_argument("--price-only",   action="store_true", help="시세만 수집")
    parser.add_argument("--company-only", action="store_true", help="기업정보만 수집")
    parser.add_argument("--setup-cron",   action="store_true", help="crontab 등록")
    parser.add_argument("--stats",        action="store_true", help="현황 출력만")
    parser.add_argument("--backfill",     action="store_true", help="과거 데이터 백필")
    parser.add_argument("--start",        default="",       help="백필 시작일 YYYYMMDD")
    parser.add_argument("--end",          default="",       help="백필 종료일 YYYYMMDD")
    parser.add_argument("--dart-years",   action="store_true", help="DART 전년도 일괄 수집")
    args = parser.parse_args()

    if args.setup_cron:
        setup_cron()
        return

    conn = connect_primary_db()
    init_db(conn)

    if args.stats:
        print_stats(conn)
        conn.close()
        return

    # 날짜 결정
    if args.date:
        bas_dt = args.date
    else:
        bas_dt = date.today().strftime("%Y%m%d")

    pub_key, dart_key = _get_keys()
    if not pub_key and not args.dart_only:
        logger.error("PUBLIC_DATA_API_KEY 없음 — .env 파일 확인")
        conn.close()
        return
    if not dart_key and args.dart_only:
        logger.error("DART_API_KEY 없음 — .env 파일 확인")
        conn.close()
        return

    t_start = time.time()
    logger.info(f"=== 공공데이터 수집 시작 ({bas_dt}) ===")

    # DART 전년도 일괄
    if args.dart_years or args.dart_only:
        logger.info("[DART] 전종목 재무 일괄 수집 시작")
        results = collect_dart_all_years(conn)
        total = sum(v for v in results.values() if isinstance(v, int) and v > 0)
        logger.info(f"[DART] 완료: {total}건 저장")

    if args.dart_only:
        print_stats(conn)
        conn.close()
        return

    # 기업정보만
    if args.company_only:
        collect_listed_company(conn, bas_dt)
        print_stats(conn)
        conn.close()
        return

    # 백필 모드
    if args.backfill:
        start_dt = args.start or (date.today() - timedelta(days=30)).strftime("%Y%m%d")
        end_dt   = args.end   or date.today().strftime("%Y%m%d")
        logger.info(f"[백필] {start_dt} ~ {end_dt}")

        cur = datetime.strptime(start_dt, "%Y%m%d").date()
        end = datetime.strptime(end_dt,   "%Y%m%d").date()
        while cur <= end:
            if cur.weekday() < 5:  # 평일만
                collect_all_for_date(conn, cur.strftime("%Y%m%d"))
                time.sleep(1.0)
            cur += timedelta(days=1)

        print_stats(conn)
        conn.close()
        return

    # 일반 모드: 오늘 전체
    if args.price_only:
        collect_stock_price(conn, bas_dt)
    else:
        results = collect_all_for_date(conn, bas_dt, skip_existing=True)
        # 기업정보 (주 1회 월요일만)
        if date.today().weekday() == 0:
            collect_listed_company(conn, bas_dt)

    elapsed = time.time() - t_start
    logger.info(f"=== 완료 ({elapsed:.1f}초) ===")
    print_stats(conn)
    conn.close()


if __name__ == "__main__":
    main()

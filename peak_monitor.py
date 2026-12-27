"""
peak_monitor.py — 스탁이지 3전략 모니터 (즉시 알림 버전)

기능:
  · Peak Easy / 모멘텀 Easy / 벨류 Easy 동시 모니터링
  · 신규 편입 감지 즉시 텔레그램 발송 (감지 지연 최소화)
  · 이탈 종목 감지 즉시 텔레그램 발송
  · 가상매매 DB 기록

사이트 조회(2026-12-26): 거래일 15:30·16:30·17:30부터 각 1회만(stockeasy_browser.SLOTS). 이 루프는 1~10분마다 새 값이
  있는지만 확인하고, 새 값이 왔을 때와 30분마다(실패한 미러 주문 재시도) 저장된 값으로 처리한다.
  3개 전략은 ThreadPoolExecutor로 병렬 실행
"""

import time
from collections import deque
import threading
import requests
import logging
import logging.handlers
import json
import sys
import atexit
import os
import re
import httpx
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, date, timedelta
from bs4 import BeautifulSoup

sys.path.insert(0, "/Volumes/Realtek_NVME/stock_dashboard/runtime")
from notifier import send as send_telegram, load_history as _load_sent_history, purge_old_keys as _clear_old_sent_keys

# ──────────────────────────────────────────────────────────────
# 로거
# ──────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.handlers.RotatingFileHandler(
            "/Volumes/Realtek_NVME/stock_dashboard/runtime/peak_monitor.log",
            maxBytes=10 * 1024 * 1024,  # 10MB
            backupCount=3,
            encoding="utf-8",
        ),
    ],
)
logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

# ──────────────────────────────────────────────────────────────
# 설정
# ──────────────────────────────────────────────────────────────
import config

# 2026-10-11: 현금 산술은 서버와 **같은 순수 모듈**을 쓴다(모니터가 DB 엔진을 끌어오지 않게 분리).
from virtual_cash_math import (  # noqa: E402
    LIMIT_INSUFFICIENT_CASH,
    OVERDRAFT_TOLERANCE_KRW,
    plan_buy_quantity,
    required_cash,
)

STOCKEASY_EMAIL    = getattr(config, "STOCKEASY_EMAIL",    "")
STOCKEASY_PASSWORD = getattr(config, "STOCKEASY_PASSWORD", "")
BASE_API           = "http://127.0.0.1:8000"
MAX_BUDGET         = 10_000_000   # 가상매매 한도 1,000만원
API_TIMEOUT_DEFAULT = 6
API_TIMEOUT_UPDATE = 2
API_UPDATE_MAX_PENDING = 6
API_UPDATE_MAX_PENDING_PER_STRATEGY = 2
API_UPDATE_MAX_WORKERS = API_UPDATE_MAX_PENDING
API_UPDATE_STALE_AFTER = API_TIMEOUT_UPDATE + 1.0
API_UPDATE_REAPER_INTERVAL = 0.25
_API_EXECUTOR = ThreadPoolExecutor(max_workers=API_UPDATE_MAX_WORKERS, thread_name_prefix="peak-api")
_PENDING_UPDATE_POSTS: set = set()
_PENDING_UPDATE_META: dict = {}
_UPDATE_OUTCOMES = deque(maxlen=4096)
_UPDATE_STATE_LOCK = threading.RLock()
_UPDATE_REAPER_WAKE = threading.Event()
_UPDATE_REAPER_STARTED = False
_UPDATE_SEQUENCE = 0


def _record_update_outcome(meta: dict, outcome: str, *, detail: str = "") -> None:
    if meta.get("terminal"):
        return
    meta["terminal"] = True
    _UPDATE_OUTCOMES.append({
        "id": meta["id"],
        "strategy": meta["strategy"],
        "stock_name": meta["stock_name"],
        "outcome": outcome,
        "detail": detail,
        "age_seconds": round(max(0.0, time.monotonic() - meta["submitted_at"]), 3),
    })


def _finish_update_future(future) -> None:
    with _UPDATE_STATE_LOCK:
        meta = _PENDING_UPDATE_META.pop(future, None)
        _PENDING_UPDATE_POSTS.discard(future)
        if meta is None:
            return
        try:
            result = future.result()
            _record_update_outcome(meta, "delivered" if result else "failed")
        except Exception as exc:
            _record_update_outcome(meta, "failed", detail=type(exc).__name__)


def _reap_update_futures() -> None:
    now = time.monotonic()
    with _UPDATE_STATE_LOCK:
        for future, meta in list(_PENDING_UPDATE_META.items()):
            if future.done():
                _finish_update_future(future)
                continue
            if meta["pending"] and now - meta["submitted_at"] >= API_UPDATE_STALE_AFTER:
                cancelled = future.cancel()
                meta["pending"] = False
                _PENDING_UPDATE_POSTS.discard(future)
                _record_update_outcome(meta, "timed_out", detail="cancelled" if cancelled else "running")
                logger.warning(
                    "[API POST] /api/trend/update timed out (%s): %s/%s",
                    "cancelled" if cancelled else "running slot retained",
                    meta["strategy"], meta["stock_name"],
                )
                if cancelled:
                    _PENDING_UPDATE_META.pop(future, None)


def _start_update_reaper() -> None:
    global _UPDATE_REAPER_STARTED
    with _UPDATE_STATE_LOCK:
        if _UPDATE_REAPER_STARTED:
            return
        _UPDATE_REAPER_STARTED = True

    def _loop() -> None:
        while not _UPDATE_REAPER_WAKE.wait(API_UPDATE_REAPER_INTERVAL):
            _reap_update_futures()

    threading.Thread(target=_loop, name="peak-update-reaper", daemon=True).start()


def _shutdown_api_executor() -> None:
    _UPDATE_REAPER_WAKE.set()
    _API_EXECUTOR.shutdown(wait=False, cancel_futures=True)


atexit.register(_shutdown_api_executor)

# ── 폴링 주기 (초) ──────────────────────────────────────────
# 새 값 확인 간격이다. 사이트를 여는 횟수는 stockeasy_browser의 일정이 정한다.
INTERVAL_MARKET_CLOSE = 60    # 15:00~16:30
INTERVAL_IDLE         = 600   # 그 밖의 시간
REPROCESS_SEC         = 1800  # 같은 값으로 다시 처리(서버 일시 오류로 실패한 미러 주문 재시도)

# ── 전략별 설정 ─────────────────────────────────────────────
STRATEGY_URLS = {
    "peak":     "https://stockeasy.intellio.kr/strategy-room/peak",
    "momentum": "https://stockeasy.intellio.kr/strategy-room/momentum",
    "value":    "https://stockeasy.intellio.kr/strategy-room/value",
}
STRATEGY_NAMES = {
    "peak":     "Peak Easy",
    "momentum": "모멘텀 Easy",
    "value":    "벨류 Easy",
}

LOGIN_URL    = "https://stockeasy.intellio.kr/api/auth/login"
SESSION_FILE = "/Volumes/Realtek_NVME/stock_dashboard/runtime/stockeasy_session.json"

# 편출 오탐 방지: 1회 누락으로 즉시 편출 확정하지 않음
_EXIT_MISS_COUNTS: dict[tuple[str, str], int] = {}
# 2026-10-07: 가드가 거부(409)한 가상매수는 그날 다시 시도하지 않는다 — 10분마다 같은 거부 반복(10-06 밤 480건) 방지
_BUY_REJECTED_TODAY: set[tuple[str, str, str]] = set()
# 2026-10-07(REVIEW_PLAN §23-2 ③): 거부 사유별 재시도 — shadow(하루 내내 불변)는 당일 중지, 노출 한도 등은 60분 뒤 재시도
_BUY_RETRY_AFTER: dict[tuple[str, str], datetime] = {}
_RECOVERY_BUY_OUTCOMES: dict[tuple[str, str, str], str] = {}
BUY_RETRY_MINUTES = 60
_LAST_POST_STATUS: dict[str, int] = {}
_LAST_POST_BODY: dict[str, str] = {}
# 미러 가상계좌(스탁이지 그대로 복제, REVIEW_PLAN §23-3 · Stock_Strategy §11) — 운영 키와 별도로 기록
MIRROR_SUFFIX = "_mirror"
# 운영 계좌·알림 없이 미러만 두는 전략. momentum_v2 = 현재 사이트의 '모멘텀 Easy'(portfolio 5, 최대 20종목)
MIRROR_ONLY = {"momentum_v2": "모멘텀 Easy(신)"}
# 2026-12-26 사용자 결정: 구 모멘텀(portfolio 1) 미러 종료 — 신 모멘텀만 복제한다. 되살리려면 여기서 뺀다.
RETIRED_MIRRORS = {"momentum"}
# 최대 보유 수가 정해진 미러는 남은 현금을 빈 자리 수로 나눠 산다 — 고정 1,000만원이면 1억원으로 10종목밖에 못 채운다.
MIRROR_SLOTS = {"momentum_v2": (20, 4_900_000)}  # (최대 종목 수, 종목당 상한)
# 지금 처리 중인 사이트 값의 받은 시각. 같은 값을 다시 읽은 것은 '연속 누락'으로 세지 않는다.
_SNAPSHOT_ID: float | None = None
_EXIT_MISS_SNAPSHOT: dict[tuple[str, str], float] = {}
EXIT_MISS_CONFIRM_COUNT = 2


# ──────────────────────────────────────────────────────────────
# 폴링 주기 계산
# ──────────────────────────────────────────────────────────────
def get_poll_interval() -> int:
    """현재 시각에 따라 최적 폴링 주기(초) 반환."""
    now = datetime.now()
    if now.weekday() >= 5:
        return INTERVAL_IDLE

    h, m = now.hour, now.minute
    t = h * 60 + m

    market_close_start = 15 * 60        # 15:00
    market_close_end   = 16 * 60 + 30   # 16:30

    if market_close_start <= t < market_close_end:
        return INTERVAL_MARKET_CLOSE
    return INTERVAL_IDLE


# ──────────────────────────────────────────────────────────────
# 스탁이지 세션
# ──────────────────────────────────────────────────────────────
class StockeasySession:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent":     "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                              "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept":         "text/html,application/xhtml+xml,*/*;q=0.8",
            "Accept-Language":"ko-KR,ko;q=0.9",
            "Referer":        "https://stockeasy.intellio.kr/",
        })
        self._lock = threading.Lock()  # 세션은 thread-safe하게 사용
        self._load_session()

    def _save_session(self) -> None:
        try:
            cookies = dict(self.session.cookies)
            with open(SESSION_FILE, "w") as f:
                json.dump(cookies, f)
        except Exception as e:
            logger.debug(f"[Session] 저장 실패: {e}")

    def _load_session(self) -> None:
        try:
            if os.path.exists(SESSION_FILE):
                with open(SESSION_FILE) as f:
                    for k, v in json.load(f).items():
                        self.session.cookies.set(k, v)
                logger.info("[Session] 세션 복원")
        except Exception:
            pass

    def login(self) -> bool:
        """로그인 (API → 폼 방식 순서로 시도)."""
        # 1순위: JSON API
        try:
            r = self.session.post(
                LOGIN_URL,
                json={"email": STOCKEASY_EMAIL, "password": STOCKEASY_PASSWORD},
                headers={"Content-Type": "application/json"},
                timeout=15,
            )
            if r.ok and ("token" in r.text or "access" in r.text.lower()):
                logger.info("[Login] API 로그인 성공")
                self._save_session()
                return True
        except Exception as e:
            logger.debug(f"[Login] API 방식 실패: {e}")

        # 2순위: 폼 POST
        try:
            csrf = None
            for url in [
                "https://stockeasy.intellio.kr/login",
                "https://stockeasy.intellio.kr/auth/login",
            ]:
                try:
                    rg   = self.session.get(url, timeout=10)
                    soup = BeautifulSoup(rg.text, "html.parser")
                    inp  = (soup.find("input", {"name": "_token"}) or
                            soup.find("meta",  {"name": "csrf-token"}))
                    if inp:
                        csrf = inp.get("value") or inp.get("content")
                        break
                except Exception:
                    continue

            form = {"email": STOCKEASY_EMAIL, "password": STOCKEASY_PASSWORD}
            if csrf:
                form["_token"] = csrf

            for post_url in [LOGIN_URL, "https://stockeasy.intellio.kr/login"]:
                try:
                    rp = self.session.post(post_url, data=form, timeout=15, allow_redirects=True)
                    if rp.ok and "logout" in rp.text.lower():
                        logger.info(f"[Login] 폼 로그인 성공: {post_url}")
                        self._save_session()
                        return True
                except Exception:
                    continue
        except Exception as e:
            logger.error(f"[Login] 폼 방식 실패: {e}")

        logger.error("[Login] 로그인 실패")
        return False

    def get_strategy_page(self, strategy: str) -> str | None:
        """전략 페이지 HTML. 세션 만료 시 자동 재로그인."""
        url = STRATEGY_URLS.get(strategy)
        if not url:
            return None

        with self._lock:
            for attempt in range(2):
                try:
                    r = self.session.get(url, timeout=15)
                    if "login" in r.url.lower() or "로그인" in r.text[:500]:
                        if attempt == 0:
                            logger.info(f"[Fetch] {strategy} 세션 만료 → 재로그인")
                            self.login()
                            continue
                        logger.error(f"[Fetch] {strategy} 재로그인 후에도 접근 불가")
                        return None
                    return r.text
                except Exception as e:
                    logger.error(f"[Fetch] {strategy} 오류: {e}")
                    return None
        return None


# ──────────────────────────────────────────────────────────────
# HTML 파싱
# ──────────────────────────────────────────────────────────────
def _num(txt: str) -> float:
    t = str(txt).strip().replace(",", "").replace("%", "").replace("원", "")
    try:
        return float(t)
    except Exception:
        return 0.0


def _days(txt: str) -> int:
    t = str(txt).strip()
    NEW_KEYWORDS = ("진입", "진입중", "당일", "신규", "편입", "신규편입",
                    "New", "new", "TODAY", "today", "진입일", "-", "")
    if t in NEW_KEYWORDS:
        return -1
    n = re.sub(r"[^0-9]", "", t)
    try:
        return int(n)
    except Exception:
        return 0


def _parse_entry_date(txt: str) -> str:
    """
    'MM/DD' → 'YYYY-MM-DD' (연도를 현재 연도에서 동적으로 결정).
    - 12월에 1~3월 날짜가 나오면 내년으로 처리 (신규 편입 예정)
    - 파싱된 날짜가 오늘보다 미래(7일 초과)면 작년으로 처리 (과거 편입일)
    """
    t = str(txt).strip()
    if "/" in t:
        parts = t.split("/")
        if len(parts) == 2:
            try:
                mm, dd = int(parts[0]), int(parts[1])
                today  = date.today()
                year   = today.year
                # 12월에 1~3월 날짜 → 내년 편입 예정
                if today.month == 12 and mm <= 3:
                    year += 1
                candidate = date(year, mm, dd)
                # 파싱 결과가 오늘보다 7일 이상 미래 → 작년 날짜
                if (candidate - today).days > 7:
                    year -= 1
                return f"{year}-{mm:02d}-{dd:02d}"
            except Exception:
                pass
    return t


def _parse_sector(txt: str) -> tuple[str, int]:
    """'원자력96' → ('원자력', 96) / '바이오신약84' → ('바이오신약', 84)"""
    t = str(txt).strip()
    m = re.match(r'^(.+?)(\d{1,3})$', t)
    if m:
        return m.group(1).strip(), int(m.group(2))
    return t, 0


def parse_strategy_page(html: str) -> dict:
    """
    스탁이지 전략 페이지 파싱.

    반환:
      holdings: [{name, sector, sector_score, buy_price, current_price,
                  entry_date, hold_days, profit_pct}]
      exits:    [{name, sector, buy_price, sell_price,
                  entry_date, hold_days, profit_pct}]
    """
    soup   = BeautifulSoup(html, "html.parser")
    result = {
        "holdings": [],
        "exits":    [],
        "updated":  datetime.now().strftime("%m/%d %H:%M"),
    }

    # updated 텍스트 파싱
    for el in soup.select("span, p, div"):
        txt = el.get_text(strip=True)
        if "updated" in txt.lower() and "/" in txt:
            result["updated"] = txt
            break

    def _parse_table(table, is_holding: bool) -> list:
        rows_data = []
        for row in table.select("tr"):
            cells = [c.get_text(strip=True) for c in row.select("td")]
            if not cells or len(cells) < 5:
                continue
            if cells[0] in ("섹터", "종목명"):
                continue

            # 7컬럼 (섹터 포함) or 6컬럼 (섹터 없음)
            if len(cells) >= 7:
                sector_raw = cells[0]
                stock_name = cells[1]
                buy_price  = _num(cells[2])
                price2     = _num(cells[3])
                entry_raw  = cells[4]
                hold_raw   = cells[5]
                profit_raw = cells[6]
            elif len(cells) == 6:
                try:
                    float(cells[0].replace(",", ""))
                    continue   # 첫 셀이 숫자면 잘못된 행
                except ValueError:
                    pass
                sector_raw = ""
                stock_name = cells[0]
                buy_price  = _num(cells[1])
                price2     = _num(cells[2])
                entry_raw  = cells[3]
                hold_raw   = cells[4]
                profit_raw = cells[5]
            else:
                continue

            # 종목명이 숫자면 잘못된 파싱 → 스킵
            try:
                float(stock_name.replace(",", ""))
                continue
            except ValueError:
                pass

            if not stock_name or stock_name == "종목명":
                continue

            sector, score = _parse_sector(sector_raw)
            entry_date    = _parse_entry_date(entry_raw)
            hold_days     = _days(hold_raw)
            profit_pct    = _num(profit_raw)

            row_d = {
                "name":         stock_name,
                "sector":       sector,
                "sector_score": score,
                "buy_price":    buy_price,
                "entry_date":   entry_date,
                "hold_days":    hold_days,
                "profit_pct":   profit_pct,
            }
            if is_holding:
                row_d["current_price"] = price2
            else:
                row_d["sell_price"] = price2

            rows_data.append(row_d)
        return rows_data

    for table in soup.select("table"):
        headers    = " ".join(th.get_text(strip=True) for th in table.select("th"))
        if "현재가" in headers:
            result["holdings"] = _parse_table(table, is_holding=True)
        elif "매도가" in headers:
            result["exits"] = _parse_table(table, is_holding=False)

    logger.info(f"[Parse] 보유={len(result['holdings'])} 이탈={len(result['exits'])}")
    return result


# ──────────────────────────────────────────────────────────────
# API 연동
# ──────────────────────────────────────────────────────────────
def api_post(path: str, data: dict) -> dict | None:
    try:
        timeout = API_TIMEOUT_UPDATE if path == "/api/trend/update" else API_TIMEOUT_DEFAULT
        r = httpx.post(f"{BASE_API}{path}", json=data, timeout=timeout)
        _LAST_POST_STATUS[path] = r.status_code
        _LAST_POST_BODY[path] = r.text[:2000]
        if not r.is_success:
            # 2026-10-07: 거부 사유(409 = 가상매매 가드: shadow·노출 한도 등)를 남긴다 — 예전엔 'DB 저장 실패'로만 보였다
            logger.warning(f"[API POST] {path} HTTP {r.status_code}: {r.text[:200]}")
            return None
        return r.json()
    except Exception as e:
        logger.error(f"[API POST] {path}: {e}")
        return None


def api_get(path: str) -> dict | list | None:
    try:
        r = httpx.get(f"{BASE_API}{path}", timeout=API_TIMEOUT_DEFAULT)
        return r.json() if r.is_success else None
    except Exception as e:
        logger.error(f"[API GET] {path}: {e}")
        return None


def api_post_background(path: str, data: dict) -> None:
    """비핵심 갱신성 API는 메인 모니터 루프를 막지 않도록 비동기로 전송."""
    if path != "/api/trend/update":
        _API_EXECUTOR.submit(api_post, path, data)
        return

    global _UPDATE_SEQUENCE
    _start_update_reaper()
    _reap_update_futures()
    strategy = str(data.get("strategy") or "")
    stock_name = str(data.get("stock_name") or "")
    update_key = (strategy, stock_name)
    now = time.monotonic()
    with _UPDATE_STATE_LOCK:
        active = [meta for meta in _PENDING_UPDATE_META.values() if not meta.get("finished")]
        pending = [meta for meta in active if meta.get("pending")]
        pending_for_strategy = [meta for meta in pending if meta["strategy"] == strategy]
        active_for_strategy = [meta for meta in active if meta["strategy"] == strategy]
        duplicate = any(meta.get("update_key") == update_key and meta.get("pending") for meta in pending)
        if duplicate or len(pending) >= API_UPDATE_MAX_PENDING or len(active) >= API_UPDATE_MAX_WORKERS or len(active_for_strategy) >= API_UPDATE_MAX_PENDING_PER_STRATEGY:
            _UPDATE_SEQUENCE += 1
            outcome = (
                "coalesced" if duplicate else
                "skipped_global_cap" if len(pending) >= API_UPDATE_MAX_PENDING else
                "skipped_strategy_cap" if len(active_for_strategy) >= API_UPDATE_MAX_PENDING_PER_STRATEGY else
                "skipped_worker_cap"
            )
            _record_update_outcome({
                "id": _UPDATE_SEQUENCE, "strategy": strategy, "stock_name": stock_name,
                "submitted_at": now, "terminal": False,
            }, outcome)
            logger.warning(
                "[API POST] %s terminal=%s strategy=%s pending=%d active=%d",
                path, outcome, strategy, len(pending), len(active),
            )
            return

        _UPDATE_SEQUENCE += 1
        meta = {
            "id": _UPDATE_SEQUENCE, "strategy": strategy, "stock_name": stock_name,
            "update_key": update_key, "submitted_at": now, "pending": True,
            "terminal": False, "finished": False,
        }
        fut = _API_EXECUTOR.submit(api_post, path, data)
        _PENDING_UPDATE_POSTS.add(fut)
        _PENDING_UPDATE_META[fut] = meta
        fut.add_done_callback(_finish_update_future)


def calc_quantity(price: float, budget: int = MAX_BUDGET) -> int:
    if not price or price <= 0:
        return 0
    return int(budget // price)


# ──────────────────────────────────────────────────────────────
# 미러 계좌 동기화 (2026-10-07, REVIEW_PLAN §23-3 · Stock_Strategy S29·§11)
# ──────────────────────────────────────────────────────────────
# ──────────────────────────────────────────────────────────────
# 미러 매수 보류 상태 (2026-10-11 P0: 현금 부족 409 를 매 회차 재시도하던 결함)
#
# 실측 사고: momentum_mirror 잔액이 917만원인데 미러는 편입마다 고정 1,000만원을 주문해
# `POST /api/trend/buy` 가 500(원장 초과인출) → peak_monitor 는 "DB 저장 실패" 로 보고 30분마다
# 같은 2건을 영원히 재시도했다(09:58·10:28·10:58·11:23·11:53 `fail:2`).
# 이제는 (전략·종목·편입일) 로 **보류**하고 **잔액 또는 후보 가격이 바뀔 때만** 다시 시도한다.
# ──────────────────────────────────────────────────────────────
_MIRROR_BUY_HOLDS: dict[tuple[str, str, str], dict] = {}
_MIRROR_HOLD_LOGGED: set[tuple[str, str, str]] = set()
BALANCE_CHANGE_EPSILON = 0.5  # 서버가 원 단위로 반올림해 내려주므로 1원 미만은 '동일'로 본다


def mirror_hold_key(strategy_key: str, name: str, entry_date: str) -> tuple[str, str, str]:
    return (strategy_key, str(name or ""), str(entry_date or ""))


def mirror_buy_is_held(key: tuple[str, str, str], *, price: float | None, balance: float | None) -> dict | None:
    """보류 중이면 보류 기록을, 재시도해도 되면 None 을 돌려준다.

    재시도 조건(planner 확정): **현금 잔액이 바뀌었거나 후보 가격이 바뀐 경우에만**.
    둘 다 그대로면 주문을 아예 보내지 않는다(잔액 < 1건 예산인 계좌에서 무한 재시도 방지).
    """
    hold = _MIRROR_BUY_HOLDS.get(key)
    if not hold:
        return None
    if balance is not None and hold.get("balance") is not None:
        if abs(float(balance) - float(hold["balance"])) > BALANCE_CHANGE_EPSILON:
            return None
    if price is not None and hold.get("price") is not None:
        if abs(float(price) - float(hold["price"])) > 1e-9:
            return None
    return hold


def mirror_buy_hold(
    key: tuple[str, str, str],
    *,
    price: float | None,
    balance: float | None,
    reason: str,
    target_quantity: int,
    affordable_quantity: int | None = None,
    note: str = "",
) -> None:
    """보류를 기록한다(사유·목표수량·잔액·가격). 같은 상태가 반복되면 로그는 1회만."""
    _MIRROR_BUY_HOLDS[key] = {
        "reason": reason,
        "price": float(price) if price is not None else None,
        "balance": float(balance) if balance is not None else None,
        "target_quantity": int(target_quantity or 0),
        "affordable_quantity": None if affordable_quantity is None else int(affordable_quantity),
        "held_at": datetime.now().isoformat(timespec="seconds"),
        "note": note,
    }
    if key not in _MIRROR_HOLD_LOGGED:
        _MIRROR_HOLD_LOGGED.add(key)
        logger.warning(
            "[미러] %s %s 보류 — %s (목표=%s주 잔액=%s 가격=%s%s) · 잔액이나 가격이 바뀔 때만 재시도",
            key[0], key[1], reason, target_quantity,
            "-" if balance is None else f"{float(balance):,.0f}",
            "-" if price is None else f"{float(price):,.0f}",
            f" 가능={affordable_quantity}주" if affordable_quantity is not None else "",
        )


def mirror_buy_release(key: tuple[str, str, str]) -> None:
    """매수 성공·편입 소멸 시 보류 해제(사전이 무한히 자라지 않게)."""
    _MIRROR_BUY_HOLDS.pop(key, None)
    _MIRROR_HOLD_LOGGED.discard(key)


def _count_exit_miss(key: tuple[str, str]) -> int:
    if _SNAPSHOT_ID is None or _EXIT_MISS_SNAPSHOT.get(key) != _SNAPSHOT_ID:
        _EXIT_MISS_COUNTS[key] = int(_EXIT_MISS_COUNTS.get(key, 0)) + 1
        if _SNAPSHOT_ID is not None:
            _EXIT_MISS_SNAPSHOT[key] = _SNAPSHOT_ID
    return _EXIT_MISS_COUNTS[key]


def _mirror_cash(key: str) -> float | None:
    """미러 계좌의 **가용 현금**을 서버에서 읽는다(모니터는 별도 프로세스라 DB 를 직접 보지 않는다).

    원장 잔액을 먼저 본다. performance 는 응답 캐시라 방금 끝난 매도 대금이 빠져 있을 수 있다.
    """
    ledger = api_get(f"/api/trend/ledger/{key}?limit=1")
    balance = ((ledger.get("summary") or {}).get("balance_krw") if isinstance(ledger, dict) else None)
    if balance is not None:
        return float(balance)
    perf = api_get("/api/trend/performance")
    if not isinstance(perf, dict):
        return None
    row = ((perf.get("strategies") or {}).get(key) or {})
    cash = row.get("cash")
    try:
        return float(cash)
    except (TypeError, ValueError):
        return None


def _mirror_rejection_reason(r: dict | None) -> tuple[str, dict]:
    """409 본문에서 사유와 서버가 계산한 잔액/최대가능수량을 꺼낸다(추측하지 않는다)."""
    if _LAST_POST_STATUS.get("/api/trend/buy") != 409:
        return "", {}
    try:
        body = json.loads(_LAST_POST_BODY.get("/api/trend/buy") or "{}")
    except ValueError:
        return "", {}
    detail = body.get("detail") if isinstance(body, dict) else None
    if not isinstance(detail, dict):
        return "", {}
    reasons = detail.get("reasons") or []
    reason = next((str(x) for x in reasons if x), "")
    return reason, detail


def sync_mirror(
    strategy: str,
    site_holdings: list,
    site_exits: list,
    now_str: str,
    *,
    source_quality: str = "ok",
) -> dict:
    """스탁이지 보유 목록과 <strategy>_mirror 가상계좌를 맞춘다.

    규칙: 사이트에 있고 미러에 없으면 매수(위험게이트·공통 손절 없음 — 서버가 mirror=True·미러 키만 허용),
    미러에 있고 사이트에 없으면 연속 EXIT_MISS_CONFIRM_COUNT회 확인 후 매도(사이트 이탈표에 있으면 즉시).
    수량(2026-10-11 정책 ①): 목표 = 1,000만원 예산이되 **계좌 잔액 기반 최대가능수량으로 제한**한다.
    잔액이 0주면 주문하지 않고 보류한다(0주 주문 금지). 부분 체결은 목표수량·제한사유를 주문에 실어
    서버가 보유행에 감사 기록으로 남기게 한다.
    가격: price/sell_price = 감지 시점 현재가(따라 샀을 때), source_price = 스탁이지 기재 매수가·매도가(일치 판정).
    알림 없음(운영 계좌가 이미 알린다).
    """
    key = strategy + MIRROR_SUFFIX
    out = {"bought": 0, "sold": 0, "held": 0, "fail": 0, "source_quality": source_quality}
    db_all = api_get(f"/api/trend/holdings?strategy={key}")
    if db_all is None:
        logger.warning(f"[미러] {key} 보유 조회 실패 — 이번 회차 건너뜀")
        return out
    active = {h["stock_name"]: h for h in db_all if h.get("is_active")}
    site = {h["name"]: h for h in site_holdings if h.get("name")}
    exits = {e["name"]: e for e in site_exits if e.get("name")}

    # 편입이 사라진 종목의 보류는 정리한다(사전 무한 증가 방지).
    for hold_key in [k for k in _MIRROR_BUY_HOLDS if k[0] == key and k[1] not in site]:
        mirror_buy_release(hold_key)

    # 매도를 먼저 처리해 판 돈으로 같은 회차의 편입을 산다(예전엔 매수가 먼저라 1~4주만 사고 끝났다).
    # A successful empty payload is not evidence that every prior holding left
    # the site.  Do not advance EXIT_MISS_CONFIRM_COUNT on that observation;
    # only an explicit sell-history row may still confirm the exit immediately.
    empty_snapshot = source_quality in {"empty_success", "api_error"} or (
        source_quality == "ok" and not site_holdings and not site_exits and bool(active)
    )
    for name, db_h in active.items():
        if name in site:
            continue
        mk = (key, name)
        if empty_snapshot and name not in exits:
            logger.warning(f"[편출보류] {key} / {name} — 빈 성공 응답은 누락 확인에 포함하지 않음")
            continue
        if _count_exit_miss(mk) < EXIT_MISS_CONFIRM_COUNT and name not in exits:
            continue
        e = exits.get(name) or {}
        # 감지 시점 가격 = 오늘 사이트 이탈표 가격. DB 현재가는 전날 값이라 이탈표에 없을 때만 쓴다.
        cur = e.get("sell_price") or db_h.get("current_price") or db_h.get("buy_price") or 0
        r = api_post("/api/trend/sell", {"stock_name": name, "strategy": key, "sell_price": cur, "sold_at": now_str,
                                         "source_price": e.get("sell_price") or None})
        if r and r.get("status") == "ok":
            _EXIT_MISS_COUNTS[mk] = 0
            out["sold"] += 1
            logger.info(f"[미러] {key} 매도 {name} 현재가={float(cur or 0):,.0f} 스탁이지 매도가={e.get('sell_price')}")
        else:
            out["fail"] += 1

    remaining_cash = _mirror_cash(key)  # 이번 회차에 아직 안 쓴 현금
    held_count = sum(1 for name in active if name in site)
    for name, h in site.items():
        _EXIT_MISS_COUNTS[(key, name)] = 0
        price = h.get("current_price") or h.get("buy_price") or 0
        if name in active:
            hold_days = max(h.get("hold_days", 0) or 0, 0)
            # 배경 전송은 전략당 동시 2건까지라 나머지 종목 가격이 몇 주씩 멈춰 있었다 → 바뀐 종목만 차례로 보낸다.
            if price and (price != active[name].get("current_price") or hold_days != active[name].get("hold_days")):
                api_post("/api/trend/update", {"stock_name": name, "strategy": key, "current_price": price,
                                               "hold_days": hold_days, "profit_pct": h.get("profit_pct", 0)})
            continue
        if not price:
            continue
        entry_date = h.get("entry_date") or now_str[:10]
        hold_key = mirror_hold_key(key, name, entry_date)
        held = mirror_buy_is_held(hold_key, price=price, balance=remaining_cash)
        if held:
            out["held"] += 1
            continue

        budget = MAX_BUDGET
        if strategy in MIRROR_SLOTS:
            slots, budget = MIRROR_SLOTS[strategy]
            if remaining_cash is not None:
                budget = min(budget, remaining_cash * 0.99 / max(1, slots - held_count))
        target_qty = calc_quantity(price, budget) or (1 if strategy in MIRROR_SLOTS else 0)
        plan = plan_buy_quantity(target_qty, price, remaining_cash)
        if plan["quantity"] <= 0:
            # 살 수 있는 수량이 0 — 0주 주문을 만들지 않고 보류한다(정책 ①).
            mirror_buy_hold(
                hold_key, price=price, balance=remaining_cash, reason=LIMIT_INSUFFICIENT_CASH,
                target_quantity=target_qty, affordable_quantity=plan.get("affordable_quantity") or 0,
                note="잔액으로 1주도 살 수 없음",
            )
            out["held"] += 1
            continue

        r = api_post("/api/trend/buy", {
            "stock_name": name, "stock_code": h.get("stock_code") or "", "sector": h.get("sector", ""),
            "sector_score": h.get("sector_score", 0), "buy_price": price, "quantity": plan["quantity"],
            "target_quantity": target_qty, "limit_reason": plan["limit_reason"] or "",
            "entry_date": entry_date, "hold_days": 0, "detected_at": now_str,
            "strategy": key, "mirror": True, "source_price": h.get("buy_price") or None,
        })
        if r and r.get("status") == "ok":
            out["bought"] += 1
            held_count += 1
            mirror_buy_release(hold_key)
            if remaining_cash is not None:
                remaining_cash = max(0.0, remaining_cash - required_cash(plan["quantity"], price))
            limit_note = (
                f" · 부분체결(목표 {target_qty}주 → {plan['quantity']}주, {plan['limit_reason']})"
                if plan["limit_reason"] else ""
            )
            logger.info(
                f"[미러] {key} 매수 {name} 현재가={price:,.0f} 수량={plan['quantity']:,}주 "
                f"스탁이지 매수가={float(h.get('buy_price') or 0):,.0f}{limit_note}"
            )
        else:
            reason, detail = _mirror_rejection_reason(r)
            if reason == LIMIT_INSUFFICIENT_CASH:
                # 서버가 준 잔액/최대가능수량을 그대로 보류 기록에 남긴다(추측 금지).
                server_balance = detail.get("balance", remaining_cash)
                mirror_buy_hold(
                    hold_key, price=price, balance=server_balance, reason=reason,
                    target_quantity=int(detail.get("quantity") or target_qty),
                    affordable_quantity=detail.get("max_affordable_quantity"),
                )
                out["held"] += 1
            else:
                out["fail"] += 1
    return out


# ──────────────────────────────────────────────────────────────
# 단일 전략 1회 실행
# ──────────────────────────────────────────────────────────────
def run_once(session: StockeasySession, strategy: str) -> None:
    """1개 전략 1회 스크래핑 + 감지 즉시 처리."""
    strategy_name = STRATEGY_NAMES.get(strategy) or MIRROR_ONLY.get(strategy, strategy)
    now_str       = datetime.now().strftime("%Y-%m-%d %H:%M")
    today_str     = date.today().isoformat()
    yesterday_str = (date.today() - timedelta(days=1)).isoformat()

    # ── 보유·이탈 취득 ────────────────────────────────────────
    # 2026-10-07: 스탁이지 페이지 표 열 구성이 9월 초 바뀌어 HTML 파서가 열을 잘못 읽음(편입일 '26.10.02'를
    # 보유일 261002일로, 편입일 자리에 가격) → 모든 편입이 '복구편입'으로 오판. 로그인 실패·응답 지연도 잦음.
    # 정형 API(stockeasy_analyzer.fetch_strategy_api — 앱 토큰, 로그인 불필요)를 먼저 쓰고 실패할 때만 HTML.
    # 상세 docs/Stock_Strategy.md S29.
    data = None
    try:
        from stockeasy_analyzer import fetch_strategy_api
        data = fetch_strategy_api(strategy)
        if data is not None:
            logger.info(f"[{strategy_name}] 스탁이지 API 보유={len(data.get('holdings') or [])} 이탈={len(data.get('exits') or [])}")
    except Exception as e:
        logger.warning(f"[{strategy_name}] 스탁이지 API 오류 — HTML로 대체: {e}")
        data = None
    if data is None:
        # 2026-10-26: HTML 페이지 요청·없는 로그인 URL POST 재시도 경로 제거(스탁이지 부하 최소화).
        # 데이터는 stockeasy_browser 로그인 세션의 전략 API 1회 조회만 사용한다.
        logger.warning(f"[{strategy_name}] 스탁이지 전략 데이터 취득 실패 — 이번 주기 건너뜀")
        return
    data.setdefault("holdings", [])
    data.setdefault("exits", [])
    site_holdings = data["holdings"]
    site_exits    = data["exits"]

    # 미러 계좌 먼저(운영 계좌 처리 중 continue·return 과 무관하게) — REVIEW_PLAN §23-3
    try:
        source_quality = "empty_success" if not site_holdings and not site_exits else "ok"
        m = {} if strategy in RETIRED_MIRRORS else sync_mirror(
            strategy, site_holdings, site_exits, now_str, source_quality=source_quality)
        if any(m.get(k) for k in ("bought", "sold", "held", "fail")):
            logger.info(f"[미러] {strategy}{MIRROR_SUFFIX} {m}")
    except Exception as e:
        logger.warning(f"[미러] {strategy} 동기화 오류: {e}")
    if strategy in MIRROR_ONLY:
        return

    # ── DB 포지션 취득 ────────────────────────────────────────
    db_all         = api_get(f"/api/trend/holdings?strategy={strategy}") or []
    db_active      = [h for h in db_all if h.get("is_active")]
    db_active_names = {h["stock_name"] for h in db_active}
    db_all_names    = {h["stock_name"] for h in db_all}  # 활성+비활성 전체
    site_hold_names = {h["name"] for h in site_holdings}
    site_exit_names = {e["name"] for e in site_exits}

    logger.info(
        f"[{strategy_name}] 사이트 보유={len(site_holdings)} 이탈={len(site_exits)}"
        f" | DB 활성={len(db_active)}"
    )

    # ══ Case 1: 신규 편입 ════════════════════════════════════
    for h in site_holdings:
        name       = h["name"]
        hold_days  = h.get("hold_days", 0)
        entry_date = h.get("entry_date", "")

        if name in db_active_names:
            _EXIT_MISS_COUNTS[(strategy, name)] = 0
            # 현재가·수익률 업데이트만
            price = h.get("current_price") or h.get("buy_price") or 0
            api_post_background("/api/trend/update", {
                "stock_name":    name,
                "strategy":      strategy,
                "current_price": price,
                "hold_days":     max(hold_days, 0),
                "profit_pct":    h.get("profit_pct", 0),
                "updated_at":    now_str,
            })
            continue

        # ── 신규 편입 판단 ─────────────────────────────────────
        # 원칙: entry_date가 오늘이거나 hold_days == -1("진입" 텍스트)
        is_new   = False
        new_why  = ""
        recovery_key = (strategy, name, entry_date)

        if hold_days == -1:
            # "진입" 텍스트 — 가장 확실한 신규 신호
            is_new  = True
            new_why = "진입텍스트"
        elif entry_date == today_str:
            # 오늘 편입일 (hold_days=0 or 1 or 2까지 허용)
            if hold_days <= 2:
                is_new  = True
                new_why = f"오늘편입+{hold_days}일"
        elif entry_date == yesterday_str and hold_days in (0, 1):
            # 장 마감 후 편입 → 사이트가 다음날 아침 업데이트하는 경우
            is_new  = True
            new_why = f"어제편입+{hold_days}일(장마감후편입)"

        if not is_new:
            # 복구 편입: DB에 한 번도 없었던 종목은 hold_days 무관하게 동기화
            # (봇 다운·세션 만료 등으로 편입 감지 윈도우를 놓친 경우)
            if name not in db_all_names:
                if recovery_key in _RECOVERY_BUY_OUTCOMES:
                    logger.info(
                        f"[복구편입] {strategy_name} / {name} — 이미 종료된 복구 시도 "
                        f"({_RECOVERY_BUY_OUTCOMES[recovery_key]})"
                    )
                    continue
                is_new  = True
                new_why = f"복구편입(DB누락+{hold_days}일보유)"
                logger.warning(
                    f"[복구편입] {strategy_name} / {name} — DB에 이력 없음 "
                    f"hold={hold_days}일 entry={entry_date} → 강제 편입"
                )
            else:
                logger.debug(
                    f"[스킵] {name} hold={hold_days}일 entry={entry_date} "
                    f"(오늘={today_str}) — 신규 아님"
                )
                continue

        logger.info(f"[신규감지] ★ {strategy_name} / {name} — {new_why}")

        # 즉시 매수 처리 + 텔레그램 전송
        price = h.get("current_price") or h.get("buy_price") or 0
        qty   = calc_quantity(price)
        total = round(price * qty)

        if (strategy, name, today_str) in _BUY_REJECTED_TODAY:
            continue
        _retry_at = _BUY_RETRY_AFTER.get((strategy, name))
        if _retry_at and datetime.now() < _retry_at:
            continue
        _LAST_POST_STATUS.pop("/api/trend/buy", None)
        result = api_post("/api/trend/buy", {
            "stock_name":   name,
            "sector":       h.get("sector", ""),
            "sector_score": h.get("sector_score", 0),
            "buy_price":    price,
            "quantity":     qty,
            "entry_date":   entry_date,
            "hold_days":    0,
            "detected_at":  now_str,
            "strategy":     strategy,
        })

        if new_why.startswith("복구편입"):
            _RECOVERY_BUY_OUTCOMES[recovery_key] = (
                "delivered" if result and result.get("status") == "ok" else "failed"
            )

        if result and result.get("status") == "ok":
            sector_str = f" [{h['sector']}({h['sector_score']})]" if h.get("sector") else ""
            msg = (
                f"🟢 <b>[{strategy_name}] 신규 편입 감지!</b>{sector_str}\n"
                f"종목: <b>{name}</b>\n"
                f"현재가: <b>{price:,.0f}원</b>\n"
                f"가상매수: {qty:,}주 × {price:,.0f}원 = <b>{total:,.0f}원</b>\n"
                f"편입일: {entry_date} | 감지: {now_str}"
            )
            dedup_key = f"buy_{strategy}_{name}_{entry_date}"
            _cur_h = datetime.now().hour
            if not (8 <= _cur_h < 22):  # 22:00~08:00 야간 알림 억제
                logger.info(f"[야간억제] {name} 신규편입 감지 (야간 알림 보류)")
                sent = False
            else:
                sent = send_telegram(msg, key=dedup_key)
            if sent:
                logger.info(f"[알림] ✅ [{strategy_name}] {name} 신규편입 텔레그램 발송")
        else:
            if _LAST_POST_STATUS.get("/api/trend/buy") == 409:
                try:
                    reasons = (json.loads(_LAST_POST_BODY.get("/api/trend/buy") or "{}").get("detail") or {}).get("reasons") or []
                except Exception:
                    reasons = []
                if reasons and all(str(x).startswith(("shadow_strategy", "already_sold_same_entry")) for x in reasons):
                    _BUY_REJECTED_TODAY.add((strategy, name, today_str))
                    logger.info(f"[신규편입] {name}: 거부({'; '.join(map(str, reasons))[:80]}) — 오늘은 재시도 안 함")
                else:
                    _BUY_RETRY_AFTER[(strategy, name)] = datetime.now() + timedelta(minutes=BUY_RETRY_MINUTES)
                    logger.info(f"[신규편입] {name}: 가드 거부({'; '.join(map(str, reasons))[:120]}) — {BUY_RETRY_MINUTES}분 뒤 재시도")
            else:
                logger.warning(f"[신규편입] {name}: DB 저장 실패 result={result}")

    # ══ Case 2: 이탈 감지 ════════════════════════════════════
    for db_h in db_active:
        name = db_h["stock_name"]

        if db_h.get("strategy", "peak") != strategy:
            continue
        if name in site_hold_names:
            _EXIT_MISS_COUNTS[(strategy, name)] = 0
            continue  # 아직 보유중

        # 사이트 이탈 테이블에 명시되었으면 즉시 확정, 아니면 연속 누락 N회 확인 후 확정
        miss_key = (strategy, name)
        miss_cnt = _count_exit_miss(miss_key)
        if name not in site_exit_names and miss_cnt < EXIT_MISS_CONFIRM_COUNT:
            logger.warning(
                f"[편출보류] {strategy_name} / {name} "
                f"(site_exits 미포함, 연속누락 {miss_cnt}/{EXIT_MISS_CONFIRM_COUNT})"
            )
            continue

        # 이탈 처리
        site_exit = next((e for e in site_exits if e["name"] == name), None)
        sell_price = (
            site_exit.get("sell_price", 0) if site_exit
            else db_h.get("current_price") or db_h.get("buy_price") or 0
        )
        buy_price = db_h.get("buy_price", 0) or 0
        qty       = db_h.get("quantity",  0) or 0
        profit    = round((sell_price - buy_price) * qty)
        pct       = round((sell_price - buy_price) / buy_price * 100, 2) if buy_price else 0
        hold_days = (
            site_exit.get("hold_days", 0) if site_exit
            else db_h.get("hold_days", 0)
        )

        logger.info(f"[이탈] {strategy_name} / {name} 매도가={sell_price:,.0f} 손익={profit:+,.0f}원")

        result = api_post("/api/trend/sell", {
            "stock_name": name,
            "strategy":   strategy,
            "sell_price": sell_price,
            "sold_at":    now_str,
            "profit_pct": pct,
        })

        if result and result.get("status") == "ok":
            _EXIT_MISS_COUNTS[miss_key] = 0
            emoji = "🔴" if profit < 0 else ("🟡" if profit == 0 else "🟢")
            msg = (
                f"{emoji} <b>[{strategy_name}] 이탈 종목</b>\n"
                f"종목: <b>{name}</b>\n"
                f"매수가: {buy_price:,.0f}원 → 매도가: <b>{sell_price:,.0f}원</b>\n"
                f"보유: {hold_days}일 | 수량: {qty:,}주\n"
                f"손익: <b>{profit:+,.0f}원 ({pct:+.2f}%)</b>\n"
                f"확인: {now_str}"
            )
            dedup_key = f"sell_{strategy}_{name}_{today_str}"
            _cur_h = datetime.now().hour
            if not (8 <= _cur_h < 22):  # 22:00~08:00 야간 알림 억제
                logger.info(f"[야간억제] {name} 이탈 감지 (야간 알림 보류)")
                sent = False
            else:
                sent = send_telegram(msg, key=dedup_key)
            if sent:
                logger.info(f"[알림] ✅ [{strategy_name}] {name} 이탈 텔레그램 발송")
        else:
            logger.warning(f"[이탈] {name}: DB 처리 실패 result={result}")


# ──────────────────────────────────────────────────────────────
# 전략 병렬 실행
# ──────────────────────────────────────────────────────────────
_LAST_SOURCE_ERROR = ""


def refresh_snapshot() -> float | None:
    """예정 시각이 지났으면 사이트를 1회 읽고, 값의 받은 시각을 돌려준다. 못 읽으면 None(이유가 바뀔 때만 기록)."""
    global _LAST_SOURCE_ERROR
    import stockeasy_browser as sb
    try:
        fetched_at = sb.current_snapshot()["fetched_at"]
        if _LAST_SOURCE_ERROR:
            logger.info("[스탁이지] 조회 복구")
        _LAST_SOURCE_ERROR = ""
    except Exception as e:
        fetched_at = None
        if str(e) != _LAST_SOURCE_ERROR:
            logger.warning(f"[스탁이지] 새 값 없음 — {e}")
        _LAST_SOURCE_ERROR = str(e)
    reason = sb.read_state()["reason"]
    if reason in ("login_required", "connection_refused") and 8 <= datetime.now().hour < 22:
        todo = ("맥에서 stockeasy_browser.py login 실행 후 로그인해 주세요." if reason == "login_required"
                else "사이트가 연결을 거부했습니다. 거래일 하루 3회(15:30·16:30·17:30)만 다시 확인합니다.")
        send_telegram(f"⚠️ <b>스탁이지 동기화 멈춤</b>\n{todo}", key=f"stockeasy_{reason}_{date.today().isoformat()}")
    return fetched_at


def run_all_strategies(session: StockeasySession) -> None:
    """전략별 처리를 ThreadPoolExecutor로 병렬 실행."""
    strategies = [*STRATEGY_NAMES, *MIRROR_ONLY]

    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="monitor") as ex:
        futures = {
            ex.submit(run_once, session, strat): strat
            for strat in strategies
        }
        for fut in as_completed(futures):
            strat = futures[fut]
            try:
                fut.result()
            except Exception as e:
                logger.error(f"[병렬실행] {strat} 오류: {e}")


# ──────────────────────────────────────────────────────────────
# 진입점
# ──────────────────────────────────────────────────────────────
def main() -> None:
    global _SNAPSHOT_ID
    once = "--once" in sys.argv

    logger.info("=" * 60)
    logger.info("Peak Monitor 시작 (즉시 알림 버전)")
    logger.info("  사이트 조회: 거래일 15:30·16:30·17:30부터 각 1회 (stockeasy_browser.SLOTS)")
    logger.info(f"  텔레그램: {'✅ 설정됨' if config.TELEGRAM_BOT_TOKEN else '❌ 미설정'}")
    logger.info("=" * 60)

    _load_sent_history()
    from notifier import _sent as _notifier_sent
    logger.info(f"[Init] 전송 이력: {len(_notifier_sent)}건 로드")

    session = StockeasySession()
    # 2026-10-26: 이메일 로그인 POST 제거 — 스탁이지는 소셜 로그인만 지원해 매 시작마다 실패 요청만 보냈다.
    # 데이터는 stockeasy_browser.py 로그인 세션(사용자 1회 로그인)으로 읽는다.

    if once:
        logger.info("[테스트] 1회 실행 모드")
        _SNAPSHOT_ID = refresh_snapshot()
        if _SNAPSHOT_ID is not None:
            run_all_strategies(session)
        return

    # 자정 이력 정리 스레드
    def _daily_cleanup():
        while True:
            now = datetime.now()
            nxt = (now + timedelta(days=1)).replace(hour=0, minute=1, second=0, microsecond=0)
            time.sleep(max(0, (nxt - datetime.now()).total_seconds()))
            _clear_old_sent_keys()

    threading.Thread(target=_daily_cleanup, daemon=True, name="SentKeyCleanup").start()

    # 메인 루프
    loop_count = 0
    processed_at = float("-inf")
    while True:
        interval = get_poll_interval()
        t_start  = time.monotonic()

        snapshot_id = refresh_snapshot()
        if snapshot_id is None or (snapshot_id == _SNAPSHOT_ID and t_start - processed_at < REPROCESS_SEC):
            time.sleep(interval)
            continue
        _SNAPSHOT_ID, processed_at = snapshot_id, t_start
        try:
            run_all_strategies(session)
        except Exception as e:
            logger.error(f"[루프] 오류: {e}")

        loop_count += 1
        elapsed  = time.monotonic() - t_start
        sleep_t  = max(0, interval - elapsed)

        now_str  = datetime.now().strftime("%H:%M:%S")
        next_str = (datetime.now() + timedelta(seconds=sleep_t)).strftime("%H:%M:%S")
        logger.info(
            f"[루프 #{loop_count}] 완료 ({elapsed:.1f}초) — "
            f"다음 실행: {next_str} (폴링:{interval//60}분{interval%60}초)"
        )
        time.sleep(sleep_t)


def _acquire_daemon_lock() -> None:
    """중복 실행 방지. 이미 실행 중이면 즉시 종료."""
    import atexit
    pid_path = "/Volumes/Realtek_NVME/stock_dashboard/runtime/logs/peak_monitor.pid"
    os.makedirs(os.path.dirname(pid_path), exist_ok=True)

    if os.path.exists(pid_path):
        try:
            existing = int(open(pid_path).read().strip())
            if existing == os.getpid():
                # serve_foreground.sh가 먼저 PID를 썼을 때 자기 자신을 중복으로 오인하는 방지
                pass
            else:
                os.kill(existing, 0)
                logger.warning(f"[중복 실행 방지] PID {existing}가 이미 실행 중입니다. 종료합니다.")
                raise SystemExit(0)
        except (ProcessLookupError, ValueError):
            pass

    with open(pid_path, "w") as _f:
        _f.write(str(os.getpid()))

    atexit.register(lambda: os.unlink(pid_path) if os.path.exists(pid_path) else None)
    logger.info(f"[시작] PID {os.getpid()} — {pid_path} 잠금 획득")


if __name__ == "__main__":
    _acquire_daemon_lock()
    main()

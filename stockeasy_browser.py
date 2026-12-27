"""stockeasy_browser.py — 로그인한 스탁이지 세션으로 전략 포트폴리오를 읽는 단일 경로 (2026-10-26)

[배경] 2026-10-22 16:13부터 스탁이지가 데이터 API를 로그인 필수로 바꿨다.
  - /stockdata/api/v1/portfolio/{id}/holdings: 비로그인 요청은 연결을 끊음(RemoteDisconnected)
  - /stockdata/api/v1/rs/dashboard-data: 401 "인증이 필요합니다"
  - 로그인은 소셜(OAuth: Google/네이버/카카오/Apple)만 지원 → 이메일·비밀번호 자동 로그인 불가
[방식] 사용자가 전용 Chrome 프로필에서 본인 계정으로 1회 로그인하고, 수집은 그 세션에서 사이트 화면과 같은
  방식(fetch, credentials: include)으로 읽는다. 프로필은 gemini_browser와 같은 LAUNCH_KW(진짜 Chrome·키체인)로
  열어 쿠키가 지워지지 않게 한다.

로그인(사용자 1회): cd /Volumes/Realtek_NVME/stock_dashboard/runtime && venv/bin/python3 stockeasy_browser.py login
상태 확인:         venv/bin/python3 stockeasy_browser.py check

[조회 일정] 사용자 지시(2026-12-26): 하루 3회 이하 — 거래일 SLOTS 시각부터 1시간 안에 각 1회, 그 밖에는 열지 않는다.
  5분 캐시로 하루 140~210회 열다가 24시간 단위로 연결이 거부되던 일의 재발 방지다. 실패해도 같은 시간대에 다시 열지 않는다.
  방문은 peak_monitor의 current_snapshot() 하나만 시작하고, 그 한 번에 보유종목·거래 원장·지표를 모두 받는다
  (stockeasy_visit_extras.py). 화면·분석·launchd 작업은 저장된 파일만 읽는다. 모든 경로가 _guard를 지난다.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import time
from contextlib import contextmanager, nullcontext
from datetime import datetime, time as dtime, timedelta
from pathlib import Path

from gemini_browser import LAUNCH_KW

ROOT = Path(__file__).resolve().parent
PROFILE = Path("/Volumes/Realtek_NVME/stock_dashboard/browser_profiles/stockeasy")
CACHE = ROOT / "data_cache" / "stockeasy_portfolios.json"
LOCK = ROOT / "run" / "stockeasy_profile.lock"
SITE = "https://stockeasy.intellio.kr/"
AUTH_PROBE = "/stockdata/api/v1/rs/dashboard-data"
PORTFOLIO_IDS = (1, 2, 3, 5)  # 1=구 모멘텀, 5=신 모멘텀. 서로 덮어쓰지 않는다.
STATE = ROOT / "data_cache" / "stockeasy_access_state.json"
SLOTS = (dtime(15, 30), dtime(16, 30), dtime(17, 30))
SLOT_WINDOW = timedelta(hours=1)
MAX_VISITS_PER_DAY = 3
_session = None  # 방문 중인 세션. 같은 방문 안의 _lock·_fetch는 새로 열지 않고 이 세션을 쓴다.


class NotLoggedIn(RuntimeError):
    pass


class SourceBackoff(RuntimeError):
    """사이트를 열지 않는다(조회 시각이 아님·이번 시간대 조회 끝·하루 상한)."""


def _now() -> float:
    return time.time()


def read_state() -> dict:
    try:
        state = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    return {"visits": [], "reason": None, "detail": "", "since": None, **state}


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _set_problem(reason: str | None, detail: str = "") -> None:
    state = read_state()
    since = state["since"] if reason and state["reason"] == reason else (_now() if reason else None)
    state.update(reason=reason, detail=detail[:300], since=since)
    _write_json(STATE, state)


def _trading_day(day) -> bool:
    from trading_calendar import is_kr_trading_day
    return is_kr_trading_day(day)


def due_slot(now: datetime) -> datetime | None:
    """지금 열어도 되는 조회 시간대의 시작 시각. 시간대가 아니면 None."""
    if _trading_day(now.date()):
        for slot in SLOTS:
            at = datetime.combine(now.date(), slot)
            if at <= now < at + SLOT_WINDOW:
                return at
    return None


def latest_update(now: datetime) -> datetime:
    """사이트의 가장 최근 하루치 자료가 나온 시각(직전 거래일의 첫 조회 시각). 이보다 오래된 캐시는 지난 자료다."""
    day = now.date()
    for _ in range(30):
        at = datetime.combine(day, SLOTS[0])
        if at <= now and _trading_day(day):
            return at
        day -= timedelta(days=1)
    raise RuntimeError("최근 30일에 거래일이 없음 — 거래일 달력 확인 필요")


def _guard() -> datetime:
    now, state = datetime.fromtimestamp(_now()), read_state()
    slot = due_slot(now)
    why = f" — 직전 문제: {state['reason']} {state['detail']}" if state["reason"] else ""
    if slot is None:
        raise SourceBackoff("스탁이지 조회 시각 아님(거래일 15:30·16:30·17:30)" + why)
    if any(v >= slot.timestamp() for v in state["visits"]):
        raise SourceBackoff(f"스탁이지 {slot:%H:%M} 조회는 이미 했음" + why)
    midnight = datetime.combine(now.date(), dtime()).timestamp()
    if sum(v >= midnight for v in state["visits"]) >= MAX_VISITS_PER_DAY:
        raise SourceBackoff(f"스탁이지 하루 {MAX_VISITS_PER_DAY}회 조회 끝" + why)
    return slot


def _record_visit() -> None:
    state = read_state()
    state["visits"] = [v for v in state["visits"] if v > _now() - 7 * 86400] + [_now()]
    _write_json(STATE, state)


def _lock(wait_sec: int, force: bool = False):
    if _session is not None:
        return nullcontext_file()
    if not force:
        _guard()
    LOCK.parent.mkdir(exist_ok=True)
    fh = open(LOCK, "w")
    deadline = time.time() + wait_sec
    while True:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fh
        except BlockingIOError:
            if time.time() > deadline:
                fh.close()
                raise TimeoutError("스탁이지 프로필을 다른 작업이 사용 중")
            time.sleep(2)


class nullcontext_file(nullcontext):
    """방문 중에 부르는 _lock의 결과 — 잠금은 이미 잡혀 있다."""

    def close(self) -> None:
        pass


class _Session:
    def __init__(self, page):
        self.page = page

    def fetch(self, paths: list[str]) -> dict:
        return self.page.evaluate(FETCH_JS, paths)

    def open(self, url: str, settle_ms: int = 8000) -> str:
        """같은 창에서 화면을 열고 보이는 글자를 돌려준다."""
        self.page.goto(url if url.startswith("http") else SITE.rstrip("/") + url, wait_until="domcontentloaded", timeout=90000)
        self.page.wait_for_timeout(settle_ms)
        return self.page.inner_text("body")


@contextmanager
def _open(headless: bool = True):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(str(PROFILE), headless=headless,
                                                   viewport={"width": 1280, "height": 900}, **LAUNCH_KW)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(SITE, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(2500)
            yield _Session(page)
        finally:
            ctx.close()


@contextmanager
def _visit():
    """사이트 방문 1회. 잠금을 잡은 쪽만 부른다. 여는 순간 횟수에 넣으므로 실패해도 같은 시간대에 다시 열지 않는다."""
    global _session
    _guard()
    _record_visit()
    try:
        with _open() as session:
            _session = session
            yield session
    except NotLoggedIn:
        raise
    except Exception as exc:
        refused = "ERR_CONNECTION_REFUSED" in str(exc)
        _set_problem("connection_refused" if refused else "visit_failed",
                     "ERR_CONNECTION_REFUSED" if refused else f"{type(exc).__name__}: {exc}")
        raise
    finally:
        _session = None


def _fetch(paths: list[str]) -> dict:
    if _session is not None:
        return _session.fetch(paths)
    with _visit() as session:
        return session.fetch(paths)


def _read_cache() -> dict | None:
    """가장 최근 거래일 자료면 돌려준다."""
    try:
        data = json.loads(CACHE.read_text(encoding="utf-8"))
        fresh = data["fetched_at"] >= latest_update(datetime.fromtimestamp(_now())).timestamp()
        return data if fresh and data["portfolios"] else None
    except (OSError, ValueError, KeyError):
        return None


def current_snapshot() -> dict:
    """{"fetched_at", "portfolios"}. 조회 시간대이고 아직 안 열었으면 한 번 열고, 아니면 저장된 값을 준다.

    최근 거래일 값이 없으면 예외를 낸다 — 지난 값을 오늘 값처럼 돌려주지 않는다.
    """
    try:
        fh = _lock(wait_sec=90)
    except SourceBackoff:
        cached = _read_cache()
        if cached:
            return cached
        raise
    try:
        slot = _guard()  # 잠금을 기다리는 동안 다른 프로세스가 열었을 수 있다
        with _visit() as session:
            data = _receive_portfolios(session)
            try:
                import stockeasy_visit_extras
                stockeasy_visit_extras.run(session, slot)
            except Exception as exc:
                import logging
                logging.getLogger(__name__).warning("[스탁이지] 부가 자료 저장 실패: %s", exc)
            return data
    except Exception:
        cached = _read_cache()  # 앞 시간대에 받은 오늘 값이 있으면 그것을 쓴다(문제는 STATE에 남는다)
        if cached:
            return cached
        raise
    finally:
        fh.close()


def _receive_portfolios(session) -> dict:
    paths = [f"/stockdata/api/v1/portfolio/{i}/holdings" for i in PORTFOLIO_IDS]
    res = session.fetch(paths)
    status = {p: (res.get(p) or {}).get("status") for p in paths}
    # 비로그인 요청은 401이거나 연결이 끊겨 0으로 온다. 첫 화면은 열렸으므로 둘 다 로그인 문제로 본다.
    if any(v == 401 for v in status.values()) or all(v == 0 for v in status.values()):
        _set_problem("login_required", "stockeasy_browser.py login 필요")
        raise NotLoggedIn("스탁이지 로그인 만료 — stockeasy_browser.py login 필요")
    got = {str(i): res[p]["body"] for i, p in zip(PORTFOLIO_IDS, paths)
           if status[p] == 200 and isinstance(res[p]["body"], dict)}
    if not got:
        raise RuntimeError("스탁이지 포트폴리오 응답 없음: " + json.dumps(status))
    if len(got) < len(PORTFOLIO_IDS):
        _set_problem("incomplete_response", json.dumps(status))
        got = {**(_read_cache() or {"portfolios": {}})["portfolios"], **got}
    else:
        _set_problem(None)
    data = {"fetched_at": _now(), "portfolios": got}
    _write_json(CACHE, data)
    return data


def fetch_portfolios() -> dict:
    """저장된 최근 거래일 값만 읽는다. 사이트를 열지 않는다."""
    cached = _read_cache()
    if cached:
        return cached["portfolios"]
    state = read_state()
    raise SourceBackoff(f"스탁이지 최근 거래일 값 없음({state['reason'] or '아직 조회 전'})")


def fetch_portfolio(portfolio_id: int) -> dict | None:
    return fetch_portfolios().get(str(portfolio_id))


def login(wait_min: int) -> bool:
    """창을 띄워 사용자가 소셜 로그인 → 인증 API가 200이 되면 저장하고 닫는다."""
    from playwright.sync_api import sync_playwright
    fh = _lock(wait_sec=120, force=True)
    _record_visit()
    try:
        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(str(PROFILE), headless=False,
                                                       viewport={"width": 1280, "height": 900}, **LAUNCH_KW)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(SITE, wait_until="domcontentloaded", timeout=60000)
            print(f"열린 Chrome 창에서 스탁이지에 본인 계정으로 로그인해 주세요. 확인되면 자동으로 닫힙니다(최대 {wait_min}분).")
            ok = False
            for _ in range(wait_min * 6):
                page.wait_for_timeout(10000)
                try:
                    probe = ctx.pages[-1].evaluate(FETCH_JS, [AUTH_PROBE])
                    if probe[AUTH_PROBE]["status"] == 200:
                        ok = True
                        break
                except Exception:
                    pass
            page.wait_for_timeout(2000)
            ctx.close()
    finally:
        fh.close()
    if ok:
        _set_problem(None)
    print("✅ 스탁이지 로그인 저장 완료" if ok else f"⚠️ {wait_min}분 안에 로그인이 확인되지 않았습니다.")
    return ok


def check() -> bool:
    """저장된 상태만 보여준다. 사이트를 열지 않는다(하루 3회 제한)."""
    state = read_state()
    show = lambda t: datetime.fromtimestamp(t).strftime("%m-%d %H:%M")
    cached = _read_cache()
    print("최근 접속:", ", ".join(show(v) for v in state["visits"][-6:]) or "기록 없음")
    print("최근 거래일 값:", show(cached["fetched_at"]) if cached else "없음")
    print("문제:", f"{state['reason']} {state['detail']}" if state["reason"] else "없음")
    return bool(cached) and not state["reason"]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["login", "check"])
    ap.add_argument("--wait-min", type=int, default=10)
    a = ap.parse_args()
    raise SystemExit(0 if (login(a.wait_min) if a.cmd == "login" else check()) else 1)

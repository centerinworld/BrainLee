"""gemini_browser.py — 구독형 Gemini 웹 자동화용 Chrome 실행의 단일 기준 (2026-10-17)

[근본 원인 — 로그인이 계속 풀리던 이유]
진짜 Chrome은 로그인 쿠키를 macOS 키체인의 "Chrome Safe Storage" 키로 암호화한다. Playwright는 기본적으로
`--use-mock-keychain`(가짜 키)으로 Chrome을 띄우는데, 그 상태로 같은 프로필을 열면 쿠키를 복호화하지 못하고
**복호화 실패 쿠키를 삭제**한다. 2026-09-12 17:01·17:03 두 계정 로그인 성공 → 같은 날 22:03 notebooklm_browser_robot.py가
기본 옵션으로 프로필을 열어 로그인 쿠키 소실(브라우저 기록·쿠키 생성일로 확인).

[규칙] browser_profiles/gemini_account_* 를 여는 코드는 반드시 이 모듈의 launch()만 쓴다.
  - channel="chrome"(설치된 진짜 Chrome), `--use-mock-keychain`·`--enable-automation` 제거.
  - 로그인도 이 모듈(login)로 같은 방식으로 띄운 창에서 한다 → 암호화 경로가 항상 같다.
  - 로그인 확인 후 Cookies 백업(backups/gemini_cookies/) — 다른 도구가 지워도 복원할 수 있다(같은 키체인 키라 유효).

사용(사용자 1회): cd /Volumes/Realtek_NVME/stock_dashboard/runtime && venv/bin/python3 gemini_browser.py login --account 1
상태 확인: venv/bin/python3 gemini_browser.py check   /  복원: venv/bin/python3 gemini_browser.py restore --account 1
"""
from __future__ import annotations

import argparse
import asyncio
import re
import shutil
import sqlite3
import tempfile
import os
import signal
from datetime import datetime
from pathlib import Path

PROFILES = {"1": Path("/Volumes/Realtek_NVME/stock_dashboard/browser_profiles/gemini_account_1"),
            "2": Path("/Volumes/Realtek_NVME/stock_dashboard/browser_profiles/gemini_account_2")}
BACKUP = Path(__file__).resolve().parent / "backups" / "gemini_cookies"
AUTH_COOKIES = ("SID", "__Secure-1PSID", "__Secure-3PSID")
LAUNCH_KW = dict(channel="chrome", ignore_default_args=["--use-mock-keychain", "--password-store=basic", "--enable-automation"],
                 args=["--no-first-run", "--no-default-browser-check", "--disable-blink-features=AutomationControlled"])


LOCK_DIR = Path(__file__).resolve().parent / "run"


class ProfileBusy(RuntimeError):
    pass


def _acquire(account: str, wait_sec: int):
    """같은 프로필을 두 작업(딥 리서치·Gems)이 동시에 열면 Chrome이 프로필 잠금으로 실패한다 → 계정별 파일 잠금."""
    import fcntl
    import time as _t
    LOCK_DIR.mkdir(exist_ok=True)
    fh = open(LOCK_DIR / f"gemini_profile_{account}.lock", "w")
    deadline = _t.time() + wait_sec
    while True:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fh
        except BlockingIOError:
            if _t.time() > deadline:
                fh.close()
                raise ProfileBusy(f"계정 {account} 프로필을 다른 작업이 사용 중")
            _t.sleep(15)


async def launch(p, account: str, headless: bool = True, wait_sec: int = 3600):
    """프로필을 여는 유일한 방법. 닫을 때 잠금도 풀린다(ctx.close)."""
    fh = await asyncio.to_thread(_acquire, account, wait_sec)
    tracked = _chrome_pids_for_profile(account)
    try:
        ctx = await p.chromium.launch_persistent_context(str(PROFILES[account]), headless=headless,
                                                         viewport={"width": 1400, "height": 1000}, **LAUNCH_KW)
    except Exception:
        fh.close()
        raise
    _orig_close = ctx.close

    async def _close(*a, **k):
        try:
            await _orig_close(*a, **k)
        finally:
            _cleanup_tracked_chrome(account, tracked | (_chrome_pids_for_profile(account) - tracked))
            fh.close()
    ctx.close = _close
    return ctx


def _chrome_pids_for_profile(account: str) -> set[int]:
    """Return only Chrome processes whose command line names this exact profile."""
    try:
        import psutil
        needle = str(PROFILES[account].resolve())
        out = set()
        for proc in psutil.process_iter(["pid", "cmdline"]):
            cmd = " ".join(proc.info.get("cmdline") or [])
            if needle in cmd and proc.info["pid"] != os.getpid():
                out.add(int(proc.info["pid"]))
        return out
    except Exception:
        return set()


def _cleanup_tracked_chrome(account: str, pids: set[int]) -> None:
    """Kill lingering children only after rechecking their exact profile identity."""
    try:
        import psutil
        needle = str(PROFILES[account].resolve())
        for pid in pids:
            try:
                proc = psutil.Process(pid)
                cmd = " ".join(proc.cmdline())
                if needle in cmd and proc.pid != os.getpid():
                    proc.terminate()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
    except Exception:
        pass


# ── 채팅 조작(구독형 Gemini 웹) — 화면 개편 대비 후보 선택자를 여러 개 둔다 ──
INPUT_SEL = 'rich-textarea [contenteditable="true"], div[contenteditable="true"][role="textbox"], div[contenteditable="true"]'


async def click_text(page, patterns, timeout=5000) -> bool:
    import re
    for pat in patterns:
        for role in ("button", "menuitem", "menuitemcheckbox", "option", "link"):
            loc = page.get_by_role(role, name=re.compile(pat, re.I))
            try:
                if await loc.count():
                    await loc.first.click(timeout=timeout)
                    return True
            except Exception:
                pass
    return False


async def new_chat(page):
    await page.goto("https://gemini.google.com/app", wait_until="domcontentloaded", timeout=90000)
    await page.wait_for_timeout(4000)
    # /app 재진입만으로는 현재 선택된 이전 대화가 유지될 수 있다.
    # 리포트마다 독립 대화에서 처리해 이전 문맥과 업로드 파일이 섞이지 않게 한다.
    await click_text(page, [r"^새 채팅$", r"^New chat$"], timeout=5000)
    await page.wait_for_timeout(1500)


async def attach_file(page, path: str) -> bool:
    """'+'/업로드 메뉴를 열고 숨은 file input에 파일을 넣는다."""
    try:
        async with page.expect_file_chooser(timeout=8000) as fc:
            if not await click_text(page, [r"파일 업로드", r"Upload file", r"업로드 및 도구", r"업로드 메뉴", r"Open upload file menu", r"^\+$", r"추가"]):
                raise RuntimeError("upload button")
            await page.wait_for_timeout(800)
            await click_text(page, [r"파일 업로드", r"Upload files?", r"^파일$"], timeout=3000)
        chooser = await fc.value
        await chooser.set_files(path)
    except Exception:
        inputs = page.locator('input[type="file"]')
        if not await inputs.count():
            return False
        await inputs.first.set_input_files(path)
    await page.wait_for_timeout(5000)
    return True


async def send_prompt(page, text: str):
    box = page.locator(INPUT_SEL).first
    await box.click()
    await page.keyboard.insert_text(text)
    await page.wait_for_timeout(600)
    if not await click_text(page, [r"^(메시지 )?보내기$", r"^Send( message)?$", r"프롬프트 보내기"], timeout=4000):
        await page.keyboard.press("Enter")


async def wait_answer(page, timeout_sec: int = 300) -> str:
    """'대답 중지/Stop' 버튼이 사라지고 마지막 응답 길이가 3번 연속 같으면 완료로 본다."""
    import time as _t
    import re as _re

    def is_progress_status(text: str) -> bool:
        """Return whether Gemini's live-region text is only transient progress UI.

        The redesigned UI can put strings such as ``Analyzing ...`` in the
        same aria-live region used for model output.  Those strings are stable
        for several polls while the answer is still being generated, so they
        must never be returned as the answer.
        """
        value = " ".join((text or "").split()).strip()
        if not value or "[요약]" in value:
            return False
        return bool(_re.match(
            r"^(?:Analyzing|Generating|Thinking|Searching|Reading|Reviewing|Processing|"
            r"분석 중|답변 생성 중|생각 중|검색 중|읽는 중|검토 중|처리 중)"
            r"(?:\b|\s|…|\.{3})",
            value,
            _re.I,
        ))

    async def response_text() -> str:
        # Gemini DOM은 model-response -> aria-live -> 일반 본문으로 바뀌어 왔다.
        for selector in ('model-response', 'message-content', '.model-response-text', '[aria-live="polite"]'):
            loc = page.locator(selector)
            if await loc.count():
                texts = [t.strip() for t in await loc.all_inner_texts() if t.strip()]
                for text in reversed(texts):
                    if not is_progress_status(text):
                        return text
        # 마지막 폴백: 프롬프트와 응답 모두 화면 본문에 있으므로 마지막 [요약]부터 읽는다.
        body = await page.locator('body').inner_text()
        idx = body.rfind('[요약]')
        if idx >= 0:
            text = body[idx:]
            text = _re.split(r'\n\s*(?:Gemini는 AI|새 창에서 열기)\s*', text, maxsplit=1)[0]
            return text.strip()
        return ''

    deadline = _t.time() + timeout_sec
    last, stable = "", 0
    await page.wait_for_timeout(5000)
    while _t.time() < deadline:
        txt = await response_text()
        busy = await page.get_by_role("button", name=_re.compile(r"(대답 생성 중지|응답 생성 중지|대답 중지|생성 중지|Stop (response|generating))", _re.I)).count()
        if txt and txt == last and not busy:
            stable += 1
            if stable >= 3:
                return txt
        else:
            stable = 0
        last = txt
        await page.wait_for_timeout(4000)
    return last


def auth_cookie_count(account: str) -> int:
    """쿠키 DB에 구글 로그인 쿠키(SID류)가 몇 개 있는지 — 브라우저를 띄우지 않고 확인(파일 복사본을 읽음)."""
    src = PROFILES[account] / "Default" / "Cookies"
    if not src.exists():
        return 0
    with tempfile.TemporaryDirectory() as td:
        dst = Path(td) / "c.db"
        shutil.copy2(src, dst)
        con = sqlite3.connect(dst)
        try:
            ph = ",".join("?" * len(AUTH_COOKIES))
            return con.execute(f"SELECT COUNT(*) FROM cookies WHERE host_key LIKE '%google.com' AND name IN ({ph})", AUTH_COOKIES).fetchone()[0]
        finally:
            con.close()


def backup(account: str) -> Path | None:
    if auth_cookie_count(account) == 0:
        return None
    BACKUP.mkdir(parents=True, exist_ok=True)
    dst = BACKUP / f"account{account}_Cookies_{datetime.now():%Y%m%d_%H%M%S}"
    shutil.copy2(PROFILES[account] / "Default" / "Cookies", dst)
    return dst


def restore(account: str) -> Path | None:
    files = sorted(BACKUP.glob(f"account{account}_Cookies_*"))
    if not files:
        return None
    shutil.copy2(files[-1], PROFILES[account] / "Default" / "Cookies")
    return files[-1]


async def is_logged_in(page) -> bool:
    import re
    await page.goto("https://gemini.google.com/app", wait_until="domcontentloaded", timeout=90000)
    await page.wait_for_timeout(5000)
    body = await page.inner_text("body")
    url = page.url.lower()
    account_link = await page.locator(ACCOUNT_LINK_SEL).count() > 0
    return login_state_from_page(url, body, account_link=account_link)


# 2026-10-26 화면 개편으로 '새 채팅'이 아이콘(aria-label)만 남고 본문 글자에서 사라졌다 → 본문 글자만 보던
# 판정이 정상 로그인을 '세션 만료'로 오판했다(10-23~26 deep research 3회 login_required). 로그인 상태에서만
# 보이는 계정 아바타 링크를 1순위 신호로 쓴다(로그아웃 Gemini도 입력창은 있으므로 입력창은 근거가 아니다).
ACCOUNT_LINK_SEL = 'a[aria-label^="Google 계정"], a[aria-label^="Google Account"]'


def login_state_from_page(url: str, body: str, account_link: bool = False) -> bool:
    """Classify a Gemini page without trusting cookie presence alone.

    Google can retain encrypted SID cookies after the server-side session has
    expired.  The page is therefore the source of truth for the preflight.
    """
    text = body or ""
    if "accounts.google.com" in (url or ""):
        return False
    if re.search(r"활동을 저장하려면\s*로그인|로그인하여 Gemini 사용|Sign in to save|Sign in to Gemini", text, re.I):
        return False
    if re.search(r"(^|\n)로그인(\n|$)|(^|\n)Sign in(\n|$)", text, re.I):
        return False
    if account_link:
        return True
    # A logged-in Gemini app exposes either the new-chat action or the prompt
    # editor.  Requiring one prevents a blank/error page being accepted.
    return bool(re.search(r"새 채팅|New chat|rich-textarea|무엇이든 물어보세요|Ask Gemini", text, re.I))


async def verify_account(account: str) -> tuple[bool, str]:
    """Open one persistent profile and verify the live Gemini session."""
    from playwright.async_api import async_playwright
    if auth_cookie_count(account) == 0:
        return False, "인증 쿠키 없음"
    try:
        async with async_playwright() as p:
            ctx = await launch(p, account, headless=True, wait_sec=60)
            try:
                page = ctx.pages[0] if ctx.pages else await ctx.new_page()
                ok = await is_logged_in(page)
                return (True, "확인됨") if ok else (False, "Gemini 페이지에서 로그인 만료 또는 로그아웃 상태")
            finally:
                await ctx.close()
    except Exception as exc:
        return False, f"브라우저 확인 실패: {type(exc).__name__}: {exc}"


async def login_confirmed(pages) -> bool:
    """로그인 대기 중 판정. 페이지를 이동시키지 않고, 계정 아바타 링크가 보일 때만 성공으로 본다.

    쿠키 개수 + 주소만 보던 이전 판정은 로그아웃 상태(만료 쿠키 3개)에서도 20초 만에 '성공'이라며
    창을 닫고 로그아웃 쿠키를 백업했다(2026-12-04 계정 2).
    """
    for page in pages:
        try:
            if not page.url.startswith("https://gemini.google.com"):
                continue
            body = await page.inner_text("body")
            account_link = await page.locator(ACCOUNT_LINK_SEL).count() > 0
        except Exception:
            continue
        if account_link and login_state_from_page(page.url, body, account_link=True):
            return True
    return False


async def login_persisted(ctx) -> bool:
    """새 탭에서 Gemini 를 다시 열어도 로그인 상태인지 확인(패스키 재확인 등 중간 단계를 성공으로 보지 않는다)."""
    probe = await ctx.new_page()
    try:
        return await is_logged_in(probe)
    except Exception:
        return False
    finally:
        await probe.close()


async def _login(account: str, wait_min: int):
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        ctx = await launch(p, account, headless=False)
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto("https://gemini.google.com/app")
        print(f"[계정 {account}] 열린 Chrome 창에서 구글 로그인(구독 계정)을 해 주세요. 로그인이 확인되면 자동으로 닫힙니다(최대 {wait_min}분).")
        ok = False
        for _ in range(wait_min * 6):
            await page.wait_for_timeout(10000)
            try:
                if auth_cookie_count(account) > 0 and await login_confirmed(ctx.pages):
                    await page.wait_for_timeout(15000)
                    if await login_persisted(ctx):
                        ok = True
                        break
                    await page.wait_for_timeout(45000)
            except Exception as exc:  # 쿠키 DB 잠금·탭 생성 실패는 일시적 — 다음 주기에 다시 본다
                print(f"[계정 {account}] 확인 일시 실패: {type(exc).__name__}")
        await page.wait_for_timeout(3000)
        await ctx.close()
    if ok:
        b = backup(account)
        print(f"✅ 계정 {account} 로그인 저장 완료. 쿠키 백업: {b}")
    else:
        print(f"⚠️ 계정 {account}: {wait_min}분 안에 로그인이 확인되지 않았습니다.")


async def _check():
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        for a in PROFILES:
            n = auth_cookie_count(a)
            ok = False
            if n:
                ctx = await launch(p, a, headless=True)
                page = ctx.pages[0] if ctx.pages else await ctx.new_page()
                ok = await is_logged_in(page)
                await ctx.close()
            print(f"계정 {a}: 로그인 쿠키 {n}개, Gemini 로그인 상태 {'✅' if ok else '❌'}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["login", "check", "restore"])
    ap.add_argument("--account", default="1", choices=["1", "2"])
    ap.add_argument("--wait-min", type=int, default=10)
    a = ap.parse_args()
    if a.cmd == "login":
        asyncio.run(_login(a.account, a.wait_min))
    elif a.cmd == "check":
        asyncio.run(_check())
    else:
        print(restore(a.account) or "백업 없음")

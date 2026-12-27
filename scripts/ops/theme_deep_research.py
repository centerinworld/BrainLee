"""
scripts/ops/theme_deep_research.py — 구독형 Gemini(웹) Deep Research로 테마 보고서를 보름마다 갱신 (2026-10-17)

사용자 결정: API가 아니라 사용자가 구독 중인 Gemini 웹(gemini.google.com)의 Deep Research를 쓴다.
로그인된 Chrome 프로필(browser_profiles/gemini_account_1·2)을 Playwright로 열어
  ① 새 채팅 → ② 도구에서 Deep Research 선택 → ③ 질문 입력(최근 15일 트릴리온 원문 + DB 숫자 + 직전 보고서)
  → ④ '연구 시작' → ⑤ 완료 대기(최대 75분) → ⑥ 보고서 본문·채팅 주소를 theme_research_reports에 저장.
보고서는 사용자 Gemini 기록에도 남는다(chat_url). 화면: Stock Lab › 테마 리서치 › 에너지 투자 가이드.

로그인 만료 시 status='login_required'로 기록하고 텔레그램 알림 — 사용자가 한 번 로그인하면 된다:
  cd /Volumes/Realtek_NVME/stock_dashboard/runtime && venv/bin/python3 gemini_browser.py login --account 1
실행:
  cd runtime && set -a; . ./.env; set +a; PYTHONPATH=runtime_pg_bootstrap:. venv/bin/python3 scripts/ops/theme_deep_research.py --theme energy
  --check-login : 로그인 여부만 확인 / --headed : 창을 띄워서 실행(디버그) / --dry-run : 질문만 만들어 출력
Gemini 화면 구조가 바뀌면 단계별 스크린샷(logs/deep_research/)으로 어디서 멈췄는지 확인한다.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from db_compat import connect_primary_db  # noqa: E402

SHOT_DIR = ROOT / "logs" / "deep_research"
LOCK = ROOT / "run" / "theme_deep_research.lock"


def ensure_table(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS theme_research_reports (
        id BIGSERIAL PRIMARY KEY, theme TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'running',
        account TEXT, engine TEXT DEFAULT 'gemini_web_deep_research', prompt TEXT, report_text TEXT,
        chat_url TEXT, error TEXT, source_posts INTEGER DEFAULT 0, window_from TEXT, window_to TEXT,
        started_at TEXT, finished_at TEXT)""")
    conn.commit()


# ── 질문 만들기 ─────────────────────────────────────────────────────────
def build_prompt(theme: str) -> tuple[str, int, str, str]:
    from energy_outlook import CHANNEL_ID, classify, TOPICS
    from routes.energy_outlook import _build_summary
    conn = connect_primary_db(timeout=30)
    try:
        ensure_table(conn)
        since = (datetime.now() - timedelta(days=15)).strftime("%Y-%m-%d")
        rows = conn.execute("SELECT message_id, msg_date, text, views FROM telegram_channel_posts WHERE channel_id=? AND msg_date>=? ORDER BY message_id",
                            (CHANNEL_ID, since)).fetchall()
        prev = conn.execute("SELECT finished_at, report_text FROM theme_research_reports WHERE theme=? AND status='done' ORDER BY id DESC LIMIT 1",
                            (theme,)).fetchone()
    finally:
        conn.close()
    posts = [(m, d, t, v or 0) for m, d, t, v in rows if classify(t)]
    top = sorted(posts, key=lambda x: -x[3])[:35]
    longest = sorted([p for p in posts if p not in top], key=lambda x: -len(x[2]))[:10]
    picked = sorted(top + longest, key=lambda x: x[0])
    lines = [f"- [{d[:10]} #{m}] " + re.sub(r"\s+", " ", t)[:320] for m, d, t, v in picked]

    s = _build_summary()
    def g(lst, key):
        x = next((y for y in lst if y["key"] == key), None)
        return f"{x['label']} 전쟁후 {x['avg_war']}%, 1개월 {x['avg_1m']}%" if x else ""
    nums = [f"{c['label']} {c['last']} (전쟁후 {c['war']}%, 1개월 {c['r1m']}%, {c['date']})" for c in s["commodities"] + s["benchmarks"]]
    nums += [("" if g(s["us"], k).startswith("미국") else "미국 ") + g(s["us"], k) for k in ("refining", "tanker", "drilling", "major", "gas", "coal", "nuclear", "power")]
    nums += ["국내 " + g(s["kr"], k) for k in ("refining", "gas", "ship", "pipe", "nuclear", "grid", "utility")]

    prev_txt = ""
    if prev and prev[1]:
        prev_txt = f"\n[직전 보고서({prev[0][:10]}) 요지 — 무엇이 바뀌었는지 비교할 것]\n" + re.sub(r"\s+", " ", prev[1])[:3500]

    prompt = f"""당신은 한국의 초보 개인투자자를 돕는 에너지 산업 리서치 애널리스트입니다. 아래 자료를 바탕으로 최신 뉴스·공식 통계를 직접 조사해 '에너지(원유·정유·경유/디젤·천연가스/LNG·석탄·원자력/우라늄·전력) 투자 보고서'를 한국어로 작성해 주세요. 오늘은 {datetime.now():%Y-%m-%d}입니다.

[자료 1] 텔레그램 '트릴리온'(@Trillion_labs) 채널 최근 15일 에너지 관련 글 {len(posts)}건 중 핵심 {len(picked)}건(날짜·글번호·발췌). 이 채널은 지정학·원자재·공급망을 깊게 보는 개인 투자자 채널이며 에너지 강세 시각이 강합니다.
{chr(10).join(lines)}

[자료 2] 우리 데이터베이스 기준 숫자(전쟁후 = 2026-02-27 이란 공습 직전 대비)
{chr(10).join('- ' + n for n in nums if n)}
{prev_txt}

[작성 요청]
1. 맨 앞에 '3줄 요약'과 '지난 보고서 이후 바뀐 점'.
2. 채널의 핵심 주장마다: (가) 무슨 말인지 초보자 말로 풀이 (나) 왜 그렇게 보는지(근거·의도) (다) 최신 뉴스·데이터로 검증 — 맞는 점/틀렸거나 과장된 점을 구분하고 출처 링크를 붙일 것.
3. 전문 용어(크랙 스프레드, 톤마일, VLCC, 데이티드 브렌트, SMP, FID, HALEU 등)는 처음 나올 때 한 문장으로 설명.
4. 세 가지 시나리오(전쟁 장기화 / 휴전·해협 정상화 / 수요 붕괴·침체)의 현재 확률 판단과 그 근거, 각 시나리오를 알려 줄 지표.
5. 업종별(미국 정유, 유조선, 해양시추, 석탄, 메이저, LNG·가스, 원자력·우라늄, 전력·가스발전, 국내 정유, 국내 가스·전력 공기업, 국내 조선·LNG선 기자재, 국내 원전·전력기기) 매력도와 대표 종목(국내는 종목명+6자리 코드, 미국은 티커), 각 종목을 '왜' 고르는지와 위험.
6. 앞으로 보름 동안 확인할 일정·지표 체크리스트.
7. 투자 권유가 아닌 교육·리서치 목적임을 명시. 확인되지 않은 내용은 '미확인'으로 표시.
"""
    return prompt, len(posts), since, datetime.now().strftime("%Y-%m-%d")


# ── Gemini 웹 자동화 ─────────────────────────────────────────────────────
async def _shot(page, name):
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        await page.screenshot(path=str(SHOT_DIR / f"{datetime.now():%Y%m%d_%H%M%S}_{name}.png"))
    except Exception:
        pass


async def _click_text(page, patterns, timeout=8000) -> bool:
    for pat in patterns:
        for role in ("button", "menuitem", "menuitemcheckbox", "option", "link"):
            loc = page.get_by_role(role, name=re.compile(pat, re.I))
            try:
                if await loc.count():
                    await loc.first.click(timeout=timeout)
                    return True
            except Exception:
                pass
        loc = page.get_by_text(re.compile(pat, re.I))
        try:
            if await loc.count():
                await loc.first.click(timeout=timeout)
                return True
        except Exception:
            pass
    return False


async def _logged_in(page) -> bool:
    body = await page.inner_text("body")
    if re.search(r"활동을 저장하려면 로그인|Sign in to save", body):
        return False
    return not await page.get_by_role("link", name=re.compile(r"^(로그인|Sign in)$")).count()


async def run_web(prompt: str, account: str, headed: bool, timeout_min: int, check_only: bool) -> dict:
    from playwright.async_api import async_playwright
    import gemini_browser as gb
    from gemini_deep_research_ui import capture_diagnostics, click_text, select_deep_research
    if gb.auth_cookie_count(account) == 0:      # 브라우저를 띄우기 전에 파일로 확인(로그인 없으면 열지 않음)
        return {"status": "login_required", "error": f"계정 {account}: 구글 로그인 쿠키 없음 — gemini_browser.py login --account {account}"}
    async with async_playwright() as p:
        ctx = await gb.launch(p, account, headless=not headed)   # 프로필은 반드시 gemini_browser.launch로만 연다(가짜 키체인 금지)
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        try:
            await page.goto("https://gemini.google.com/app", wait_until="domcontentloaded", timeout=90000)
            await page.wait_for_timeout(6000)
            await _shot(page, "01_open")
            if not await _logged_in(page):
                return {"status": "login_required", "error": f"계정 {account} 로그아웃 상태"}
            if check_only:
                return {"status": "logged_in"}

            # ② Gemini's current path is '업로드 및 도구' -> 'Deep Research'.
            ok = await select_deep_research(page)
            await page.wait_for_timeout(1500)
            await _shot(page, "02_tool")
            if not ok:
                await capture_diagnostics(page, "theme_tool_not_found")
                return {"status": "failed", "error": "Deep Research 도구 버튼을 찾지 못함(화면 구조 변경 가능) — logs/deep_research 스크린샷 확인"}

            # ③ 입력
            box = page.locator('rich-textarea [contenteditable="true"], div[contenteditable="true"][role="textbox"], div[contenteditable="true"]').first
            await box.click()
            await page.keyboard.insert_text(prompt)
            await page.wait_for_timeout(1000)
            sent = await _click_text(page, [r"^(메시지 )?보내기$", r"^Send( message)?$", r"프롬프트 보내기"], timeout=5000)
            if not sent:
                await page.keyboard.press("Enter")
            await _shot(page, "03_sent")

            # ④ 연구 계획 → '연구 시작'
            started = False
            for _ in range(60):                       # 최대 10분
                await page.wait_for_timeout(10000)
                if await _click_text(page, [r"연구 시작", r"리서치 시작", r"Start research"], timeout=3000):
                    started = True
                    break
            await _shot(page, "04_start")
            if not started:
                return {"status": "failed", "error": "'연구 시작' 버튼이 나타나지 않음", "chat_url": page.url}

            # ⑤ 완료 대기 — '내보내기/Export' 또는 '완료' 문구가 나타나고 진행 표시가 사라질 때
            deadline = time.time() + timeout_min * 60
            done = False
            while time.time() < deadline:
                await page.wait_for_timeout(30000)
                body = await page.inner_text("body")
                if re.search(r"(Docs로 내보내기|Export to Docs|공유 및 내보내기|Share & Export|조사를 완료|research is complete|완료했습니다)", body) \
                        and not re.search(r"(연구 중|리서치 중|Researching|웹사이트 검색 중)", body[-3000:]):
                    done = True
                    break
            await _shot(page, "05_done" if done else "05_timeout")
            if not done:
                return {"status": "failed", "error": f"{timeout_min}분 안에 완료되지 않음", "chat_url": page.url}

            # ⑥ 본문 추출: 보고서 패널(가장 긴 텍스트 블록)
            text = await page.evaluate("""() => {
                const cands = [...document.querySelectorAll('deep-research-immersive-panel, immersive-panel, [class*="immersive"], message-content, .markdown')];
                let best = '';
                for (const el of cands) { const t = el.innerText || ''; if (t.length > best.length) best = t; }
                return best;
            }""")
            if len(text or "") < 1500:
                return {"status": "failed", "error": f"보고서 본문 추출 실패(길이 {len(text or '')})", "chat_url": page.url}
            return {"status": "done", "report_text": text, "chat_url": page.url}
        except Exception as e:  # noqa: BLE001
            await _shot(page, "99_error")
            await capture_diagnostics(page, "theme_error")
            return {"status": "failed", "error": f"{type(e).__name__}: {e}"[:800], "chat_url": page.url}
        finally:
            await ctx.close()


def notify(msg: str):
    try:
        import notifier
        notifier.send(msg, key=f"deep_research:{datetime.now():%Y%m%d}:{msg[:20]}")
    except Exception:
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--theme", default="energy")
    ap.add_argument("--account", default="auto", choices=["auto", "1", "2"])
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--check-login", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--timeout-min", type=int, default=75)
    a = ap.parse_args()

    if a.check_login:
        for acct in ("1", "2"):
            print(acct, asyncio.run(run_web("", acct, a.headed, 1, True)))
        return
    prompt, n, wf, wt = build_prompt(a.theme)
    if a.dry_run:
        print(prompt)
        print(f"\n[질문 길이 {len(prompt)}자, 원문 {n}건]")
        return

    LOCK.parent.mkdir(exist_ok=True)
    if LOCK.exists() and time.time() - LOCK.stat().st_mtime < 3 * 3600:
        print("이미 실행 중"); return
    LOCK.write_text(str(datetime.now()))
    conn = connect_primary_db(timeout=30)
    try:
        ensure_table(conn)
        rid = conn.execute("""INSERT INTO theme_research_reports (theme, status, prompt, source_posts, window_from, window_to, started_at)
                              VALUES (?, 'running', ?, ?, ?, ?, ?) RETURNING id""",
                           (a.theme, prompt, n, wf, wt, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))).fetchone()[0]
        conn.commit()
        res, used = None, None
        for acct in (["1", "2"] if a.account == "auto" else [a.account]):
            used = acct
            res = asyncio.run(run_web(prompt, acct, a.headed, a.timeout_min, False))
            if res["status"] == "done":
                break
            print(f"계정 {acct}: {res}")
        conn.execute("""UPDATE theme_research_reports SET status=?, account=?, report_text=?, chat_url=?, error=?, finished_at=? WHERE id=?""",
                     (res["status"], used, res.get("report_text"), res.get("chat_url"), res.get("error"),
                      datetime.now().strftime("%Y-%m-%d %H:%M:%S"), rid))
        conn.commit()
        print(json.dumps({"id": rid, "status": res["status"], "error": res.get("error"), "chars": len(res.get("report_text") or "")}, ensure_ascii=False))
        if res["status"] == "login_required":
            notify("🔑 Gemini 딥 리서치: 구독 계정 로그인이 만료됐습니다. 이 PC 터미널에서 cd /Volumes/Realtek_NVME/stock_dashboard/runtime && venv/bin/python3 gemini_browser.py login --account 1")
        elif res["status"] != "done":
            notify(f"⚠️ Gemini 딥 리서치({a.theme}) 실패: {res.get('error')}")
        else:
            notify(f"✅ Gemini 딥 리서치({a.theme}) 보고서 갱신 — Stock Lab › 에너지 투자 가이드")
    finally:
        conn.close()
        LOCK.unlink(missing_ok=True)


if __name__ == "__main__":
    main()

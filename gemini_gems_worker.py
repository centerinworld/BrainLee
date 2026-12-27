"""
gemini_gems_worker.py — 증권사 리포트 PDF를 구독형 Gemini(웹)로 실제 분석 (v3, 2026-10-17 재작성)

[이전 v2의 문제] Gemini를 호출하지 않고 "분석 예약됨" 문구만 gems_daily_learned_logs에 넣으면서 로그에는
"✅ … → Gemini Advanced"라고 남겼다(2026-09-12 ~ 10-17 기록 960건이 그런 빈 기록 — status='placeholder'로 표시).
또 '오늘 처리한 파일'만 제외해 같은 파일을 매일 다시 넣었다.

[v3] 사용자 결정(2026-10-17): 구독형 Gemini 웹으로 실제 분석.
  - 프로필은 gemini_browser.launch로만 연다(가짜 키체인 금지 — 로그인 소실 원인, docs/OPEN_ITEMS.md C21).
  - 로그인 쿠키가 없으면 브라우저를 띄우지 않고 "분석 0건 — 로그인 필요"를 사실대로 기록·알림.
  - reports/ 의 최신 PDF 중 아직 analyzed가 아닌 것을 하루 GEMS_DAILY_MAX(기본 10)건까지 — 구독 사용량 보호.
  - 각 PDF: 새 채팅 → 파일 첨부 → 고정 질문 → 답변 대기 → [요약]/[성장 전망]/[강세]/[약세] 구간으로 나눠 저장.
  - 화면 구조가 바뀌어 실패하면 status='failed'와 이유를 남긴다(성공으로 기록하지 않는다).
실행: launchd com.stock-dashboard.cron.gemini_gems_worker (매일 06:00). 수동: venv/bin/python3 gemini_gems_worker.py [--max N] [--headed]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import re
from datetime import date, datetime
from pathlib import Path

from db_compat import connect_primary_db
import gemini_browser as gb

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("GeminiGemsWorker")

BASE_DIR = Path("/Volumes/Realtek_NVME/stock_dashboard")
REPORTS_DIR = BASE_DIR / "reports"
STATUS_LOG_PATH = BASE_DIR / "logs" / "gemini_gems_status.json"
DAILY_MAX = int(os.getenv("GEMS_DAILY_MAX", "10"))

PROMPT_VERSION = "gems_v4_evidence_20261022"
PROMPT = """이 작업은 첨부된 증권사 문서의 사실 요약·정보 추출입니다. 투자 권유나 개인 맞춤형 금융 조언을 하지 말고, 문서에 명시된 내용만 한국어로 정리해 주세요. 문서에 없는 내용은 추측하지 말고 '리포트에 없음'이라고 쓰세요. 실적(실제치)과 전망치(추정치)를 반드시 구분하고, 숫자에는 기간·단위를 붙이세요. 이전 리포트에서 흔히 쓰는 일반론을 반복하지 말고, 이 문서에서 새로 확인되는 숫자·가정·변경점을 우선하세요. 아래 네 구간 제목을 그대로 사용하세요.
[요약] 대상, 보고서 기준일, 핵심 주장 3줄. 문서의 결론과 근거를 분리하세요.
[성장 전망] 2026~2027년 매출·이익 전망, 전년 대비 변화율, 목표주가·투자의견, 그 전망을 만드는 가정과 근거 숫자. 실제치와 추정치를 표시하세요.
[강세 논리] 문서에 명시된 긍정 요인 3가지와 각각의 확인 시점 또는 근거 수치.
[약세 논리] 문서에 명시된 리스크·부정 요인 3가지와 반대 근거 또는 불확실성. 문서에 없으면 '리포트에 없음'이라고 쓰세요."""


def init_db():
    conn = connect_primary_db()
    conn.execute("""CREATE TABLE IF NOT EXISTS gems_daily_learned_logs (
        id BIGSERIAL PRIMARY KEY, learned_date TEXT, target_type TEXT, target_name TEXT, source_file_name TEXT,
        account_used TEXT, key_insights_summary TEXT, growth_2026_2027 TEXT, bull_vs_bear TEXT,
        tokens_context_size TEXT, token_quota_snapshot TEXT, learned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    cols = {r[0] for r in conn.execute("SELECT column_name FROM information_schema.columns WHERE table_name='gems_daily_learned_logs'").fetchall()}
    for col, ddl in (("status", "TEXT DEFAULT 'analyzed'"), ("raw_response", "TEXT"), ("source_file_path", "TEXT"), ("error", "TEXT"), ("prompt_version", "TEXT")):
        if col not in cols:
            conn.execute(f"ALTER TABLE gems_daily_learned_logs ADD COLUMN {col} {ddl}")
    # v2가 남긴 빈 기록 표시(1회성, 재실행 안전)
    conn.execute("""UPDATE gems_daily_learned_logs SET status='placeholder'
                    WHERE key_insights_summary LIKE '%분석 예약됨%' AND (status IS NULL OR status='analyzed')""")
    conn.commit()
    conn.close()


def pending_reports(limit: int) -> list[Path]:
    conn = connect_primary_db()
    try:
        # 같은 날 실패한 파일이 대기열 맨 앞을 독점하지 않게 한다.
        # 일시적 실패는 다음 실행일에 한 번 재시도하고, 영구 실패는 계속 제외한다.
        done = {r[0] for r in conn.execute(
            """SELECT source_file_name FROM gems_daily_learned_logs
               WHERE status IN ('analyzed','failed_permanent')
                  OR (status='failed' AND learned_date=?)""", (date.today().isoformat(),)).fetchall()}
    finally:
        conn.close()
    files = [p for p in REPORTS_DIR.rglob("*.pdf") if p.is_file()]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return [p for p in files if p.name not in done][:limit]


def target_of(path: Path) -> tuple[str, str]:
    conn = connect_primary_db()
    try:
        r = conn.execute("SELECT r.stock_code, r.sector, u.stock_name FROM report_files r LEFT JOIN stock_universe u ON u.stock_code=r.stock_code "
                         "WHERE r.file_path=? OR r.file_path LIKE ? LIMIT 1", (str(path), f"%{path.name}")).fetchone()
    except Exception:
        r = None
    finally:
        conn.close()
    if r and r[2]:
        return "STOCK", r[2]
    if r and r[1]:
        return "SECTOR", r[1]
    return "UNKNOWN", "미분류"


def split_sections(text: str) -> dict:
    out = {}
    for key in ("요약", "성장 전망", "강세 논리", "약세 논리"):
        m = re.search(rf"\[?{key}\]?\s*[:：]?\s*(.+?)(?=\n\s*\[?(요약|성장 전망|강세 논리|약세 논리)\]|\Z)", text, re.S)
        out[key] = m.group(1).strip() if m else ""
    return out


def record(path: Path, account: str | None, status: str, sections: dict | None = None, raw: str | None = None, error: str | None = None):
    ttype, tname = target_of(path)
    s = sections or {}
    conn = connect_primary_db()
    conn.execute("""INSERT INTO gems_daily_learned_logs (learned_date, target_type, target_name, source_file_name, source_file_path,
                    account_used, key_insights_summary, growth_2026_2027, bull_vs_bear, status, raw_response, error, prompt_version)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                 (date.today().isoformat(), ttype, tname, path.name, str(path), f"Gemini 구독 계정 {account}" if account else None,
                  s.get("요약"), s.get("성장 전망"),
                  (f"[강세] {s.get('강세 논리','')}\n[약세] {s.get('약세 논리','')}" if s else None), status, raw, error, PROMPT_VERSION))
    conn.commit()
    conn.close()


async def analyze(files: list[Path], account: str, headed: bool) -> tuple[int, int]:
    from playwright.async_api import async_playwright
    ok = fail = 0
    async with async_playwright() as p:
        ctx = await gb.launch(p, account, headless=not headed)
        try:
            page = ctx.pages[0] if ctx.pages else await ctx.new_page()
            await gb.new_chat(page)
            if not await gb.is_logged_in(page):
                logger.error("계정 %s: 브라우저에서 로그아웃 상태", account)
                return 0, 0
            for i, f in enumerate(files, 1):
                try:
                    if not await gb.is_logged_in(page):
                        raise RuntimeError("AUTH_EXPIRED: 분석 중 Gemini 로그인 세션이 만료됨")
                    await gb.new_chat(page)
                    if not await gb.attach_file(page, str(f)):
                        raise RuntimeError("파일 첨부 버튼을 찾지 못함")
                    await gb.send_prompt(page, PROMPT)
                    ans = await gb.wait_answer(page, timeout_sec=300)
                    sec = split_sections(ans)
                    if len(ans) < 200 or not sec["요약"]:
                        raise RuntimeError(f"답변이 비었거나 형식 불일치(길이 {len(ans)})")
                    record(f, account, "analyzed", sec, ans)
                    ok += 1
                    logger.info("[%d/%d] ✅ 분석 완료 %s", i, len(files), f.name[:60])
                except Exception as e:  # noqa: BLE001
                    fail += 1
                    record(f, account, "failed", error=f"{type(e).__name__}: {e}"[:500])
                    logger.warning("[%d/%d] ❌ 실패 %s — %s", i, len(files), f.name[:60], e)
                    try:
                        gb.SHOT = Path(__file__).resolve().parent / "logs" / "gems_fail.png"
                        await page.screenshot(path=str(gb.SHOT))
                    except Exception:
                        pass
                    if fail >= 3 and ok == 0:
                        logger.error("연속 실패 3건 — 화면 구조 변경 가능성, 오늘 중단")
                        break
        finally:
            await ctx.close()
    return ok, fail


def verify_accounts(accounts: list[str]) -> tuple[list[str], list[str]]:
    """Return live-verified accounts and human-readable auth failures."""
    async def _run():
        valid, problems = [], []
        for account in accounts:
            ok, reason = await gb.verify_account(account)
            if ok:
                valid.append(account)
            else:
                problems.append(f"계정 {account}: {reason}")
        return valid, problems
    return asyncio.run(_run())


def save_status(**kw):
    STATUS_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATUS_LOG_PATH.write_text(json.dumps({"last_run": datetime.now().isoformat(), **kw}, ensure_ascii=False, indent=2), encoding="utf-8")


def daily_counts() -> tuple[int, int]:
    conn = connect_primary_db()
    try:
        row = conn.execute(
            """SELECT
                 SUM(CASE WHEN status='analyzed' THEN 1 ELSE 0 END),
                 SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END)
               FROM gems_daily_learned_logs WHERE learned_date=?""",
            (date.today().isoformat(),),
        ).fetchone()
        return int(row[0] or 0), int(row[1] or 0)
    finally:
        conn.close()


def notify(msg: str):
    try:
        import notifier
        notifier.send(msg, key=f"gems:{date.today()}:{msg[:15]}")
    except Exception:
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=DAILY_MAX)
    ap.add_argument("--headed", action="store_true")
    a = ap.parse_args()
    init_db()
    cookie_accounts = [k for k in gb.PROFILES if gb.auth_cookie_count(k) > 0]
    accounts, auth_problems = verify_accounts(cookie_accounts) if cookie_accounts else ([], ["로그인 쿠키가 있는 계정 없음"])
    if auth_problems:
        logger.error("Gemini 인증 사전 점검 실패: %s", " / ".join(auth_problems))
        notify("🔑 Gems Gemini 로그인 점검 실패: " + " / ".join(auth_problems) + " — gemini_browser.py login --account 1 또는 --account 2 필요")
    files = pending_reports(a.max)
    logger.info("미분석 PDF 대기 %d건(오늘 상한 %d), 로그인된 계정 %s", len(files), a.max, accounts or "없음")
    if not accounts:
        logger.error("❌ 분석 0건 — Gemini 구독 계정 로그인 필요")
        save_status(analyzed=0, failed=0, reason="login_required_or_expired", auth_problems=auth_problems)
        return
    if not files:
        save_status(analyzed=0, failed=0, reason="no_pending")
        return
    # 로그인된 계정이 여러 개면 동일 파일을 재시도하지 않고 작업을 분할한다.
    ok = fail = 0
    for idx, account in enumerate(accounts):
        batch = files[idx::len(accounts)]
        if not batch:
            continue
        batch_ok, batch_fail = asyncio.run(analyze(batch, account, a.headed))
        ok += batch_ok
        fail += batch_fail
    logger.info("🎉 실제 분석 %d건 · 실패 %d건 (계정 %s)", ok, fail, accounts)
    daily_ok, daily_fail = daily_counts()
    save_status(analyzed=ok, failed=fail, daily_analyzed=daily_ok, daily_failed=daily_fail,
                accounts=accounts, auth_problems=auth_problems)
    # 정상 완료는 조용히 끝내고, 실패가 있을 때만 점검 알림을 보낸다.
    if fail:
        notify(f"⚠️ Gems 리포트 분석 실패: 이번 실행 성공 {ok}건·실패 {fail}건, 오늘 누적 성공 {daily_ok}건·실패 {daily_fail}건 — logs/gems_fail.png 확인")


if __name__ == "__main__":
    main()

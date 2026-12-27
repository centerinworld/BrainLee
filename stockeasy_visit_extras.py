"""스탁이지를 연 김에 함께 받는 자료 (2026-12-26). stockeasy_browser.current_snapshot()이 방문 중에만 부른다.

16:30: 거래 원장(5·2번) + RS·신고가·시장신호·테마 + 돌파워치·ETF 업종 화면. 17:30: 빠진 것 재시도 + 종목 리서치 대화 본문.
사이트를 따로 열지 않는다 — 기존 수집기의 _lock/_fetch는 방문 중 세션을 그대로 쓴다.
"""
from __future__ import annotations

import importlib.util
import json
import logging
import re
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RESEARCH = ROOT / "research_outputs" / "stockeasy_research_chats"
CHATS_PER_VISIT = 5
logger = logging.getLogger(__name__)


def _script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "research" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def save_ledgers(session) -> str:
    return _script("stockeasy_capture_transactions").collect(ROOT / "research_outputs" / "stockeasy_reconciliation")["status"]


def save_site_metrics(session) -> str:
    daily = _script("stockeasy_site_daily")
    day_dir = daily.OUT / datetime.now().date().isoformat()
    day_dir.mkdir(parents=True, exist_ok=True)
    for name, path in daily.PAGES.items():
        target = day_dir / f"{name}_text.txt"
        if not target.exists():
            try:
                target.write_text(session.open(path), encoding="utf-8")
            except Exception as exc:
                logger.warning("[스탁이지] %s 화면 저장 실패: %s", name, exc)
    daily.PAGES = {}  # 화면은 위에서 받았다. main()이 브라우저를 또 열지 않게 한다.
    return daily.main()["status"]


def research_links(portfolios: dict) -> dict[str, dict]:
    """{대화 ID: 종목 정보} — 보유종목에 붙은 공개 리서치 대화 링크."""
    out = {}
    for pid, body in portfolios.items():
        for rows in (body.get("holdings") or {}).values():
            for h in rows:
                m = re.search(r"/share_chat/([0-9a-f-]{36})$", (h.get("research") or {}).get("share_url") or "")
                if m:
                    item = out.setdefault(m.group(1), {"stock_code": h["stock_code"], "stock_name": h["stock_name"], "held_by": []})
                    item["held_by"].append({"portfolio_id": pid, "buy_date": h.get("buy_date")})
    return out


def save_research_chats(session) -> str:
    import stockeasy_browser as sb
    links = research_links(sb.fetch_portfolios())
    todo = [(k, v) for k, v in links.items() if not (RESEARCH / f"{k}.json").exists()][:CHATS_PER_VISIT]
    RESEARCH.mkdir(parents=True, exist_ok=True)
    for chat_id, info in todo:
        text = session.open(f"/share_chat/{chat_id}")
        # 질문 입력란이 어떻게 생겼는지도 남긴다(질문 기능 연결용). 입력·전송은 하지 않는다.
        inputs = session.page.eval_on_selector_all(
            "textarea,input,[contenteditable=true],button,a[href*=chat]",
            "els => els.slice(0,80).map(e => ({tag:e.tagName, text:(e.innerText||'').slice(0,60), hint:e.placeholder||e.ariaLabel||'', href:e.getAttribute('href')||''}))")
        sb._write_json(RESEARCH / f"{chat_id}.json", {**info, "fetched_at": time.time(), "text": text, "inputs": inputs})
    return f"{len(todo)}건 저장, {len(links) - len(todo)}건 이미 있음·대기"


def run(session, slot: datetime) -> dict:
    if slot.hour < 16:  # RS·원장 확정(15:49 무렵) 전
        return {}
    jobs = [save_ledgers, save_site_metrics] + ([save_research_chats] if slot.hour >= 17 else [])
    result = {}
    for job in jobs:  # 하나가 실패해도 나머지는 받는다
        try:
            result[job.__name__] = job(session)
        except Exception as exc:
            result[job.__name__] = f"실패: {type(exc).__name__}: {exc}"[:200]
    logger.info("[스탁이지] %s 부가 자료 %s", slot.strftime("%H:%M"), json.dumps(result, ensure_ascii=False))
    return result

"""Shared, diagnosable Gemini Deep Research UI helpers."""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DIAGNOSTIC_DIR = ROOT / "research_outputs" / "gems_diag"


async def capture_diagnostics(page, name: str) -> None:
    """Persist a screenshot and a redacted tools-menu DOM snapshot on UI failures."""
    DIAGNOSTIC_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    try:
        await page.screenshot(path=str(DIAGNOSTIC_DIR / f"{stamp}_{name}.png"), full_page=True)
    except Exception:
        pass
    try:
        buttons = await page.locator("button, [role='menuitem'], [role='menuitemcheckbox'], [role='option']").evaluate_all(
            """els => els.map((e, i) => ({
                index: i,
                tag: e.tagName,
                text: (e.innerText || '').trim(),
                aria: e.getAttribute('aria-label'),
                title: e.getAttribute('title'),
                visible: !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length)
            }))"""
        )
        (DIAGNOSTIC_DIR / f"{stamp}_{name}_tools.json").write_text(
            json.dumps(buttons, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        # Keep diagnostics scoped to controls; page-wide text can contain prompts,
        # report contents, account identifiers, or other secrets.
        snippet = await page.locator(
            "[role='menu'], [role='listbox'], [role='menuitem'], [role='menuitemcheckbox'], [role='option']"
        ).evaluate_all("els => els.map(e => e.outerHTML.slice(0, 1200)).join('\\n')")
        (DIAGNOSTIC_DIR / f"{stamp}_{name}_menu.html").write_text(snippet[:20000], encoding="utf-8")
    except Exception:
        pass


async def click_text(page, patterns, timeout=5000) -> bool:
    for pat in patterns:
        rx = re.compile(pat, re.I)
        for role in ("button", "menuitem", "menuitemcheckbox", "option", "link"):
            loc = page.get_by_role(role, name=rx)
            try:
                if await loc.count():
                    await loc.first.click(timeout=timeout)
                    return True
            except Exception:
                pass
        loc = page.get_by_text(rx)
        try:
            if await loc.count():
                await loc.first.click(timeout=timeout)
                return True
        except Exception:
            pass
    return False


async def open_more_tools(page) -> bool:
    """Open the tools menu's 'More tools' sub-menu (hover + ArrowRight). True if the row was found."""
    for name in (re.compile(r"^도구\s*더보기$"), re.compile(r"^More\s+tools$", re.I)):
        loc = page.get_by_role("menuitem", name=name)
        try:
            if await loc.count():
                await loc.first.hover(timeout=2500)
                await loc.first.press("ArrowRight")
                await page.wait_for_timeout(900)
                return True
        except Exception:
            pass
    return False


async def select_deep_research(page) -> bool:
    """Select Deep Research across Gemini menu/locale/UI variants.

    Each bounded attempt starts from a settled page and uses a different path:
    role/name selectors, aria/title selectors, then keyboard navigation. A miss
    is diagnosed before the next attempt; no caller can turn this into a loop.
    """
    tool_patterns = [r"^Deep Research$", r"딥\s*리서치", r"심층\s*리서치", r"Deep\s*research"]
    opener_patterns = [
        r"^업로드\s*및\s*도구(?:\s*메뉴)?$", r"^업로드\s*메뉴$", r"^도구(?:\s*메뉴)?$",
        r"^Upload(?:\s+and)?\s+tools?(?:\s+menu)?$", r"^Tools?(?:\s+and\s+files)?$",
        r"^More$", r"^추가$", r"^\+$",
    ]
    for attempt in range(1, 4):
        await page.wait_for_timeout(700 + attempt * 300)
        if await click_text(page, tool_patterns, timeout=1800):
            return True
        opened = await click_text(page, opener_patterns, timeout=2500)
        if not opened:
            # aria-label/title often survives a visual-label rewrite.
            for selector in (
                '[aria-label*="도구" i], [aria-label*="tools" i], [aria-label*="upload" i], '
                '[title*="도구" i], [title*="tools" i], [data-tooltip*="tools" i]'
            ):
                loc = page.locator(selector)
                try:
                    if await loc.count():
                        await loc.first.click(timeout=1800)
                        opened = True
                        break
                except Exception:
                    pass
        if opened:
            await page.wait_for_timeout(500 + attempt * 250)
            if await click_text(page, tool_patterns, timeout=2500):
                return True
            # 2026-11-25 (live-verified): Deep Research lives in the "도구 더보기" (More tools) sub-menu,
            # which opens on hover / ArrowRight (a plain click only highlights the row).
            if await open_more_tools(page):
                if await click_text(page, tool_patterns, timeout=2500):
                    return True
        if attempt == 3:
            break
        # Last-resort keyboard path: escape stale overlays, focus the composer
        # controls, open the menu, and activate the matching menu item.
        try:
            await page.keyboard.press("Escape")
            await page.keyboard.press("Shift+Tab")
            await page.keyboard.press("Enter")
            await page.wait_for_timeout(600)
            if await click_text(page, tool_patterns, timeout=2200):
                return True
        except Exception:
            pass
        await capture_diagnostics(page, f"tools_miss_{attempt}")
    return False

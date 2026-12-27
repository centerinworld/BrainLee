import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "ops"))
import gemini_deep_research_ui as ui  # noqa: E402


class _Page:
    async def wait_for_timeout(self, ms):
        pass


def test_select_deep_research_opens_more_tools_submenu(monkeypatch):
    state = {"menu": False, "more": False}
    seen = []

    async def fake_more(page):
        if state["menu"]:
            state["more"] = True
            return True
        return False

    async def fake_click(page, patterns, timeout=0):
        seen.append(patterns[0])
        joined = " ".join(patterns)
        if "업로드" in joined:           # opener: tools menu opens
            state["menu"] = True
            return True
        if "Deep" in joined or "딥" in joined:   # only visible after the sub-menu is open
            return state["more"]
        return False

    monkeypatch.setattr(ui, "click_text", fake_click)
    monkeypatch.setattr(ui, "open_more_tools", fake_more)
    assert asyncio.run(ui.select_deep_research(_Page())) is True
    assert state["more"]

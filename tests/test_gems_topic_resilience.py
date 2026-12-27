import asyncio
from datetime import date

import scripts.ops.gems_topic_deep_research as worker
import scripts.ops.gemini_deep_research_ui as ui


class _Keyboard:
    def __init__(self):
        self.presses = []

    async def press(self, key):
        self.presses.append(key)


class _Locator:
    async def count(self):
        return 0


class _Page:
    def __init__(self):
        self.keyboard = _Keyboard()

    async def wait_for_timeout(self, _ms):
        pass

    def locator(self, _selector):
        return _Locator()


def test_tools_selector_role_strategy(monkeypatch):
    calls = []

    async def fake_click(_page, patterns, timeout=0):
        calls.append((patterns, timeout))
        return len(calls) == 1

    monkeypatch.setattr(ui, "click_text", fake_click)
    assert asyncio.run(ui.select_deep_research(_Page())) is True
    assert len(calls) == 1


def test_tools_selector_keyboard_fallback_is_bounded(monkeypatch):
    page = _Page()
    calls = []

    async def fake_click(_page, patterns, timeout=0):
        calls.append(patterns)
        # Direct/menu attempts fail; the first keyboard retry succeeds.
        return len(calls) == 4

    async def no_diag(*_args, **_kwargs):
        pass

    monkeypatch.setattr(ui, "click_text", fake_click)
    monkeypatch.setattr(ui, "capture_diagnostics", no_diag)
    assert asyncio.run(ui.select_deep_research(page)) is True
    assert page.keyboard.presses == ["Escape", "Shift+Tab", "Enter"]
    assert len(calls) == 4


def test_account_order_alternates_by_day():
    assert worker.account_order(["1", "2"], date(2026, 11, 24)) == ["1", "2"]
    assert worker.account_order(["1", "2"], date(2026, 11, 25)) == ["2", "1"]


def test_memory_guard_fails_closed_on_missing_metrics():
    def missing(*_args, **_kwargs):
        return type("R", (), {"stdout": ""})()

    ok, detail = worker.memory_guard(missing)
    assert ok is False
    assert detail["reason"] == "resource_parse_failed"


def test_memory_guard_accepts_safe_fake_macos_metrics():
    def safe(args, **_kwargs):
        if args[0] == "sysctl":
            return type("R", (), {"stdout": "vm.swapusage: used = 512.00M"})()
        return type("R", (), {"stdout": "Mach Virtual Memory Statistics: (page size of 4096 bytes)\nPages free: 500000.\nPages inactive: 500000."})()

    ok, detail = worker.memory_guard(safe)
    assert ok is True
    assert detail["swap_used_mb"] == 512.0


def test_schedule_window_is_exactly_08(monkeypatch):
    from datetime import datetime
    assert worker.in_schedule_window(datetime(2026, 11, 24, 8, 59))
    assert not worker.in_schedule_window(datetime(2026, 11, 24, 9, 0))


def _fake_macos(swap_used, swap_total, free_pages, inactive_pages, free_pct):
    def run(args, **_kwargs):
        if args[0] == "sysctl":
            return type("R", (), {"stdout": f"vm.swapusage: total = {swap_total}M  used = {swap_used}M  free = 1.00M"})()
        if args[0] == "memory_pressure":
            return type("R", (), {"stdout": f"System-wide memory free percentage: {free_pct}%"})()
        return type("R", (), {"stdout": f"Mach Virtual Memory Statistics: (page size of 4096 bytes)\nPages free: {free_pages}.\nPages inactive: {inactive_pages}."})()
    return run


def test_memory_guard_ignores_stale_swap_when_pressure_is_low():
    # 12-01..03 situation: 3.6 GB swap left over, but 85% free and plenty reclaimable.
    ok, detail = worker.memory_guard(_fake_macos(3600, 5120, 500000, 500000, 85))
    assert ok is True
    assert detail["free_pct"] == 85


def test_memory_guard_blocks_when_free_percentage_is_low():
    ok, _ = worker.memory_guard(_fake_macos(512, 5120, 500000, 500000, 20))
    assert ok is False


def test_memory_guard_blocks_when_swap_nearly_exhausted():
    ok, _ = worker.memory_guard(_fake_macos(4800, 5120, 500000, 500000, 85))
    assert ok is False


def test_memory_guard_blocks_when_reclaimable_is_small():
    ok, _ = worker.memory_guard(_fake_macos(512, 5120, 1000, 1000, 85))
    assert ok is False

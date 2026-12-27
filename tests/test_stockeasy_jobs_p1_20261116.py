import importlib.util
import json
import sys
import types
from datetime import datetime
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


def load_site():
    path = ROOT / "scripts/research/stockeasy_site_daily.py"
    spec = importlib.util.spec_from_file_location("stockeasy_site_daily_p1", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FixedDateTime(datetime):
    @classmethod
    def now(cls):
        return cls(2026, 11, 16, 16, 30, 0)


class Lock:
    def close(self):
        return None


def install_fake_playwright(monkeypatch, failing_paths=(), page_error="Page.goto: net::ERR_CONNECTION_REFUSED"):
    failing = set(failing_paths)
    state = {"calls": [], "waits": [], "closed": False}

    class FakePage:
        def goto(self, url, **kwargs):
            state["calls"].append(url)
            if any(url.endswith(path) for path in failing):
                raise RuntimeError(page_error)

        def wait_for_timeout(self, ms):
            state["waits"].append(ms)

        def inner_text(self, selector):
            assert selector == "body"
            return f"text:{state['calls'][-1]}"

    class FakeContext:
        pages = []

        def __init__(self):
            self.page = FakePage()

        def new_page(self):
            return self.page

        def close(self):
            state["closed"] = True

    class FakeChromium:
        @staticmethod
        def launch_persistent_context(profile, **kwargs):
            assert profile.endswith("profile")
            assert kwargs["headless"] is True
            return FakeContext()

    class FakePlaywright:
        chromium = FakeChromium()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    sync_api = types.ModuleType("playwright.sync_api")
    sync_api.sync_playwright = lambda: FakePlaywright()
    package = types.ModuleType("playwright")
    package.sync_api = sync_api
    monkeypatch.setitem(sys.modules, "playwright", package)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", sync_api)
    return state


def prepare_main(monkeypatch, tmp_path, fetch):
    site = load_site()
    fake_calendar = types.SimpleNamespace(is_kr_trading_day=lambda: True)
    fake_browser = types.ModuleType("stockeasy_browser")
    fake_browser._lock = lambda wait_sec: Lock()
    fake_browser._fetch = fetch
    fake_browser.PROFILE = tmp_path / "profile"
    fake_browser.LAUNCH_KW = {}
    fake_browser.SITE = "https://stockeasy.invalid/"
    monkeypatch.setitem(sys.modules, "trading_calendar", fake_calendar)
    monkeypatch.setitem(sys.modules, "stockeasy_browser", fake_browser)
    monkeypatch.setattr(site, "datetime", FixedDateTime)
    monkeypatch.setattr(site, "OUT", tmp_path)
    return site


def test_failure_reason_recognises_connection_refused_and_missing_etf_code():
    site = load_site()
    assert site.failure_reason("Page.goto: net::ERR_CONNECTION_REFUSED") == "connection_refused"
    assert site.failure_reason("Connection refused by remote host") == "connection_refused"
    assert site.failure_reason("missing etf_code for momentum holding") == "missing_etf_code"
    assert site.failure_reason("etf_code is required") == "missing_etf_code"
    assert site.run_status({}, {"new_high_candidates": {"reason": "connection_refused"}}) == "failed"


def test_connection_refused_is_recorded_failure_not_saved(tmp_path, monkeypatch):
    site = prepare_main(
        monkeypatch,
        tmp_path,
        lambda paths: {
            path: {"status": 0, "error": "net::ERR_CONNECTION_REFUSED"}
            for path in paths
        },
    )
    install_fake_playwright(monkeypatch, failing_paths=set(site.PAGES.values()))

    result = site.main()

    assert result["status"] == "failed"
    assert result["reason"] == "connection_refused"
    receipt = json.loads((tmp_path / "2026-11-16" / "run_status.json").read_text())
    assert receipt["status"] == "failed"
    assert receipt["artifact_status"] == "failed"
    assert receipt["reason"] == "connection_refused"
    assert sorted(path.name for path in (tmp_path / "2026-11-16").glob("*.json")) == ["run_status.json"]


def test_http_api_failure_keeps_wt_marker_but_receipt_is_not_success(tmp_path, monkeypatch):
    site = prepare_main(
        monkeypatch,
        tmp_path,
        lambda paths: {path: {"status": 503, "error": "upstream unavailable"} for path in paths},
    )
    install_fake_playwright(monkeypatch)

    result = site.main()

    day_dir = tmp_path / "2026-11-16"
    assert result["status"] == "partial"
    assert {name: result["saved"][name] for name in site.PATHS} == {
        name: "failed:503" for name in site.PATHS
    }
    assert {name: result["saved"][name] for name in site.PAGES} == {
        name: "text" for name in site.PAGES
    }
    assert all(result["failures"][name]["reason"] == "site_request_failed" for name in site.PATHS)
    assert sorted(path.name for path in day_dir.glob("*.json")) == ["run_status.json"]
    assert all((day_dir / f"{name}_text.txt").exists() for name in site.PAGES)


def test_missing_etf_code_is_recorded_failure(tmp_path, monkeypatch):
    def fail_fetch(paths):
        return {
            path: {
                "status": 200,
                "body": {"path": path},
                "reason": "missing_etf_code",
            }
            for path in paths
        }

    site = prepare_main(monkeypatch, tmp_path, fail_fetch)
    install_fake_playwright(
        monkeypatch,
        failing_paths=set(site.PAGES.values()),
        page_error="site unavailable",
    )

    result = site.main()

    assert result["status"] == "failed"
    assert result["reason"] == "missing_etf_code", result
    assert result["saved"] == {name: "failed:200" for name in site.PATHS}
    assert all(result["failures"][name]["reason"] == "missing_etf_code" for name in site.PATHS)
    assert all(result["failures"][name]["reason"] == "site_request_failed" for name in site.PAGES)
    receipt = json.loads((tmp_path / "2026-11-16" / "run_status.json").read_text())
    assert receipt["status"] == "failed"
    assert receipt["reason"] == "missing_etf_code"
    assert sorted(path.name for path in (tmp_path / "2026-11-16").glob("*.json")) == ["run_status.json"]


def test_page_failure_does_not_discard_other_page_or_api_outputs(tmp_path, monkeypatch):
    site = prepare_main(
        monkeypatch,
        tmp_path,
        lambda paths: {path: {"status": 200, "body": {"path": path}} for path in paths},
    )
    page_state = install_fake_playwright(
        monkeypatch,
        failing_paths={site.PAGES["new_high_candidates"]},
    )

    result = site.main()

    day_dir = tmp_path / "2026-11-16"
    assert result["status"] == "partial"
    assert result["failures"]["new_high_candidates"]["reason"] == "connection_refused"
    assert result["saved"]["etf_sector"] == "text"
    assert (day_dir / "etf_sector_text.txt").exists()
    assert not (day_dir / "new_high_candidates_text.txt").exists()
    assert all((day_dir / f"{name}.json").exists() for name in site.PATHS)
    assert 2000 in page_state["waits"], "WT inter-page 2s pacing must be preserved"


def test_full_success_preserves_wt_outputs_and_receipt(tmp_path, monkeypatch):
    site = prepare_main(
        monkeypatch,
        tmp_path,
        lambda paths: {path: {"status": 200, "body": [{"path": path}]} for path in paths},
    )
    page_state = install_fake_playwright(monkeypatch)

    result = site.main()

    day_dir = tmp_path / "2026-11-16"
    assert result["status"] == "saved"
    assert set(result["saved"]) == set(site.PATHS) | set(site.PAGES)
    assert all((day_dir / f"{name}.json").exists() for name in site.PATHS)
    assert all((day_dir / f"{name}_text.txt").exists() for name in site.PAGES)
    assert page_state["waits"].count(2000) == len(site.PAGES)
    receipt = json.loads((day_dir / "run_status.json").read_text())
    assert receipt["status"] == "saved"
    assert receipt["artifact_status"] == "saved"
    assert receipt["failures"] == {}


def test_cli_exits_nonzero_for_partial_or_failed(monkeypatch, capsys):
    site = load_site()
    monkeypatch.setattr(site, "main", lambda: {"status": "failed", "reason": "connection_refused"})
    assert site.cli() == 1
    assert json.loads(capsys.readouterr().out)["status"] == "failed"

    monkeypatch.setattr(site, "main", lambda: {"status": "saved", "saved": {"rs": 1}})
    assert site.cli() == 0
    assert json.loads(capsys.readouterr().out)["status"] == "saved"


def test_scheduler_raises_when_every_stockeasy_strategy_failed(monkeypatch):
    from scheduler import CollectionScheduler

    fake = types.ModuleType("stockeasy_autotrade")
    fake.run_stockeasy_all_strategies_sync = lambda: {
        "ok": True,
        "results": {
            "momentum": {"ok": False, "reason": "missing_etf_code"},
            "peak": {"ok": False, "reason": "fetch_failed"},
            "value": {"ok": False, "reason": "fetch_failed"},
        },
    }
    monkeypatch.setitem(sys.modules, "stockeasy_autotrade", fake)
    scheduler = CollectionScheduler.__new__(CollectionScheduler)

    with pytest.raises(RuntimeError, match="스탁이지 전 전략 수집 실패"):
        scheduler._job_stockeasy_30m_sync()


def test_scheduler_allows_partial_strategy_success(monkeypatch):
    from scheduler import CollectionScheduler

    fake = types.ModuleType("stockeasy_autotrade")
    fake.run_stockeasy_all_strategies_sync = lambda: {
        "ok": True,
        "results": {
            "momentum": {"ok": False, "reason": "missing_etf_code"},
            "peak": {"ok": True},
            "value": {"ok": True},
        },
    }
    monkeypatch.setitem(sys.modules, "stockeasy_autotrade", fake)
    scheduler = CollectionScheduler.__new__(CollectionScheduler)

    assert scheduler._job_stockeasy_30m_sync() is None

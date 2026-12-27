import gzip
import importlib.util
import json
import plistlib
from pathlib import Path
from datetime import date


PATH = Path(__file__).parents[1] / "scripts/review/fetch_krx_openapi_20261005.py"
spec = importlib.util.spec_from_file_location("fetch_krx_openapi_20261005", PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class _Response:
    status_code = 200

    def __init__(self, rows):
        self.rows = rows
        self.text = "{}"

    def json(self):
        return {"OutBlock_1": self.rows}


def test_empty_cached_response_is_retried_and_replaced(monkeypatch, tmp_path):
    monkeypatch.setattr(mod, "RAW", tmp_path)
    path = tmp_path / "sto_stk_bydd_trd" / "20261027.json.gz"
    path.parent.mkdir()
    path.write_bytes(gzip.compress(b"[]"))
    monkeypatch.setattr(mod.requests, "get", lambda *a, **k: _Response([{"ISU_CD": "005930"}]))
    result = mod.Krx(1).get("sto/stk_bydd_trd", "20261027")
    assert result == [{"ISU_CD": "005930"}]
    assert json.loads(gzip.decompress(path.read_bytes())) == result


def test_empty_api_response_is_not_cached(monkeypatch, tmp_path):
    monkeypatch.setattr(mod, "RAW", tmp_path)
    monkeypatch.setattr(mod.requests, "get", lambda *a, **k: _Response([]))
    result = mod.Krx(1).get("sto/stk_bydd_trd", "20261027")
    assert result == []
    assert not (tmp_path / "sto_stk_bydd_trd" / "20261027.json.gz").exists()


class _RetryKrx:
    def __init__(self, root, empty_rounds=2):
        self.root = root
        self.empty_rounds = empty_rounds
        self.calls = {}

    def get(self, ep, ds):
        key = (ep, ds)
        self.calls[key] = self.calls.get(key, 0) + 1
        if self.calls[key] <= self.empty_rounds:
            return []
        path = self.root / ep.replace("/", "_") / f"{ds}.json.gz"
        path.parent.mkdir(parents=True, exist_ok=True)
        rows = [{"ISU_CD": "005930", "TDD_CLSPRC": "100"}]
        path.write_bytes(gzip.compress(json.dumps(rows).encode()))
        return rows


def test_recent_retry_retries_two_delayed_days_until_both_publish(tmp_path):
    krx = _RetryKrx(tmp_path, empty_rounds=2)
    end = date(2026, 10, 30)

    # Two runs see delayed publication; neither creates a false empty cache.
    mod.retry_missing_recent_raw(krx, end_day=end, count=2, raw_root=tmp_path)
    mod.retry_missing_recent_raw(krx, end_day=end, count=2, raw_root=tmp_path)
    assert list(tmp_path.rglob("*.json.gz")) == []

    # The next run retries both dates and both stock markets, then stores them.
    targets = mod.retry_missing_recent_raw(krx, end_day=end, count=2, raw_root=tmp_path)
    assert len(targets) == 4
    assert len(list(tmp_path.rglob("*.json.gz"))) == 4
    assert all(v == 3 for v in krx.calls.values())


def test_recent_retry_does_not_request_existing_raw(tmp_path):
    path = tmp_path / "sto_stk_bydd_trd" / "20261030.json.gz"
    path.parent.mkdir(parents=True)
    path.write_bytes(gzip.compress(b"[{\"ISU_CD\": \"005930\"}]"))
    missing = mod.missing_recent_raw_files(date(2026, 10, 30), count=1, raw_root=tmp_path)
    assert ("sto/stk_bydd_trd", "20261030") not in missing
    assert ("sto/ksq_bydd_trd", "20261030") in missing


def test_nightly_retry_proposal_is_scheduled_at_2200():
    plist_path = Path(__file__).parents[1] / "launchd/com.stock-dashboard.krx-raw-retry.plist"
    config = plistlib.loads(plist_path.read_bytes())
    assert config["RunAtLoad"] is False
    assert config["StartCalendarInterval"] == {"Hour": 22, "Minute": 0}
    assert any(arg.endswith("krx_raw_retry_recent.sh") for arg in config["ProgramArguments"])

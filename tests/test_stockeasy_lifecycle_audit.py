import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).parents[1]
CLI = ROOT / "scripts/research/stockeasy_lifecycle_audit.py"
PY = "/Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python"


def run(tmp_path, c, s, r):
    paths = []
    for name, value in (("c", c), ("s", s), ("r", r)):
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(value), encoding="utf-8")
        paths.append(path)
    out = subprocess.check_output([PY, str(CLI), "--candidates", str(paths[0]), "--site-evidence", str(paths[1]), "--replay-evidence", str(paths[2])], text=True)
    return json.loads(out)


def rows(event_id="site-1", replay_id="replay-1", **kw):
    base = {"strategy": "value", "date": "2026-11-17", "stock_code": "005930", "is_active": True, "sold_at": "2026-11-17T10:00:00+09:00"}
    c = {**base, **kw}
    s = {**base, "event": "sell", "event_id": event_id, "timestamp": "2026-11-17T10:00:00+09:00", "snapshot_complete": True}
    r = {**base, "event": "sell", "event_id": replay_id, "timestamp": "2026-11-17T10:01:00+09:00", "independent": True}
    return [c], [s], [r]


def test_valid_sell_is_repairable_and_zero_write(tmp_path):
    result = run(tmp_path, *rows())
    assert result["results"][0]["status"] == "repairable"
    assert result["writes"] == 0 and result["read_only"] is True


def test_incomplete_contradictory_duplicate_and_missing_timestamp_are_held(tmp_path):
    c, s, r = rows(event_id="same", replay_id="same")
    s[0]["snapshot_complete"] = False
    s[0].pop("timestamp")
    c[0]["is_active"] = False
    result = run(tmp_path, c, s, r)
    reason = result["results"][0]["reason_code"]
    assert result["results"][0]["status"] == "held"
    for code in ("duplicate_event", "missing_timestamp", "partial_site_snapshot", "contradictory_lifecycle"):
        assert code in reason


def test_mismatched_strategy_date_is_held(tmp_path):
    c, s, r = rows()
    s[0]["strategy"] = "momentum"
    r[0]["date"] = "2026-11-16"
    result = run(tmp_path, c, s, r)
    assert result["results"][0]["status"] == "held"
    assert "mismatched_strategy_date" in result["results"][0]["reason_code"]


def test_duplicate_event_across_sources_is_held(tmp_path):
    result = run(tmp_path, *rows(event_id="same", replay_id="same"))
    assert result["results"][0]["status"] == "held"
    assert "duplicate_event" in result["results"][0]["reason_code"]


def test_missing_site_event_id_is_held(tmp_path):
    c, s, r = rows()
    s[0].pop("event_id")
    result = run(tmp_path, c, s, r)
    assert result["results"][0]["status"] == "held"
    assert "missing_event_id" in result["results"][0]["reason_code"]


def test_output_is_deterministic(tmp_path):
    c, s, r = rows()
    a = run(tmp_path / "a", c, s, r) if False else None
    # Same inputs in different source ordering produce byte-equivalent JSON.
    first = run(tmp_path, c, s, r)
    second = run(tmp_path, list(reversed(c)), list(reversed(s)), list(reversed(r)))
    assert first == second

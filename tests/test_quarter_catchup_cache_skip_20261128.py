import gzip
import json

from scripts.ops import quarter_catchup_20261121 as catchup


def _target(rcept_no):
    return {"stock_code": "000001", "year": 2026, "quarter": 3,
            "dart_year": 2026, "dart_quarter": 3, "report_code": "11014",
            "rcept_no": rcept_no}


def _write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(json.dumps(payload).encode()))


def _run(tmp_path, monkeypatch, payload, target_rcept="new"):
    monkeypatch.setattr(catchup.fin_norm, "RAW_DART", tmp_path)
    target = _target(target_rcept)
    for fs in ("CFS", "OFS"):
        _write(catchup._raw_path(target, fs), payload)
    calls = []
    monkeypatch.setattr(catchup, "_reader_fetch", lambda reader, target, fs, **kw: calls.append(fs) or [{"rcept_no": target["rcept_no"]}])
    catchup.fetch_raw(object(), [target], force_refresh=True)
    return calls


def test_unchanged_rcept_skips_both_fetches(tmp_path, monkeypatch):
    assert _run(tmp_path, monkeypatch, {"status": "000", "rcept_no": "new", "list": [{"rcept_no": "new"}]}) == []


def test_changed_rcept_fetches_both_report_types(tmp_path, monkeypatch):
    assert _run(tmp_path, monkeypatch, {"status": "000", "rcept_no": "old", "list": [{"rcept_no": "old"}]}) == ["CFS", "OFS"]


def test_corrupt_cache_fetches_both_report_types(tmp_path, monkeypatch):
    monkeypatch.setattr(catchup.fin_norm, "RAW_DART", tmp_path)
    target = _target("new")
    for fs in ("CFS", "OFS"):
        path = catchup._raw_path(target, fs)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"not gzip")
    calls = []
    monkeypatch.setattr(catchup, "_reader_fetch", lambda reader, target, fs, **kw: calls.append(fs) or [{"rcept_no": target["rcept_no"]}])
    catchup.fetch_raw(object(), [target], force_refresh=True)
    assert calls == ["CFS", "OFS"]

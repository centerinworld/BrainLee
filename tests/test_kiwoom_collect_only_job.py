from datetime import datetime
import json

import collectors.kiwoom_collect_only_job as job


def _credit_payload(dt="20261116"):
    return {"crd_trde_trend": [{"dt": dt, "remn": "1", "amt": "2", "remn_rt": "3"}]}


def _foreign_payload(dt="20261116"):
    return {"stk_frgnr": [{
        "dt": dt, "close_pric": "70000", "chg_qty": "1", "poss_stkcnt": "2",
        "wght": "3", "limit_exh_rt": "4",
    }]}


class FakeCollector:
    pass


def test_collect_only_writes_staging_report_and_never_canonical(monkeypatch, tmp_path):
    monkeypatch.setattr(job, "is_kr_trading_day", lambda _date: True)
    calls = []

    def fake_request(_collector, api_id, _path, _body):
        calls.append(api_id)
        return _credit_payload() if api_id == "ka10013" else _foreign_payload()

    monkeypatch.setattr(job, "_request", fake_request)
    result = job.run_collect_only_once(
        now=datetime(2026, 11, 17, 19, 30),
        stock_codes=["5930"], collector_factory=FakeCollector,
        report_root=tmp_path, rate_limit_seconds=0, sleep_fn=lambda _seconds: None,
    )

    assert result["canonical_writes"] == 0
    assert calls == ["ka10013", "ka10008"]
    report = json.loads((tmp_path / f"run-{result['run_id']}.json").read_text())
    assert report["mode"] == "collect_only"
    assert report["promotion"] == "manual_only_requires_apply_and_approval_ref"
    assert report["records"][0]["credit"]["status"] == "COMPLETE"
    assert report["records"][0]["foreign_limit"]["status"] == "COMPLETE"
    assert not list(tmp_path.glob("*canonical*"))


def test_one_endpoint_failure_does_not_stop_other_endpoint_or_next_code(monkeypatch, tmp_path):
    monkeypatch.setattr(job, "is_kr_trading_day", lambda _date: True)
    calls = []

    def fake_request(_collector, api_id, _path, body):
        calls.append((api_id, body["stk_cd"]))
        if api_id == "ka10013" and body["stk_cd"] == "000001":
            raise RuntimeError("credit timeout")
        return _credit_payload() if api_id == "ka10013" else _foreign_payload()

    monkeypatch.setattr(job, "_request", fake_request)
    result = job.run_collect_only_once(
        now=datetime(2026, 11, 17, 19, 30),
        stock_codes=["000001", "000002"], collector_factory=FakeCollector,
        report_root=tmp_path, rate_limit_seconds=0, sleep_fn=lambda _seconds: None,
    )

    assert result["attempted"] == 2
    assert calls[-1] == ("ka10008", "000002")
    first, second = result["records"]
    assert first["credit"]["status"] == "FAILED"
    assert first["foreign_limit"]["status"] == "COMPLETE"
    assert second["credit"]["status"] == "COMPLETE"


def test_market_hours_guard_is_fail_closed(monkeypatch, tmp_path):
    monkeypatch.setattr(job, "is_kr_trading_day", lambda _date: True)
    result = job.run_collect_only_once(
        now=datetime(2026, 11, 17, 12, 0), stock_codes=["000001"],
        collector_factory=FakeCollector, report_root=tmp_path,
    )
    assert result == {"status": "SKIPPED_MARKET_HOURS", "attempted": 0, "canonical_writes": 0}
    assert not list(tmp_path.iterdir())

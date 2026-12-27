from pathlib import Path


ROOT = Path(__file__).parents[1]


def test_scheduler_yields_shared_quota_to_quarterly_snapshot():
    source = (ROOT / "scheduler.py").read_text(encoding="utf-8")
    assert "def _fnguide_quarterly_snapshot_pending" in source
    assert "connect_primary_db(readonly=True" in source
    assert "quarterly snapshot backlog is pending" in source
    probe = source.index("def _fnguide_quarterly_snapshot_pending")
    job = source.index("def _job_fnguide_dart_verify_sweep")
    guard = source.index("if self._fnguide_quarterly_snapshot_pending():", job)
    call = source.index("run_verify_sweep(limit=150)", job)
    assert probe < job < guard < call


def test_scheduler_probe_has_fail_closed_quota_behavior():
    source = (ROOT / "scheduler.py").read_text(encoding="utf-8")
    probe = source[source.index("def _fnguide_quarterly_snapshot_pending"):]
    assert "return True" in probe.split("def _loop_fnguide_dart_verify_sweep", 1)[0]
    assert "yielding shared FNGUIDE quota" in source


def test_scheduler_probe_does_not_exclude_non_zero_ending_codes():
    source = (ROOT / "scheduler.py").read_text(encoding="utf-8")
    probe = source[source.index("def _fnguide_quarterly_snapshot_pending"):]
    probe = probe.split("def _loop_fnguide_dart_verify_sweep", 1)[0]
    assert "su.stock_code LIKE '%0'" not in probe

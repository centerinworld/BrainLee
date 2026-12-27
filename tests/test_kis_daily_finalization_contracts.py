from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCHEDULER = (ROOT / "scheduler.py").read_text(encoding="utf-8")


def test_active_1800_kis_job_runs_provisional_finalization_after_fetch():
    fetch = SCHEDULER.index('raise RuntimeError(f"KIS OHLCV 수집 실패(returncode={proc.returncode})")')
    finalize = SCHEDULER.index("reconcile_provisional_rows(", fetch)
    core_indices = SCHEDULER.index("core_saved = self._collect_kis_core_indices()", finalize)

    assert "apply_price_provisional_close_krx_20261026" in SCHEDULER[fetch:finalize]
    assert "user_policy_20261026_provisional_auto_reconcile" in SCHEDULER[finalize:core_indices]


def test_intraday_writer_is_not_disabled_by_finalization_fix():
    assert "self._job_intraday_prices" in SCHEDULER
    assert "_loop_intraday_price" in SCHEDULER

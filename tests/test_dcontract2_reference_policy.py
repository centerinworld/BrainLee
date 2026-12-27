from datetime import datetime
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import close_verify_policy as policy


def _row(status, *, kind=policy.FALLBACK_KIS):
    return {
        "trade_date": "2026-11-27",
        "checked_at": "2026-11-28 04:00:00",
        "status": status,
        "close_mismatch": 63,
        "compared": 80,
        "mismatch_pct": 0.7875,
        "reference_kind": kind,
    }


def test_missing_official_reference_is_a_warning_not_a_job_failure():
    arbiter = {**_row(policy.STATUS_OK, kind=policy.OFFICIAL_KRX),
               "trade_date": "2026-11-26", "checked_at": "2026-11-26 19:30:00",
               "close_mismatch": 0, "compared": 80, "mismatch_pct": 0.0}
    verdict = policy.evaluate_close_verify_fresh(
        [_row(policy.STATUS_MISMATCH), arbiter], now=datetime(2026, 11, 28, 12, 0)
    )
    assert verdict["verdict"] == policy.V_WARN_REFERENCE_UNVERIFIED
    assert verdict["verdict"] not in policy.FAILING_VERDICTS


def test_genuine_reference_fetch_error_still_fails():
    arbiter = {**_row(policy.STATUS_OK, kind=policy.OFFICIAL_KRX),
               "trade_date": "2026-11-26", "checked_at": "2026-11-26 19:30:00",
               "close_mismatch": 0, "compared": 80, "mismatch_pct": 0.0}
    verdict = policy.evaluate_close_verify_fresh(
        [_row(policy.STATUS_FETCH_FAILED), arbiter], now=datetime(2026, 11, 28, 12, 0)
    )
    assert verdict["verdict"] == policy.V_FAIL_FETCH
    assert verdict["verdict"] in policy.FAILING_VERDICTS

from datetime import date
from scripts.ops.chain_status_daily import find_latest_chain

def test_detects_drifted_chain_and_preserves_each_rc():
    log = """\
2026-11-26 04:00:02 ▶ venv/bin/python scripts/ops/backup_and_verify_dart_raw_daily.py
2026-11-26 04:12:14 ◀ rc=0
2026-11-26 04:12:14 ▶ venv/bin/python scripts/collect_fnguide_quarterly_snapshot_20260926.py 2026 3
2026-11-26 05:37:24 ◀ rc=0
2026-11-26 07:17:34 ▶ venv/bin/python scripts/review/apply_restated_quarterly_20261010.py --seibro --apply
2026-11-26 07:23:41 ◀ rc=1
2026-11-26 07:23:45 ▶ venv/bin/python scripts/review/build_field_verification_20261003.py
2026-11-26 07:29:05 ◀ rc=0
2026-11-26 07:29:05 ▶ scripts/review/daily_da_candidates_wrapper_20261030.sh
2026-11-26 07:34:56 ◀ rc=0
"""
    result = find_latest_chain(log, date(2026, 11, 26))
    assert result["observed"] and result["start"] == "2026-11-26 04:00:02" and result["end"] == "2026-11-26 07:34:56"
    assert {step["name"]: step["rc"] for step in result["steps"]}["apply_restated_quarterly_20261010.py"] == 1

def test_does_not_use_fixed_hour_and_rejects_incomplete_chain():
    log = """\
2026-11-27 06:13:02 ▶ venv/bin/python scripts/ops/backup_and_verify_dart_raw_daily.py
2026-11-27 06:13:03 ◀ rc=0
2026-11-27 06:20:00 ▶ venv/bin/python scripts/collect_fnguide_quarterly_snapshot_20260926.py 2026 3
2026-11-27 06:20:01 ◀ rc=0
"""
    assert find_latest_chain(log, date(2026, 11, 27))["observed"] is False

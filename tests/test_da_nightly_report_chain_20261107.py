from pathlib import Path
import re
ROOT=Path(__file__).resolve().parents[1]
CHAIN=(ROOT/'scripts/ops/da_nightly_report_chain.sh').read_text()
def test_wrapper_has_no_apply_mode():
    assert '--mode apply' not in CHAIN
    assert '--mode report' in CHAIN
def test_date_paths_are_used():
    assert 'da_fnguide_incremental_${DAY}.json' in CHAIN
    assert 'da_nightly_report_${DAY}.json' in CHAIN
def test_failure_stops_before_report():
    assert 'incremental_${DAY}' in CHAIN and 'report_${DAY}' in CHAIN
    assert 'then notify_fail "incremental_${DAY}"; exit 1; fi' in CHAIN

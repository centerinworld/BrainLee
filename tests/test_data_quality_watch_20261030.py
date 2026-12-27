from datetime import date, datetime
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.review.monitor_data_quality_daily_20261030 import (  # noqa: E402
    build_snapshot,
    evaluate_alerts,
    krx_raw_missing_days,
    should_defer_alert,
)


class FakeConn:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, _sql):
        return self

    def fetchall(self):
        return self.rows


def metric(area, day, rate, run_id):
    return (area, f"{day}T20:00:00+09:00", 100, 99, 1, 0, rate, rate, run_id, "일반")


def test_alert_rules_cover_thresholds_and_overwritten(tmp_path):
    snap = {
        "metrics": {
            "가격": {"pass_rate_percent": 99.998},
            "수급": {"pass_rate_percent": 99.998},
            "손익·재무상태": {"resolution_rate_percent": 90.0},
            "현금흐름": {"resolution_rate_percent": 99.0},
            "CapEx": {"resolution_rate_percent": 99.0},
            "감가상각": {"resolution_rate_percent": 99.0},
        },
        "previous": {"finance_resolution_rates": {"손익·재무상태": 90.02}},
        "retention": {"overwritten": 2},
        "disclosure_collection": {"failure_rate_percent": 11.0},
    }
    rules = {x["rule"] for x in evaluate_alerts(snap)}
    assert rules == {"가격_below_threshold", "수급_below_threshold",
                     "손익·재무상태_resolution_drop", "retention_overwritten",
                     "disclosure_collection_failure_rate"}


def test_night_alert_is_deferred_and_day_alert_is_not():
    kst = ZoneInfo("Asia/Seoul")
    assert should_defer_alert(datetime(2026, 10, 30, 23, 0, tzinfo=kst))
    assert not should_defer_alert(datetime(2026, 10, 30, 10, 0, tzinfo=kst))


def test_raw_missing_days_counts_each_service(tmp_path):
    (tmp_path / "sto_stk_bydd_trd").mkdir()
    (tmp_path / "ksq_bydd_trd").mkdir()
    (tmp_path / "sto_stk_bydd_trd" / "20261030.json.gz").write_text("x")
    result = krx_raw_missing_days(tmp_path, date(2026, 10, 30), count=1)
    assert result["expected_files"] == 2
    assert result["missing_files"] == 1


def test_snapshot_uses_latest_row_per_area_and_previous_for_delta(tmp_path):
    rows = [metric("가격", "2026-10-30", 99.998, "p2"), metric("가격", "2026-10-29", 99.999, "p1"),
            metric("수급", "2026-10-30", 100.0, "s2"), metric("수급", "2026-10-29", 100.0, "s1"),
            metric("감가상각", "2026-10-30", 90.0, "d2"), metric("감가상각", "2026-10-29", 90.1, "d1")]
    snap = build_snapshot(FakeConn(rows), as_of=date(2026, 10, 30), output_dir=tmp_path, raw_root=tmp_path)
    assert snap["metrics"]["가격"]["run_id"] == "p2"
    assert snap["previous"]["price"] == 99.999
    assert snap["metrics"]["감가상각"]["resolution_rate_percent"] == 90.0

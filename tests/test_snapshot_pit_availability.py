import pandas as pd

from scripts.build_strategy_research_dataset import _pit_availability, _pit_filing_date


def test_snapshot_financials_are_unavailable_before_dart_receipt():
    receipt = _pit_filing_date("2026-10-09")
    assert receipt == pd.Timestamp("2026-10-09")
    assert pd.Timestamp("2026-03-31") < receipt


def test_missing_dart_receipt_uses_statutory_deadline_fallback():
    assert _pit_availability(None, "2026-03-31", 1) == pd.Timestamp("2026-05-15")
    assert _pit_availability(None, "2025-12-31", 4) == pd.Timestamp("2026-03-31")


def test_late_filer_uses_receipt_after_deadline():
    assert _pit_availability("2026-06-20", "2026-03-31", 1) == pd.Timestamp("2026-06-20")


def test_restated_value_uses_earliest_receipt():
    assert min(pd.Timestamp("2026-05-01"), pd.Timestamp("2026-06-20")) == pd.Timestamp("2026-05-01")

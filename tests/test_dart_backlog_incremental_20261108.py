from datetime import datetime, timedelta

from collectors.dart_backlog_collector import (
    DART_BACKLOG_DAILY_CALL_LIMIT,
    DartCallBudget,
    _disclosure_index_needs_refresh,
    _is_periodic_reporting_window,
    _backlog_period_decision,
    _select_incremental_candidates,
)
from scripts.review.fetch_dart_priority_queue_20261107 import REPRT


def test_incremental_backlog_skips_seen_rcept_and_caps_new_work():
    candidates = [
        {"stock_code": "000001", "rcept_no": "old"},
        {"stock_code": "000002", "rcept_no": "new-1"},
        {"stock_code": "000003", "rcept_no": "new-2"},
    ]
    fresh, skipped = _select_incremental_candidates(candidates, {"old"}, 1)
    assert [row["rcept_no"] for row in fresh] == ["new-1"]
    assert skipped == 1
    assert DART_BACKLOG_DAILY_CALL_LIMIT == 5_000


def test_incremental_backlog_without_limit_keeps_all_unseen():
    candidates = [{"rcept_no": "a"}, {"rcept_no": "b"}]
    fresh, skipped = _select_incremental_candidates(candidates, set(), None)
    assert [row["rcept_no"] for row in fresh] == ["a", "b"]
    assert skipped == 0


def test_q4_uses_annual_report_code_and_q3_is_separate_d6_input():
    assert REPRT[4] == "11011"  # annual; Q4 is derived as annual minus Q3 YTD
    assert REPRT[3] == "11014"  # Q3 YTD source used by the D-6 calculation


def test_call_budget_counts_list_and_document_retries_before_next_attempt():
    budget = DartCallBudget(limit=4)
    assert budget.reserve("list") is True
    assert budget.reserve("document") is True
    assert budget.reserve("document") is True  # a key-rotation retry
    assert budget.total_calls == 3
    assert budget.list_calls == 1
    assert budget.document_calls == 2
    assert budget.exhausted is True
    assert budget.reserve("document") is False
    assert budget.total_calls == 3


def test_existing_period_is_not_overwritten_and_becomes_candidate():
    existing = {"source_rcept_no": "old-rcept"}
    assert _backlog_period_decision(existing, "new-rcept") == "UPDATE_CANDIDATE"
    assert _backlog_period_decision(existing, "old-rcept") == "ALREADY_EXISTS"


def test_new_period_is_insertable():
    assert _backlog_period_decision(None, "new-rcept") == "NEW_PERIOD"


def test_next_run_can_continue_after_a_capped_batch():
    candidates = [{"rcept_no": f"r{i}"} for i in range(4)]
    first, skipped = _select_incremental_candidates(candidates, set(), 2)
    assert [r["rcept_no"] for r in first] == ["r0", "r1"]
    assert skipped == 2
    # The unselected candidates are not marked as processed, so a later run
    # can receive them once the first batch has committed.
    second, skipped = _select_incremental_candidates(candidates[2:], {"r0", "r1"}, 2)
    assert [r["rcept_no"] for r in second] == ["r2", "r3"]
    assert skipped == 0


def test_stale_disclosure_index_refreshes_and_shares_budget():
    now = datetime(2026, 11, 8, 12, 0)
    assert _disclosure_index_needs_refresh(now - timedelta(hours=37), 10, now) is True
    budget = DartCallBudget(limit=4)
    assert budget.reserve("list") is True
    assert budget.reserve("document") is True
    assert budget.total_calls == 2


def test_fresh_disclosure_index_skips_list_refresh():
    now = datetime(2026, 11, 8, 12, 0)
    assert _disclosure_index_needs_refresh(now - timedelta(hours=1), 10, now) is False


def test_reporting_window_with_no_periodic_rows_requires_refresh():
    now = datetime(2026, 11, 8, 12, 0)
    assert _is_periodic_reporting_window(now.date()) is True
    assert _disclosure_index_needs_refresh(now - timedelta(hours=1), 0, now) is True

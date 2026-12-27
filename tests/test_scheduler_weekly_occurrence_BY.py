from datetime import datetime

from scheduler import _next_weekly_occurrence


def test_restart_sunday_before_target_runs_same_day():
    now = datetime(2026, 11, 29, 0, 39)
    assert _next_weekly_occurrence(now, 6, 1, 20) == datetime(2026, 11, 29, 1, 20)


def test_target_at_or_after_target_time_moves_to_next_week():
    target = datetime(2026, 11, 29, 1, 20)
    assert _next_weekly_occurrence(target, 6, 1, 20) == datetime(2026, 12, 6, 1, 20)
    assert _next_weekly_occurrence(target.replace(second=1), 6, 1, 20) == datetime(2026, 12, 6, 1, 20)


def test_other_weekdays_preserve_target_weekday_and_time():
    now = datetime(2026, 12, 2, 12, 0)
    assert _next_weekly_occurrence(now, 0, 6, 30) == datetime(2026, 12, 7, 6, 30)
    assert _next_weekly_occurrence(now, 6, 3, 30) == datetime(2026, 12, 6, 3, 30)


def test_month_and_year_boundary():
    now = datetime(2026, 12, 31, 23, 59)
    assert _next_weekly_occurrence(now, 6, 1, 20) == datetime(2027, 1, 3, 1, 20)

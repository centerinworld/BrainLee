import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "ops"))

from sync_us_daily_quotes_and_factors import is_provisional_bar_refresh as f


def mm(date, stored, incoming):
    return {"date": date, "stored_close": stored, "incoming_close": incoming, "ratio": stored / incoming}


def test_amd_case_latest_bar_only_is_provisional():
    # 2026-11-19 06:30 KST에 저장된 11-18 잠정 봉(506.94) → 확정 530.14
    assert f([mm("2026-11-18", 506.94, 530.14)], "2026-11-19", 480)


def test_history_wide_mismatch_is_real_basis_change():
    many = [mm(f"2024-11-{d:02d}", 100.0, 98.0) for d in range(20, 28)]
    assert not f(many, "2026-11-19", 5)


def test_old_date_mismatch_blocked():
    assert not f([mm("2026-11-02", 100.0, 101.0)], "2026-11-19", 480)


def test_more_than_three_recent_blocked():
    assert not f([mm(f"2026-11-1{d}", 100.0, 101.0) for d in range(4)], "2026-11-19", 480)


def test_large_deviation_blocked():
    assert not f([mm("2026-11-18", 100.0, 130.0)], "2026-11-19", 480)


def test_bad_inputs_blocked():
    assert not f([], "2026-11-19", 480)
    assert not f([{"date": "x"}], "2026-11-19", 480)
    assert not f([mm("2026-11-18", 0.0, 10.0)], "2026-11-19", 480)
    assert not f([mm("2026-11-18", 100.0, 101.0)], "not-a-date", 480)
    assert not f([mm("2026-11-20", 100.0, 101.0)], "2026-11-19", 480)  # 수신 최신일보다 미래


def test_nan_inf_blocked():
    assert not f([mm("2026-11-18", 100.0, float("nan"))], "2026-11-19", 480)
    assert not f([mm("2026-11-18", float("inf"), 100.0)], "2026-11-19", 480)
    assert not f([mm("2026-11-18", 100.0, float("inf"))], "2026-11-19", 480)


def test_anchor_required():
    one = [mm("2026-11-18", 506.94, 530.14)]
    assert not f(one, "2026-11-19")        # 앵커 미제공
    assert not f(one, "2026-11-19", 19)    # 앵커 부족
    assert f(one, "2026-11-19", 20)        # 경계값 통과


def test_four_day_boundary():
    assert f([mm("2026-11-15", 100.0, 101.0)], "2026-11-19", 480)      # 정확히 4일
    assert not f([mm("2026-11-14", 100.0, 101.0)], "2026-11-19", 480)  # 5일

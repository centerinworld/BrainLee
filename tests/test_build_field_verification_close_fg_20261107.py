from pathlib import Path

from scripts.review.build_field_verification_20261003 import close, close_fg, close_fx_fnguide_05


def test_db_fnguide_gate_is_absolute_even_for_large_values():
    assert close_fg(1_000_000_000, 1_004_000_001) is False
    assert close(1_000_000_000, 1_004_000_001) is True


def test_db_fnguide_gate_accepts_within_two_million():
    assert close_fg(100_000_000, 102_000_000) is True


def test_measurement_source_uses_close_fg_for_db_fnguide():
    source = Path(__file__).parents[1].joinpath("scripts/review/build_field_verification_20261003.py").read_text()
    start = source.index("elif (close_fx_fnguide_05(dv, sv) if code in fx_codes else close_fg(dv, sv)):")
    end = source.index('else:\n                status = "원인 조사"', start)
    branch = source[start:end]
    assert "close_fx_fnguide_05(dv, sv)" in branch
    assert "close_fg(dv, sv)" in branch


def test_foreign_04_percent_difference_is_confirmed():
    assert close_fx_fnguide_05(100_000_000, 100_000_000 * 1.004) is True


def test_foreign_06_percent_difference_is_not_confirmed():
    assert close_fx_fnguide_05(1_000_000_000, 1_000_000_000 * 1.006) is False


def test_krw_three_million_difference_is_not_confirmed():
    assert close_fg(100_000_000, 103_000_000) is False


def test_foreign_missing_fnguide_is_unconfirmed():
    assert close_fx_fnguide_05(100_000_000, None) is False


def test_foreign_one_point_five_million_difference_is_confirmed():
    assert close_fx_fnguide_05(100_000_000, 101_500_000) is True

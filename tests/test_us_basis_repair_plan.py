from scripts.ops import us_basis_repair_plan as p


def _src(start_day, n, price=10.0):
    from datetime import date, timedelta
    d0 = date.fromisoformat(start_day)
    return [((d0 + timedelta(days=i)).isoformat(), price, price * 1.01, price * 0.99, price) for i in range(n)]


def _stored(src, factor=1.0):
    return [(r[0], r[4] * factor) for r in src]


def test_classify_ratio_patterns():
    assert p.classify_ratio([]) == "no_overlap"
    assert p.classify_ratio([1.0, 1.0001]) == "match"
    assert p.classify_ratio([1.0375] * 5) == "const_dividend_like"
    assert p.classify_ratio([6.665] * 5) == "const_split_like"
    assert p.classify_ratio([1.0, 2.0, 3.0]) == "varying"


def test_replace_full_when_source_covers_stored():
    s = _src("2024-01-01", 100)
    r = p.plan_ticker("AAA", _stored(s, 6.0), s)
    assert r["decision"] == "replace_full"
    assert r["ratio_pattern"] == "const_split_like"


def test_partial_when_source_starts_late():
    s = _src("2024-01-01", 100)
    stored = _stored(_src("2023-01-01", 465), 6.0)
    r = p.plan_ticker("BBB", stored, s)
    assert r["decision"] == "manual_partial"


def test_invalid_ohlc_and_no_source():
    s = _src("2024-01-01", 10)
    s[3] = (s[3][0], 10.0, 9.0, 11.0, 10.0)  # high < low
    assert p.plan_ticker("CCC", _stored(s, 6.0), s)["decision"] == "manual_invalid"
    assert p.plan_ticker("DDD", [("2024-01-01", 1.0)], [])["decision"] == "manual_no_source"


def _step(s, at, new_price):
    s = list(s)
    s[at:] = [(r[0], new_price, new_price * 1.01, new_price * 0.99, new_price) for r in s[at:]]
    return s


def test_unadjusted_split_jump_blocks_replace():
    s = _step(_src("2024-01-01", 10), 5, 5.0)  # exactly 0.5 -> 2:1 split signature
    r = p.plan_ticker("EEE", _stored(s, 6.0), s)
    assert r["decision"] == "manual_invalid" and r["source_split_like_jumps"] == 1


def test_real_large_move_is_kept():
    s = _step(_src("2024-01-01", 10), 5, 13.7)  # +37%, not an integer ratio
    r = p.plan_ticker("FFF", _stored(s, 6.0), s)
    assert r["decision"] == "replace_full" and r["source_large_jumps"] == 1
    assert r["source_split_like_jumps"] == 0


def test_already_ok_when_no_current_mismatch():
    s = _src("2024-01-01", 30)
    r = p.plan_ticker("GGG", _stored(s, 1.01), s)  # 1% < 2% tolerance
    assert r["decision"] == "already_ok" and r["still_mismatch_dates"] == 0


def test_stored_only_dates_force_manual_partial():
    s = _src("2024-01-01", 30)
    stored = _stored(s, 6.0) + [("2024-03-01", 60.0)]  # stored date not in source
    r = p.plan_ticker("HHH", stored, s)
    assert r["decision"] == "manual_partial" and r["stored_only_dates"] == 1


def test_source_ending_early_is_partial():
    s = _src("2024-01-01", 30)
    stored = _stored(_src("2024-01-01", 60), 6.0)
    r = p.plan_ticker("III", stored, s)
    assert r["decision"] == "manual_partial"


def test_malformed_source_rows_are_blocked_not_replaced():
    s = _src("2024-01-01", 30)
    bad = list(s)
    bad[4] = (bad[4][0], float("nan"), 10.1, 9.9, 10.0)
    bad[7] = ("not-a-date", 10.0, 10.1, 9.9, 10.0)
    bad.append(bad[2])  # duplicate date
    r = p.plan_ticker("JJJ", _stored(s, 6.0), bad)
    assert r["decision"] == "manual_invalid" and r["source_bad_rows"] == 3


def test_sanitize_source_sorts_and_dedupes():
    rows, c = p.sanitize_source([("2024-01-02", 1, 1, 1, 1), ("2024-01-01", 1, 1, 1, 1), ("2024-01-02", 2, 2, 2, 2)])
    assert [r[0] for r in rows] == ["2024-01-01", "2024-01-02"] and rows[1][4] == 2.0 and c["duplicate"] == 1


def test_missing_volume_is_reported():
    s = [(r[0], r[1], r[2], r[3], r[4], None) for r in _src("2024-01-01", 10)]
    r = p.plan_ticker("KKK", _stored(s, 6.0), s)
    assert r["source_missing_volume"] == 10 and r["decision"] == "replace_full"


def test_main_uses_readonly_connection():
    import inspect

    assert "connect_primary_db(readonly=True)" in inspect.getsource(p.main)
    import re

    code = inspect.getsource(p)
    assert not re.search(r"\b(INSERT\s+(OR\s+\w+\s+)?INTO|DELETE\s+FROM|UPDATE\s+\w+\s+SET)\b", code, re.I)
    assert ".commit(" not in code and "executemany" not in code


def test_no_overlap_is_manual_not_already_ok():
    s = _src("2024-01-01", 10)
    stored = _stored(_src("2020-01-01", 10), 1.0)
    assert p.plan_ticker("EEE", stored, s)["decision"] == "manual_partial"


def test_invalid_ohlc_without_mismatch_is_not_already_ok():
    s = _src("2024-01-01", 10)
    s[3] = (s[3][0], 10.0, 9.0, 11.0, 10.0)
    assert p.plan_ticker("FFF", _stored(s, 1.0), s)["decision"] == "manual_invalid"


def test_calendar_invalid_date_and_short_row_blocked():
    s = _src("2024-01-01", 10)
    s.append(("2024-02-31", 10.0, 10.1, 9.9, 10.0))
    s.append(("2024-03-01", 10.0))
    rows, bad = p.sanitize_source(s)
    assert bad["bad_date"] == 1 and bad["non_finite"] == 1 and len(rows) == 10
    assert p.plan_ticker("GGG", _stored(_src("2024-01-01", 10), 6.0), s)["decision"] == "manual_invalid"


def test_split_like_jump_without_mismatch_is_not_already_ok():
    s = _src("2024-01-01", 10)
    s = s[:5] + [(r[0], r[1] / 2, r[2] / 2, r[3] / 2, r[4] / 2) for r in s[5:]]
    assert p.plan_ticker("HHH", _stored(s, 1.0), s)["decision"] == "manual_invalid"

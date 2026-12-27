from datetime import date

from backtest_common import _get_financial_as_of
from pit_financial_loader import financial_rows, get


class Cursor:
    def __init__(self, rows):
        self.rows = rows
        self.sql = ""
        self.params = None

    def execute(self, sql, params):
        self.sql, self.params = sql, params
        return self

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


def test_get_requires_asof_and_never_falls_back():
    c = Cursor([])
    try:
        get(c, "000001", "revenue", (2024, 2))
    except ValueError:
        pass
    else:
        raise AssertionError("missing PIT cutoff must fail closed")


def test_get_contains_availability_and_revision_cutoffs():
    c = Cursor([("000001", 2024, 2, "CFS", "revenue", 10, "3개월",
                  "2024-08-15", "r1", "최초", None)])
    row = get(c, "000001", "revenue", (2024, 2), asof="2024-12-31")
    assert row["value"] == 10
    assert "available_at<=?" in c.sql
    assert "valid_until IS NULL OR valid_until>?" in c.sql


def test_financial_rows_prefers_cfs_and_keeps_missing_fields_none():
    rows = [
        ("000001", 2024, 2, "OFS", "revenue", 9, "3개월", "2024-08-15", "o", "최초", None),
        ("000001", 2024, 2, "CFS", "revenue", 10, "3개월", "2024-08-15", "c", "최초", None),
        ("000001", 2024, 2, "CFS", "operating_profit", 2, "3개월", "2024-08-15", "c", "최초", None),
    ]
    out = financial_rows(Cursor(rows), ["000001"], asof="2024-12-31")
    # Both bases stay in the batch history; the engine selector chooses CFS
    # only among rows visible on the signal date.
    assert {row[12] for row in out["000001"]} == {"CFS", "OFS"}
    selected = _get_financial_as_of(out["000001"], "2024-12-31")
    assert selected[2] == 10
    assert selected[3] == 2
    assert selected[4] is None  # no silent EPS fallback
    assert selected[12:14] == ("CFS", "3개월")


def test_financial_rows_dedupes_latest_revision_and_uses_consistent_metadata():
    rows = [
        ("000001", 2024, 2, "CFS", "revenue", 10, "3개월", "2024-08-15", "2024-08-15", "r1", "최초", None),
        ("000001", 2024, 2, "CFS", "revenue", 11, "3개월", "2024-08-15", "2024-08-16", "r2", "정정", None),
        ("000001", 2024, 2, "CFS", "net_income", 4, "3개월", "2024-08-15", "2024-08-16", "r2", "정정", None),
    ]
    out = financial_rows(Cursor(rows), ["000001"], asof="2024-12-31")["000001"]
    assert len(out) == 2
    assert out[0][2] == 10
    assert out[1][2] == 11
    assert out[1][7] == 4
    assert out[1][10:12] == ("2024-08-15", "2024-08-16")
    assert out[1][16] == "r2"


def test_financial_rows_rejects_ytd_for_quarterly_engine_period():
    rows = [("000001", 2024, 2, "CFS", "revenue", 99, "누적", "2024-08-15", "2024-08-15", "r1", "최초", None)]
    assert financial_rows(Cursor(rows), ["000001"], asof="2024-12-31")["000001"] == []


def test_batch_history_selects_revision_visible_on_each_signal_date_and_normalizes_pg_dates():
    rows = [
        ("000001", 2024, 2, "CFS", "revenue", 10, "3개월", date(2024, 8, 15), date(2024, 8, 15), "r1", "최초", None),
        ("000001", 2024, 2, "CFS", "revenue", 11, "3개월", date(2024, 8, 15), date(2024, 9, 2), "r2", "정정", None),
    ]
    loaded = financial_rows(Cursor(rows), ["000001"], asof="2024-12-31")["000001"]
    assert _get_financial_as_of(loaded, "2024-08-20")[2] == 10
    latest = _get_financial_as_of(loaded, "2024-09-03")
    assert latest[2] == 11
    assert latest[16] == "r2"


def test_signal_date_validity_and_basis_are_not_batch_end_decisions():
    rows = [
        # OFS is visible first; CFS arrives later and must not leak backward.
        ("000001", 2024, 2, "OFS", "revenue", 9, "3개월", date(2024, 8, 15), date(2024, 8, 15), "o1", "최초", None),
        ("000001", 2024, 2, "CFS", "revenue", 10, "3개월", date(2024, 8, 15), date(2024, 9, 2), "c1", "최초", None),
        # The earlier revision expires; the selector must not use it after expiry.
        ("000001", 2024, 1, "CFS", "revenue", 7, "3개월", date(2024, 5, 15), date(2024, 5, 15), "q1", "최초", date(2024, 8, 1)),
    ]
    loaded = financial_rows(Cursor(rows), ["000001"], asof=date(2024, 12, 31))["000001"]
    assert _get_financial_as_of(loaded, "2024-08-20")[2] == 9
    assert _get_financial_as_of(loaded, "2024-09-03")[2] == 10
    q1 = [row for row in loaded if row[1] == 1]
    assert _get_financial_as_of(q1, "2024-08-02") is None


def test_basis_is_selected_per_period_not_globally():
    rows = [
        ("000480", 2024, 1, "OFS", "revenue", 9, "3개월", date(2024, 5, 15), date(2024, 5, 15), "o1", "최초", None),
        ("000480", 2024, 2, "CFS", "revenue", 10, "3개월", date(2024, 8, 15), date(2024, 8, 15), "c2", "최초", None),
    ]
    loaded = financial_rows(Cursor(rows), ["000480"], asof=date(2024, 12, 31))["000480"]
    assert _get_financial_as_of(loaded, "2024-06-01")[2] == 9
    assert _get_financial_as_of(loaded, "2024-09-01")[2] == 10
    assert _get_financial_as_of(loaded, "2024-06-01")[12] == "OFS"

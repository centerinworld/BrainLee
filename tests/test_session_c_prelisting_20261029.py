import sqlite3
from scripts.review.build_field_verification_20261003 import prelisting_or_delisted_na

def _db(tmp_path, rows):
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE price_history(stock_code TEXT,date TEXT,close REAL)")
    c.execute("CREATE TABLE security_master_history(stock_code TEXT,effective_from TEXT,effective_to TEXT,is_tradable INTEGER)")
    c.executemany("INSERT INTO price_history VALUES (?,?,?)", rows)
    return c

def test_positive_trade_overrides_late_listing(tmp_path):
    c = _db(tmp_path, [("999999", "2021-03-02", 100.0)])
    c.execute("INSERT INTO security_master_history VALUES ('999999','2022-01-01',NULL,1)")
    assert prelisting_or_delisted_na(c, "999999", 2021) is None

def test_zero_close_does_not_count_as_trade(tmp_path):
    c = _db(tmp_path, [("999999", "2021-03-02", 0.0)])
    c.execute("INSERT INTO security_master_history VALUES ('999999','2022-01-01',NULL,1)")
    assert prelisting_or_delisted_na(c, "999999", 2021).startswith("PRELISTING")

def test_lookup_error_is_not_silently_classified_as_na():
    class Broken:
        def execute(self, *args):
            raise RuntimeError("db lookup failed")
    try:
        prelisting_or_delisted_na(Broken(), "999999", 2021)
    except RuntimeError as exc:
        assert str(exc) == "db lookup failed"
    else:
        raise AssertionError("lookup error was converted to NA")

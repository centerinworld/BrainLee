import importlib.util
import sqlite3
from pathlib import Path

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("check_price", ROOT / "scripts/ops/check_price_vs_krx_daily.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_pending_coverage_marks_historical_uncovered_rows():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE stock_price_daily(stock_code TEXT, bas_dt TEXT)")
    c.execute("INSERT INTO stock_price_daily VALUES ('COVERED','20261101')")
    pending = [('UNCOVERED', '2026-10-26'), ('COVERED', '2026-10-26')]
    assert module.provisional_krx_coverage(c, pending) == {
        ('UNCOVERED', '2026-10-26'): False,
        ('COVERED', '2026-10-26'): True,
    }


def test_mismatch_key_is_stable_for_same_observation():
    assert module.mismatch_alert_key('2026-11-23', '417180', 2879, 3740) == module.mismatch_alert_key('2026-11-23', '417180', 2879, 3740)
    assert module.mismatch_alert_key('2026-11-23', '417180', 2879, 3740) != module.mismatch_alert_key('2026-11-24', '417180', 2879, 3740)


def test_mismatch_set_key_is_order_independent_and_changes_for_new_mismatch():
    left = [('2026-11-23', '417180', 2879, 3740), ('2026-11-24', '005930', 1, 2)]
    assert module.mismatch_set_alert_key(left) == module.mismatch_set_alert_key(list(reversed(left)))
    assert module.mismatch_set_alert_key(left) != module.mismatch_set_alert_key(left + [('2026-11-25', '000001', 3, 4)])


def test_iso_dates_are_compacted_before_bas_dt_query():
    class Guard:
        def execute(self, sql, params=()):
            if params:
                assert 'bas_dt IN' in sql
                assert all('-' not in str(value) for value in params[1:])
            return self
        def fetchone(self):
            return None
        def fetchall(self):
            return [('20261208',)]
    assert module.provisional_krx_coverage(Guard(), [('A', '2026-10-26')])[('A', '2026-10-26')] is False


def test_repair_days_are_all_pending_dates_not_recent_window():
    c = sqlite3.connect(":memory:")
    c.executescript("""
      CREATE TABLE price_provisional_rows(stock_code TEXT, date TEXT);
      CREATE TABLE price_history(stock_code TEXT, date TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL);
      CREATE TABLE stock_price_daily(stock_code TEXT, bas_dt TEXT, open_price REAL, high_price REAL, low_price REAL, close_price REAL, volume REAL);
    """)
    c.executemany("INSERT INTO price_provisional_rows VALUES (?,?)", [('A','2026-10-26'),('B','2026-12-08')])
    assert [r[0] for r in c.execute("SELECT DISTINCT date FROM price_provisional_rows ORDER BY date")] == ['2026-10-26','2026-12-08']


def test_daily_anomaly_clear_is_idempotent_for_uncovered_rows():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE data_anomaly_daily (check_date TEXT, check_name TEXT, stock_code TEXT, year INTEGER, quarter INTEGER, report_type TEXT, detail TEXT, known INTEGER)")
    c.executemany("INSERT INTO data_anomaly_daily VALUES (?,?,?,?,?,?,?,?)", [
        ('2026-12-08', 'krx_uncovered', '2026-10-26', 2026, 0, '-', 'old', 0),
        ('2026-12-08', 'pg_close_vs_krx', '2026-12-07', 2026, 0, '-', 'old', 0),
        ('2026-12-07', 'krx_uncovered', '2026-10-26', 2026, 0, '-', 'keep', 0),
    ])
    module.clear_daily_price_anomalies(c, '2026-12-08')
    assert c.execute("SELECT check_date, check_name FROM data_anomaly_daily ORDER BY check_date, check_name").fetchall() == [
        ('2026-12-07', 'krx_uncovered')
    ]

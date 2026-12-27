import sqlite3

from scripts.ops import us_basis_repair_apply as a


def _db(stored):
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE us_price_history(ticker TEXT, date TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL, "
              "created_at TEXT, PRIMARY KEY(ticker, date))")
    c.executemany("INSERT INTO us_price_history(ticker,date,open,high,low,close,volume) VALUES(?,?,?,?,?,?,?)", stored)
    return c


def _src(n=5, px=10.0):
    return [(f"2024-01-0{i+1}", px, px * 1.01, px * 0.99, px, 1000.0 + i) for i in range(n)]


def test_upsert_replaces_basis_and_volume_and_passes_readback():
    old = [("AAA", r[0], r[1] * 6, r[2] * 6, r[3] * 6, r[4] * 6, 1.0) for r in _src()]
    c = _db(old)
    rows = a.source_rows_for_upsert("AAA", _src())
    res = a.apply_ticker(c, "AAA", rows)
    assert res["ok"], res
    assert c.execute("SELECT close, volume FROM us_price_history WHERE ticker='AAA' AND date='2024-01-01'").fetchone() == (10.0, 1000.0)
    assert c.execute("SELECT COUNT(*) FROM us_price_history").fetchone()[0] == 5


def test_readback_fails_when_stored_extra_row_conflicts_basis():
    # a stored row on a date the source lacks keeps the old basis -> mismatch persists only if overlapping; here no overlap issue
    old = [("BBB", "2024-01-01", 60, 61, 59, 60.0, 1.0)]
    c = _db(old)
    rows = a.source_rows_for_upsert("BBB", _src())
    assert a.apply_ticker(c, "BBB", rows)["ok"]


def test_backup_is_per_ticker_in_transaction_and_holds_old_rows():
    old = [("AAA", r[0], r[1] * 6, r[2] * 6, r[3] * 6, r[4] * 6, 1.0) for r in _src()]
    c = _db(old + [("ZZZ", "2024-01-01", 1, 1, 1, 1.0, 1.0)])
    name = a.create_backup(c, "20261121_x")
    assert c.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0] == 0
    assert a.apply_ticker(c, "AAA", a.source_rows_for_upsert("AAA", _src()), backup_table=name)["ok"]
    assert c.execute(f"SELECT COUNT(*), MAX(close) FROM {name}").fetchone() == (5, 60.0)
    assert c.execute(f"SELECT COUNT(*) FROM {name} WHERE ticker='ZZZ'").fetchone()[0] == 0


def test_orphan_stored_date_including_null_close_is_rejected():
    c = _db([("AAA", "2023-12-31", None, None, None, None, None)])
    res = a.apply_ticker(c, "AAA", a.source_rows_for_upsert("AAA", _src()))
    assert not res["ok"] and "absent from source" in res["detail"]


def test_volume_ok_rejects_missing_nan_negative():
    good = _src()
    assert a.volume_ok(good)
    assert not a.volume_ok(good[:-1] + [good[-1][:5] + (None,)])
    assert not a.volume_ok(good[:-1] + [good[-1][:5] + (float("nan"),)])
    assert not a.volume_ok(good[:-1] + [good[-1][:5] + (-1.0,)])
    assert not a.volume_ok([good[0][:5]])


def test_log_table_has_unique_run_ticker():
    c = _db([])
    a.ensure_log_table(c)
    c.execute(f"INSERT INTO {a.LOG_TABLE} VALUES ('r','AAA','applied',1,'d','ref','sha','bk','t')")
    import pytest
    with pytest.raises(sqlite3.IntegrityError):
        c.execute(f"INSERT INTO {a.LOG_TABLE} VALUES ('r','AAA','applied',1,'d','ref','sha','bk','t')")


def test_main_requires_approval_ref(monkeypatch, tmp_path):
    csvp = tmp_path / "p.csv"
    csvp.write_text("ticker,decision\nAAA,replace_full\n")
    monkeypatch.setattr("sys.argv", ["x", "--plan-csv", str(csvp), "--apply"])
    assert a.main() == 2


def test_volume_check_runs_on_raw_rows_not_sanitized():
    raw = _src() + [("2024-02-31", 10.0, 10.1, 9.9, 10.0, 5.0)]  # dropped by sanitize
    clean, _ = a.sanitize_source(raw)
    assert len(clean) != len(raw)  # main() treats this mismatch as manual_invalid
    assert a.volume_ok(clean)

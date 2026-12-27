import csv
import sqlite3
from pathlib import Path

import pytest

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "ops"))
import check_price_vs_krx_daily as module


def db():
    c = sqlite3.connect(":memory:")
    c.create_function("set_config", 3, lambda *args: "1")
    c.executescript("""
      CREATE TABLE price_history(stock_code TEXT, date TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL);
      CREATE TABLE stock_price_daily(stock_code TEXT, bas_dt TEXT, open_price REAL, high_price REAL, low_price REAL, close_price REAL, volume REAL);
      CREATE TABLE price_history_fix_backup(run_id TEXT,stock_code TEXT,date TEXT,old_open REAL,old_high REAL,old_low REAL,old_close REAL,old_volume REAL,new_open REAL,new_high REAL,new_low REAL,new_close REAL,new_volume REAL,reason TEXT,fixed_at TEXT);
      CREATE TABLE data_fix_log(fixed_at TEXT,table_name TEXT,scope TEXT,row_count INTEGER,fix_rule TEXT,old_value_summary TEXT,new_value_summary TEXT,source TEXT,run_id TEXT);
    """)
    c.execute("INSERT INTO price_history VALUES ('A','2026-11-20',10,12,9,10,100)")
    c.execute("INSERT INTO stock_price_daily VALUES ('A','20261120',11,13,8,11,110)")
    c.commit()
    return c


def list_file(tmp_path, close="10"):
    p = tmp_path / "fix.csv"
    with p.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["stock_code", "date", "close"])
        w.writeheader(); w.writerow({"stock_code": "A", "date": "2026-11-20", "close": close})
    return p


def test_guard_refuses_drifted_close(tmp_path):
    assert module.repair_from_list(db(), list_file(tmp_path, "9"), apply=False) == []


def test_dry_run_writes_nothing(tmp_path):
    c = db(); module.repair_from_list(c, list_file(tmp_path), apply=False)
    assert c.execute("SELECT close FROM price_history").fetchone()[0] == 10
    assert c.execute("SELECT COUNT(*) FROM price_history_fix_backup").fetchone()[0] == 0


def test_apply_replaces_and_backs_up(tmp_path):
    c = db(); module.repair_from_list(c, list_file(tmp_path), apply=True)
    assert c.execute("SELECT open,close,volume FROM price_history").fetchone() == (11, 11, 110)
    assert c.execute("SELECT old_close,new_close,reason FROM price_history_fix_backup").fetchone() == (10, 11, "unmarked value → KRX official (PRICEFIX3)")


def test_main_refuses_without_token(tmp_path, monkeypatch):
    monkeypatch.delenv("OWNER_APPLY_TOKEN", raising=False)
    monkeypatch.setattr(module.argparse.ArgumentParser, "parse_args", lambda self: type("A", (), {"repair_from_list": str(list_file(tmp_path)), "apply": True, "dry_run": False})())
    assert module.main() == 2


def add_row(c, code, day, pg, krx):
    c.execute("INSERT INTO price_history VALUES (?,?,?,?,?,?,?)", (code, day, *pg))
    c.execute("INSERT INTO stock_price_daily VALUES (?,?,?,?,?,?,?)", (code, day.replace('-', ''), *krx))


def test_halted_bar_uses_positive_krx_ohlc(tmp_path):
    c = db(); c.execute("DELETE FROM price_history"); c.execute("DELETE FROM stock_price_daily")
    add_row(c, 'H', '2026-11-20', (100, 100, 100, 100, 0), (101, 103, 99, 102, 0))
    p = tmp_path / 'halted.csv'; p.write_text('stock_code,date,close\nH,2026-11-20,100\n')
    planned = module.repair_from_list(c, p, False)
    assert planned[0][3][:4] == (101, 103, 99, 102)


def test_invalid_bar_is_refused(tmp_path, capsys):
    c = db(); c.execute("DELETE FROM price_history"); c.execute("DELETE FROM stock_price_daily")
    add_row(c, 'I', '2026-11-20', (100, 100, 100, 100, 0), (90, 95, 99, 92, 0))
    p = tmp_path / 'invalid.csv'; p.write_text('stock_code,date,close\nI,2026-11-20,100\n')
    assert module.repair_from_list(c, p, False) == []
    assert 'invalid bar' in capsys.readouterr().out


def test_large_change_refused_without_neighbour_agreement(tmp_path, capsys):
    c = db(); c.execute("DELETE FROM price_history"); c.execute("DELETE FROM stock_price_daily")
    add_row(c, 'L', '2026-11-20', (100, 110, 90, 100, 10), (140, 145, 135, 140, 10))
    p = tmp_path / 'large.csv'; p.write_text('stock_code,date,close\nL,2026-11-20,100\n')
    assert module.repair_from_list(c, p, False) == []
    assert 'large change' in capsys.readouterr().out


def test_large_change_allowed_with_two_agreeing_neighbours(tmp_path):
    c = db(); c.execute("DELETE FROM price_history"); c.execute("DELETE FROM stock_price_daily")
    add_row(c, 'N', '2026-11-20', (100, 110, 90, 100, 10), (140, 145, 135, 140, 10))
    add_row(c, 'N', '2026-11-19', (140, 145, 135, 140, 10), (140, 145, 135, 140, 10))
    add_row(c, 'N', '2026-11-21', (140, 145, 135, 140, 10), (140, 145, 135, 140, 10))
    p = tmp_path / 'allowed.csv'; p.write_text('stock_code,date,close\nN,2026-11-20,100\n')
    assert len(module.repair_from_list(c, p, False)) == 1

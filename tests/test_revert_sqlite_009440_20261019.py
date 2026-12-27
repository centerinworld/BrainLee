import importlib.util
import sqlite3
from pathlib import Path


SCRIPT = Path(__file__).parents[1] / "scripts/fix/revert_sqlite_009440_20261019.py"
spec = importlib.util.spec_from_file_location("revert_sqlite_009440", SCRIPT)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)


def _make_db(path: Path, canonical_value=-4_984_549_580.0):
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE financial_data (
          id INTEGER PRIMARY KEY, stock_code TEXT, year INTEGER, quarter INTEGER,
          is_annual INTEGER, report_type TEXT, net_income REAL
        );
        CREATE TABLE canonical_financial_data (
          id INTEGER PRIMARY KEY, stock_code TEXT, year INTEGER, quarter INTEGER,
          is_annual INTEGER, report_type TEXT, net_income REAL, source_row_id INTEGER
        );
        CREATE TABLE backup_009440 (
          id INTEGER PRIMARY KEY, stock_code TEXT, year INTEGER, quarter INTEGER,
          is_annual INTEGER, report_type TEXT, net_income REAL
        );
        """
    )
    identity = (35291, "009440", 2024, 0, 1, "CFS")
    con.execute("INSERT INTO financial_data VALUES (?, ?, ?, ?, ?, ?, ?)", (*identity, -4_984_549_580.0))
    con.execute("INSERT INTO canonical_financial_data VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (1, "009440", 2024, 0, 1, "CFS", canonical_value, 35291))
    con.execute("INSERT INTO backup_009440 VALUES (?, ?, ?, ?, ?, ?, ?)", (35291, "009440", 2024, 0, 1, "CFS", 42_173_000_000.0))
    con.commit()
    con.close()


def _run(db: Path, *args):
    return mod.main(["--db", str(db), "--backup-table", "backup_009440", *args])


def test_dry_run_is_read_only(tmp_path):
    db = tmp_path / "stock.db"
    _make_db(db)
    assert _run(db) == 0
    con = sqlite3.connect(db)
    assert con.execute("SELECT net_income FROM financial_data WHERE id=35291").fetchone()[0] == -4_984_549_580.0
    assert con.execute("SELECT name FROM sqlite_master WHERE name LIKE 'audit_009440_restore%'").fetchone() is None


def test_apply_requires_approval(tmp_path):
    db = tmp_path / "stock.db"
    _make_db(db)
    assert _run(db, "--apply") == 2


def test_apply_audits_and_reads_back(tmp_path):
    db = tmp_path / "stock.db"
    _make_db(db)
    assert _run(db, "--apply", "--approval-ref", "review-20261019") == 0
    con = sqlite3.connect(db)
    assert con.execute("SELECT net_income FROM financial_data WHERE id=35291").fetchone()[0] == 42_173_000_000.0
    assert con.execute("SELECT net_income FROM canonical_financial_data WHERE id=1").fetchone()[0] == 42_173_000_000.0
    assert con.execute("SELECT COUNT(*) FROM audit_009440_restore_20261019").fetchone()[0] == 1
    assert con.execute("SELECT approved_basis FROM audit_009440_restore_20261019").fetchone()[0] == "review-20261019"


def test_second_apply_is_idempotent(tmp_path):
    db = tmp_path / "stock.db"
    _make_db(db)
    assert _run(db, "--apply", "--approval-ref", "review-20261019") == 0
    assert _run(db, "--apply", "--approval-ref", "review-20261019-second") == 0
    con = sqlite3.connect(db)
    assert con.execute("SELECT COUNT(*) FROM audit_009440_restore_20261019").fetchone()[0] == 1


def test_unexpected_canonical_value_aborts_without_write(tmp_path):
    db = tmp_path / "stock.db"
    _make_db(db, canonical_value=123.0)
    assert _run(db, "--apply", "--approval-ref", "review-20261019") == 1
    con = sqlite3.connect(db)
    assert con.execute("SELECT net_income FROM financial_data WHERE id=35291").fetchone()[0] == -4_984_549_580.0

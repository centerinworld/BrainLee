import sqlite3

import pytest
from scripts import convert_cf_cumulative_to_quarterly as converter

from scripts.convert_cf_cumulative_to_quarterly import (
    CONVERSION_COLS,
    limit_conversion_plan,
    _record_conversion_log,
    step_1_backup,
)


def test_generic_converter_does_not_derive_capex_q_from_policy_variant_capex():
    assert CONVERSION_COLS == ["operating_cf", "investing_cf", "financing_cf"]
    assert "capex" not in CONVERSION_COLS


def test_limit_caps_total_update_rows_in_stable_category_order():
    plan = {"quarter_updates": list(range(3)), "q4_source_updates": list(range(2)), "q1_standalone": list(range(2))}
    limited = limit_conversion_plan(plan, 4)
    assert limited["quarter_updates"] == [0, 1, 2]
    assert limited["q4_source_updates"] == [0]
    assert limited["q1_standalone"] == []


def test_limit_requires_positive_value():
    with pytest.raises(ValueError, match="positive"):
        limit_conversion_plan({"quarter_updates": [], "q4_source_updates": [], "q1_standalone": []}, 0)


def test_backup_is_unique_and_never_drops_existing_backup(tmp_path):
    db = sqlite3.connect(tmp_path / "backup.db")
    db.execute("CREATE TABLE cash_flow_data (id INTEGER PRIMARY KEY, value REAL)")
    db.execute("INSERT INTO cash_flow_data VALUES (1, 10)")
    first = step_1_backup(db, "cf_conversion_test")
    db.execute("UPDATE cash_flow_data SET value=20 WHERE id=1")
    second = step_1_backup(db, "cf_conversion_test")
    assert first != second
    assert db.execute(f"SELECT value FROM {first}").fetchone()[0] == 10
    assert db.execute(f"SELECT value FROM {second}").fetchone()[0] == 20
    db.close()


def test_fix_log_is_optional_and_records_backup_and_changed_ids(tmp_path):
    db = sqlite3.connect(tmp_path / "fixlog.db")
    db.execute("CREATE TABLE cash_flow_data (id INTEGER PRIMARY KEY, value REAL)")
    db.execute("CREATE TABLE data_fix_log (fixed_at TEXT, table_name TEXT, scope TEXT, "
               "row_count INTEGER, fix_rule TEXT, old_value_summary TEXT, "
               "new_value_summary TEXT, source TEXT, run_id TEXT)")
    backup = step_1_backup(db, "cf_conversion_log_test")
    assert _record_conversion_log(
        db, run_id="cf_conversion_log_test", backup_name=backup,
        changed_row_ids=[3, 8],
    )
    row = db.execute("SELECT table_name, scope, row_count, run_id FROM data_fix_log").fetchone()
    assert row == ("cash_flow_data", f"backup={backup}; changed_row_ids=3,8", 2,
                   "cf_conversion_log_test")
    db.execute("DROP TABLE data_fix_log")
    assert not _record_conversion_log(
        db, run_id="cf_conversion_no_log", backup_name=backup, changed_row_ids=[3]
    )
    db.close()


def test_main_rejects_apply_without_owner_token(monkeypatch, capsys):
    monkeypatch.delenv("OWNER_APPLY_TOKEN", raising=False)
    assert converter.main(["--apply", "--approval-ref", "review-ref"]) == 2
    assert "OWNER_APPLY_TOKEN" in capsys.readouterr().out

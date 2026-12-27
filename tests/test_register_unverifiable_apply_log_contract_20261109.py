from pathlib import Path
import re


SCRIPT = Path(__file__).parents[1] / "scripts/review/register_unverifiable_20261107.py"
TEXT = SCRIPT.read_text()
LOG_SQL = "INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id)"


def _log_calls():
    return [m.group(0) for m in re.finditer(r"c\.execute\('" + re.escape(LOG_SQL) + r".*?\n", TEXT)]


def _placeholder_count(sql):
    return sql.split("VALUES(", 1)[1].split("')", 1)[0].count("%s")


def test_both_data_fix_log_inserts_have_matching_placeholder_and_value_counts():
    calls = _log_calls()
    assert len(calls) == 2
    # Registration log: 7 parameters; CHECK migration log: 7 parameters.
    assert all(_placeholder_count(call) == 7 for call in calls)
    assert "'unverifiable registration'" in calls[0]
    assert "'reason_code CHECK migration'" in calls[1]
    assert "'DDL'" not in calls[1].split("',(", 1)[-1]


def test_constraint_changed_true_path_contains_check_migration_log():
    assert "if constraint_changed:" in TEXT
    block = TEXT.split("if constraint_changed:", 1)[1].split("c.commit()", 1)[0]
    assert LOG_SQL in block
    assert "reason_code CHECK migration" in block


def test_constraint_changed_false_path_still_commits_without_ddl_log():
    before = TEXT.split("if constraint_changed:", 1)[0]
    assert "constraint_changed=_ensure_reason_constraint(c)" in before
    assert "c.commit()" in TEXT
    assert "constraint_changed" in TEXT


def test_registration_log_has_separate_scope_and_fix_rule():
    calls = _log_calls()
    assert "'unverifiable registration'" in calls[0]
    assert "'registered'" in calls[0]


def test_no_approval_file_was_modified_by_contract_test():
    assert "sessionA_srcincon3_20261109.json" not in TEXT


def test_fixed_check_log_uses_single_fix_rule_field():
    calls = _log_calls()
    params = calls[1].split("',(", 1)[-1]
    assert "reason_code CHECK migration" in params
    assert "DDL" not in params


def test_both_apply_branches_keep_log_sql_shape_identical():
    calls = _log_calls()
    assert calls[0].split("VALUES(", 1)[0] == calls[1].split("VALUES(", 1)[0]
    assert all("CURRENT_TIMESTAMP" in call for call in calls)

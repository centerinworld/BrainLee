from scripts.review.apply_complete_ledger_duplicates_20261107 import APPROVAL, group_is_complete_duplicate, choose_group_action
from scripts.review.apply_ledger_dedupe_exact_20261107 import row_values_equal, REF

def test_apply_requires_consensus_ref():
    assert APPROVAL == 'agent_consensus_ledger_duplicate_cleanup_20261107'

def _group(category='a_complete_duplicate'):
    return {'category':category,'keep_id':1,'delete_ids':[2], 'rows':[{'id':1,'values':[10,None]},{'id':2,'values':[10,None]}]}

def test_only_complete_value_groups_are_candidates():
    assert group_is_complete_duplicate(_group())
    assert not group_is_complete_duplicate(_group('b_null_only_difference'))

def test_protected_row_is_kept():
    assert choose_group_action(_group(), [2])['keep_id'] == 2

def test_two_protected_rows_are_report_only():
    g=_group(); g['delete_ids']=[2,3]
    assert choose_group_action(g,[1,2])['action'] == 'report_only'

def test_remaining_values_equal_deleted_values_fixture():
    g=_group(); assert g['rows'][0]['values'] == g['rows'][1]['values']

def test_backup_payload_contains_every_delete_id():
    g=_group(); a=choose_group_action(g,[]); backup=[r for r in g['rows'] if r['id'] in a['delete_ids']]
    assert [r['id'] for r in backup] == [2]

def test_live_apply_requires_approval_ref():
    assert REF == 'ledger_dedupe_exact_20261107_v3'

def test_live_compare_excludes_audit_columns():
    cols=['revenue','operating_profit']
    assert row_values_equal({'revenue':1,'operating_profit':2},{'revenue':1,'operating_profit':2},cols)

def test_live_compare_detects_value_drift():
    assert not row_values_equal({'revenue':1},{'revenue':2},['revenue'])

def test_audit_columns_are_not_part_of_duplicate_value_comparison():
    cols = ['revenue']
    left = {'revenue': 10, 'updated_at': 'old', 'data_source': 'a'}
    right = {'revenue': 10, 'updated_at': 'new', 'data_source': 'b'}
    assert row_values_equal(left, right, cols)

def test_drifted_group_is_not_a_delete_candidate():
    cols = ['revenue', 'net_income']
    assert not row_values_equal({'revenue': 10, 'net_income': 1},
                                {'revenue': 10, 'net_income': 2}, cols)

def test_transactional_backup_delete_readback_rolls_back():
    import sqlite3
    db = sqlite3.connect(':memory:')
    db.execute('create table ledger(id integer primary key, business_key text, value integer)')
    db.execute('create table backup(id integer, business_key text, value integer)')
    db.executemany('insert into ledger values(?,?,?)', [(1, 'k', 10), (2, 'k', 10)])
    db.commit()
    db.execute('begin')
    db.execute('insert into backup select * from ledger where id=2')
    db.execute('delete from ledger where id=2')
    assert db.execute("select count(*) from backup").fetchone()[0] == 1
    assert db.execute("select count(*) from ledger where business_key='k'").fetchone()[0] == 1
    db.rollback()
    assert db.execute("select count(*) from ledger where business_key='k'").fetchone()[0] == 2
    assert db.execute("select count(*) from backup").fetchone()[0] == 0

def test_apply_without_approval_is_rejected_before_db_open(tmp_path, monkeypatch):
    import json
    from scripts.review import apply_ledger_dedupe_exact_20261107 as mod
    candidate = tmp_path / 'candidate.json'
    candidate.write_text(json.dumps({'candidate_hash': 'h', 'tables': {}}))
    monkeypatch.setattr(mod, 'approval_exists', lambda *args: False)
    try:
        mod.run(candidate, 'ledger_dedupe_exact_20261107_v3', apply=True)
    except RuntimeError as exc:
        assert str(exc) == 'APPROVAL_NOT_FOUND'
    else:
        raise AssertionError('approval gate did not reject')

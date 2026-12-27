import json

import pytest

from scripts.review import apply_dedup_delete_20261121 as m


class _Cur:
    def __init__(self, rows=None, rowcount=1):
        self._rows, self.rowcount = rows or [], rowcount

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return self._rows


class _Conn:
    def __init__(self, rows, refs=()):
        self.rows, self.refs = rows, set(refs)

    def execute(self, sql, params=()):
        if sql.startswith('SELECT id,'):
            return _Cur([r for r in self.rows if r[0] in params[0]])
        if 'source_row_id' in sql:
            return _Cur([(1,)] if params[0] in self.refs else [])
        return _Cur()


G = {'table': 'cash_flow_data', 'keep_id': 1, 'delete_ids': [2], 'diff_cols': ['capex']}
ROWS = [(1, '003490', 2016, None, True, 'CFS', 1145144671487.0), (2, '003490', 2016, None, True, 'CFS', 1094768090.0)]


def test_check_group_ok():
    snap = {('cash_flow_data', 2): {'capex': 1094768090.0}}
    assert m.check_group(_Conn(ROWS), G, snap)[0] == '003490'


def test_check_group_blocks_referenced_row():
    with pytest.raises(AssertionError, match='referenced_by'):
        m.check_group(_Conn(ROWS, refs={2}), G, {('cash_flow_data', 2): {'capex': 1094768090.0}})


def test_check_group_blocks_missing_snapshot():
    with pytest.raises(AssertionError, match='snapshot_missing'):
        m.check_group(_Conn(ROWS), G, {})


def test_run_requires_conflicts_snapshot(tmp_path):
    p = tmp_path / 'plan.json'
    p.write_text(json.dumps({'groups': [G]}))
    with pytest.raises(AssertionError, match='conflicts_snapshot_required'):
        m.run(str(p), m.plan_hash([G]), 'x', apply=False, conflicts=None)


def test_check_group_blocks_value_drift():
    with pytest.raises(AssertionError, match='value_drift'):
        m.check_group(_Conn(ROWS), G, {('cash_flow_data', 2): {'capex': 5.0}})


def test_check_group_blocks_key_mismatch():
    rows = [ROWS[0], (2, '003490', 2017, None, True, 'CFS', 1094768090.0)]
    with pytest.raises(AssertionError, match='business_key_mismatch'):
        m.check_group(_Conn(rows), G, {('cash_flow_data', 2): {'capex': 1094768090.0}})


def test_apply_requires_approval(tmp_path, monkeypatch):
    p = tmp_path / 'plan.json'
    p.write_text(json.dumps({'groups': [G]}))
    monkeypatch.setattr(m, 'approval_exists', lambda ref: False)
    monkeypatch.setattr(m, 'connect_primary_db', lambda **k: (_ for _ in ()).throw(AssertionError('DB must not be opened')))
    with pytest.raises(AssertionError, match='approval_not_found'):
        m.run(str(p), m.plan_hash([G]), 'x', apply=True, conflicts=str(p))

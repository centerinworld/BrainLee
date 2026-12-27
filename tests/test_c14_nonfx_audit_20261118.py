import importlib.util
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "review"))
spec = importlib.util.spec_from_file_location("c14_audit", ROOT / "scripts/review/audit_depreciation_outliers_20261021.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def test_frozen_input_is_exactly_41_non_fx_unique_keys():
    import json
    rows = [r for r in json.loads(audit.FROZEN_INPUT.read_text())['rows'] if r.get('classification') == 'UNVERIFIED']
    keys = {int(r['row_id']) for r in rows}
    assert len(rows) == len(keys) == 41


def test_fnguide_query_keeps_cfs_ofs_and_period_contract():
    class C:
        def execute(self, sql, args):
            assert "report_type=?" in sql and "field='depreciation'" in sql
            assert args == ('000001', 2023, 4, 'CFS')
            return self
        def fetchone(self):
            return (100.0, 100.0, 'wcomp_raw', '2026-11-18', 'FS-2026-10-03', '확정(2소스)', None)
    got = audit.fnguide_evidence(C(), '000001', 2023, 4, 'CFS')
    assert got['fnguide_consol_typ'] == 'CFS'
    assert got['fnguide_period_rule'].startswith('quarter=3-month')


def test_document_parse_errors_are_explicit(monkeypatch, tmp_path):
    bad = tmp_path / 'bad.zip'
    bad.write_bytes(b'not-a-zip')
    monkeypatch.setattr(audit, 'glob', type('G', (), {'glob': staticmethod(lambda _: [str(bad)])}))
    monkeypatch.setattr(audit, 'load_main', lambda _: (_ for _ in ()).throw(ValueError('bad document')))
    got = audit.document_note_evidence('000001', 2023, 'CFS')
    assert got['doc_note_value'] is None
    assert got['doc_note_error'].startswith('document_parse_error:ValueError')

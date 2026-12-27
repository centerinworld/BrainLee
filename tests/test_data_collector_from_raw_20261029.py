import gzip, json
import data_collector
import fin_norm

def _collector(monkeypatch, tmp_path):
    monkeypatch.setattr(fin_norm, 'RAW_DART', tmp_path)
    monkeypatch.setattr(fin_norm, 'dart_key_for_fiscal', lambda c,y,q:(y,q))
    obj=object.__new__(data_collector.DataCollector)
    obj.dart=None; obj._fn_collected=set()
    obj._get_latest_disclosed_quarter=lambda:(2026,2)
    obj._financial_exists=lambda *a,**k:False
    return obj

def test_from_raw_plans_cfs_ofs_without_dart_or_db_write(monkeypatch, tmp_path):
    obj=_collector(monkeypatch,tmp_path)
    for fs in ('CFS','OFS'):
        p=tmp_path/'000080'/f'2026_2_{fs}.json.gz';p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(gzip.compress(json.dumps([{'account_id':'x'}]).encode()))
    assert {x['report_type'] for x in obj.collect_fundamentals('000080',dry_run=True,from_raw=True,raw_year=2026,raw_quarter=2)} == {'CFS','OFS'}

def test_from_raw_missing_is_reported(monkeypatch,tmp_path):
    obj=_collector(monkeypatch,tmp_path)
    plan=obj.collect_fundamentals('000080',dry_run=True,from_raw=True,raw_year=2026,raw_quarter=2)
    assert any(x.get('status')=='RAW_MISSING' for x in plan)

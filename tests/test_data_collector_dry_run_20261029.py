import json
import gzip
import pandas as pd
import data_collector
import fin_norm

def test_raw_cache_is_non_overwriting(tmp_path, monkeypatch):
    monkeypatch.setattr(fin_norm, 'RAW_DART', tmp_path)
    monkeypatch.setattr(fin_norm, 'dart_key_for_fiscal', lambda c,y,q:(y,q))
    rows=[{'account_id':'x','thstrm_amount':'1'}]
    assert data_collector.DataCollector._save_dart_raw_response('000080',2026,3,'OFS',rows)
    assert not data_collector.DataCollector._save_dart_raw_response('000080',2026,3,'OFS',[{'x':2}])
    p=next(tmp_path.rglob('*_OFS.json.gz'))
    assert json.loads(gzip.decompress(p.read_bytes())) == rows

def test_account_id_priority_and_report_type(monkeypatch):
    sent={}
    class Resp:
        def raise_for_status(self): pass
    monkeypatch.setattr(data_collector.httpx,'post',lambda *a,**k:(sent.update(k['json']) or Resp()))
    monkeypatch.setattr(data_collector.fin_truth, 'source_currency', lambda *a: 'KRW')
    obj=object.__new__(data_collector.DataCollector);obj.base_url='http://test';obj._fn_collected=set()
    df=pd.DataFrame([{'account_id':'ifrs-full_ProfitLoss','account_nm':'당기순이익','thstrm_amount':'100'}, {'account_id':'ifrs-full_ProfitLossAttributableToOwnersOfParent','account_nm':'지배','thstrm_amount':'90'}])
    obj._save_financial_data('000080',2026,3,False,df,report_type='CFS')
    assert sent['report_type']=='CFS' and sent['net_income']==90.0


def test_save_financial_data_uses_fin_truth_for_krw_path(monkeypatch):
    sent = {}
    class Resp:
        def raise_for_status(self): pass
    monkeypatch.setattr(data_collector.httpx, 'post', lambda *a, **k: (sent.update(k['json']) or Resp()))
    monkeypatch.setattr(data_collector.fin_truth, 'source_currency', lambda *a: 'KRW')
    obj = object.__new__(data_collector.DataCollector); obj.base_url = 'http://test'; obj._fn_collected=set()
    df = pd.DataFrame([{'account_id':'ifrs-full_Assets','account_nm':'자산총계','thstrm_amount':'123'}])
    obj._save_financial_data('000080', 2026, 2, False, df, report_type='OFS')
    assert sent['report_type'] == 'OFS' and sent['total_assets'] == 123.0


def test_save_financial_data_fx_branch_reaches_fin_truth(monkeypatch):
    import sys, types
    class Resp:
        def raise_for_status(self): pass
    monkeypatch.setattr(data_collector.httpx, 'post', lambda *a, **k: Resp())
    monkeypatch.setattr(data_collector.fin_truth, 'source_currency', lambda *a: 'USD')
    class Conn:
        class Result:
            def fetchone(self): return None
        def execute(self, *a): return self.Result()
        def close(self): pass
    class Lock:
        def __enter__(self): return self
        def __exit__(self, *a): pass
    fx = types.SimpleNamespace(
        prepare_fx_payload=lambda code, year, quarter, fs, m, fgv: (m, False),
        fx_advisory_lock=lambda conn: Lock(),
    )
    monkeypatch.setitem(sys.modules, 'fx_daily_ingest', fx)
    import db_compat
    monkeypatch.setattr(db_compat, 'connect_primary_db', lambda **k: Conn())
    obj = object.__new__(data_collector.DataCollector); obj.base_url = 'http://test'; obj._fn_collected=set()
    df = pd.DataFrame([{'account_id':'ifrs-full_Assets','account_nm':'자산총계','thstrm_amount':'123'}])
    obj._save_financial_data('900340', 2026, 2, False, df, report_type='CFS')

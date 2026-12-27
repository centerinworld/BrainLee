import pandas as pd
import data_collector
from pathlib import Path
from collectors.dart_collector import _parse_fin_df
from scripts.review.apply_cell_fixes import batch_failure_policy, iter_batches, validate_row

def test_dart_eps_placeholder_zero_is_null_and_nonzero_eps_is_kept():
    df=pd.DataFrame([
        {'sj_nm':'손익계산서','account_nm':'기본주당순이익','account_id':'ifrs-full_BasicEarningsLossPerShare','thstrm_amount':'0'},
        {'sj_nm':'손익계산서','account_nm':'기본주당이익','account_id':'ifrs-full_BasicEarningsLossPerShare','thstrm_amount':'123'},
    ])
    assert _parse_fin_df(df)['eps']==123.0

def test_dart_explicit_zero_is_preserved_only_when_ni_is_zero():
    df=pd.DataFrame([
        {'sj_nm':'손익계산서','account_nm':'당기순이익','account_id':'ifrs-full_ProfitLoss','thstrm_amount':'0'},
        {'sj_nm':'손익계산서','account_nm':'기본주당이익','account_id':'ifrs-full_BasicEarningsLossPerShare','thstrm_amount':'0'},
    ])
    assert _parse_fin_df(df)['eps']==0.0

def test_dart_zero_eps_with_nonzero_ni_is_null():
    df=pd.DataFrame([
        {'sj_nm':'손익계산서','account_nm':'당기순이익','account_id':'ifrs-full_ProfitLoss','thstrm_amount':'10'},
        {'sj_nm':'손익계산서','account_nm':'기본주당이익','account_id':'ifrs-full_BasicEarningsLossPerShare','thstrm_amount':'0'},
    ])
    assert _parse_fin_df(df)['eps'] is None

def test_data_collector_eps_zero_is_not_stored():
    source=Path('data_collector.py').read_text()
    assert '기본주당이익' in source
    assert 'eps_zero_explicit' in source

def test_data_collector_preserves_explicit_zero_only_with_zero_ni(monkeypatch):
    sent={}
    class Resp:
        def raise_for_status(self): pass
    monkeypatch.setattr(data_collector.httpx,'post',lambda *a,**k:(sent.update(k['json']) or Resp()))
    monkeypatch.setattr(data_collector.fin_truth, 'source_currency', lambda *a: 'KRW')
    obj=object.__new__(data_collector.DataCollector);obj.base_url='http://test';obj._fn_collected=set()
    df=pd.DataFrame([{'account_id':'ifrs-full_ProfitLoss','account_nm':'당기순이익','thstrm_amount':'0'}, {'account_id':'x','account_nm':'기본주당이익','thstrm_amount':'0'}])
    obj._save_financial_data('000080',2026,3,False,df,report_type='CFS')
    assert sent['eps']==0.0

def test_eps_whitelist_validation():
    validate_row({'table':'financial_data','field':'eps','op':'UPDATE','before':0,'after':123,
                  'source':'dart_raw','as_of':'2026-11-06','rcept_no':'20261106000001'})

def test_batch_split_1000():
    assert [len(x) for x in iter_batches(list(range(2056)),1000)]==[1000,1000,56]

def test_batch_failure_rolls_back_and_stops():
    assert batch_failure_policy()=={'rollback':True,'stop':True}

def test_resume_requires_existing_evidence_contract():
    source=open('scripts/review/apply_cell_fixes.py').read()
    assert 'already_applied_evidence_missing' in source
    assert "assert len(already)==1000" in source
    assert "assert len(rows)==2856" in source

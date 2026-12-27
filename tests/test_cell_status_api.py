from routes import cell_status

def test_actual_db_900310_has_two_unverifiable_rows():
    rows=cell_status.cell_status('900310')
    target=[r for r in rows if r['year']==2025 and r['quarter']==4 and r['report_type']=='CFS' and r['field'] in {'net_income','revenue'}]
    assert {r['field'] for r in target}=={'net_income','revenue'}
    for r in target:
        assert r['status']=='unverifiable' and r['reason_code']=='UNVERIFIABLE_FX_BASIS'
        assert r['reason_label']=='환율 환산 방식 차이로 검증 불가' and r['approved_basis']
        assert r['approval_ref']=='agent_consensus_20261107_unverifiable_20261107_v6b'
        assert r['run_id'] and r['db_value'] is not None and r['fnguide_value'] is not None
        assert r['policy_value'] is not None and r['raw_amount'] is not None and r['currency']=='CNY'

def test_actual_db_024890_capex_exception_has_evidence():
    rows=cell_status.cell_status('024890')
    r=next(x for x in rows if (x['year'],x['quarter'],x['report_type'],x['field'])==(2025,4,'CFS','capex'))
    assert r['status']=='exception' and r['reason_code']=='FNGUIDE_ONLY_DIFF'
    assert r['reason_label']=='FnGuide와 정의 차이(원문 = DB)'
    assert r['approved_basis']=='D-1 조건부 승인(사용자 10-09)'
    assert r['approval_ref']=='agent_consensus_20261107_capex_d1_exception_20261107_v5'
    assert r['run_id']=='generic_exception_05d5bd6188df' and r['db_value'] is not None and r['fnguide_value'] is not None

def test_missing_code_returns_empty():
    assert cell_status.cell_status('000000')==[]

def test_missing_status_tables_return_empty(monkeypatch):
    class Missing:
        def execute(self,*args): raise RuntimeError('relation "financial_field_exception" does not exist')
        def close(self): pass
    monkeypatch.setattr(cell_status,'connect_primary_db',lambda **kwargs: Missing())
    assert cell_status.cell_status('900310')==[]

def test_all_live_exception_reason_codes_have_labels():
    conn=cell_status.connect_primary_db(readonly=True,timeout=30)
    try: codes={r[0] for r in conn.execute('select distinct reason_code from financial_field_exception').fetchall()}
    finally: conn.close()
    assert codes <= set(cell_status.LABELS)

#!/usr/bin/env python3
"""Read-only residual IS/BS and CF audit for Session A."""
import csv, gzip, hashlib, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
import fin_truth, fin_norm

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / 'research_outputs/baseline_keys_B20261009.csv'
ISBS_OUT = ROOT / 'research_outputs/sessionA_isbs_residual7_20261107.json'
CF_OUT = ROOT / 'research_outputs/sessionA_cf_residual5_20261107.json'
RESIDUAL12_OUT = ROOT / 'research_outputs/sessionA_residual12_v3_20261107.json'
FIELDS = {'revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity'}
CF_CASES = [
 ('900070',2025,3,'operating_cf_q'), ('900310',2025,3,'operating_cf_q'),
 ('900310',2025,4,'investing_cf_q'), ('900310',2025,4,'financing_cf_q'),
 ('950220',2025,4,'financing_cf_q')]

def tol(a,b): return abs(float(a)-float(b)) <= max(2_000_000, abs(float(b))*0.01)
def close1(a,b): return a is not None and b is not None and abs(float(a)-float(b)) <= 1.0
def fx(code,y,q):
    c=fin_truth.source_currency(code,y,0 if q in (0,4) else q,'CFS')
    return c, (1.0 if c=='KRW' else fin_truth.fx_end(c,y,q,code=code))

def avg_fx(code,y,q):
    c=fin_truth.source_currency(code,y,0 if q in (0,4) else q,'CFS')
    if c=='KRW': return c,1.0
    s=fin_truth._fx_rates().get('JPY100' if c=='JPY' else c)
    if s is None: return c,None
    return c,fin_truth.avg(s,y,0 if q in (0,4) else q)

def isbs(c):
    base={tuple(r) for r in csv.reader(BASE.open()) if r and r[0] != 'stock_code'}
    exc={tuple(map(str,r)) for r in c.execute('select stock_code,year,quarter,report_type,field from financial_field_exception').fetchall()}
    rows=[]
    for r in json.load(open(ROOT/'research_outputs/fiscal_scope_dryrun_20261107_baseline_dryrun.json'))['rows']:
        k=tuple(str(x) for x in r[:5])
        if k in base and k not in exc and r[4] in FIELDS and r[8] not in ('확정(3소스)','확정(2소스)'):
            rows.append(r)
    assert len(rows)==7, len(rows)
    out=[]
    for r in rows:
        code,y,q,fs,f,db,fg,nav=r[:8]
        kind=fin_truth.financial_column_kind({'quarter':q,'is_annual':q==0},f)
        expected=fin_truth.expected_financial_fnguide_basis(code,y,q,fs,f,kind)
        ccy=fin_truth.source_currency(code,y,0 if q in (0,4) else q,fs)
        trial={}
        # For foreign Q4 cells, make the missing-value reason auditable by
        # recomputing D-6 from the raw annual and Q3 YTD inputs.  This is
        # diagnostic only; no value is written and no FnGuide value is used.
        if q==4 and f in {'revenue','operating_profit','net_income'}:
            raw_a=fin_norm.raw(str(code),int(y),0,fs,f)
            raw_3=fin_norm.raw(str(code),int(y),3,fs,f)
            ccy0,r0=fx(code,y,0); ccy3,r3=fx(code,y,3)
            trial={'raw_annual':raw_a,'raw_q3_ytd':raw_3,'annual_rate':r0,'q3_rate':r3,
                   'direct_foreign_difference_rate_q4':None if raw_a is None or raw_3 is None or r0 is None else (raw_a-raw_3)*r0,
                   'cumulative_each_period_rate_difference':None if raw_a is None or raw_3 is None or r0 is None or r3 is None else raw_a*r0-raw_3*r3,
                   'rate_keys':['annual_period_end','q3_period_end']}
            if expected is None and trial['direct_foreign_difference_rate_q4'] is not None:
                expected=trial['direct_foreign_difference_rate_q4']; reason='EXPECTED_NONE_RECONSTRUCTED_D6'
        if expected is None: cls='검증 불가'; reason='EXPECTED_NONE'
        elif ccy and ccy!='KRW': cls='검증 불가'; reason='FX_BASIS'
        elif db is not None and tol(db,expected) and fg is not None and not tol(fg,expected): cls='D-1 예외'; reason='FNGUIDE_ONLY_DIFF'
        elif db is not None and not tol(db,expected) and (fg is None or tol(fg,expected)):
            cls='정정 후보'; reason='DB_POLICY_MISMATCH'
        else: cls='검증 불가'; reason='ACCOUNT_NOT_DISCLOSED' if expected is None else 'UNEXPLAINED'
        out.append({'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':f,'db_value':db,'fnguide_value':fg,'naver_value':nav,'kind':kind,'expected_policy_value':expected,'currency':ccy,'trial_modes':trial,'classification':cls,'reason_code':reason,'source':'fin_truth.expected_financial_fnguide_basis','candidate':({'row_id':None,'table':'financial_data','field':f,'op':'UPDATE','before':db,'after':expected,'source':'dart_raw','as_of':'2026-11-07'} if cls=='정정 후보' else None)})
    assert len(out)==7
    return {'read_only':True,'baseline':'field_verif_20261107_222523','rows':out,'counts':{k:sum(x['classification']==k for x in out) for k in ('정정 후보','D-1 예외','검증 불가')}}

def cf(c):
    official={tuple(x['key']):x.get('fnguide') for x in json.load(open(ROOT/'research_outputs/kpi_residual_keys_fx_only_20261107.json'))['keys']}
    out=[]
    for code,y,q,fq in CF_CASES:
        f=fq[:-2] if fq.endswith('_q') else fq
        # Production raw CF path: annual q0, Q3 YTD q3, and q2 YTD when needed.
        ann=fin_truth._raw_cf(code,y,0,'CFS',f,with_meta=True)
        q3=fin_truth._raw_cf(code,y,3,'CFS',f,with_meta=True)
        q2=fin_truth._raw_cf(code,y,2,'CFS',f,with_meta=True)
        ccy, r3=fx(code,y,3); _, r2=fx(code,y,2); _, r0=fx(code,y,0); _, r4=fx(code,y,4)
        _, m3=avg_fx(code,y,3); _, m2=avg_fx(code,y,2); _, m0=avg_fx(code,y,0); _, m4=avg_fx(code,y,4)
        a=ann.get('value') if ann else None; v3=q3.get('value') if q3 else None; v2=q2.get('value') if q2 else None
        if q==3:
            direct_raw=None if v3 is None or v2 is None else v3-v2
            direct=None if direct_raw is None or r3 is None else direct_raw*r3
            alt=None if v3 is None or v2 is None or r3 is None or r2 is None else v3*r3-v2*r2
            direct_avg=None if direct_raw is None or m3 is None else direct_raw*m3
            cum_avg=None if v3 is None or v2 is None or m3 is None or m2 is None else v3*m3-v2*m2
            annual_half=(None if v3 is None or v2 is None or m0 is None or m2 is None else v3*m0-v2*m2)
            formula='direct=(Q3 YTD-Q2 YTD)*Q3 end; b=Q3 YTD*Q3 end-Q2 YTD*Q2 end; a/c use period/annual averages'
            rate_keys=['2025Q3_end','2025Q2_end']
        else:
            direct_raw=None if a is None or v3 is None else a-v3
            direct=None if direct_raw is None or r4 is None else direct_raw*r4
            alt=None if a is None or v3 is None or r0 is None or r3 is None else a*r0-v3*r3
            direct_avg=None if direct_raw is None or m4 is None else direct_raw*m4
            cum_avg=None if a is None or v3 is None or m0 is None or m3 is None else a*m0-v3*m3
            annual_half=None if a is None or v3 is None or m0 is None or m2 is None else a*m0-v3*m2
            formula='direct=(annual-Q3 YTD)*Q4 end; b=annual*annual end-Q3 YTD*Q3 end; a/c use averages'
            rate_keys=['2025_annual_end/annual_policy','2025Q3_end']
        row=c.execute(f"select id,{fq} from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type='CFS' and is_annual=%s order by id desc limit 1",(code,y,q,q==0)).fetchone()
        db=row[1] if row else None
        fg=official.get((code,y,q,'CFS',f))
        trials={'direct_3m_end':direct,'cumulative_end_difference':alt,'direct_3m_average':direct_avg,'cumulative_average_difference':cum_avg,'annual_or_half_average':annual_half}
        matches=[k for k,v in trials.items() if close1(v,fg)] if fg is not None else []
        if matches: cls='FX_BASIS'
        elif close1(db,direct): cls='FX_UNEXPLAINED'
        else: cls='UNMATCHED_OR_HOLD'
        out.append({'stock_code':code,'year':y,'quarter':q,'report_type':'CFS','field':fq,'db_value':db,'fnguide_value':fg,'currency':ccy,'raw':{'annual':a,'q3_ytd':v3,'q2_ytd':v2},'rates':{'q3_end':r3,'q2_end':r2,'annual':r0,'q4_end':r4,'q3_avg':m3,'q2_avg':m2,'annual_avg':m0,'q4_avg':m4,'keys':rate_keys,'source':'fin_truth.fx_end / fin_truth.avg / fin_truth._fx_rates'},'trial_values':trials,'fnguide_matching_methods':matches,'formula':formula,'classification':cls,'sign_note':'D-6 sign retained; 950220 financing_cf_q is negative in DB and must not be sign-flipped'})
    assert len(out)==5
    return {'read_only':True,'cases':out,'counts':{k:sum(x['classification']==k for x in out) for k in ('FX_BASIS','FX_UNEXPLAINED','DB_OPERATING_POLICY','UNMATCHED_OR_HOLD')}}

def main():
    c=connect_primary_db(readonly=True,timeout=900)
    a=isbs(c); b=cf(c); c.close()
    ISBS_OUT.write_text(json.dumps(a,ensure_ascii=False,indent=2)+'\n')
    CF_OUT.write_text(json.dumps(b,ensure_ascii=False,indent=2)+'\n')
    residual12={'read_only':True,'db_writes':0,'isbs':a,'cf':b,'note':'FnGuide values are taken from the official residual key/baseline when present; absent values remain null and are not inferred. Foreign Q4 trial modes are recorded without changing the production policy.'}
    RESIDUAL12_OUT.write_text(json.dumps(residual12,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'isbs':a['counts'],'cf':b['counts'],'db_writes':0,'artifacts':[str(ISBS_OUT),str(CF_OUT),str(RESIDUAL12_OUT)]},ensure_ascii=False))
if __name__=='__main__': main()

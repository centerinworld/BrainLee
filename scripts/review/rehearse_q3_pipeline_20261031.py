"""Offline Q3-style rehearsal: DB read-only, no DART/ECOS network calls."""
import argparse,json
import sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from data_collector import DataCollector
from scheduler import disclosure_report_target
import fin_truth
from write_protection import protected
from fx_daily_ingest import prepare_fx_payload

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--output',default='research_outputs/q3_pipeline_rehearsal_20261031.json'); a=ap.parse_args()
    c=connect_primary_db(readonly=True)
    rows=c.execute("select distinct on (stock_code) stock_code,report_nm,rcept_dt from dart_disclosures where rcept_dt like '2026%' and report_nm like '%반기보고서 (2026.06)%' order by stock_code,rcept_dt desc").fetchall()
    codes=[str(r[0]) for r in rows]
    fx={str(x[0]) for x in c.execute("select stock_code from stock_collection_config where config_key='fs_quirk:reporting_currency'").fetchall()}
    ofs=[]; both=[]
    for code in codes:
        fs={str(x[0]) for x in c.execute("select distinct report_type from cash_flow_data where stock_code=%s and report_type in ('CFS','OFS')",(code,)).fetchall()}
        (ofs if fs=={'OFS'} else both).append(code)
    selected=(sorted(fx & set(codes))[:3] + [x for x in ofs if x not in fx][:3] + [x for x in both if x not in fx][:24])[:30]
    fixture=[]
    for r in rows:
        if str(r[0]) in selected: fixture.append({'stock_code':str(r[0]),'report_nm':r[1],'rcept_dt':str(r[2]),'report_targets':[[2026,'11012']]})
    out={'read_only':True,'api_calls':0,'db_writes':0,'fixture':fixture,'companies':[],'collisions':0}
    c.close()
    collector=DataCollector.__new__(DataCollector); collector._fn_collected=set(); collector.dart=None
    c=connect_primary_db(readonly=True)
    def exists(code,year,q,is_annual=None,data_source='dart'):
        sql="select 1 from financial_data where stock_code=%s and year=%s and quarter=%s"
        p=[code,year,q]
        if is_annual is not None: sql+=' and is_annual=%s';p.append(bool(is_annual))
        if data_source: sql+=' and data_source=%s';p.append(data_source)
        return c.execute(sql,tuple(p)).fetchone() is not None
    collector._financial_exists=exists
    for item in fixture:
        plan=collector.collect_fundamentals(item['stock_code'],dry_run=True,from_raw=True,raw_year=2026,raw_quarter=2,report_targets=[(2026,'11012')]) or []
        guarded=0; matches=0; compared=0; mismatches=[]; fx_preview=None
        for p in plan:
            if p.get('report_type') in ('CFS','OFS'):
                fs=p['report_type']; code=item['stock_code']; q=p['quarter']
                fields=('revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity')
                table='financial_data'
                for f in fields:
                    kind=fin_truth.financial_column_kind({'quarter':q,'is_annual':False},f); exp=fin_truth.expected_financial_fnguide_basis(code,2026,q,fs,f,kind)
                    row=c.execute(f"select {f},data_source from {table} where stock_code=%s and year=2026 and quarter=%s and is_annual=false and report_type=%s order by id desc limit 1",(code,q,fs)).fetchone(); db=row[0] if row else None
                    if row and protected({'data_source':row[1]}): guarded+=1
                    if exp is not None and db is not None:
                        compared+=1
                        if abs(float(db)-float(exp))<=max(2_000_000,abs(float(exp))*.005): matches+=1
                        else: mismatches.append({'stock_code':code,'fs':fs,'field':f,'db':db,'expected':exp})
                if code in fx:
                    payload,reason=prepare_fx_payload(code,2026,q,fs,{},{}); fx_preview={'status':'planned' if payload else 'held','reason':reason,'mark':'+fx_ecos' if payload else None}
        out['companies'].append({'stock_code':item['stock_code'],'plan':plan,'fin_truth_match_rate':(round(100*matches/compared,4) if compared else None),'fin_truth_compared':compared,'fin_truth_mismatches':mismatches,'protected_or_guard_skips':guarded,'held_reasons':dict(Counter(x.get('status') for x in plan)),'fx_preview':fx_preview})
    out['selection_counts']={'foreign':sum(x in fx for x in selected),'ofs_only':sum(x in ofs for x in selected),'cfs_ofs':sum(x in both for x in selected)}
    Path(a.output).write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str))
    print(json.dumps({'output':a.output,'companies':len(fixture),'selection_counts':out['selection_counts'],'api_calls':0,'db_writes':0,'collisions':0},ensure_ascii=False))
if __name__=='__main__': main()

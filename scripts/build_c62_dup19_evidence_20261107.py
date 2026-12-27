#!/usr/bin/env python3
import gzip, json, re, sys
from pathlib import Path
from collections import defaultdict
ROOT=Path(__file__).resolve().parents[1]; OUT=ROOT/'research_outputs/sessionC_dup19_evidence_20261107.json'; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_norm

FIELDS=['revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity']
def raw_rows(code,y,q,fs):
    p=fin_norm.RAW_DART/str(code)/f'{y}_{q}_{fs}.json.gz'
    if not p.exists(): return {'path':str(p),'exists':False,'rows':[]}
    try: payload=gzip.decompress(p.read_bytes())
    except gzip.BadGzipFile: payload=p.read_bytes()
    return {'path':str(p),'exists':True,'rows':json.loads(payload)}
def evidence(code,y,q,fs,field):
    # Record both current thstrm and, for the pre-2023 annual policy window,
    # the next filing's comparative value; no policy conclusion is made here.
    files=[(y,0,'thstrm_amount')]
    if q not in (None,0): files=[(y,int(q),'thstrm_amount')]
    if q in (None,0) and int(y)<=2022: files.append((int(y)+1,0,'frmtrm_amount'))
    out=[]
    for yy,qq,col in files:
        rr=raw_rows(code,yy,qq,fs); hits=[]
        wanted=fin_norm.dart_key(field,fs)
        for r in rr['rows']:
            aid=str(r.get('account_id') or '')
            nm=str(r.get('account_nm') or '')
            # account_id is preferred; the label is retained for auditability.
            if aid==wanted or (field=='revenue' and '매출' in nm) or (field=='operating_profit' and '영업이익' in nm) or (field=='net_income' and ('당기순이익' in nm or '지배주주' in nm)) or (field=='total_assets' and nm=='자산총계') or (field=='total_liabilities' and nm=='부채총계') or (field=='total_equity' and nm=='자본총계'):
                hits.append({'account_id':aid or None,'account_nm':nm,'column':col,'amount':r.get(col),'rcept_no':r.get('rcept_no')})
        out.append({'path':rr['path'],'exists':rr['exists'],'period_year':yy,'period_quarter':qq,'column':col,'matches':hits})
    return out
def main():
    prior=json.loads((ROOT/'research_outputs/sessionC_screen_dup_impact_20261107.json').read_text())
    cells=[]
    for d in prior['details']:
        for f,v in d['field_diffs'].items(): cells.append((d['key'],f,v))
    assert len(cells)==19
    c=connect_primary_db(readonly=True,timeout=900)
    run=prior['kpi_status_source']['run_id']
    out=[]
    for key,f,v in cells:
        code,y,q,annual,fs=key; ids=v['screen_row_ids']
        cols=['id','stock_code','year','quarter','is_annual','report_type','data_source','created_at','updated_at']+FIELDS
        rows=[dict(zip(cols,tuple(r))) for r in c.execute('SELECT '+','.join(cols)+' FROM financial_data WHERE id=ANY(?)',(ids,)).fetchall()]
        logs={}
        for r in rows:
            pats=[f'financial_data/{r["id"]}/{f}',f'id={r["id"]}',f'/{r["id"]}/']
            logs[r['id']]=[dict(zip(['id','fixed_at','table_name','scope','row_count','fix_rule','old_value_summary','new_value_summary','source','run_id'],tuple(x))) for x in c.execute("SELECT id,fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id FROM data_fix_log WHERE table_name='financial_data' AND (fix_rule LIKE ? OR fix_rule LIKE ? OR scope LIKE ?)",(f'%{pats[0]}%',f'%{pats[1]}%',f'%{pats[2]}%')).fetchall()]
        st=c.execute('SELECT db_value,fnguide_value,naver_value FROM financial_field_verification WHERE run_id=? AND stock_code=? AND year=? AND quarter IS NOT DISTINCT FROM ? AND report_type=? AND field=?',(run,code,y,q,fs,f)).fetchone()
        fgv=tuple(st) if st else (None,None,None)
        row_ev=[]
        for r in rows:
            row_ev.append({'id':r['id'],'different_field_values':{f:r[f] for f in FIELDS if len({x[f] for x in rows})>1},'value':r[f],'data_source':r['data_source'],'created_at':r['created_at'],'updated_at':r['updated_at'],'data_fix_log_matches':logs[r['id']]})
        within=[r['id'] for r in rows if fgv[1] is not None and r[f] is not None and abs(float(r[f])-float(fgv[1]))<=2_000_000]
        dart=dart=[]
        for r in rows:
            ev=evidence(code,y,q,fs,f)
            vals={str(h.get('amount')) for e in ev for h in e['matches']}
            if str(r[f]) in vals: dart.append(r['id'])
        out.append({'key':key,'field':f,'rows':row_ev,'financial_field_verification':{'run_id':run,'fnguide_value':fgv[1],'naver_value':fgv[2]},'dart_evidence':evidence(code,y,q,fs,f),'fnuguide_within_2m_row_ids':within,'dart_raw_same_row_ids':dart,'processor_first_row_id':rows[0]['id'] if rows else None,'processor_order':'year DESC, quarter DESC (processor.py:208-210; no id tie-break)','kpi_row_id':v['kpi_row_id'],'kpi_selection':'CFS first, quarter 0 first, id DESC (ledger_reader.py:16-18)'})
    result={'read_only':True,'db_writes':0,'source':'sessionC_screen_dup_impact_20261107.json','kpi_run_id':run,'target_cell_count':len(out),'groups_with_differing_cells':len({tuple(x['key']) for x in out}),'evidence':out}
    OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2,default=str)); print(json.dumps({'output':str(OUT),'cells':len(out),'groups':result['groups_with_differing_cells']},ensure_ascii=False))
if __name__=='__main__': main()

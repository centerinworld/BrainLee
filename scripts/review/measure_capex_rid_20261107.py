"""Read-only R-ID impact scan over DART raw CapEx reports."""
import gzip,json,re,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_truth
OUT=ROOT/'research_outputs/sessionB_capex_rid_20261107.json'; RAW=ROOT.parent/'data_raw/dart_fnltt'
def load(p):
    try:
        d=json.loads(gzip.decompress(p.read_bytes())); return d if isinstance(d,list) else d.get('list',d.get('rows',[]))
    except Exception:return []
def close(a,b): return a is not None and b is not None and abs(float(a)-float(b))<=max(2_000_000,abs(float(b or 0))*.005)
def main():
    c=connect_primary_db(readonly=True,timeout=1800)
    ver={(str(r[0]),int(r[1]),int(r[2]),str(r[3])):(r[4],r[5],r[6],r[7]) for r in c.execute("select stock_code,year,quarter,report_type,status,db_value,fnguide_value,compared_column from financial_field_verification where field='capex'").fetchall()}
    affected=[]; pattern=Counter(); examples=[]
    for p in RAW.rglob('*.json.gz'):
        m=re.search(r'/([0-9]{6})/(\d{4})_([0-3])_(CFS|OFS)\.json\.gz$',str(p))
        if not m: continue
        code,y,q,fs=m.group(1),int(m.group(2)),int(m.group(3)),m.group(4); rows=load(p)
        base=fin_truth.select_cf_total(rows,'capex'); rid=fin_truth.select_cf_total(rows,'capex',allow_component_id_reclassification=True)
        if not base or not rid: continue
        bv=float(base.get('thstrm_amount')); rv=float(rid.get('thstrm_amount'))
        if abs(bv-rv)<1: continue
        key=(code,y,q,fs); status,db,fg,comp=ver.get(key,(None,None,None,None)); old_ok=bool(status and str(status).startswith('확정')); new_ok=close(rv,fg)
        cls='d_confirmed_to_unconfirmed' if old_ok and not new_ok else ('a_unconfirmed_to_confirmed' if not old_ok and new_ok else ('c_confirmed_maintained' if old_ok and new_ok else 'b_unresolved'))
        label=str(base.get('account_nm') or ''); pattern['component_id_reclassified']+=1
        if '비품' in label or '비품' in str(rid.get('account_nm') or ''): pattern['office_equipment_pattern']+=1
        if '자본화차입원가' in str(rid.get('account_nm') or ''): pattern['capitalized_borrowing_cost_pattern']+=1
        rec={'key':list(key),'path':str(p),'old_value':bv,'rid_value':rv,'old_account_id':base.get('account_id'),'old_account_nm':base.get('account_nm'),'rid_account_id':rid.get('account_id'),'rid_account_nm':rid.get('account_nm'),'classification':cls,'db_value':db,'fnguide_value':fg,'status':status,'compared_column':comp}
        affected.append(rec)
        if len(examples)<10: examples.append(rec)
    c.close(); counts=Counter(x['classification'] for x in affected)
    out={'run_id':'B76-capex-rid-20261107','read_only':True,'db_writes':0,'default_operating_path_off':True,'affected_raw_report_keys':len(affected),'classification_counts':dict(counts),'classification_sum_assert':sum(counts.values())==len(affected),'pattern_counts':dict(pattern),'examples':examples,'rows':affected,'special_cases':[x for x in affected if x['key'][:2] in [['072770',2026],['059090',2026]]],'regression_d_goal':counts['d_confirmed_to_unconfirmed']==0,'implementation':'analysis option allow_component_id_reclassification=True; fin_truth default unchanged'}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'affected':len(affected),'counts':dict(counts),'patterns':dict(pattern)},ensure_ascii=False))
if __name__=='__main__':main()

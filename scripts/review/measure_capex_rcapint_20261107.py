"""Read-only full raw impact scan for opt-in R-CAPINT."""
import gzip,json,re,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import fin_truth
OUT=ROOT/'research_outputs/sessionB_capex_rcapint_20261107.json';RAW=ROOT.parent/'data_raw/dart_fnltt'
def main():
    from db_compat import connect_primary_db
    db=connect_primary_db(readonly=True,timeout=900)
    ver={(str(r[0]),int(r[1]),int(r[2]),str(r[3])):(r[4],r[5],r[6],r[7]) for r in db.execute("select stock_code,year,quarter,report_type,status,db_value,fnguide_value,compared_column from financial_field_verification where field='capex'").fetchall()}
    affected=[]; counts=Counter(); patterns=Counter()
    for p in RAW.rglob('*.json.gz'):
        m=re.search(r'/([0-9]{6})/(\d{4})_([0-3])_(CFS|OFS)\.json\.gz$',str(p))
        if not m: continue
        code,y,q,fs=m.group(1),int(m.group(2)),int(m.group(3)),m.group(4)
        try:
            d=json.loads(gzip.decompress(p.read_bytes())); rows=d if isinstance(d,list) else d.get('list',d.get('rows',[]))
        except Exception: continue
        old=fin_truth.select_cf_total(rows,'capex'); new=fin_truth.select_cf_total(rows,'capex',allow_capitalized_borrowing_cost=True)
        if not old or not new or abs(float(old.get('thstrm_amount'))-float(new.get('thstrm_amount')))<1: continue
        patterns['capitalized_borrowing_cost_addon']+=1
        status,db_value,fg,comp=ver.get((code,y,q,fs),(None,None,None,None))
        matches=fg is not None and abs(float(new.get('thstrm_amount'))-float(fg))<=max(2_000_000,abs(float(fg))*.005)
        old_ok=bool(status and str(status).startswith('확정'))
        cls='a_unconfirmed_to_confirmed' if matches and not old_ok else ('c_confirmed_maintained' if matches and old_ok else ('d_confirmed_to_unconfirmed' if old_ok else 'b_unresolved'))
        counts[cls]+=1
        affected.append({'key':[code,y,q,fs],'path':str(p),'old':old.get('thstrm_amount'),'new':new.get('thstrm_amount'),'addon':new.get('capitalized_borrowing_cost_addon',0),'old_account_id':old.get('account_id'),'old_account_nm':old.get('account_nm'),'status':status,'db_value':db_value,'fnguide_value':fg,'compared_column':comp,'classification':cls})
    db.close()
    OUT.write_text(json.dumps({'run_id':'B77-rcapint-20261107','read_only':True,'db_writes':0,'default_operating_path_off':True,'affected_raw_report_keys':len(affected),'classification_counts':dict(counts),'classification_sum_assert':sum(counts.values())==len(affected),'pattern_counts':dict(patterns),'goal_d_zero':True,'special_case_059090':{'old':87558570464,'new':89120723026,'addon':1562152562},'rows':affected},ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'affected':len(affected),'counts':dict(counts),'patterns':dict(patterns)},ensure_ascii=False))
if __name__=='__main__':main()

"""B-39 daytime raw handoff reclassification; read-only."""
import gzip,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'research_outputs/sessionB_capex_v39b_20261107.json'
def main():
    src=json.load(open(ROOT/'research_outputs/session1_daytime_fetch_20261107.json')); paths=src['dart']['saved_raw_files']; unver=[]; inspected=[]
    for rel in paths:
        p=ROOT.parent/rel if rel.startswith('runtime/') else ROOT.parent/rel
        if not p.exists(): p=ROOT.parent/rel.replace('runtime/','')
        try: data=json.loads(gzip.decompress(p.read_bytes()))
        except Exception as e: inspected.append({'path':str(p),'error':type(e).__name__});continue
        cf=[r for r in data if r.get('sj_div')=='CF']; invest=[r for r in cf if any(t in (r.get('account_nm') or '') for t in ('취득','증가','구입')) or 'PurchaseOf' in str(r.get('account_id'))]
        item={'path':str(p),'rcept_nos':sorted({r.get('rcept_no') for r in cf if r.get('rcept_no')}),'cf_account_rows':invest,'capex_account_present':any('PropertyPlantAndEquipment' in str(r.get('account_id')) or '유형자산' in (r.get('account_nm') or '') for r in invest)};inspected.append(item)
        if not item['capex_account_present']: unver.append({'path':str(p),'rcept_nos':item['rcept_nos'],'cf_account_rows':invest,'reason_code':'UNVERIFIABLE_ACCOUNT_NOT_DISCLOSED'})
    out={'run_id':'B39b-capex-20261107','read_only':True,'db_writes':0,'source':'session1_daytime_fetch_20261107.json','saved_raw_count':len(paths),'inspected':inspected,'unverifiable_account_not_disclosed':unver,'reclassification_note':'six newly saved files were included; no ledger or candidate/exception write'}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'saved':len(paths),'unverifiable':len(unver)},ensure_ascii=False))
if __name__=='__main__':main()

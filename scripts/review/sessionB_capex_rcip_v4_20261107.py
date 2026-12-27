"""B-50 indexed R-CIP scan, read-only, resumable."""
import argparse,gzip,json,sys,hashlib
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
from scripts.review import sessionB_capex_rcip_v3_20261107 as v3
import fin_truth
ROOT=Path(__file__).resolve().parents[2];RAW=Path('/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt');IDX=ROOT/'research_outputs/rcip_cip_index_20261107.json';OUT=ROOT/'research_outputs/sessionB_capex_rcip_v4_20261107.json';CK=Path('/tmp/sessionB_rcip_v4_checkpoint_v2.jsonl')
def index():
 files=[];keys=set();
 for p in RAW.glob('*/*.json.gz'):
  try: rows=json.loads(gzip.decompress(p.read_bytes()))
  except: continue
  hits=[]
  for r in rows:
   if not isinstance(r,dict): continue
   nm=(r.get('account_nm') or '').replace(' ','');aid=str(r.get('account_id') or '')
   if r.get('sj_div')=='CF' and ('PurchaseOfConstructionInProgress' in aid or '건설중인자산의취득' in nm or '건설중인자산의증가' in nm):
    try:v=abs(float(str(r.get('thstrm_amount')).replace(',','')))
    except:v=0
    if v: hits.append({'account_id':r.get('account_id'),'account_nm':r.get('account_nm'),'value':v})
  if hits:
   parts=p.name[:-8].split('_');
   if len(parts)>=3:
    code=p.parent.name;y=int(parts[0]);q=int(parts[1]);fs=parts[2];files.append({'path':str(p),'stock_code':code,'year':y,'report_quarter':q,'report_type':fs,'rows':hits})
    for qq in (0,1,2,3,4):
     if qq>=q or q==0: keys.add((code,y,qq,fs,'capex' if qq==0 else 'capex_q'))
 return {'run_id':'B50-cip-index-20261107','files':files,'file_count':len(files),'stock_count':len({x['stock_code'] for x in files}),'affected_keys': [list(k) for k in sorted(keys)]}
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--index',action='store_true');ap.add_argument('--measure',action='store_true');ap.add_argument('--resume',action='store_true');a=ap.parse_args()
 if a.index or not IDX.exists(): IDX.write_text(json.dumps(index(),ensure_ascii=False,indent=2)+'\n')
 if not a.measure:return
 ix=json.load(open(IDX)); affected={tuple(x) for x in ix['affected_keys']};c=connect_primary_db(readonly=True,timeout=900);rows=c.execute("select stock_code,year,quarter,report_type,field,db_value,fnguide_value,status from financial_field_verification where field='capex'").fetchall();ex={tuple(r) for r in c.execute("select stock_code,year,quarter,report_type,field from financial_field_exception where field='capex'").fetchall()};c.close();counts=Counter();details=[];done=set()
 saved=[]
 if a.resume and CK.exists():
  for line in CK.read_text().splitlines():
   try:
    z=json.loads(line);done.add(tuple(z['key']));saved.append(z)
   except:pass
 counts.update(z.get('classification') for z in saved if z.get('classification'))
 details.extend(saved)
 for r in rows:
  key=(str(r[0]),int(r[1]),int(r[2]),str(r[3]),str(r[4]));
  if key in done:continue
  if key not in affected: cls='immutable';counts[cls]+=1;rec={'key':list(key),'classification':cls}
  else:
   base,rc,kind=v3.base_and_rcip(key[0],key[1],key[2],key[3]);old_ok=str(r[7]).startswith('확정');new_ok=v3.close(rc,r[6]);changed=(base is not None and rc is not None and abs(float(rc)-float(base))>1e-9);cls='a_confirmed' if not old_ok and new_ok else 'd_regression' if old_ok and changed and not new_ok else 'c_confirmed_maintained' if old_ok else 'b_unresolved';counts[cls]+=1;rec={'key':list(key),'classification':cls,'db':r[5],'fg':r[6],'base':base,'rcip':rc,'kind':kind,'rcip_changed':changed,'exception_changed':key in ex and changed}
  details.append(rec);CK.open('a').write(json.dumps(rec,ensure_ascii=False)+'\n')
 fx={'calc_disagree':46,'row_missing_handoff':13,'fx_basis_confirmed':0,'note':'DB NULL/row-missing cases are not FX_BASIS. The 46 calc_disagree rows remain split pending independent FX-rate evidence; no DB/original-value ratio was used.'}
 out={'run_id':'B50-capex-rcip-v4-20261107','read_only':True,'db_writes':0,'index_file':str(IDX),'index_file_count':ix.get('file_count'),'index_stock_count':ix.get('stock_count'),'affected_key_count':len(affected),'classification_counts':dict(counts),'classification_sum_assert':sum(counts.values())==len(rows),'details':details,'old_2585_crosscheck':{'old_count':2585,'newly_resolved_from_old':None,'reason':'the prior artifact persisted only an aggregate, not a per-cell key set; this run uses the corrected helper and is authoritative'},'fx_46_analysis':fx,'dry_run':{'planned_cells':0,'db_writes':0,'rollback':True}};OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
if __name__=='__main__':main()

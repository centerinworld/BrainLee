#!/usr/bin/env python3
import gzip,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; RAW=Path('/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt')
SRC=ROOT/'research_outputs/sessionB_capex441_v2_20261107.json'; OUT=ROOT/'research_outputs/sessionC_capex112_file_matrix_20261107.json'
def inspect(p):
 if not p.exists(): return {'path':str(p),'exists':False,'ppe_rows':[]}
 try:
  rows=json.loads(gzip.open(p,'rt',encoding='utf-8').read()); hits=[]
  for r in rows:
   if r.get('sj_div')!='CF': continue
   aid=str(r.get('account_id') or ''); nm=str(r.get('account_nm') or '')
   if 'PurchaseOfPropertyPlantAndEquipment' in aid or ('유형자산' in nm and '취득' in nm):
    hits.append({'account_id':r.get('account_id'),'account_nm':r.get('account_nm'),'thstrm_amount':r.get('thstrm_amount')})
  return {'path':str(p),'exists':True,'ppe_rows':hits}
 except Exception as e: return {'path':str(p),'exists':True,'ppe_rows':[],'parse_error':type(e).__name__+': '+str(e)}
def main():
 src=json.loads(SRC.read_text()); rows=src['account_not_disclosed_112']['rows']; out=[]
 for x in rows:
  code,y,q,fs,field=x['key']; specs=[(y,1),(y,2),(y,3),(y,0),(y-1,0)]; files=[inspect(RAW/str(code)/f'{yy}_{qq}_{fs}.json.gz') for yy,qq in specs]
  missing=[f['path'] for f in files if not f['exists']]
  out.append({'key':x['key'],'files':files,'all_files_present':not missing,'missing_files':missing,'ppe_row_present_in_all':all(f['exists'] and bool(f['ppe_rows']) for f in files)})
 result={'read_only':True,'db_writes':0,'source':str(SRC),'source_count':len(rows),'superseded_artifacts':['research_outputs/sessionC_capex_doc_check_20261107.json'],'reason':'C-56 section classification and period selection were invalid; this artifact performs presence checks only','rows':out,'counts':{'all_files_present':sum(r['all_files_present'] for r in out),'ppe_row_present_in_all':sum(r['ppe_row_present_in_all'] for r in out),'missing_any':sum(bool(r['missing_files']) for r in out)}}
 assert len(out)==112
 sample=next(r for r in out if r['key']==['488280',2025,3,'CFS','capex_q'])
 assert any(f['path'].endswith('2025_3_CFS.json.gz') and f['exists'] for f in sample['files'])
 assert any(h['thstrm_amount']=='393627169' for f in sample['files'] for h in f['ppe_rows'])
 assert any(f['path'].endswith('2025_1_CFS.json.gz') and not f['exists'] for f in sample['files'])
 assert any(f['path'].endswith('2025_2_CFS.json.gz') and not f['exists'] for f in sample['files'])
 OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'count':len(out),'counts':result['counts']},ensure_ascii=False))
if __name__=='__main__':main()

import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import fin_norm
def main():
 rows=json.loads((ROOT/'research_outputs/field_verif_20261030_211454_baseline_dryrun.json').read_text())['rows']
 keys=[]
 for r in rows:
  if r[4]!='capex' or r[8] not in ('원인 조사','미확인(DB 없음)'): continue
  code,y,q,fs=str(r[0]),int(r[1]),int(r[2]),str(r[3]); kind='is_quarter' if (r[15] if len(r)>15 else 'capex')=='capex_q' and q!=4 else ('is_derived_q4' if (r[15] if len(r)>15 else 'capex')=='capex_q' else 'is_annual')
  by,bq=fin_norm.dart_key_for_fiscal(code,y,q); path=fin_norm.RAW_DART/code/f'{by}_{bq}_{fs}.json.gz'
  if path.exists(): continue
  keys.append({'stock_code':code,'year':y,'quarter':q,'dart_key':f'{by}_{bq}','fs':fs,'field':'capex','expected_kind':kind})
 out=[]; seen=set()
 for x in keys:
  k=(x['stock_code'],x['year'],x['quarter'],x['fs'])
  if k not in seen: seen.add(k); out.append(x)
 p=ROOT/'research_outputs/capex_missing_raw_keys_20261031.json';p.write_text(json.dumps({'read_only':True,'db_writes':0,'keys':out,'count':len(out)},ensure_ascii=False,indent=2)+'\n');print('keys',len(out))
if __name__=='__main__':main()

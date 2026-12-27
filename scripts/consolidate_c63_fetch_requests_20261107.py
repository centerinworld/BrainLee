#!/usr/bin/env python3
import json, re, sys
from pathlib import Path
from collections import defaultdict
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'research_outputs/fetch_request_consolidated_20261107.json'
sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db

def add(bucket, path, key, source):
    if not path: return
    p=str(path); bucket[p]['path']=p; bucket[p]['keys'].append({'key':key,'source':source})
def parse_path(p):
    m=re.search(r'/([^/]+)/([0-9]{4})_([0123])_(CFS|OFS)\.json\.gz$',p)
    return {'stock_code':m.group(1),'year':int(m.group(2)),'report_code':m.group(3),'report_type':m.group(4)} if m else {}
def main():
    bucket=defaultdict(lambda:{'path':None,'keys':[]})
    b=json.loads((ROOT/'research_outputs/sessionB_capex_and112_followup_20261107.json').read_text())
    for x in b['fetch_queue']['keys']:
        for s in x.get('dart_sources',[]):
            if s.get('reason') or not Path(s.get('path','')).exists(): add(bucket,s.get('path'),x,'sessionB.fetch_queue')
    a=json.loads((ROOT/'research_outputs/sessionA_capex_extract52_v3_20261107.json').read_text())
    for x in a.get('missing',[]):
        for p in x.get('missing_files',[]): add(bucket,p,x['key'],'sessionA.capex_extract52_v3')
    m=json.loads((ROOT/'research_outputs/sessionC_capex112_file_matrix_20261107.json').read_text())
    for x in m['rows']:
        for p in x.get('missing_files',[]): add(bucket,p,x['key'],'sessionC.capex112_file_matrix')
    r=json.loads((ROOT/'research_outputs/sessionA_residual12_v2_20261107.json').read_text())
    for x in r.get('rows',[]):
        for p in x.get('missing_files',[]): add(bucket,p,x['key'],'sessionA.residual12')
    for v in bucket.values():
        seen=set(); out=[]
        for z in v['keys']:
            sig=(json.dumps(z['key'],sort_keys=True,default=str),z['source'])
            if sig not in seen: seen.add(sig); out.append(z)
        v['keys']=out
    c=connect_primary_db(readonly=True,timeout=120); rows=[]
    for p,v in sorted(bucket.items()):
        meta=parse_path(p); code=meta.get('stock_code')
        su=c.execute('SELECT listed_date FROM stock_universe WHERE stock_code=?',(code,)).fetchone() if code else None
        first=c.execute('SELECT MIN(date) FROM price_history WHERE stock_code=?',(code,)).fetchone() if code else None
        listed=str(su[0]) if su and su[0] else None; first_trade=str(first[0]) if first and first[0] else None
        anchor=listed or first_trade; fy=meta.get('year')
        pre=bool(fy and anchor and str(anchor)[:4].isdigit() and fy<int(str(anchor)[:4]))
        rows.append({**meta,'path':p,'exists':Path(p).exists(),'impacting_kpi_keys':v['keys'],'listed_date':listed,'first_price_date':first_trade,'pre_listing_suspected':pre})
    allkeys=sum((x['impacting_kpi_keys'] for x in rows),[]); uniq={json.dumps(x['key'],sort_keys=True,default=str) for x in allkeys}
    out={'read_only':True,'db_writes':0,'inputs':['sessionB_capex_and112_followup_20261107.json','sessionA_capex_extract52_v3_20261107.json','sessionA_residual12_v2_20261107.json','sessionC_capex112_file_matrix_20261107.json'],'file_count':len(rows),'existing_file_count':sum(x['exists'] for x in rows),'missing_file_count':sum(not x['exists'] for x in rows),'impacting_kpi_key_count':len(uniq),'pre_listing_suspected_file_count':sum(x['pre_listing_suspected'] for x in rows),'files':rows,'assertions':{'unique_paths':len(rows)==len(set(x['path'] for x in rows)),'all_paths_are_fnltt':all(parse_path(x['path']) for x in rows)}}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'file_count':len(rows),'kpi_keys':len(uniq),'pre_listing':out['pre_listing_suspected_file_count']},ensure_ascii=False))
if __name__=='__main__': main()

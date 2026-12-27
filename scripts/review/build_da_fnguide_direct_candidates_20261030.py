#!/usr/bin/env python3
"""D&A FnGuide 직접기준 후보 생성기. 기본 dry-run/읽기 전용."""
import csv,gzip,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'scripts/review'))
from db_compat import connect_primary_db
from compare_db_vs_fnguide_raw_20261003 import parse_code, RAW
FIELDS={'depreciation':'cash_flow_data','depreciation_amortization':'financial_data'}
def precision_of(v, peers=()):
    """값 기반 정밀도. 단일 억원 배수는 같은 파일의 동료 값으로 보조 판정한다."""
    if v is None: return None
    if abs(float(v)) % 1e8 < .5: return '억원(판정불가)' if not any(abs(float(x)) % 1e8 >= .5 for x in peers if x is not None) else '백만원'
    if abs(float(v)) % 1e6 < .5: return '백만원'
    return '원'
def main():
 c=connect_primary_db(readonly=True,timeout=900); rows=[]; rawcache={}
 q="""select distinct on (stock_code,year,quarter,report_type,field) stock_code,year,quarter,report_type,field,db_value,fnguide_value,fnguide_source from financial_field_verification where field in ('depreciation','depreciation_amortization') and fnguide_value is not null and year>=2021 order by stock_code,year,quarter,report_type,field,verified_at desc nulls last"""
 for r in c.execute(q).fetchall():
  code,y,qtr,fs,field,db,fg,src=r; rid=None
  if code not in rawcache: rawcache[code]=parse_code(code)[0]
  raw=rawcache[code].get((int(y),int(qtr),str(fs)),{}).get(field)
  peers=list(rawcache[code].get((int(y),int(qtr),str(fs)),{}).values())
  precision=precision_of(raw,peers); eligible=False
  if raw is not None and db is not None and abs(float(db)-float(fg))>2_000_000 and precision in ('원','백만원'): eligible=True
  rows.append({'id':rid,'table':FIELDS[field],'field':field,'stock_code':code,'year':y,'quarter':qtr,'report_type':fs,'current_value':db,'fnguide_value':fg,'raw_source_file':src,'precision':precision,'period_rule':'annual' if qtr==0 else ('Q4=D-6 annual−Q3 YTD' if qtr==4 else '3-month'), 'xbrl_value':None,'eligible':eligible,'group_key':f'{code}|{y}|{qtr}|{fs}'})
 # group safety: only groups with all candidate cells eligible; no partial group candidates
 groups={x['group_key'] for x in rows if x['eligible']}; eligible=[]
 for g in groups:
  gs=[x for x in rows if x['group_key']==g]
  if gs and all(x['eligible'] for x in gs): eligible.extend(gs)
 out={'approval_ref':'user_approved_20261029_da_fnguide_direct','read_only':True,'db_writes':0,'rows':eligible,'scanned_rows':len(rows),'eligible_rows':len(eligible),'precision_counts':{},'raw_coverage':sum(x['precision'] is not None for x in rows)}
 for x in rows: out['precision_counts'][x['precision'] or 'no_raw']=out['precision_counts'].get(x['precision'] or 'no_raw',0)+1
 p=ROOT/'research_outputs/da_fnguide_direct_candidates_v2_20261030.json';p.write_text(json.dumps(out,ensure_ascii=False,indent=2));sha=hashlib.sha256(p.read_bytes()).hexdigest();out['sha256']=sha;p.write_text(json.dumps(out,ensure_ascii=False,indent=2))
 with (ROOT/'research_outputs/da_fnguide_direct_candidates_v2_20261030.csv').open('w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=['id','table','field','stock_code','year','quarter','report_type','current_value','fnguide_value','raw_source_file','precision','period_rule','xbrl_value','eligible','group_key']);w.writeheader();w.writerows(eligible)
 same=sum(1 for x in rows if x['field']=='depreciation' and any(y['stock_code']==x['stock_code'] and y['year']==x['year'] and y['quarter']==x['quarter'] and y['report_type']==x['report_type'] and y['field']=='depreciation_amortization' and y['fnguide_value']==x['fnguide_value'] for y in rows))
 print(json.dumps({'scanned_rows':len(rows),'raw_coverage':out['raw_coverage'],'eligible_rows':len(eligible),'precision_counts':out['precision_counts'],'same_fg_cross_field':same,'sha256':sha},ensure_ascii=False))
if __name__=='__main__':main()

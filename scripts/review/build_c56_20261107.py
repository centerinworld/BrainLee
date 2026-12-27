#!/usr/bin/env python3
import json,re,zipfile,sys
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
OUT=ROOT/'research_outputs/sessionC_capex_doc_check_20261107.json'
SRC=ROOT/'research_outputs/sessionB_capex441_v2_20261107.json'; BASE=ROOT/'research_outputs/fiscal_scope_dryrun_20261107_baseline_dryrun.json'
LABELS=('유형자산의 취득','건설중인자산의 취득','기계장치의 취득','차량운반구의 취득','비품의 취득','기계장치','차량운반구','비품')
def plain(s): return re.sub(r'\s+',' ',re.sub(r'<[^>]+>',' ',s)).strip()
def extract(path):
 if not path or not Path(path).exists(): return {'status':'missing','matches':[],'sections':[]}
 matches=[]; sections=[]; units=[]
 try:
  with zipfile.ZipFile(path) as z:
   for name in z.namelist():
    if not name.lower().endswith(('.xml','.html','.htm')): continue
    txt=plain(z.read(name).decode('utf-8','ignore'))
    for lab in LABELS:
     for m in re.finditer(re.escape(lab),txt):
      sn=max(0,m.start()-350); en=min(len(txt),m.end()+500); chunk=txt[sn:en]
      unit=re.search(r'(?:단위|단위:|단위\s*)[^가-힣\d]{0,20}([가-힣]+)',chunk)
      amt=re.search(r'([-−]?[\d,]+(?:\.\d+)?)\s*(?:원|천원|백만원|억원)?',txt[m.end():min(len(txt),m.end()+180)])
      matches.append({'zip_member':name,'matched_label':lab,'section_title':'현금흐름표' if '현금흐름표' in chunk else ('유형자산 주석' if '유형자산' in chunk or '취득' in chunk else '미확인'),'raw_line_text':chunk,'amount_text':amt.group(0) if amt else None,'unit_text':unit.group(1) if unit else None})
    for um in re.finditer(r'단위\s*[:：]?\s*[^<]{0,30}',txt): units.append(um.group(0))
  return {'status':'parsed','matches':matches,'units':units}
 except Exception as e: return {'status':'parse_failed','error':type(e).__name__+': '+str(e),'matches':[]}
def main():
 src=json.loads(SRC.read_text()); base=json.loads(BASE.read_text()); basekeys={(str(r[0]),int(r[1]),int(r[2]),str(r[3]),str(r[4])) for r in base['rows']}
 c=connect_primary_db(readonly=True,timeout=900); nondec=set()
 for r in c.execute("select distinct stock_code from stock_collection_config where config_key='fs_quirk:fiscal_month' and config_value <> '12'").fetchall(): nondec.add(str(r[0]))
 # fiscal-scope dry-run stores the compared field in its final column; capex_q
 # rows therefore match against r[16], not the stored base column r[4].
 basekeys={(str(r[0]),int(r[1]),int(r[2]),str(r[3]),str(r[15])) for r in base['rows'] if len(r)>15}
 allrows=src['account_not_disclosed_112']['rows']; inter=[r for r in allrows if tuple([str(r['key'][0]),int(r['key'][1]),int(r['key'][2]),str(r['key'][3]),str(r['key'][4])]) in basekeys and str(r['key'][0]) not in nondec]
 present=[r for r in inter if r.get('document_paths')]; missing=[r for r in inter if not r.get('document_paths')]; results=[]
 for r in present:
  docs=[{'path':p,**extract(p)} for p in r['document_paths']]; matches=[m for d in docs for m in d['matches']]; status='미공시 아님' if any(m['section_title']=='현금흐름표' for m in matches) else ('주석에만 있음' if any(m['section_title']=='유형자산 주석' for m in matches) else ('문서 파싱 실패' if any(d['status']=='parse_failed' for d in docs) else 'ACCOUNT_NOT_DISCLOSED 확인'))
  results.append({'key':r['key'],'document_paths':r['document_paths'],'documents':docs,'judgement':status,'source_classification':r['classification']})
 out={'read_only':True,'db_writes':0,'input_count':112,'baseline_intersection_count':len(inter),'nondec_excluded_count':len([r for r in allrows if str(r['key'][0]) in nondec]),'document_present_count':len(present),'document_missing_count':len(missing),'document_missing_keys':[r['key'] for r in missing],'results':results,'counts':dict(Counter(r['judgement'] for r in results)),'asserts':{'partition':len(results)+len(missing)==len(inter),'document_present_source_rows':len(present)==66},'scope_basis':str(BASE),'no_amount_conversion':True}
 assert out['asserts']['partition']; OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'intersection':len(inter),'present':len(present),'missing':len(missing),'counts':out['counts']},ensure_ascii=False))
if __name__=='__main__':main()

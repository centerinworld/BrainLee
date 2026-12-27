#!/usr/bin/env python3
"""List-search A path for reverse-split/share-reduction events; raw only."""
from __future__ import annotations
import json, re, sys, zipfile, io
from datetime import date, timedelta, datetime, timezone
from pathlib import Path
import requests
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from api_rate_limiter import api_limiter
from config import DART_API_KEY,DART_API_KEY2,DART_API_KEY3,DART_API_KEY4
from dart_key_manager import RotatingOpenDartReader
INP=ROOT/"research_outputs/c1_factor_fix_candidates_v3d_20261107.json"; OUT=ROOT/"research_outputs/major_reports_a_20261107.jsonl"; RAW=ROOT.parent/"data_raw/dart_major_reports"; CALLER="fetch_major_reports_a_20261107"
def parse_ratio(text):
    m=re.search(r"(\d+)\s*대\s*(\d+)",text or "")
    return {"before":int(m.group(1)),"after":int(m.group(2))} if m else None
def matches_report(name):
    return any(k in (name or "") for k in ("주식병합", "감자", "액면"))
def parse_ratio_text(text):
    text = re.sub(r"\s+", " ", text or "")
    m = re.search(r"(\d+)\s*주\s*(?:를|당)\s*(\d+)\s*주", text)
    if m: return {"before": int(m.group(1)), "after": int(m.group(2)), "pattern": "shares_to_shares"}
    m = re.search(r"(\d+)\s*대\s*(\d+)", text)
    if m: return {"before": int(m.group(1)), "after": int(m.group(2)), "pattern": "ratio_da"}
    m = re.search(r"감자\s*비율[^0-9]{0,20}(\d+(?:\.\d+)?)\s*%", text)
    if m: return {"reduction_percent": float(m.group(1)), "pattern": "reduction_percent"}
    return None
def parse_face_value_change(text):
    m=re.search(r"1\s*주당\s*액면가액\s*(\d[\d,]*)\s*원\s*(?:→|->|에서)\s*(\d[\d,]*)\s*원", re.sub(r"\s+", " ", text or ""))
    if not m: return None
    before=int(m.group(1).replace(',','')); after=int(m.group(2).replace(',',''))
    return {'before':before,'after':after,'factor':after/before if before else None,'pattern':'face_value'}
def parse_issued_share_change(text):
    m=re.search(r"(?:발행주식총수|발행주식수)[^0-9]{0,30}(\d[\d,]*)\s*주[^0-9]+(?:변경 후|후)[^0-9]{0,30}(\d[\d,]*)\s*주", re.sub(r"\s+", " ", text or ""))
    if not m: return None
    before=int(m.group(1).replace(',','')); after=int(m.group(2).replace(',',''))
    return {'before':before,'after':after,'factor':after/before if before else None,'pattern':'issued_shares'}
def classify_report_name(name):
    n=re.sub(r"\s+", "", name or "")
    if any(x in n for x in ('매매거래정지','정지해제','거래재개')): return 'excluded_exchange_notice'
    for label in ('감자결정','주식병합결정','액면병합결정','액면분할결정','변경상장'):
        if label in n: return 'decision_or_listing_change'
    return 'other'
def parse_document_zip(path):
    with zipfile.ZipFile(path) as z:
        parts=[]
        for name in z.namelist():
            if name.lower().endswith((".xml", ".html", ".htm")):
                raw=z.read(name)
                try: parts.append(raw.decode("utf-8"))
                except UnicodeDecodeError: parts.append(raw.decode("cp949", errors="replace"))
        return parse_ratio_text(" ".join(parts))
def resolve_corp(code, stock_name, cmap, by_name):
    if code in cmap: return cmap[code]
    base=re.sub(r"[0-9]?우(?:B|A)?$", "", str(stock_name or "")).strip()
    return by_name.get(base)
def rows():
 d=json.loads(INP.read_text()); allr=[x.get('source_row',x) for x in d.get('raw_reports',[])]+d.get('holds',[]); u={(str(x.get('stock_code')).zfill(6),str(x.get('event_date'))[:10],x.get('event_type')):x for x in allr}; return [x for x in u.values() if x.get('event_type') in {'reverse_split','share_reduction_unclassified'}]
def main():
 ap=__import__('argparse').ArgumentParser(); ap.add_argument('--parse-saved-only',action='store_true'); args=ap.parse_args()
 if args.parse_saved_only:
  saved=[]; counts={'ratio_found':0,'unparsed':0,'error':0}
  for line in OUT.read_text(encoding='utf-8').splitlines() if OUT.exists() else []:
   try: rec=json.loads(line)
   except Exception: continue
   if rec.get('status')!='SAVED' or not rec.get('raw_path'): continue
   try:
    ratio=parse_document_zip(rec['raw_path']); rec={**rec,'ratio':ratio,'parse_status':'parsed' if ratio else 'unparsed'}; counts['ratio_found' if ratio else 'unparsed']+=1; saved.append(rec)
   except Exception as e: rec={**rec,'parse_status':'error','parse_error':type(e).__name__}; counts['error']+=1; saved.append(rec)
  target=ROOT/'research_outputs/major_reports_a_parsed_20261107.json'; target.write_text(json.dumps({'read_only':True,'db_writes':0,'source':str(OUT),'counts':counts,'rows':saved,'generated_at':datetime.now(timezone.utc).isoformat()},ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'output':str(target),'counts':counts})); return
 keys=[x for x in (DART_API_KEY,DART_API_KEY2,DART_API_KEY3,DART_API_KEY4) if x]; reader=RotatingOpenDartReader(quota_keys=["KEY1","KEY2","KEY3","KEY4"]); cmap={str(a).zfill(6):str(b) for a,b in zip(reader.corp_codes.stock_code,reader.corp_codes.corp_code) if str(a) not in {'nan','None'}}; by_name={str(n).strip():str(c) for n,c in zip(reader.corp_codes.corp_name,reader.corp_codes.corp_code)}; done={}
 if OUT.exists():
  for l in OUT.read_text().splitlines():
   try:
    x=json.loads(l); done[x['key']]=x
   except Exception: pass
 rr=rows(); RAW.mkdir(parents=True,exist_ok=True); kws=('주식병합','감자','액면'); counts={'ratio_found':0,'not_found':0,'error':0}
 # regression event first
 rr=sorted(rr,key=lambda x:0 if str(x.get('stock_code')).zfill(6)=='001020' else 1)
 for i,x in enumerate(rr):
  code=str(x.get('stock_code')).zfill(6); event=str(x.get('event_date'))[:10]; key=f'{code}|{event}|{x.get("event_type")}'
  if key in done and done[key].get('status') not in {'ERROR'}: continue
  corp=resolve_corp(code, x.get('stock_name'), cmap, by_name); rec={'key':key,'stock_code':code,'event_date':event,'event_type':x.get('event_type'),'read_only':True,'db_writes':0,'caller':CALLER}
  if not corp: rec.update(status='ERROR',reason='corp_code_missing'); counts['error']+=1
  elif not api_limiter.wait('DART',quota_key=f'KEY{i%len(keys)+1}',caller=CALLER): rec.update(status='ERROR',reason='LIMITER_BLOCKED'); counts['error']+=1
  else:
   d=date.fromisoformat(event); params={'crtfc_key':keys[i%len(keys)],'corp_code':corp,'bgn_de':(d-timedelta(days=90)).strftime('%Y%m%d'),'end_de':(d+timedelta(days=30)).strftime('%Y%m%d'),'pblntf_ty':'B','page_count':100}
   try:
    body=requests.get('https://opendart.fss.or.kr/api/list.json',params=params,timeout=30).json(); hits=[z for z in body.get('list',[]) if matches_report(z.get('report_nm'))]
    if not hits: rec.update(status='NOT_FOUND',list_status=body.get('status'),matches=0); counts['not_found']+=1
    else:
     h=hits[0]; rp=RAW/f'a_{code}_{event}_{h.get("rcept_no")}.zip'; doc=None
     if api_limiter.wait('DART',quota_key=f'KEY{i%len(keys)+1}',caller=CALLER):
      dresp=requests.get('https://opendart.fss.or.kr/api/document.xml',params={'crtfc_key':keys[i%len(keys)],'rcept_no':h.get('rcept_no')},timeout=60); rp.write_bytes(dresp.content); doc=dresp.content.decode('utf-8','ignore')
     rec.update(status='SAVED',report_nm=h.get('report_nm'),rcept_no=h.get('rcept_no'),raw_path=str(rp),ratio=parse_ratio(doc or h.get('report_nm')),matches=len(hits)); counts['ratio_found' if rec['ratio'] else 'not_found']+=1
   except Exception as e: rec.update(status='ERROR',reason=type(e).__name__); counts['error']+=1
  with OUT.open('a',encoding='utf-8') as f:f.write(json.dumps(rec,ensure_ascii=False)+'\n')
  done[key]=rec
  if i%5==0: print(json.dumps({'processed':len(done),'total':len(rr),'counts':counts}),flush=True)
 print(json.dumps({'output':str(OUT),'processed':len(done),'total':len(rr),'counts':counts,'db_writes':0}))
if __name__=='__main__':main()

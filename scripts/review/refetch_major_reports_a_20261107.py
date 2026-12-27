#!/usr/bin/env python3
"""Resumable A-path refetch for selected notices; raw files only."""
import argparse,json,sys,zipfile,re
from datetime import date,timedelta,datetime,timezone
from pathlib import Path
import requests
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from api_rate_limiter import api_limiter
from config import DART_API_KEY,DART_API_KEY2,DART_API_KEY3,DART_API_KEY4
from dart_key_manager import RotatingOpenDartReader
from scripts.review.fetch_major_reports_a_20261107 import parse_ratio_text,parse_face_value_change,parse_issued_share_change
SEL=ROOT/'research_outputs/major_reports_a_selection_20261107.json';OUT=ROOT/'research_outputs/major_reports_a_refetch_20261107.jsonl';RAW=ROOT.parent/'data_raw/dart_major_reports';CALLER='refetch_major_reports_a_20261107'
def decode_zip(path):
 with zipfile.ZipFile(path) as z:
  txt=[]
  for n in z.namelist():
   if n.lower().endswith(('.xml','.html','.htm')):
    b=z.read(n)
    try:txt.append(b.decode('utf-8'))
    except UnicodeDecodeError:txt.append(b.decode('cp949','replace'))
  s=' '.join(txt); return parse_ratio_text(s) or parse_face_value_change(s) or parse_issued_share_change(s)
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--resume',action='store_true');args=ap.parse_args();keys=[x for x in (DART_API_KEY,DART_API_KEY2,DART_API_KEY3,DART_API_KEY4) if x];reader=RotatingOpenDartReader(quota_keys=['KEY1','KEY2','KEY3','KEY4']);cmap={str(a).zfill(6):str(b) for a,b in zip(reader.corp_codes.stock_code,reader.corp_codes.corp_code) if str(a) not in {'nan','None'}}
 d=json.loads(SEL.read_text());items=d.get('requery_candidates',[]);items.append({'key':'001020|2017-09-27|regression','stock_code':'001020','event_date':'2017-09-27','rcept_no':'20170705000398','reason':'regression_10_to_1'});seen=set();items=[x for x in items if not (x.get('key') in seen or seen.add(x.get('key')))]
 done={}
 if OUT.exists():
  for l in OUT.read_text().splitlines():
   try:done[json.loads(l)['key']]=json.loads(l)
   except Exception:pass
 counts={'ratio_found':0,'document_saved_unparsed':0,'document_not_found':0,'error':0};RAW.mkdir(parents=True,exist_ok=True)
 for i,x in enumerate(items):
  key=x['key']
  if args.resume and key in done:continue
  code=str(x.get('stock_code')).zfill(6);event=str(x.get('event_date'))[:10];rec={'key':key,'stock_code':code,'event_date':event,'caller':CALLER,'db_writes':0,'read_only':True}
  try:
   corp=cmap.get(code)
   if not corp:rec.update(status='ERROR',reason='corp_code_missing');counts['error']+=1
   else:
    dte=date.fromisoformat(event);hits=[]
    for ty in ('B','I'):
     if not api_limiter.wait('DART',quota_key=f'KEY{i%len(keys)+1}',caller=CALLER):continue
     body=requests.get('https://opendart.fss.or.kr/api/list.json',params={'crtfc_key':keys[i%len(keys)],'corp_code':corp,'bgn_de':(dte-timedelta(days=90)).strftime('%Y%m%d'),'end_de':(dte+timedelta(days=30)).strftime('%Y%m%d'),'pblntf_ty':ty,'page_count':100},timeout=30).json();hits += [h for h in body.get('list',[]) if any(k in h.get('report_nm','') for k in ('감자결정','주식병합결정','액면병합결정','액면분할결정','변경상장'))]
    if x.get('rcept_no'):hits=[{'rcept_no':x['rcept_no'],'report_nm':'감자결정'}]+hits
    if not hits:rec.update(status='DOCUMENT_NOT_FOUND');counts['document_not_found']+=1
    else:
     h=hits[0];
     if not api_limiter.wait('DART',quota_key=f'KEY{i%len(keys)+1}',caller=CALLER):rec.update(status='ERROR',reason='LIMITER_BLOCKED');counts['error']+=1
     else:
      b=requests.get('https://opendart.fss.or.kr/api/document.xml',params={'crtfc_key':keys[i%len(keys)],'rcept_no':h['rcept_no']},timeout=60).content;p=RAW/f'a_refetch_{code}_{event}_{h["rcept_no"]}.zip';p.write_bytes(b);ratio=decode_zip(p);rec.update(status='RATIO_FOUND' if ratio else 'DOCUMENT_SAVED_UNPARSED',report_nm=h.get('report_nm'),rcept_no=h['rcept_no'],raw_path=str(p),ratio=ratio);counts['ratio_found' if ratio else 'document_saved_unparsed']+=1
  except Exception as e:rec.update(status='ERROR',reason=type(e).__name__);counts['error']+=1
  with OUT.open('a',encoding='utf-8') as f:f.write(json.dumps(rec,ensure_ascii=False)+'\n')
  if i%5==0:print(json.dumps({'processed':i+1,'total':len(items),'counts':counts}),flush=True)
 print(json.dumps({'output':str(OUT),'processed':len(items),'total':len(items),'counts':counts,'db_writes':0}))
if __name__=='__main__':main()

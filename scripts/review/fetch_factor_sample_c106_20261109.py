"""C-106: fetch exact DART documents for the C-104 sample, raw-only/read-only."""
from __future__ import annotations
import hashlib, json, re, sys
from datetime import datetime, timezone
from pathlib import Path
import requests
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from api_rate_limiter import api_limiter
from dart_key_manager import get_dart_api_keys
from config import DART_API_KEY, DART_API_KEY2, DART_API_KEY3, DART_API_KEY4

ROOT=Path(__file__).resolve().parents[2]; RAW=ROOT.parent/'data_raw/dart_major_reports'
SAMPLE=ROOT/'research_outputs/sessionC_factor_reclassified_audit_20261109.json'
SOURCE=ROOT/'research_outputs/session1_factor_reclassified_20261109.json'
OUT=ROOT/'research_outputs/sessionC_factor_sample_fetch_20261109_v2.json'
CALLER='fetch_factor_sample_c106_20261109'

def parse_payload(code,event,rcept,path):
    try:
        import zipfile
        with zipfile.ZipFile(path) as z:
            text=' '.join(z.read(n).decode('utf-8','ignore') for n in z.namelist() if n.lower().endswith(('.xml','.html','.htm')))
        text=re.sub(r'\s+',' ',text)
        m=re.search(r'(\d+)\s*주\s*(?:를|당)\s*(\d+)\s*주',text)
        pct=re.search(r'감자\s*비율[^0-9]{0,20}(\d+(?:\.\d+)?)\s*%',text)
        return {'event_type_text':('병합/분할/감자 원문 문구 포함' if any(k in text for k in ('병합','분할','감자')) else '문구 미확인'),'ratio_text':m.group(0) if m else None,'reduction_percent':float(pct.group(1)) if pct else None,'raw_path':str(path),'rcept_no':rcept}
    except Exception as e:
        return {'raw_path':str(path),'rcept_no':rcept,'parse_error':type(e).__name__}

def find_existing(code, rcept):
    for path in sorted(RAW.glob(f'{code}_*.json')):
        try:
            obj=json.loads(path.read_text())
            if str(obj.get('rcept_no') or obj.get('rceptNo') or '') == str(rcept):
                return path, obj
        except Exception:
            continue
    return None, None

def main():
    d=json.loads(SAMPLE.read_text()); source_rows={(x['stock_code'],x['event_date']):x for x in json.loads(SOURCE.read_text())['rows']}; keys=get_dart_api_keys(); assert keys
    before=json.loads((ROOT/'.api_quota_state.json').read_text())['DART']
    results=[]; RAW.mkdir(parents=True,exist_ok=True)
    for i,x in enumerate(d['events']):
        code=x['stock_code']; event=x['event_date']; r=x.get('source_reconstruction_1_86') or {}
        rcept=r.get('rcept_no') or (x.get('disclosure') or {}).get('rcept_no') or source_rows.get((code,event),{}).get('rcept_no')
        rec={'stock_code':code,'event_date':event,'rcept_no':rcept,'db_factor':x.get('before'),'observed_factor':x['price_window'].get('observed_post_over_pre'),'read_only':True,'db_writes':0}
        if not rcept:
            rec.update(status='NO_RCEPT',reason='source reconstruction has no rcept_no'); results.append(rec); continue
        existing, existing_obj = find_existing(code, rcept)
        path=RAW/f'c106_{code}_{event}_{rcept}.zip'
        if existing:
            rec.update(status='ALREADY_EXISTS',raw_path=str(existing),parsed={'raw_path':str(existing),'rcept_no':rcept,'source_format':'json','fields':{k:existing_obj.get(k) for k in ('event_type','report_name','cr_std','crsc_nstklstprd','bddd','crsc_nstkdlprd','cr_rt_ostk','bfcr_tisstk_ostk','atcr_tisstk_ostk')}})
            results.append(rec); continue
        if path.exists():
            rec.update(status='ALREADY_EXISTS',raw_path=str(path),parsed=parse_payload(code,event,rcept,path)); results.append(rec); continue
        label=f'KEY{i%min(4,len(keys))+1}'
        if not api_limiter.wait('DART',quota_key=label,caller=CALLER):
            rec.update(status='LIMITER_BLOCKED'); results.append(rec); continue
        key=keys[i%len(keys)]
        try:
            resp=requests.get('https://opendart.fss.or.kr/api/document.xml',params={'crtfc_key':key,'rcept_no':rcept},timeout=60)
            if resp.headers.get('content-type','').lower().startswith('application/json') or resp.content[:1]==b'{':
                body=resp.json(); rec.update(status='NO_DATA_013' if str(body.get('status'))=='013' else 'API_ERROR',api_status=body.get('status'),api_message=body.get('message'))
            elif resp.status_code==200 and len(resp.content)>1000:
                path.write_bytes(resp.content); rec.update(status='SAVED',raw_path=str(path),bytes=len(resp.content),parsed=parse_payload(code,event,rcept,path))
            else: rec.update(status='API_ERROR',http_status=resp.status_code,bytes=len(resp.content))
        except Exception as e: rec.update(status='ERROR',reason=type(e).__name__)
        results.append(rec)
    after=json.loads((ROOT/'.api_quota_state.json').read_text())['DART']
    out={'read_only':True,'db_writes':0,'caller':CALLER,'input':str(SAMPLE),'input_sha256':hashlib.sha256(SAMPLE.read_bytes()).hexdigest(),'quota_before':{'today':before.get('today'),'count_today':before.get('count_today'),'key_counts':before.get('key_counts',{})},'quota_after':{'today':after.get('today'),'count_today':after.get('count_today'),'key_counts':after.get('key_counts',{})},'results':results,'counts':{s:sum(r['status']==s for r in results) for s in sorted(set(r['status'] for r in results))},'generated_at':datetime.now(timezone.utc).isoformat()}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'counts':out['counts'],'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()

"""RB3: collect the eight missing CapEx raw files and classify read-only."""
import gzip, json, time, xml.etree.ElementTree as ET
from pathlib import Path
import requests

ROOT=Path('/Volumes/Realtek_NVME/stock_dashboard/runtime')
RAW=Path('/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt')
OUTC=ROOT/'research_outputs/sessionAuto_rb3_candidates_20261114.json'
OUTR=ROOT/'research_outputs/sessionAuto_rb3_classification_20261114.json'
OUTS=ROOT/'research_outputs/sessionAuto_rb3_summary_20261114.md'
TARGETS=[('020400',2025,4,'OFS'),('039010',2024,0,'CFS'),('065650',2025,4,'CFS'),('067170',2025,4,'OFS'),('448900',2023,0,'CFS'),('448900',2023,0,'OFS'),('900270',2025,4,'CFS'),('900310',2025,4,'CFS')]
import sys; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from fin_truth import select_capex_with_cip_period
from scripts.review.apply_cell_fixes import candidate_hash, validate_row

def key_from_env():
    for line in (ROOT/'.env').read_text().splitlines():
        if line.startswith('DART_API_KEY='): return line.split('=',1)[1].strip()
    raise RuntimeError('DART_API_KEY_missing')
def corp_map(codes):
    root=ET.fromstring(Path('/tmp/CORPCODE.xml').read_bytes()); out={}
    for x in root.findall('list'):
        sc=(x.findtext('stock_code') or '').strip()
        if sc in codes: out[sc]=(x.findtext('corp_code') or '').strip()
    return out
def fetch(key,corp,y,rep,fs):
    d=requests.get('https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json',params={'crtfc_key':key,'corp_code':corp,'bsns_year':str(y),'reprt_code':rep,'fs_div':fs},timeout=30).json()
    if d.get('status')!='000': raise RuntimeError(f"DART_{d.get('status')}:{d.get('message','')}")
    return d.get('list',[])
def num(v):
    try: return None if v in (None,'','-') else float(str(v).replace(',',''))
    except Exception: return None
def load(code,y,q,fs):
    p=RAW/code/f'{y}_{q}_{fs}.json.gz'
    if not p.exists(): return None,str(p),'RAW_FILE_MISSING'
    try: return json.loads(gzip.decompress(p.read_bytes())),str(p),None
    except Exception as e: return None,str(p),'RAW_PARSE_ERROR:'+type(e).__name__
def selected(c,code,y,q,fs):
    rows=c.execute('SELECT id,stock_code,year,quarter,is_annual,report_type,capex,capex_q FROM cash_flow_data WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s',(code,y,q,fs)).fetchall()
    rows=[r for r in rows if (q==0 and bool(r[4])) or (q!=0 and not bool(r[4]))]
    return sorted(rows,key=lambda r:(0 if str(r[5])=='CFS' else 1,-int(r[0])))[0] if rows else None
def main():
    # Generated review artifacts are reproducible and may be refreshed; raw files are never overwritten.
    key=key_from_env(); cmap=corp_map({x[0] for x in TARGETS}); fetched=[]; existing=[]; failures=[]
    for code,y,q,fs in TARGETS:
        p=RAW/code/f'{y}_{q}_{fs}.json.gz'
        try:
            if p.exists(): existing.append({'key':[code,y,q,fs],'path':str(p),'reason':'EXISTING_FILE_NOT_OVERWRITTEN'}); continue
            rep={0:'11011',1:'11013',2:'11012',3:'11014',4:'11011'}[q]
            rows=fetch(key,cmap[code],y,rep,fs)
            p.parent.mkdir(parents=True,exist_ok=True)
            with p.open('xb') as f: f.write(gzip.compress(json.dumps(rows,ensure_ascii=False).encode('utf-8')))
            fetched.append({'key':[code,y,q,fs],'path':str(p),'rows':len(rows),'schema':'DART fnlttSinglAcntAll list gzip JSON'})
            time.sleep(0.8)
        except Exception as e:
            msg=str(e); failures.append({'key':[code,y,q,fs],'path':str(p),'reason':msg,'retry':not msg.startswith('DART_013')})
    c=connect_primary_db(readonly=True,timeout=900); results=[]; candidates=[]
    for code,y,q,fs in TARGETS:
        row=selected(c,code,y,q,fs); before=None if not row else num(row[6] if q==0 else row[7])
        fgrow=c.execute("SELECT fnguide_value FROM financial_field_verification WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s AND field='capex' ORDER BY verified_at DESC NULLS LAST LIMIT 1",(code,y,q,fs)).fetchone(); fg=None if not fgrow else num(fgrow[0])
        raw,path,err=load(code,y,q,fs); hit=None; policy=None; reason=err; evidence=[]
        try:
            if err: raise RuntimeError(err)
            if q==4:
                annual,_,ea=load(code,y,0,fs); q3,_,e3=load(code,y,3,fs)
                if ea or e3: raise RuntimeError(ea or e3)
                hit=select_capex_with_cip_period(annual,q3,quarter=4,allow_cip_addon=True,allow_capitalized_borrowing_cost=False)
            elif q in (2,3):
                prev,_,ep=load(code,y,q-1,fs)
                if ep: raise RuntimeError(ep)
                hit=select_capex_with_cip_period(raw,prev,quarter=q,allow_cip_addon=True,allow_capitalized_borrowing_cost=False)
            else: hit=select_capex_with_cip_period(raw,None,quarter=1,allow_cip_addon=True,allow_capitalized_borrowing_cost=False)
            evidence=[hit] if hit else []; policy=None if not hit else abs(num(hit.get('thstrm_amount')) or 0); reason=None if hit else 'CAPEX_ACCOUNT_NOT_FOUND'
        except Exception as e: reason=str(e)
        tol=max(2000000,abs(fg or 0)*.005) if fg is not None else None; close=policy is not None and fg is not None and abs(policy-fg)<=tol
        cls='A' if row and policy is not None and before!=policy and close else ('C' if close else 'B')
        if any(x['key']==[code,y,q,fs] and str(x['reason']).startswith('DART_013') for x in failures): cls='B'; reason='원문 없음(DART 013)'
        accounts=[{'account_id':x.get('account_id'),'account_nm':x.get('account_nm'),'thstrm_amount':x.get('thstrm_amount'),'thstrm_q_amount':x.get('thstrm_q_amount')} for x in evidence if x]
        rec={'key':[code,y,q,fs,'capex'],'classification':cls,'reason':reason or ('DB differs from policy and policy matches FnGuide within tolerance' if cls=='A' else 'policy value not independently convergent with FnGuide'),'row_id':None if not row else int(row[0]),'before':before,'policy_value':policy,'fnguide_value':fg,'raw_paths':[path],'rcept_nos':sorted({str(x.get('rcept_no')) for x in evidence if x and x.get('rcept_no')}),'account_rows':accounts,'tolerance':tol,'period_rule':'Q4=연간-Q3누계' if q==4 else ('연간 직접' if q==0 else '분기 누계 차분'),'failure':reason}
        results.append(rec)
        if cls=='A':
            cand={'table':'cash_flow_data','op':'UPDATE','row_id':int(row[0]),'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':'capex' if q==0 else 'capex_q','before':before,'after':policy,'source':'dart_capex_policy_rb3_20261114','as_of':'2026-11-14','rcept_no':rec['rcept_nos'][0] if rec['rcept_nos'] else None,'evidence':{'raw_paths':[path],'account_rows':accounts,'fnguide_value':fg,'tolerance':tol}}
            validate_row(cand); candidates.append(cand)
    c.close(); h=candidate_hash(candidates)
    OUTC.write_text(json.dumps({'candidates':candidates,'summary':{'candidate_hash':h}},ensure_ascii=False,indent=2)+'\n')
    counts={k:sum(r['classification']==k for r in results) for k in 'ABCD'}
    OUTR.write_text(json.dumps({'read_only':True,'db_writes':0,'targets':len(TARGETS),'fetched':fetched,'existing_not_overwritten':existing,'failures':failures,'rows':results,'classification_counts':counts,'candidates':len(candidates),'candidate_hash':h},ensure_ascii=False,indent=2)+'\n')
    OUTS.write_text('# RB3 원문 부재 8칸 수집·재분류 요약\n\n- 대상: 8칸\n- 신규 원문: '+str(len(fetched))+'건; 이미 수집되어 덮어쓰지 않은 파일: '+str(len(existing))+'건\n- DART 013 실패: '+str(sum(str(x['reason']).startswith('DART_013') for x in failures))+'건 (재시도 0)\n- DB 쓰기: 0; 서비스 재시작: 없음\n- 재분류: '+json.dumps(counts,ensure_ascii=False)+'\n- A 후보: '+str(len(candidates))+'건; candidate_hash: `'+h+'` (`candidate_hash`/`validate_row` 실제 호출)\n\n## 실패\n\n'+('\n'.join('- '+str(x['key'])+': '+x['reason'] for x in failures) if failures else '- 없음')+'\n')
    print(json.dumps({'fetched':len(fetched),'failures':len(failures),'counts':counts,'candidates':len(candidates),'candidate_hash':h},ensure_ascii=False))
if __name__=='__main__': main()

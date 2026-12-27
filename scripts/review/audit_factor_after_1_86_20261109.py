"""C-105 read-only reclassification using 1-86 reconstruction plus local raw evidence."""
import hashlib, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

ROOT=Path('/Volumes/Realtek_NVME/stock_dashboard')
OUT=ROOT/'runtime/research_outputs/sessionC_factor_after_1_86_20261109.json'
BASE=ROOT/'runtime/research_outputs/sessionC_factor_reclassified_audit_20261109.json'
RECON=ROOT/'runtime/research_outputs/session1_factor_direction_reconstruction_20261109.json'
RAW=ROOT/'data_raw/dart_major_reports'

def main():
    base=json.loads(BASE.read_text()); recon=json.loads(RECON.read_text())
    bykey={(x['stock_code'],x['event_date']):x for x in recon.get('candidates',[])}
    events=[]
    for x in base['events']:
        y=dict(x); r=bykey.get((x['stock_code'],x['event_date']))
        y['source_reconstruction_1_86']=r
        y['local_raw_exact_match_paths']=[]
        if r and r.get('rcept_no'):
            for p in RAW.glob(f"{x['stock_code']}_*.json"):
                try:
                    d=json.loads(p.read_text())
                    if any(str(i.get('rcept_no'))==str(r['rcept_no']) for i in d.get('list',[]) or []):
                        y['local_raw_exact_match_paths'].append(str(p))
                except Exception: pass
        if y['local_raw_exact_match_paths'] and r:
            y['reclassification']='원문 확인 필요(파일 존재; 원문 필드 재파싱 대상)'
        elif r and r.get('rcept_no'):
            y['reclassification']='판정 불가(1-86 rcept는 있으나 로컬 원문 파일 미확인)'
        else:
            y['reclassification']='판정 불가(공시 식별자 없음)'
        y['apply_candidate']=None
        events.append(y)
    counts={}
    for x in events: counts[x['reclassification']]=counts.get(x['reclassification'],0)+1
    out={'read_only':True,'db_writes':0,'source_1_86':str(RECON.relative_to(ROOT/'runtime')),'sample_seed':base['seed'],'sample_size':len(events),'priority_events':[x for x in events if (x['stock_code'],x['event_date']) in {('000300','2024-10-25'),('001260','2012-03-16'),('001260','2013-02-15')}], 'counts':counts,'events':events,'apply_candidates':[],'candidate_hash':hashlib.sha256(b'[]').hexdigest(),'rules_for_164':['원문 rcept_no exact match 필수','공시 유형·비율·효력일/변경상장일을 원문 필드로 확인','주식 수 factor와 가격 관측비는 기준일/거래정지 구간을 분리','DB 틀림은 원문 factor가 확정되고 가격·주식수 이력과 모두 모순되지 않을 때만 인정'],'limitations':['1-86 reconstruction output contains rcept/reconstructed rows but no raw document path payload for the priority 2012/2024 reports','no apply_cell_fixes dry-run was run because no proven DB-wrong row exists']}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2))
    print(json.dumps({'output':str(OUT),'sample_size':len(events),'counts':counts,'apply_candidates':0},ensure_ascii=False))
if __name__=='__main__': main()

from __future__ import annotations
import hashlib, json, time
from collections import Counter
from datetime import datetime, timezone, timedelta
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import collectors.fnguide_financial_collector as fg
OUT=ROOT/'research_outputs/sessionC_fnguide_fetch_20261104.json'
DA=ROOT/'research_outputs/sessionC_da_revert_v2_20261103.json'
CAP=ROOT/'research_outputs/sessionB_capex_fetch_plan_20261104.json'
PRIORITY=ROOT/'research_outputs/fnguide_priority_20261107.json'
def main():
    da=json.loads(DA.read_text()); cap=json.loads(CAP.read_text())
    codes=[]
    for r in da.get('rows',[]):
        if r.get('decision')=='candidate_restore_depreciation': codes.append(str(r['stock_code']))
    for r in cap.get('priority',[]): codes.append(str(r['stock_code']))
    c=connect_primary_db(readonly=True,timeout=900)
    rows=c.execute("select stock_code from stock_universe where market in ('유가증권','코스닥','KOSPI','KOSDAQ') and coalesce(stock_type,'보통주')='보통주' and coalesce(stock_name,'') not like '%ETF%' and coalesce(stock_name,'') not like '%ETN%'").fetchall(); allowed={str(r[0]) for r in rows}; c.close()
    targets=sorted(set(codes)&allowed)
    if PRIORITY.exists():
        ordered=[str(x['stock_code']) for x in json.loads(PRIORITY.read_text()).get('priority', [])]
        rank={code:i for i,code in enumerate(ordered)}
        targets=sorted(set(targets), key=lambda code:(rank.get(code, len(rank)), code))
    now_dt=datetime.now(timezone.utc); now=now_dt.isoformat(); success=[]; failed=[]; used=0
    interrupted=False
    # Resume contract: skip stocks with a fresh snapshot from this KST day.
    kst_today_start=(now_dt+timedelta(hours=9)).date()
    cutoff=datetime.combine(kst_today_start-timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)-timedelta(hours=9)
    c=connect_primary_db(readonly=True,timeout=900)
    fresh={str(r[0]) for r in c.execute("select distinct stock_code from financial_source_snapshot where data_source='fnguide' and fetched_at >= %s",(cutoff.isoformat(),)).fetchall()}
    c.close()
    targets=[x for x in targets if x not in fresh]
    # Do not consume beyond the shared limiter's remaining daily quota.
    state_path=ROOT/'.api_quota_state.json'
    try: used_before=int(json.loads(state_path.read_text()).get('FNGUIDE',{}).get('count_today',0))
    except Exception: used_before=0
    budget=max(0,1500-used_before)
    for i,code in enumerate(targets,1):
        if used >= budget: break
        got=False; err=''
        for attempt in (1,2):
            try:
                r=fg.fetch_fnguide_all(code,'CFS',annual_only=False); used+=1
                if r and r.get('quarterly'):
                    conn=connect_primary_db(timeout=120); fetched=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
                    n=0
                    for y,qmap in r['quarterly'].items():
                        for q,data in qmap.items():
                            if data and q in (1,2,3): fg.save_snapshot(conn,code,int(y),int(q),0,'CFS',r['source_url'],data,fetched); n+=1
                    conn.commit(); conn.close()
                    if n: success.append({'stock_code':code,'snapshots':n,'fetched_at':fetched}); got=True; break
                err='empty quarterly response'
            except KeyboardInterrupt:
                interrupted=True; err='interrupted_by_operator'; break
            except Exception as e: err=type(e).__name__+': '+str(e)[:180]
            if attempt==1: time.sleep(3)
        if not got: failed.append({'stock_code':code,'reason':err})
        if interrupted: break
        if i%25==0: print(f'{i}/{len(targets)} success={len(success)} failed={len(failed)}',flush=True)
    # Collection contract: the collector writes snapshots only; no ledger writes.
    result={'run_id':'sessionC_fnguide_fetch_20261104','generated_at':now,'input_sha256':hashlib.sha256((DA.read_bytes()+CAP.read_bytes())).hexdigest(),'db_writes':0,'read_only':False,'counts':{'target_stocks':len(targets),'fresh_skipped_stocks':len(fresh & set(codes) & allowed),'success_stocks':len(success),'failed_stocks':len(failed),'remaining_targets':len(targets)-len(success)-len(failed)},'quota':{'used_before':used_before,'used_this_resume':used,'used_total_estimate':used_before+used,'daily_limit':1500,'remaining_estimate':max(0,1500-used_before-used)},'interrupted':interrupted,'success':success,'failed':failed,'dry_runs':{'da_q_fill':{'approval_ref':'da_q_fill_20261104_v1','candidates':[]},'da_fnguide_apply':{'approval_ref':'da_fnguide_apply_20261104_v1','candidates':[]}},'readback_plan':'approval 후 backup → batch apply → every-cell readback; this run has no ledger writes','modified_files':[str(OUT.relative_to(ROOT)),str(Path(__file__).relative_to(ROOT))],'source_policy':'existing collectors.fnguide_financial_collector.fetch_fnguide_all/save_snapshot; snapshot-only; resume skips fresh stocks; one retry'}
    OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'output':str(OUT),'counts':result['counts'],'quota':result['quota']},ensure_ascii=False))
if __name__=='__main__': main()

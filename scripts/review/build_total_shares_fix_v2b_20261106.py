#!/usr/bin/env python3
"""Read-only neighbor-outlier gate for total_shares zero placeholders."""
import hashlib, json, statistics, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db

ROOT=Path(__file__).resolve().parents[2]
INPUT=ROOT/'research_outputs/total_shares_fix_v2_20261106.json'
OUT=ROOT/'research_outputs/total_shares_fix_v2b_20261106.json'

def period_index(year, quarter):
    return int(year)*4 + (4 if int(quarter) in (0,4) else int(quarter))

def main():
    src=json.loads(INPUT.read_text()); base=src.get('candidates',[])
    conn=connect_primary_db(readonly=True,timeout=900)
    rows=[]; counts={'candidate':0,'hold_neighbor_outlier':0,'no_neighbor':0,'event_included':0}
    try:
        for x in base:
            key=(x['stock_code'],x['report_type']); idx=period_index(x['year'],x['quarter'])
            neigh=conn.execute("SELECT year,quarter,total_shares FROM financial_data WHERE stock_code=%s AND report_type=%s AND total_shares IS NOT NULL AND total_shares<>0",key).fetchall()
            vals=[float(r[2]) for r in neigh if abs(period_index(r[0],r[1])-idx)<=4]
            median=statistics.median(vals) if vals else None
            ratio=float(x['after'])/median if median else None
            events=[]
            # security_share_history has no event_type; abrupt share-count changes are the
            # available KRX event evidence and retain the effective date/source.
            hist=conn.execute("SELECT effective_from,shares_issued,source FROM security_share_history WHERE stock_code=%s ORDER BY effective_from",(x['stock_code'],)).fetchall()
            for i in range(1,len(hist)):
                prev=float(hist[i-1][1] or 0); cur=float(hist[i][1] or 0)
                if prev>0 and cur>0 and (cur/prev>=1.5 or cur/prev<=2/3):
                    events.append({'effective_from':hist[i][0],'shares_issued':cur,'source':hist[i][2],'event_inferred':'share_count_change'})
            rec=dict(x);rec.update({'neighbor_nonzero_count':len(vals),'neighbor_median':median,'after_to_neighbor_median':ratio,'krx_share_events':events})
            if median is None:
                counts['no_neighbor']+=1;counts['candidate']+=1;rec['guard']='no_neighbor'
            elif 0.5<=ratio<=2:
                counts['candidate']+=1;rec['guard']='pass'
            elif events:
                counts['candidate']+=1;counts['event_included']+=1;rec['guard']='event_override'
            else:
                counts['hold_neighbor_outlier']+=1;rec['guard']='hold_neighbor_outlier'
            rows.append(rec)
    finally: conn.close()
    candidates=[r for r in rows if r['guard'] in ('pass','no_neighbor','event_override')]
    h=hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
    out={'run_id':'total_shares_fix_v2b_20261106','read_only':True,'db_writes':0,'input_sha256':hashlib.sha256(INPUT.read_bytes()).hexdigest(),'candidate_hash':h,'summary':{'candidate_hash':h,'planned_cells':len(candidates)},'counts':counts,'rows':rows,'candidates':candidates,'apply_plan':{'batch_size':1000,'batch_readback':True,'db_writes':0}}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'output':str(OUT),'candidate_hash':h,'counts':counts,'planned_cells':len(candidates),'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()

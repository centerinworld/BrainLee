#!/usr/bin/env python3
"""Read-only incremental D&A candidates from new FnGuide snapshots."""
import argparse,hashlib,json,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db

def candidate_hash(rows):
    return hashlib.sha256('\n'.join(sorted(f"{x['row_id']}|{x['field']}|{x['before']}|{x['after']}" for x in rows)).encode()).hexdigest()

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--since',required=True); ap.add_argument('--output',default='research_outputs/da_fnguide_incremental_20261106.json'); a=ap.parse_args()
    c=connect_primary_db(readonly=True,timeout=900)
    rs=c.execute("select id,stock_code,year,quarter,report_type,raw_data_json,fetched_at,source_url from financial_source_snapshot where data_source='fnguide' and fetched_at>%s and raw_data_json is not null order by fetched_at",(a.since,)).fetchall()
    latest={}
    for r in rs:
        try:o=json.loads(r[5])
        except Exception:continue
        latest[(r[1],int(r[2]),int(r[3]),r[4])]={'id':int(r[0]),'obj':o,'fetched_at':r[6],'source_url':r[7]}
    rows=[]; held=Counter()
    for (code,y,q,fs),s in latest.items():
        val=s['obj'].get('depreciation_q',s['obj'].get('depreciation_amortization'))
        for field,after in [('depreciation_q',val)]:
            table='cash_flow_data'; db=c.execute("select id,depreciation_q,data_source from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id desc limit 1",(code,y,q,fs)).fetchone()
            if after is None: held['snapshot_has_no_value']+=1; continue
            if not db: held['row_missing']+=1; continue
            if any(z in str(db[2] or '').lower() for z in ('restated','fnguide_direct','q2_fix','fixed170','ofs_fill')): held['protected']+=1; continue
            if float(after)<=0: held['nonpositive_da']+=1; continue
            before=db[1]; diff=abs(float(before or 0)-float(after)); rel=diff/max(abs(float(before or 0)),abs(float(after)),1.0)
            if diff<=2_000_000 or rel<=0.005: held['within_tolerance']+=1; continue
            rows.append({'row_id':int(db[0]),'table':table,'field':field,'op':'null_fill' if before is None else 'value_fill','before':before,'after':float(after),'source':'fnguide_direct','as_of':s['fetched_at'],'snapshot_key':{'snapshot_row_id':s['id'],'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':field},'snapshot_source_url':s['source_url']})
        if q>0:
            comps=[]
            for pq in range(1,q+1):
                z=latest.get((code,y,pq,fs)); v=None if not z else z['obj'].get('depreciation_q',z['obj'].get('depreciation_amortization'))
                if v is None: comps=None; break
                comps.append(float(v))
            if comps is None: held['yt_component_missing']+=1; continue
            after=sum(comps); db=c.execute("select id,depreciation_amortization,data_source from financial_data where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id desc limit 1",(code,y,q,fs)).fetchone()
            if not db: held['row_missing']+=1; continue
            if any(z in str(db[2] or '').lower() for z in ('restated','fnguide_direct','q2_fix','fixed170','ofs_fill')): held['protected']+=1; continue
            if after<=0: held['nonpositive_da']+=1; continue
            before=db[1]; diff=abs(float(before or 0)-after); rel=diff/max(abs(float(before or 0)),abs(after),1.0)
            if diff<=2_000_000 or rel<=0.005: held['within_tolerance']+=1; continue
            rows.append({'row_id':int(db[0]),'table':'financial_data','field':'depreciation_amortization','op':'null_fill' if before is None else 'value_fill','before':before,'after':after,'source':'fnguide_direct','as_of':s['fetched_at'],'snapshot_key':{'snapshot_row_id':s['id'],'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':'depreciation_amortization'},'yt_components':comps,'snapshot_source_url':s['source_url']})
    out={'read_only':True,'db_writes':0,'since':a.since,'snapshot_rows_after_since':len(rs),'snapshot_keys':len(latest),'rows':rows,'counts':dict(Counter(x['field'] for x in rows)),'held_reason_counts':dict(held),'candidate_hash':candidate_hash(rows),'candidate_hash_definition':'sha256(\\n.join(sorted(row_id|field|before|after)))'}
    Path(ROOT/a.output).write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)); print(json.dumps({'output':a.output,'snapshots':len(rs),'candidates':len(rows),'counts':dict(Counter(x['field'] for x in rows)),'candidate_hash':out['candidate_hash'][:12],'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()

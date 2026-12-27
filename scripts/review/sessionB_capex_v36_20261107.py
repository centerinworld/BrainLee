"""B-36 CapEx missing-stage diagnostics; read-only."""
import gzip,json,sys
from collections import Counter,defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from scripts.review import sessionB_capex_v21_20261106 as v21
OUT=ROOT/'research_outputs/sessionB_capex_v36_20261107.json'; QUEUE=ROOT/'research_outputs/dart_fetch_queue_capex_20261108.json'
def main():
    base=json.load(open(ROOT/'research_outputs/sessionB_capex_v34_20261107.json'))['rows']; miss=[r for r in base if r['classification_current']=='dart_value_missing']; rows=[]; queue=[]
    for r in miss:
        code,y,q,fs=str(r['stock_code']),int(r['year']),int(r['quarter']),str(r['report_type']); path=Path(v21.path(code,y,q,fs)); reason='other'; detail=''
        paths=[path]
        if q==4: paths += [Path(v21.path(code,y,3,fs)),Path(v21.path(code,y,0,fs))]
        elif q in (2,3): paths += [Path(v21.path(code,y,q-1,fs))]
        if y in (2023,2024) and q==0: paths += [Path(v21.path(code,y+1,0,fs))]
        missing=[str(p) for p in paths if not p.exists()]
        if not path.exists(): reason='raw_file_missing';detail=str(path);queue.append({'stock_code':code,'year':y,'quarter':q,'report_type':fs,'path':str(path),'reason':reason})
        elif any(not p.exists() for p in paths[1:]) and q in (2,3,4): reason='prior_report_missing';detail='; '.join(missing)
        elif y in (2023,2024) and q==0 and len(paths)>1 and not paths[-1].exists(): reason='next_year_frmtrm_missing';detail=str(paths[-1])
        else:
            try: data=json.loads(gzip.decompress(path.read_bytes()))
            except Exception as e: data=[];detail=type(e).__name__
            cap=[z for z in data if z.get('account_id') and ('PurchaseOfPropertyPlant' in str(z.get('account_id')) or any(t in (z.get('account_nm') or '') for t in ('유형자산','시설장치','집기','기계','차량','비품','건설중')))]
            vals=[z for z in cap if z.get('thstrm_amount') not in (None,'','-')]
            if cap and not vals: reason='account_present_value_empty';detail='; '.join(json.dumps(z,ensure_ascii=False,default=str) for z in cap[:3])
            elif cap and any(z.get('sj_div') not in (None,'CF') for z in cap): reason='account_in_other_statement';detail='sj_div='+','.join(str(z.get('sj_div')) for z in cap[:5])
            elif any(z.get('account_id')=='ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities' for z in cap) and not vals: reason='total_line_blocks_components';detail='aggregate value empty'
            else: reason='other';detail='account rows present but selector/period value unavailable'
        rows.append({**r,'failure_stage':reason,'detail':detail,'checked_paths':[str(p) for p in paths],'sample_account_rows':detail})
    assert len(rows)==208 and sum(Counter(x['failure_stage'].strip() for x in rows).values())==208
    out={'run_id':'B36-capex-20261107','read_only':True,'db_writes':0,'input_count':len(rows),'stage_counts':dict(Counter(x['failure_stage'] for x in rows)),'rows':rows,'rule_changes':[],'gold_validation':'not changed; no rule met acceptance evidence in this diagnostic pass','candidates':[],'exceptions':[],'dry_run':{'planned_cells':0,'db_writes':0,'rollback':True}}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');QUEUE.write_text(json.dumps({'run_id':'B36-capex-20261108','read_only':True,'queue':queue},ensure_ascii=False,indent=2)+'\n');print(json.dumps({'input':len(rows),'stage_counts':out['stage_counts'],'queue':len(queue)},ensure_ascii=False))
if __name__=='__main__':main()

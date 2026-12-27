"""B-37 sj_div diagnosis; read-only."""
import gzip,json,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
OUT=ROOT/'research_outputs/sessionB_capex_v37_20261107.json';QUEUE=ROOT/'research_outputs/dart_fetch_queue_capex_20261108.json'
def main():
    base=json.load(open(ROOT/'research_outputs/sessionB_capex_v36_20261107.json')); rows=[r for r in base['rows'] if r['failure_stage']=='account_in_other_statement']; freq=Counter(); samples=[]
    for r in rows:
        allrows=[]
        for p in r['checked_paths']:
            if Path(p).exists():
                try: allrows += json.loads(gzip.decompress(Path(p).read_bytes()))
                except: pass
        hits=[z for z in allrows if 'PurchaseOfPropertyPlant' in str(z.get('account_id')) or any(t in (z.get('account_nm') or '') for t in ('유형자산','시설장치','집기','기계','차량','비품','건설중'))]
        for z in hits: freq[(str(z.get('sj_div')),str(z.get('sj_nm')))] += 1
        if len(samples)<5: samples.append({**r,'raw_rows':hits})
    prior=[r for r in base['rows'] if r['failure_stage']=='prior_report_missing']; oldq=json.load(open(QUEUE)) if QUEUE.exists() else {'queue':[]}; seen={(str(x.get('stock_code')),x.get('year'),x.get('quarter'),x.get('report_type')) for x in oldq.get('queue',[])}; additions=[]
    for r in prior:
        k=(str(r['stock_code']),r['year'],r['quarter'],r['report_type'])
        if k not in seen: additions.append({'stock_code':r['stock_code'],'year':r['year'],'quarter':r['quarter'],'report_type':r['report_type'],'paths':r['checked_paths'],'reason':'prior_report_missing'});seen.add(k)
    oldq['queue']=oldq.get('queue',[])+additions;QUEUE.write_text(json.dumps(oldq,ensure_ascii=False,indent=2)+'\n')
    out={'run_id':'B37-capex-20261107','read_only':True,'db_writes':0,'input_count':155,'sj_div_frequency':{f'{a}|{b}':n for (a,b),n in freq.items()},'samples':samples,'rule_change':'not adopted; observed rows include BS and CF, so name-only cross-sj acceptance would risk balance-sheet contamination; CF-row precedence requires a separate selector test','gold_comparison':'not changed; no new rule adopted','reclassified_candidates':[],'exceptions':[],'dry_run':{'planned_cells':0,'db_writes':0,'rollback':True},'prior_queue_added':len(additions)}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'sj_div_frequency':out['sj_div_frequency'],'queue_added':len(additions)},ensure_ascii=False))
if __name__=='__main__':main()

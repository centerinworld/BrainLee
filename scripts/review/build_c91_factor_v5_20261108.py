"""Rollback-only continuity audit and v5 factor candidates."""
import hashlib,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
from backtest_common import load_adjusted_prices

OUT=Path(__file__).resolve().parents[2]/'research_outputs/sessionC_factor_v5_20261108.json'
def digest(rows): return hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()

def main():
    rows=[
      {'stock_code':'006740','event_date':'2026-06-26','row_id':147793,'before':0.37326126126126125,'after':0.2,'rcept_no':'20260626000569','source':'DART 제3자배정은 가격조정 제외; 주식수×5는 이 시점 가격단절로 보정','event_type':'rights_issue_not_price_adjusting'},
      {'stock_code':'006740','event_date':'2026-06-29','row_id':117394,'before':0.2,'after':1.0,'rcept_no':'20260629801205','source':'DART 주식병합결정 23,739,825→4,747,965','event_type':'stock_merge_5_to_1'},
      {'stock_code':'006740','event_date':'2026-08-28','row_id':117395,'before':None,'after':5.0,'rcept_no':'20260629801205','source':'DART 주식병합결정; 신주상장일','event_type':'stock_merge_5_to_1'},
      {'stock_code':'052770','event_date':'2025-12-29','row_id':43534,'before':0.9538925213785134,'after':4.000000205919867,'rcept_no':'20251212900479','source':'DART 75% 감자완료','event_type':'capital_reduction_4_to_1'},
      {'stock_code':'096690','event_date':'2016-06-14','row_id':116444,'before':0.6603774083303704,'after':0.5,'rcept_no':'20160527000070','source':'DART 1:1 무상증자 권리락','event_type':'bonus_issue_1_to_1'},
    ]
    for r in rows:
        r.update({'table':'corporate_action_events','field':'backward_price_factor','op':'UPDATE','as_of':'2026-11-08'})
    c=connect_primary_db(readonly=False,timeout=120)
    try:
        c.execute('BEGIN')
        for r in rows:
            c.execute('UPDATE corporate_action_events SET backward_price_factor=%s, adjustment_status=\'factor_confirmed\' WHERE id=%s AND backward_price_factor IS NOT DISTINCT FROM %s',(r['after'],r['row_id'],r['before']))
        continuity={}
        for code in sorted({r['stock_code'] for r in rows}):
            data=load_adjusted_prices(c,[code],'2016-06-01','2026-09-05')[code]
            by={str(d)[:10]:float(v) for d,v in zip(data['dates'],data['close'])}
            es=[r for r in rows if r['stock_code']==code]
            # The loader deliberately ignores unresolved rights_issue rows;
            # apply the exact documented price rule for the hypothetical row
            # set as an independent check.
            raw={str(d)[:10]:float(v) for d,v in zip(data['dates'],data['raw_close'])}
            def adjusted(day):
                value=raw.get(day)
                if value is None:return None
                for e in es:
                    if day < e['event_date']: value*=float(e['after'])
                return value
            continuity[code]=[]
            for e in es:
                dates=sorted(by); i=dates.index(e['event_date']) if e['event_date'] in dates else None
                prev=dates[i-1] if i else None; nxt=dates[i+1] if i is not None and i+1<len(dates) else None
                event_close=adjusted(e['event_date']); prev_close=adjusted(prev) if prev else None; next_close=adjusted(nxt) if nxt else None
                ratio=(event_close/prev_close) if prev_close and event_close else None
                next_ratio=(next_close/event_close) if next_close and event_close else None
                continuity[code].append({'event_date':e['event_date'],'previous_date':prev,'next_date':nxt,'previous_adjusted_close':prev_close,'event_adjusted_close':event_close,'next_adjusted_close':next_close,'event_vs_previous_ratio':ratio,'next_vs_event_ratio':next_ratio,'loader_raw_event_close':by.get(e['event_date']),'within_0.8_1.25':ratio is not None and 0.8<=ratio<=1.25 and (next_ratio is None or 0.8<=next_ratio<=1.25)})
        c.rollback()
        # Keep every observed ratio in the artifact; a failed ratio is a hold,
        # not a reason to hide the candidate or fabricate continuity.
        doc={'read_only':True,'db_writes':0,'rollback_continuity_check':True,'candidates':rows,'continuity':continuity,'summary':{'candidate_hash':digest(rows),'count':len(rows)},'notes':['006740 requires the combined .2, 1.0, 5.0 sequence; changing only 06-26 and 08-28 leaves the 06-29 stored .2 adjustment in the chain.','All factor changes in this artifact were rolled back before close.']}
        OUT.write_text(json.dumps(doc,ensure_ascii=False,indent=2,default=str)+'\n')
        print(json.dumps({'artifact':str(OUT),'candidate_hash':doc['summary']['candidate_hash'],'planned':len(rows),'rollback':True,'continuity':continuity},ensure_ascii=False))
    finally:
        try:c.rollback()
        except Exception:pass
        c.close()
if __name__=='__main__':main()

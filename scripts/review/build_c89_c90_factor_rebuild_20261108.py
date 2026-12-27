"""Read-only rebuild of the 006740/052770/096690 factor candidates."""
import hashlib, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db

OUT=Path(__file__).resolve().parents[2]/'research_outputs/sessionC_006740_rebuild_20261107.json'

def h(rows):
    return hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()

def main():
    c=connect_primary_db(readonly=True,timeout=30)
    try:
        events={}
        for code in ('006740','052770','096690'):
            events[code]=[list(r) for r in c.execute("select id,event_date,event_type,old_shares,new_shares,share_ratio,backward_price_factor,evidence_report_name,evidence_rcept_no,source,adjustment_status from corporate_action_events where stock_code=%s order by event_date,id",(code,)).fetchall()]
        p=c.execute("select date,close from price_history where stock_code='006740' and date in ('2026-08-04','2026-08-28') order by date").fetchall()
        observed_006740=float(p[1][1])/float(p[0][1])
        candidates=[
          {'stock_code':'006740','event_date':'2026-06-26','event_type':'third_party_rights_issue_not_price_adjusting','table':'corporate_action_events','field':'backward_price_factor','row_id':147793,'before':0.37326126126126125,'after':1.0,'source':'DART major report: third-party allotment is not a price adjustment','as_of':'2026-11-08','rcept_no':'20260626000569','price_prev':None,'price_event':None,'observed_factor':None,'evidence':'신주 3,695,110주·발행가 1,299원; 기존 주주 권리 없음'},
          {'stock_code':'006740','event_date':'2026-08-28','event_type':'stock_merge_5_to_1','table':'corporate_action_events','field':'backward_price_factor','row_id':117395,'before':None,'after':5.0,'source':'DART 주식병합결정','as_of':'2026-11-08','rcept_no':'20260629801205','price_prev':{'date':'2026-08-04','close':float(p[0][1])},'price_event':{'date':'2026-08-28','close':float(p[1][1])},'observed_factor':observed_006740,'evidence':'23,739,825주 → 4,747,965주; 효력 2026-08-07; 신주상장 2026-08-28'},
          {'stock_code':'052770','event_date':'2025-12-29','event_type':'capital_reduction_75pct_4_to_1','table':'corporate_action_events','field':'backward_price_factor','row_id':43534,'before':0.9538925213785134,'after':4.000000205919867,'source':'DART 감자완료','as_of':'2026-11-08','rcept_no':'20251212900479','price_prev':{'date':'2025-12-26','close':247.0},'price_event':{'date':'2025-12-29','close':952.0},'observed_factor':3.854251012145749,'evidence':'75% 감자, 효력 2025-12-10, 변경상장 2025-12-29'},
          {'stock_code':'096690','event_date':'2016-06-14','event_type':'bonus_issue_1_to_1','table':'corporate_action_events','field':'backward_price_factor','row_id':116444,'before':0.6603774083303704,'after':0.5,'source':'DART 무상증자 1:1','as_of':'2026-11-08','rcept_no':'20160527000070','price_prev':{'date':'2016-06-13','close':8120.0},'price_event':{'date':'2016-06-14','close':4105.0},'observed_factor':0.5055418719211823,'evidence':'2016-06-14 권리락, 1:1 무상증자; 별도 1:5 액면분할 row 116445 factor 0.2 확인'},
        ]
        for r in candidates:
            assert r['row_id'] is not None and r['rcept_no']
        doc={'read_only':True,'db_writes':0,'all_006740_events':events,'candidates':candidates,'summary':{'candidate_hash':h(candidates),'count':len(candidates)},'observations':{'006740_price_ratio':observed_006740,'006740_price_rows':[list(x) for x in p]},'notes':['033180 excluded: session1 confirmed third-party rights issue with no split/merge/bonus evidence.','096690 2016-08-26 1:5 split exists as row 116445 with factor 0.2; no correction proposed.','006740 2026-08-28 row exists but is typed rights_issue; UPDATE-only candidate is retained for review because user requested the listing-date row be corrected to factor 5.']}
        OUT.write_text(json.dumps(doc,ensure_ascii=False,indent=2,default=str)+'\n')
        print(json.dumps({'artifact':str(OUT),'candidate_hash':doc['summary']['candidate_hash'],'candidate_count':4,'db_writes':0,'006740_event_count':len(events['006740']),'006740_observed_factor':observed_006740},ensure_ascii=False))
    finally:c.close()
if __name__=='__main__':main()

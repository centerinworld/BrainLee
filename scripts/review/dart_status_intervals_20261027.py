#!/usr/bin/env python3
"""Read-only DART/KRX trading-status intervals and impact simulation."""
from __future__ import annotations
import csv, json, sys
from collections import Counter
from datetime import datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db  # noqa: E402

OUT=ROOT/'research_outputs/dart_status_intervals_20261027.json'
CSV=ROOT/'research_outputs/dart_status_intervals_20261027.csv'

def _event_kind(title: str) -> str | None:
    t=(title or '').replace(' ','')
    if '거래정지' in t and '해제' not in t: return 'HALTED'
    if '정리매매종료' in t or ('상장폐지' in t and '정리매매' not in t and '우려' not in t and '안내' not in t): return 'DELISTED'
    if '정리매매' in t and any(x in t for x in ('개시','재개')): return 'LIQUIDATION_TRADING'
    if '거래정지해제' in t and '정리매매' in t: return 'LIQUIDATION_TRADING'
    if '거래정지해제' in t or ('정지해제' in t): return 'TRADING'
    return None

def build_intervals(events, as_of='2026-10-26'):
    events=sorted(events,key=lambda x:(str(x.get('rcept_dt') or ''),str(x.get('rcept_no') or '')))
    intervals=[]; current='TRADING'; start=None; evidence=None
    for event in events:
        kind=_event_kind(event.get('report_nm',''))
        if not kind: continue
        day=str(event.get('rcept_dt') or '')[:10]
        if not day: continue
        if start is not None and start < day:
            intervals.append({'start_date':start,'end_date':day,'status':current,'evidence':evidence})
        current=kind; start=day
        evidence={'rcept_no':event.get('rcept_no'),'rcept_dt':event.get('rcept_dt'),'report_nm':event.get('report_nm')}
    if start is not None:
        intervals.append({'start_date':start,'end_date':None,'status':current,'evidence':evidence})
    return intervals, current

def classify_official_first(official_rows, trading_dates, events, as_of='2026-10-26', halt_streak=3):
    """Classify current status with KRX official trading rows as primary evidence."""
    def norm_day(value):
        s=str(value or '').replace('-','')[:8]
        return f'{s[:4]}-{s[4:6]}-{s[6:8]}' if len(s)==8 and s.isdigit() else str(value or '')[:10]
    rows=[r for r in official_rows if norm_day(r.get('bas_dt')) <= as_of]
    positive={norm_day(r['bas_dt']) for r in rows if float(r.get('volume') or 0) > 0}
    last_positive=max(positive) if positive else None
    recent_dates=[norm_day(d) for d in trading_dates if norm_day(d) <= as_of]
    missing_streak=0
    for day in reversed(recent_dates):
        if day in positive: break
        missing_streak += 1
    kinds=[(_event_kind(e.get('report_nm','')), str(e.get('rcept_dt') or '')[:10], e) for e in events]
    liquidation=[x for x in kinds if x[0]=='LIQUIDATION_TRADING']
    delisted=[x for x in kinds if x[0]=='DELISTED']
    if liquidation and liquidation[-1][1] <= as_of:
        return 'LIQUIDATION_TRADING', {'basis':'DART_LIQUIDATION_WITH_KRX_CONTEXT','event':liquidation[-1][2],'last_positive':last_positive,'missing_streak':missing_streak}
    if delisted and (not last_positive or delisted[-1][1] > last_positive) and delisted[-1][1] <= as_of:
        return 'DELISTED', {'basis':'DART_DELIST_AFTER_LAST_KRX_TRADE','event':delisted[-1][2],'last_positive':last_positive,'missing_streak':missing_streak}
    if missing_streak >= halt_streak:
        return 'HALTED', {'basis':'KRX_NO_POSITIVE_VOLUME_STREAK','last_positive':last_positive,'missing_streak':missing_streak}
    return 'TRADING', {'basis':'KRX_POSITIVE_VOLUME_RECENT','last_positive':last_positive,'missing_streak':missing_streak}

def _codes(conn):
    return [str(r[0]) for r in conn.execute("""SELECT DISTINCT m.stock_code
      FROM security_master_history m JOIN dart_disclosures d ON d.stock_code=m.stock_code
      WHERE m.is_tradable=1 AND m.is_etf_etn=0 AND m.security_type='주권'
        AND m.market IN ('KOSPI','KOSDAQ')
        AND d.rcept_dt BETWEEN '2026-01-01' AND '2026-12-31'
        AND (d.report_nm ILIKE '%거래정지%' OR d.report_nm ILIKE '%상장폐지%' OR d.report_nm ILIKE '%정리매매%' OR d.report_nm ILIKE '%관리종목%')
      ORDER BY m.stock_code""").fetchall()]

def load_dart_status_intervals(conn, codes=None, as_of='2026-10-26'):
    """Build status intervals without writing master rows or creating tables."""
    codes=codes or _codes(conn); result=[]
    trading_dates=[r[0] for r in conn.execute("SELECT DISTINCT bas_dt FROM stock_price_daily WHERE bas_dt BETWEEN '20261001' AND ? ORDER BY bas_dt",(as_of.replace('-',''),)).fetchall()]
    for code in codes:
        events=[dict(zip(('rcept_no','rcept_dt','report_nm'),r)) for r in conn.execute("""SELECT rcept_no,rcept_dt,report_nm FROM dart_disclosures
          WHERE stock_code=? AND (report_nm ILIKE '%거래정지%' OR report_nm ILIKE '%상장폐지%' OR report_nm ILIKE '%정리매매%' OR report_nm ILIKE '%관리종목%')
          ORDER BY rcept_dt,rcept_no""",(code,)).fetchall()]
        intervals,_event_current=build_intervals(events,as_of)
        official=[dict(zip(('bas_dt','volume','open_price','high_price','low_price'),r)) for r in conn.execute("SELECT bas_dt,volume,open_price,high_price,low_price FROM stock_price_daily WHERE stock_code=? AND bas_dt BETWEEN '20260901' AND ? ORDER BY bas_dt",(code,as_of.replace('-',''))).fetchall()]
        current,status_evidence=classify_official_first(official,trading_dates,events,as_of)
        latest=conn.execute("SELECT bas_dt,volume FROM stock_price_daily WHERE stock_code=? ORDER BY bas_dt DESC LIMIT 1",(code,)).fetchone()
        master=conn.execute("SELECT stock_name,is_tradable FROM security_master_history WHERE stock_code=? ORDER BY effective_from DESC LIMIT 1",(code,)).fetchone()
        result.append({'stock_code':code,'stock_name':master[0] if master else None,'master_is_tradable':int(master[1]) if master else None,'current_status':current,'new_is_tradable':0 if current in ('HALTED','DELISTED') else 1,'new_buy_allowed':0 if current in ('HALTED','DELISTED','LIQUIDATION_TRADING') else 1,'latest_krx_date':str(latest[0])[:10] if latest else None,'status_evidence':status_evidence,'intervals':intervals})
    return result

# Contract name used by the proposed security-master integration.
_load_dart_status_intervals = load_dart_status_intervals

def simulate_impacts(conn, statuses):
    by={r['stock_code']:r for r in statuses}; removed=[c for c,r in by.items() if r['new_is_tradable']==0]; blocked=[c for c,r in by.items() if r['new_buy_allowed']==0];
    def fetch_codes(codes):
        marks=','.join('?'*len(codes)) or "''"
        buy=[dict(zip(('stock_code','stock_name'),r)) for r in conn.execute(f"SELECT stock_code,stock_name FROM buy_candidates WHERE stock_code IN ({marks})",codes).fetchall()]
        active=[dict(zip(('stock_code','quantity'),r)) for r in conn.execute(f"""SELECT p.stock_code,p.quantity FROM paper_engine_v1_position_snapshots p
      JOIN (SELECT account_id,stock_code,MAX(trade_date) d FROM paper_engine_v1_position_snapshots GROUP BY account_id,stock_code) x
      ON x.account_id=p.account_id AND x.stock_code=p.stock_code AND x.d=p.trade_date
      WHERE p.quantity>0 AND p.stock_code IN ({marks})""",codes).fetchall()]
        fills=conn.execute(f"SELECT stock_code FROM paper_engine_v1_fills WHERE side='SELL' AND stock_code IN ({marks})",codes).fetchall()
        return buy,active,fills
    buy,active,fills=fetch_codes(removed)
    buy_blocked,active_blocked,_=fetch_codes(blocked)
    return {'removed_codes':removed,'buy_blocked_codes':blocked,'buy_candidates_removed':buy,'active_positions_removed':active,'historical_removed_sell_fills':len(fills),'historical_removed_sell_codes':sorted({str(r[0]) for r in fills}),'buy_candidates_buy_blocked':buy_blocked,'active_positions_buy_blocked':active_blocked}

def main():
    c=connect_primary_db(timeout=180,readonly=True)
    try:
        statuses=load_dart_status_intervals(c); impacts=simulate_impacts(c,statuses)
    finally: c.close()
    counts=Counter(r['current_status'] for r in statuses); transitions=[r for r in statuses if r['master_is_tradable']==1 and r['new_is_tradable']==0]
    report={'generated_at':datetime.now().astimezone().isoformat(),'mode':'read_only_simulation','db_writes':0,'counts':dict(counts),'transition_1_to_0':transitions,'impacts':impacts,'status_intervals':statuses,'policy':'append-only ledger is retained; historical fills are not invalidated. Add a derived warning/event view after approval.'}
    OUT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    with CSV.open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=['stock_code','stock_name','current_status','new_is_tradable','new_buy_allowed','latest_krx_date']); w.writeheader(); w.writerows([{k:r.get(k) for k in w.fieldnames} for r in statuses])
    print(json.dumps({'output':str(OUT),'counts':dict(counts),'transition_1_to_0':len(transitions),'buy_candidates_removed':len(impacts['buy_candidates_removed']),'active_positions_removed':len(impacts['active_positions_removed']),'historical_removed_sell_fills':impacts['historical_removed_sell_fills'],'buy_candidates_buy_blocked':len(impacts['buy_candidates_buy_blocked']),'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()

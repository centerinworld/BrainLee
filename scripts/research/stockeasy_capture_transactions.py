"""Authenticated, bounded incremental transaction capture; read-only at source.

Separate portfolio IDs 5/2 and buy/sell. First sync paginates (100, max 10), later
sync stops only at a known ID in a descending page backed by a complete ledger.
Failures are persisted and do not erase the previous successful capture.
"""
from __future__ import annotations
from datetime import datetime
import json
from pathlib import Path
import sys
import time
from zoneinfo import ZoneInfo
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from stockeasy_reconciliation import PORTFOLIOS,archive,digest,event,utcnow


def merge_page(previous, page):
    """Pure pagination contract. Return merged rows and whether coverage is complete."""
    old={str(r['transaction_id']):r for r in previous.get('rows',[])}
    if any(r.get('transaction_id') is None for r in page):raise ValueError('missing_transaction_id')
    for row in page:event(row)
    days=[r['transaction_date'] for r in page]
    descending=days==sorted(days,reverse=True)
    known=any(str(r['transaction_id']) in old for r in page)
    complete=len(page)<100 or (previous.get('complete') is True and descending and known)
    for row in page:old[str(row['transaction_id'])]=row
    return list(old.values()),complete


def collect(out):
    from stockeasy_browser import _fetch,_lock
    out=Path(out);now=datetime.now(ZoneInfo('Asia/Seoul'));day=now.date().isoformat()
    # A post-close daily audit can be rerun without sending the same requests again.
    marker=out/'collection_days'/f'{day}.json'
    if marker.exists():return json.loads(marker.read_text())
    result={'date':day,'observed_at':utcnow(),'status':'collecting','issues':[],'ledgers':[]}
    source_current={}
    states={}
    for strategy in ('momentum_v2','peak'):
        for side in ('buy','sell'):
            candidates=[]
            for path in (out/'transaction_ledgers').glob('*.json'):
                data=json.loads(path.read_text())
                if data['strategy']==strategy and data['side']==side and data.get('complete'):candidates.append(data)
            prior=max(candidates,key=lambda x:x['observed_at']) if candidates else {'rows':[],'complete':False}
            states[(strategy,side)]={'prior':prior,'rows':[],'done':False,'pages':0}
    try:
        with _lock(90):
            holding_paths=[f'/stockdata/api/v1/portfolio/{PORTFOLIOS[s]}/holdings' for s in ('momentum_v2','peak')]
            holdings=_fetch(holding_paths)
            for strategy,path in zip(('momentum_v2','peak'),holding_paths):
                response=holdings.get(path,{})
                body=response.get('body') or {};meta=body.get('metadata') or {}
                try:
                    updated=datetime.fromisoformat(meta.get('updated_at',''))
                    cutoff=datetime.fromisoformat(day+'T15:20:00+09:00')
                    fresh=updated.tzinfo is not None and updated>=cutoff
                except (ValueError,TypeError):
                    fresh=False
                source_current[strategy]=(response.get('status')==200 and body.get('success') is True
                                          and meta.get('target_date')==day and fresh)
                archive(out,'observations',{'strategy':strategy,'observed_at':utcnow(),'body':body})
                if not source_current[strategy]:
                    result['issues'].append({'strategy':strategy,'type':'stale_or_missing_source_date'})
            for page in range(10):
                active=[key for key,v in states.items() if not v['done']]
                if not active:break
                paths=[f'/stockdata/api/v1/portfolio/{PORTFOLIOS[s]}/transactions?transaction_type={side}&limit=100&offset={page*100}' for s,side in active]
                responses=_fetch(paths)
                archive(out,'transaction_responses',{'at':utcnow(),'responses':responses})
                for key,path in zip(active,paths):
                    response=responses.get(path,{})
                    body=response.get('body') or {}
                    rows=body.get('transactions')
                    if response.get('status')!=200 or not isinstance(rows,list):raise ValueError('transaction_response_failed')
                    if any(r.get('transaction_type')!=key[1] for r in rows):raise ValueError('wrong_transaction_side')
                    state=states[key];state['pages']+=1
                    merged,done=merge_page(state['prior'],rows)
                    # Accumulate fetched pages plus prior; identical IDs are updated by fresh observations.
                    allrows={str(r['transaction_id']):r for r in merged}
                    for r in state['rows']:allrows[str(r['transaction_id'])]=r
                    state['rows']=list(allrows.values());state['done']=done
                time.sleep(1)
    except Exception as exc:
        category='connection_refused' if 'ERR_CONNECTION_REFUSED' in str(exc) else 'source_read_failed'
        result['issues'].append({'type':'collection_failed','error_class':type(exc).__name__,'category':category})
    for (strategy,side),state in states.items():
        ledger={'strategy':strategy,'portfolio_id':PORTFOLIOS[strategy],'side':side,'observed_at':utcnow(),
                'complete':state['done'],'rows':state['rows'],'pages':state['pages']}
        path=archive(out,'transaction_ledgers',ledger);result['ledgers'].append(str(path))
        if not state['done']:result['issues'].append({'strategy':strategy,'side':side,'type':'pagination_incomplete'})
    # Only post-close captures establish a complete daily observation. Intraday remains open.
    final=now.hour>=16
    for strategy in ('momentum_v2','peak'):
        ss=[states[(strategy,side)] for side in ('buy','sell')]
        truth={'strategy':strategy,'portfolio_id':PORTFOLIOS[strategy],'date':day,'observed_at':utcnow(),
               'complete':final and source_current.get(strategy,False) and all(x['done'] for x in ss),'events':[
                   event(r) for state in ss for r in state['rows'] if r['transaction_date']==day],
               'scope':['buy','sell'],'coverage':'authenticated_paginated_transactions',
               'capture_issues':result['issues']}
        archive(out,'truth',truth)
    result['status']='captured' if final and not result['issues'] else 'blocked'
    archive(out,'collection_runs',result)
    if result['status']=='captured':
        marker.parent.mkdir(parents=True,exist_ok=True)
        try:
            with marker.open('x') as f:json.dump(result,f,ensure_ascii=False)
        except FileExistsError:pass
    return result


if __name__=='__main__':
    r=collect(ROOT/'research_outputs'/'stockeasy_reconciliation')
    print(json.dumps({k:r[k] for k in ('date','status','issues')},ensure_ascii=False))

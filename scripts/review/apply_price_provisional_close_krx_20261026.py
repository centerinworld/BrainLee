#!/usr/bin/env python3
"""10/19~23 잠정 price_history를 KRX 공식 OHLCV로 교체하는 dry-run/apply."""
import argparse, json, sys
from datetime import datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db  # noqa: E402
from price_official_raw import load_krx_raw, same_ohlcv  # noqa: E402

APPROVAL_REF="user_approved_20261026_price_provisional959"
NEWCODE_APPROVAL_REF="user_approved_20261028_price_newcode_krxraw"
MISMATCH_APPROVAL_REF="user_approved_20261028_price_mismatch99"
AUTO_POLICY_REF="user_policy_20261026_provisional_auto_reconcile"
FIELDS=("open","high","low","close","volume")


def _record_reconcile_failures(failures):
    """Persist a read-only diagnostic artifact; the caller owns the DB transaction."""
    if not failures:
        return None
    path = ROOT / "research_outputs" / ("price_reconcile_failures_%s.json" % datetime.now().strftime("%Y%m%d"))
    existing = []
    if path.exists():
        try:
            existing = json.loads(path.read_text(encoding="utf-8")).get("failures", [])
        except (OSError, ValueError, TypeError):
            existing = []
    merged = existing + failures
    unique = []
    seen = set()
    for item in merged:
        key = (item.get("stock_code"), item.get("date"), item.get("reason"), item.get("error"))
        if key not in seen:
            seen.add(key)
            unique.append(item)
    path.write_text(json.dumps({"generated_at": datetime.now().astimezone().isoformat(),
                                "failures": unique}, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return str(path)


def raw_reconcile_plan(conn, day_start="2026-10-08", day_end="2026-10-15"):
    """Read-only plan for provisional rows covered by KRX raw snapshots."""
    out=[]
    rows=conn.execute("""SELECT p.stock_code,p.date,h.open,h.high,h.low,h.close,h.volume,
      s.open_price,s.high_price,s.low_price,s.close_price,s.volume
      FROM price_provisional_rows p JOIN price_history h ON h.stock_code=p.stock_code AND h.date=p.date
      LEFT JOIN stock_price_daily s ON s.stock_code=p.stock_code AND s.bas_dt=replace(p.date,'-','')
      WHERE p.date BETWEEN ? AND ? ORDER BY p.stock_code,p.date""", (day_start,day_end)).fetchall()
    for r in rows:
        raw=load_krx_raw(r[0], str(r[1])[:10])
        public=list(r[7:12]) if r[7] is not None else None
        stored=list(r[2:7])
        if raw is None:
            status="raw_missing"
        elif public is not None and not same_ohlcv(public, raw):
            status="public_raw_conflict"
        elif same_ohlcv(stored, raw):
            status="raw_match_no_change"
        else:
            status="raw_replace"
        out.append({"stock_code":r[0],"date":str(r[1])[:10],"status":status,
                    "stored":stored,"public":public,"raw":list(raw) if raw else None})
    return out


def apply_raw_reconcile_plan(conn, rows, approval_ref):
    if approval_ref != NEWCODE_APPROVAL_REF:
        raise ValueError("wrong new-code approval-ref")
    replacements=[]
    for r in rows:
        if r["status"] != "raw_replace":
            continue
        old=r["stored"]; new=r["raw"]
        replacements.append({'stock_code':r['stock_code'],'date':r['date'],'old':old,'new':new,
                             'fields':[f for f,a,b in zip(FIELDS,old,new) if abs(float(a or 0)-float(b or 0))>0.5],
                             'source':'krx_openapi_raw'})
    result=apply_rows(conn,replacements,approval_ref)
    clear=[r for r in rows if r['status'] in ('raw_match_no_change','raw_replace')]
    cleared=0
    for r in clear:
        cleared += conn.execute('DELETE FROM price_provisional_rows WHERE stock_code=? AND date=?',(r['stock_code'],r['date'])).rowcount
    result.update({'raw_plan_rows':len(rows),'raw_replacements':len(replacements),'raw_markers_cleared':cleared})
    return result

def plan(conn):
    rows=conn.execute("""SELECT p.stock_code,p.date,h.open,h.high,h.low,h.close,h.volume,
        s.open_price,s.high_price,s.low_price,s.close_price,s.volume
      FROM price_provisional_rows p JOIN price_history h ON h.stock_code=p.stock_code AND h.date=p.date
      JOIN stock_price_daily s ON s.stock_code=p.stock_code AND s.bas_dt=replace(p.date,'-','')
     WHERE p.date BETWEEN '2026-10-19' AND '2026-10-23' AND s.close_price>0""").fetchall()
    out=[]
    for r in rows:
        old=list(r[2:7]); new=list(r[7:12])
        changed=[f for f,a,b in zip(FIELDS,old,new) if abs(float(a or 0)-float(b or 0))>0.5]
        if changed: out.append({"stock_code":r[0],"date":str(r[1])[:10],"old":old,"new":new,"fields":changed})
    return out

def apply_rows(conn, rows, approval_ref):
    if approval_ref not in (APPROVAL_REF, NEWCODE_APPROVAL_REF, MISMATCH_APPROVAL_REF, AUTO_POLICY_REF): raise ValueError('wrong approval-ref')
    run_id='price_provisional_close_krx_20261026_'+datetime.now().strftime('%Y%m%d_%H%M%S'); now=datetime.now().isoformat(timespec='seconds')
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('price_provisional_close_krx_20261026'))")
    changed=0
    failures=[]
    for r in rows:
        conn.execute("SAVEPOINT price_reconcile_row")
        try:
            current=conn.execute('SELECT open,high,low,close,volume FROM price_history WHERE stock_code=? AND date=?',(r['stock_code'],r['date'])).fetchone()
            if current is None or all(abs(float(a or 0)-float(b or 0))<=0.5 for a,b in zip(current,r['new'])):
                conn.execute("RELEASE SAVEPOINT price_reconcile_row")
                continue
            source = r.get('source', 'stock_price_daily')
            conn.execute('''INSERT INTO price_history_fix_backup(run_id,stock_code,date,old_open,old_high,old_low,old_close,old_volume,new_open,new_high,new_low,new_close,new_volume,reason,fixed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                         (run_id,r['stock_code'],r['date'],*r['old'],*r['new'],f'provisional -> {source}; approval='+approval_ref,now))
            conn.execute("SELECT set_config('app.price_basis_checked','1',true)")
            conn.execute('UPDATE price_history SET open=?,high=?,low=?,close=?,volume=? WHERE stock_code=? AND date=?',(*r['new'],r['stock_code'],r['date']))
            conn.execute('DELETE FROM price_provisional_rows WHERE stock_code=? AND date=?',(r['stock_code'],r['date']))
            conn.execute("RELEASE SAVEPOINT price_reconcile_row")
            changed+=1
        except Exception as exc:
            conn.execute("ROLLBACK TO SAVEPOINT price_reconcile_row")
            conn.execute("RELEASE SAVEPOINT price_reconcile_row")
            failures.append({"stock_code":r['stock_code'],"date":r['date'],"reason":"row_rollback",
                             "error":str(exc),"fields":r.get('fields',[])})
    if changed:
        conn.execute("SELECT setval('data_fix_log_id_seq',(SELECT COALESCE(MAX(id),0) FROM data_fix_log))")
        conn.execute('''INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES (?,?,?,?,?,?,?,?,?)''',
                     (now,'price_history','provisional official reconciliation',changed,'provisional KIS 값 -> official source',json.dumps({'planned':len(rows)}), 'stock_price_daily_or_krx_openapi_raw', str(Path(__file__).relative_to(ROOT)),run_id))
    for r in rows:
        got=conn.execute('SELECT open,high,low,close,volume FROM price_history WHERE stock_code=? AND date=?',(r['stock_code'],r['date'])).fetchone()
        if got is None and not any(x['stock_code']==r['stock_code'] and x['date']==r['date'] for x in failures):
            failures.append({"stock_code":r['stock_code'],"date":r['date'],"reason":"readback_missing"})
    artifact=_record_reconcile_failures(failures)
    return {'run_id':run_id if changed else None,'changed':changed,
            'reconcile_failures':len(failures),'failure_artifact':artifact}

def reconcile_provisional_rows(conn, day=None, policy_ref=AUTO_POLICY_REF):
    """공식 행이 도착한 모든 날짜의 잠정 행을 교체하고 marker를 제거한다.

    ``day`` is retained for callers/tests that need a one-day scope.  The
    scheduler passes ``None`` so a next-day official publication is not missed.
    """
    day_clause = " AND p.date=?" if day is not None else ""
    params = (str(day)[:10],) if day is not None else ()
    rows=conn.execute("""SELECT p.stock_code,p.date,h.open,h.high,h.low,h.close,h.volume,
        s.open_price,s.high_price,s.low_price,s.close_price,s.volume
      FROM price_provisional_rows p JOIN price_history h ON h.stock_code=p.stock_code AND h.date=p.date
      JOIN stock_price_daily s ON s.stock_code=p.stock_code AND s.bas_dt=replace(p.date,'-','')
     WHERE s.close_price>0""" + day_clause, params).fetchall()
    planned=[]
    raw_only=[]
    raw_equal=[]
    conflicts=[]
    for r in rows:
        old=list(r[2:7]); new=list(r[7:12])
        if any(abs(float(a or 0)-float(b or 0))>0.5 for a,b in zip(old,new)):
            planned.append({'stock_code':r[0],'date':str(r[1])[:10],'old':old,'new':new,'fields':[f for f,a,b in zip(FIELDS,old,new) if abs(float(a or 0)-float(b or 0))>0.5]})
    # The public-data table can lag behind the KRX raw snapshot for new-format
    # codes.  Use raw only when the public row is absent; never choose silently
    # when both sources exist and disagree.
    raw_candidates = conn.execute("""SELECT p.stock_code,p.date,h.open,h.high,h.low,h.close,h.volume
      FROM price_provisional_rows p JOIN price_history h ON h.stock_code=p.stock_code AND h.date=p.date
     WHERE 1=1""" + day_clause, params).fetchall()
    official_keys = {(r[0], str(r[1])[:10]) for r in rows}
    for r in raw_candidates:
        key=(r[0],str(r[1])[:10])
        raw=load_krx_raw(*key)
        if raw is None or key in official_keys:
            if key in official_keys:
                public=next(x for x in rows if (x[0],str(x[1])[:10])==key)
                if raw is not None and not same_ohlcv(raw, public[7:12]):
                    conflicts.append({'stock_code':key[0],'date':key[1],'reason':'public_vs_krx_raw_conflict','public':list(public[7:12]),'raw':list(raw)})
            continue
        old=list(r[2:7])
        if same_ohlcv(old, raw):
            raw_equal.append({'stock_code':key[0],'date':key[1],'source':'krx_openapi_raw'})
        else:
            raw_only.append({'stock_code':key[0],'date':key[1],'old':old,'new':list(raw),
                             'fields':[f for f,a,b in zip(FIELDS,old,raw) if abs(float(a or 0)-float(b or 0))>0.5],
                             'source':'krx_openapi_raw'})
    if conflicts:
        planned = [x for x in planned if (x['stock_code'],x['date']) not in {(x['stock_code'],x['date']) for x in conflicts}]
    result=apply_rows(conn,planned + raw_only, policy_ref)
    # Even an already-equal row must lose its provisional marker.
    clear_keys={(r['stock_code'],r['date']) for r in planned + raw_only}
    clear_keys |= {(r['stock_code'],r['date']) for r in raw_equal}
    clear_keys |= {(r[0],str(r[1])[:10]) for r in rows
                   if same_ohlcv([r[2],r[3],r[4],r[5],r[6]], [r[7],r[8],r[9],r[10],r[11]])}
    cleared=0
    for code, d in sorted(clear_keys):
        cleared += conn.execute("DELETE FROM price_provisional_rows WHERE stock_code=? AND date=?", (code,d)).rowcount
    result['planned']=len(planned); result['markers_cleared']=cleared
    result['raw_only_planned']=len(raw_only); result['raw_equal_markers']=len(raw_equal); result['source_conflicts']=conflicts
    return result

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--apply',action='store_true'); ap.add_argument('--approval-ref',default=''); ap.add_argument('--plan-output',default='research_outputs/price_provisional_close_krx_20261026_dry_run.json'); ap.add_argument('--raw-plan',action='store_true'); ap.add_argument('--raw-apply',action='store_true'); a=ap.parse_args()
    if a.apply and a.approval_ref not in (APPROVAL_REF, NEWCODE_APPROVAL_REF, MISMATCH_APPROVAL_REF):
        ap.error('exact approval-ref required: '+APPROVAL_REF+' or '+NEWCODE_APPROVAL_REF+' or '+MISMATCH_APPROVAL_REF)
    if a.raw_plan and (a.apply or a.raw_apply):
        ap.error('--raw-plan is read-only')
    if a.raw_apply and a.approval_ref != NEWCODE_APPROVAL_REF:
        ap.error('--raw-apply requires exact approval-ref '+NEWCODE_APPROVAL_REF)
    c=connect_primary_db(timeout=1800,readonly=not (a.apply or a.raw_apply))
    try:
        if a.raw_plan or a.raw_apply:
            rows=raw_reconcile_plan(c)
            payload={"generated_at":datetime.now().astimezone().isoformat(),"mode":"read_only","rows":rows,
                     "counts":{s:sum(x['status']==s for x in rows) for s in sorted({x['status'] for x in rows})},"db_write_statements":0}
            path=Path(a.plan_output); path=path if path.is_absolute() else ROOT/path; path.parent.mkdir(parents=True,exist_ok=True)
            if a.raw_plan:
                path.write_text(json.dumps(payload,ensure_ascii=False,indent=2,default=str)); print(json.dumps(payload['counts'],ensure_ascii=False)); return
            result=apply_raw_reconcile_plan(c,rows,a.approval_ref); c.commit()
            payload.update(result); payload['mode']='apply'; payload['db_write_statements']='pending'
            path.write_text(json.dumps(payload,ensure_ascii=False,indent=2,default=str)); print(json.dumps(result,ensure_ascii=False)); return
        rows=plan(c); counts={f:sum(f in r['fields'] for r in rows) for f in FIELDS}
        payload={"generated_at":datetime.now().astimezone().isoformat(),"date_range":["2026-10-19","2026-10-23"],"changed_rows":len(rows),"field_changes":counts,"db_write_statements":0 if not a.apply else 'pending',"rows":rows}
        path=Path(a.plan_output); path=path if path.is_absolute() else ROOT/path; path.parent.mkdir(parents=True,exist_ok=True); path.write_text(json.dumps(payload,ensure_ascii=False,indent=2,default=str))
        print(json.dumps({k:payload[k] for k in ('changed_rows','field_changes','db_write_statements')},ensure_ascii=False))
        if a.apply:
            result=apply_rows(c,rows,a.approval_ref); c.commit(); print(json.dumps(result,ensure_ascii=False))
    except Exception:
        if a.apply or a.raw_apply: c.rollback()
        raise
    finally: c.close()
if __name__=='__main__': raise SystemExit(main())

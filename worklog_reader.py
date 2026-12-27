"""Read-only worklog aggregator for the Stock Lab worklog page."""
from __future__ import annotations
import json, sqlite3, subprocess
import re
from datetime import date
from pathlib import Path

BUS = Path('/Volumes/Realtek_NVME/stock_dashboard/agent_orchestrator/agent_bus.db')
ROOT = Path('/Volumes/Realtek_NVME/stock_dashboard')
OPEN_ITEMS = ROOT / 'runtime/docs/OPEN_ITEMS.md'

def _bus_rows(sql, args=()):
    if not BUS.exists(): return []
    with sqlite3.connect(BUS) as c:
        c.row_factory = sqlite3.Row
        return [dict(r) for r in c.execute(sql, args).fetchall()]

def _git(date_text):
    try:
        out=subprocess.check_output(['git','-C',str(ROOT),'log','--since',date_text+' 00:00','--until',date_text+' 23:59:59','--format=%H|%s|%aI'],text=True,timeout=10)
        return [dict(zip(('hash','subject','created_at'),x.split('|',2))) for x in out.splitlines() if x]
    except Exception:return []

def _primary_read(sql, args=()):
    try:
        from db_compat import connect_primary_db
        with connect_primary_db(readonly=True) as c:
            cols=[d[0] for d in c.execute(sql,args).description]
            return [dict(zip(cols,row)) for row in c.fetchall()]
    except Exception:return []

def _fixes(date_text):
    cols=_primary_read("SELECT column_name FROM information_schema.columns WHERE table_name='data_fix_log' ORDER BY ordinal_position")
    names={r['column_name'] for r in cols}
    wanted=[x for x in ('id','fixed_at','run_id','source','table_name','scope','row_count','fix_rule','new_value_summary') if x in names]
    if not wanted:return []
    rows=_primary_read(f"SELECT {','.join(wanted)} FROM data_fix_log WHERE CAST(fixed_at AS TEXT) LIKE %s ORDER BY fixed_at DESC LIMIT 200",(date_text+'%',))
    for row in rows:
        source=str(row.get('source') or '')
        m=re.search(r'(?:approval=|pass=)(user_approved_[A-Za-z0-9_.:-]+|[A-Za-z0-9_.:-]+)',source)
        if not m: m=re.search(r'(user_approved_[A-Za-z0-9_.:-]+)',source)
        row['approval_ref']=m.group(1) if m else None
        row['approval_ref_source']='data_fix_log.source'
    return rows

def _kpi(date_text):
    rows=_primary_read("""SELECT area,measured_at,resolution_rate,run_id,total_cells,confirmed
                         FROM data_quality_metrics_daily
                         WHERE area IN ('가격','수급','손익·재무상태')
                         AND CAST(measured_at AS TEXT) LIKE %s
                         ORDER BY measured_at DESC""",(date_text+'%',))
    out={}
    for r in rows:
        out.setdefault(r['area'],r)
    return {'price':out.get('가격'),'supply':out.get('수급'),'financial':out.get('손익·재무상태'),'source':'data_quality_metrics_daily.resolution_rate'}

def read_day(date_text: str):
    tasks=_bus_rows("SELECT * FROM tasks WHERE substr(created,1,10)=? OR substr(updated,1,10)=? ORDER BY updated DESC",(date_text,date_text))
    task_ids=[t['id'] for t in tasks]
    msgs=[]
    if task_ids: msgs=_bus_rows(f"SELECT * FROM messages WHERE task_id IN ({','.join('?'*len(task_ids))}) ORDER BY created",task_ids)
    approvals=_bus_rows("SELECT * FROM approvals WHERE substr(COALESCE(decided_at, question),1,10)=? ORDER BY id DESC",(date_text,))
    agents=_bus_rows("SELECT name,status,reason,cooldown_until,last_checked,hourly_tokens,daily_tokens,monthly_cost_krw FROM agents ORDER BY name")
    return {'date':date_text,'summary':_summary(tasks,approvals),'completed_tasks':tasks,'messages':msgs,'db_applies':_fixes(date_text),'commits':_git(date_text),'approvals':approvals,'open_items':OPEN_ITEMS.read_text(errors='ignore')[:12000] if OPEN_ITEMS.exists() else '','agents':agents,'kpi':_kpi(date_text)}

def _summary(tasks, approvals):
    done=sum(t.get('status')=='done' for t in tasks); pending=sum(a.get('decision') is None for a in approvals)
    return [f'작업 {len(tasks)}건 중 완료 {done}건',f'승인 대기 {pending}건',f'최근 상태: {tasks[0].get("status","없음") if tasks else "작업 없음"}']

def dates():
    rows=_bus_rows("SELECT DISTINCT substr(created,1,10) AS d FROM tasks WHERE d IS NOT NULL ORDER BY d DESC")
    out=[r['d'] for r in rows]
    archive=Path('/Volumes/Realtek_NVME/stock_dashboard/agent_orchestrator/daily_work_logs')
    if archive.exists(): out=sorted(set(out+[p.stem for p in archive.glob('*.json')]),reverse=True)
    return out

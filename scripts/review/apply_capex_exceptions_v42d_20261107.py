"""Apply approved v42d CapEx exceptions with live-key deduplication."""
import hashlib,json,sys
from datetime import datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
from scripts.review.fixlog_concurrency import acquire_global_write_lock, release_global_write_lock
ROOT=Path(__file__).resolve().parents[2]; INPUT=ROOT/'research_outputs/sessionB_capex_v42d_20261107.json'; EXPECTED='88e84670c721'
APPROVAL='agent_consensus_20261107_capex_exception_20261107_v42d'
def ledger_fp(c):
    rows=c.execute('select id,stock_code,year,quarter,report_type,capex,capex_q from cash_flow_data order by id').fetchall()
    return hashlib.sha256(repr([tuple(r) for r in rows]).encode()).hexdigest(),len(rows)
def main():
    d=json.loads(INPUT.read_text()); rows=d['exceptions']; h=d['exception_hash']; assert len(rows)==11 and h.startswith(EXPECTED),(len(rows),h)
    c=connect_primary_db(timeout=900,readonly=False); lock=False
    try:
        acquire_global_write_lock(c); lock=True
        before=ledger_fp(c); c.execute('BEGIN'); now=datetime.now(timezone.utc).isoformat(); inserted=skipped=0
        for r in rows:
            p=r['key'].split('|'); key=(p[0],int(p[1]),int(p[2]),p[3],p[4])
            if c.execute('select 1 from financial_field_exception where stock_code=%s and year=%s and quarter=%s and report_type=%s and field=%s',key).fetchone(): skipped+=1; continue
            ev=json.dumps({**r.get('evidence',{}),'approval_ref':APPROVAL},ensure_ascii=False)
            c.execute('insert into financial_field_exception(stock_code,year,quarter,report_type,field,reason_code,dart_evidence,db_value,fnguide_value,naver_value,exclusion_reason,approved_basis,run_id,created_at) values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',(key[0],key[1],key[2],key[3],key[4],r['reason_code'],ev,r.get('db_value'),r.get('fnguide_value'),r.get('naver_value'),r.get('exclusion_reason'),'D-1 조건부 승인(사용자 10-09)','capex_exception_20261107_v42d',now)); inserted+=1
        c.execute('insert into data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) values(%s,%s,%s,%s,%s,%s,%s,%s,%s)',(now,'financial_field_exception','CapEx v42d exception registration',inserted,'FNGUIDE_ONLY_DIFF exception registration','[]',json.dumps({'inserted':inserted,'skipped_existing':skipped,'exception_hash':h}),APPROVAL,'capex_exception_20261107_v42d'))
        c.commit(); after=ledger_fp(c); readback=sum(1 for r in rows if c.execute('select 1 from financial_field_exception where stock_code=%s and year=%s and quarter=%s and report_type=%s and field=%s',tuple(r['key'].split('|'))).fetchone())
        out={'mode':'apply','approval_ref':APPROVAL,'exception_hash':h,'requested':11,'inserted':inserted,'skipped_existing':skipped,'readback':readback,'data_fix_log_rows':1,'ledger_before':before,'ledger_after':after,'ledger_unchanged':before==after,'db_writes':inserted+1}
        (ROOT/'research_outputs/sessionB_capex_exception_applied_v42d_20261107.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n'); print(json.dumps(out,ensure_ascii=False))
    finally:
        if lock: release_global_write_lock(c)
        c.close()
if __name__=='__main__': main()

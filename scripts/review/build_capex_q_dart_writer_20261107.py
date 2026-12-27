"""B-72 DART CapEx 3M writer plan and FnGuide-source audit.

This command is read-only. It computes a NULL-only plan from local DART raw files;
the production apply hook is deliberately not exposed in this review script.
"""
from __future__ import annotations
import argparse, hashlib, json, sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review.sessionB_capex_rcip_v3_20261107 import base_and_rcip, close

WRITER_OUT=ROOT/'research_outputs/sessionB_capex_q_dart_writer_20261107.json'
AUDIT_OUT=ROOT/'research_outputs/sessionB_capex_q_fnguide_audit_20261107.json'
RESIDUAL=ROOT/'research_outputs/kpi_residual_keys_sessionD_v3_20261107.json'

def fill_candidate(before, calculated, protected=False):
    """Pure NULL-only gate used by the future safe_update writer."""
    if protected or before is not None or calculated is None:
        return False
    return float(calculated) >= 0

def is_fnguide_source(source):
    return 'fnguide' in str(source or '').lower()

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--dry-run',action='store_true')
    args=ap.parse_args()
    if not args.dry_run:
        print('read-only dry-run required: pass --dry-run'); return 2
    c=connect_primary_db(readonly=True,timeout=1800)
    rows=c.execute("""select id,stock_code,year,quarter,report_type,capex,capex_q,data_source
                     from cash_flow_data where capex_q is null
                     order by stock_code,year,quarter,id""").fetchall()
    residual_keys=set()
    if RESIDUAL.exists():
        d=json.loads(RESIDUAL.read_text())
        residual_keys={tuple([str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type'])])
                       for x in d.get('rows',[]) if x.get('area')=='CapEx'}
    plan=[]; counts=Counter(); kpi_hits=0; protected_skips=0
    for rid,code,y,q,fs,capex,capex_q,source in rows:
        if q is None or fs is None:
            counts['invalid_business_key']+=1
            continue
        # NULL-only candidates are never protected by source alone; data_fix_log is checked
        # by safe_update at apply time. This plan reports the row for that final guard.
        base,calc,kind=base_and_rcip(str(code),int(y),int(q),str(fs))
        if calc is None: counts['dart_calculation_unavailable']+=1; continue
        if calc < 0: counts['negative_q_hold']+=1; continue
        key=(str(code),int(y),int(q),str(fs))
        if key in residual_keys: kpi_hits+=1
        plan.append({'table':'cash_flow_data','row_id':int(rid),'stock_code':str(code),'year':int(y),'quarter':int(q),'report_type':str(fs),'field':'capex_q','op':'NULL_FILL','before':None,'after':float(calc),'source':'dart_capex_ppe_rcip','period_rule':'Q1 direct' if int(q)==1 else ('Q4=annual-Q3 YTD (D-6)' if int(q)==4 else 'YTD difference'),'protected_checked_at_apply':True,'kpi_residual':key in residual_keys,'helper_kind':kind})
        counts[f'planned_q{int(q)}']+=1
    # Source audit: rows written by FnGuide since 2025, classified against fresh DART calculation.
    fgrows=c.execute("""select id,stock_code,year,quarter,report_type,capex_q,data_source
                       from cash_flow_data
                       where year>=2025 and capex_q is not null
                         and lower(coalesce(data_source,'')) like '%fnguide%'""").fetchall()
    audit_counts=Counter(); audit=[]; confirmed=0
    for rid,code,y,q,fs,val,source in fgrows:
        if q is None or fs is None:
            audit_counts['invalid_business_key']+=1
            continue
        base,calc,kind=base_and_rcip(str(code),int(y),int(q),str(fs))
        if calc is None: cls='dart_calculation_unavailable'
        elif close(val,calc): cls='same_as_dart'
        else: cls='fnguide_differs_from_dart'
        # KPI status is read-only evidence where available; do not infer confirmation from source.
        kpi=c.execute("""select status from financial_field_verification
                         where stock_code=%s and year=%s and quarter=%s and report_type=%s
                           and field='capex_q' limit 1""",(str(code),int(y),int(q),str(fs))).fetchone()
        is_confirmed=bool(kpi and str(kpi[0]).startswith('확정'))
        if cls=='fnguide_differs_from_dart' and is_confirmed: confirmed+=1
        audit_counts[cls]+=1
        audit.append({'row_id':int(rid),'stock_code':str(code),'year':int(y),'quarter':int(q),'report_type':str(fs),'capex_q':val,'dart_calc':calc,'kind':kind,'classification':cls,'kpi_status':kpi[0] if kpi else None,'data_source':source})
    c.close()
    ph=hashlib.sha256(json.dumps(plan,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    WRITER_OUT.write_text(json.dumps({'run_id':'B72-capex-q-dart-writer-20261107','read_only':True,'db_writes':0,'dry_run':True,'calculation':'DART raw + R-CIP; Q1 direct, Q2/Q3 YTD difference, Q4 D-6','write_gate':'safe_update; NULL-only; protected data_fix_log rows skipped at apply','plan_count':len(plan),'counts':dict(counts),'kpi_residual_plan_count':kpi_hits,'candidate_hash':ph,'plan':plan},ensure_ascii=False,indent=2)+'\n')
    AUDIT_OUT.write_text(json.dumps({'run_id':'B72-capex-q-fnguide-audit-20261107','read_only':True,'db_writes':0,'scope':'2025-present, data_source contains fnguide, capex_q non-null','source_rows':len(fgrows),'counts':dict(audit_counts),'fnguide_equals_dart':audit_counts['same_as_dart'],'fnguide_differs_dart':audit_counts['fnguide_differs_from_dart'],'dart_unavailable':audit_counts['dart_calculation_unavailable'],'kpi_confirmed_fnguide_differs':confirmed,'rows':audit},ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'writer_plan':len(plan),'kpi_residual_plan':kpi_hits,'plan_hash':ph,'audit_rows':len(fgrows),'audit_counts':dict(audit_counts),'kpi_confirmed_fnguide_differs':confirmed},ensure_ascii=False))
    return 0
if __name__=='__main__': raise SystemExit(main())

"""Plan NULL-only DART CapEx quarter fills; production apply is separately approved."""
import argparse, gzip, json, sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_truth
from scripts.review import sessionB_capex_v21_20261106 as v21

def load(path):
    try: return json.loads(gzip.decompress(Path(path).read_bytes()))
    except Exception: return None
def close(a,b,code=None):
    if a is None or b is None: return False
    return abs(float(a)-float(b)) <= (abs(float(b))*.005 if str(code or '').startswith('9') else 2_000_000)
def calc(code,y,q,fs):
    cur=load(v21.path(code,y,q,fs))
    if not isinstance(cur,list): return None,'raw_missing'
    opts=dict(allow_cip_addon=True, allow_component_id_reclassification=True, allow_capitalized_borrowing_cost=True)
    if q==1: hit=fin_truth.select_capex_with_cip_period(cur,None,quarter=1,**opts); return (None if hit is None else float(hit['thstrm_amount'])),'q1_direct'
    prev=load(v21.path(code,y,q-1,fs))
    if not isinstance(prev,list): return None,'prior_missing'
    hit=fin_truth.select_capex_with_cip_period(cur,prev,quarter=q,**opts)
    return (None if hit is None else float(hit['thstrm_amount'])),'ytd_difference'
def fill_candidate(before,after): return before is None and after is not None and float(after)>=0
def select_target_rows(rows):
    """Select rows read by the dashboard's quarterly consumer.

    KPI/ledger_reader and /api/dashboard/cashflow?type=quarter use
    ``is_annual=false`` (ledger_reader.py:16-17; main.py:4847-4850).
    A few Q4 business keys have only the annual row, so that row is the
    documented fallback; when both exist, the annual row is never targeted.
    """
    grouped = {}
    for row in rows:
        grouped.setdefault((str(row[1]), int(row[2]), int(row[3]), str(row[5])), []).append(row)
    out = []
    meta = Counter()
    for key, items in grouped.items():
        code, year, quarter, _fs = key
        if quarter == 4:
            quarterly = [r for r in items if not bool(r[4])]
            if quarterly:
                # The KPI row is the quarterly row.  If it already has a
                # value, do not fill the annual copy (would not affect KPI).
                if any(r[6] is not None for r in quarterly):
                    meta['q4_quarterly_value_exists'] += 1
                    chosen = []
                else:
                    chosen = [r for r in quarterly if r[6] is None]
                    meta['q4_annual_rows_excluded'] += sum(1 for r in items if bool(r[4]))
            else:
                chosen = [r for r in items if r[6] is None]
                meta['annual_row_fallback'] += len(chosen)
        else:
            chosen = [r for r in items if not bool(r[4]) and r[6] is None]
        out.extend(chosen)
    return sorted(out, key=lambda r: (str(r[1]), int(r[2]), int(r[3]), str(r[5]), int(r[0]))), meta

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--dry-run',action='store_true');
    ap.add_argument('--output', default='sessionB_capex_q_null_writer_dryrun_20261108.json')
    ap.add_argument('--hold-output', default='capex_q_fill_hold_20261108.jsonl')
    ap.add_argument('--residual-file', default='kpi_residual_keys_v4_20261107.json'); args=ap.parse_args()
    if not args.dry_run: raise SystemExit('dry-run only; live apply requires separate approval')
    c=connect_primary_db(readonly=True,timeout=900)
    # Include non-NULL sibling rows so Q4 selection can enforce the KPI row
    # rule; the selected target itself is still NULL-only.
    rows=c.execute("select id,stock_code,year,quarter,is_annual,report_type,capex_q from cash_flow_data where ((year=2025 and quarter in (3,4)) or (year=2026 and quarter in (1,2))) order by stock_code,year,quarter,id").fetchall()
    rows, selection_meta = select_target_rows(rows)
    plan=[]; holds=[]; counts=Counter(); residual=set(); fg_seen=0; fg_match=0
    try:
        d=json.loads((ROOT/'research_outputs'/args.residual_file).read_text())
        residual={ (str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type'])) for x in d.get('rows',[]) if x.get('area')=='CapEx' }
    except Exception: pass
    for rid,code,y,q,is_annual,fs,before in rows:
        if not (2025 <= int(y) <= 2026 and int(q) in (1,2,3,4)): continue
        after,reason=calc(str(code),int(y),int(q),str(fs))
        if after is None: counts[reason]+=1; continue
        if after < 0: counts['negative_or_mixed_sign_hold']+=1; continue
        if not fill_candidate(before,after): counts['non_null_or_invalid']+=1; continue
        key=(str(code),int(y),int(q),str(fs)); fg=c.execute("select fnguide_value from financial_field_verification where stock_code=%s and year=%s and quarter=%s and report_type=%s and field='capex' limit 1",key).fetchone(); fg=fg[0] if fg else None
        raw_cur=load(v21.path(str(code),int(y),int(q),str(fs))) or []
        raw_prev=load(v21.path(str(code),int(y),int(q-1),str(fs))) if int(q)>1 else None
        paths=[str(v21.path(str(code),int(y),int(q),str(fs)))] + ([str(v21.path(str(code),int(y),int(q-1),str(fs)))] if int(q)>1 else [])
        all_raw=[z for rr in [raw_cur,raw_prev or []] for z in rr if isinstance(z,dict)]
        rcepts=sorted({str(z.get('rcept_no')) for z in all_raw if z.get('rcept_no')})
        accounts=[{k:z.get(k) for k in ('account_id','account_nm','thstrm_amount','thstrm_add_amount')} for z in all_raw if z.get('sj_div') in (None,'CF') and any(t in str(z.get('account_nm') or '') for t in ('취득','증가','구입'))]
        rec={'table':'cash_flow_data','row_id':int(rid),'stock_code':str(code),'year':int(y),'quarter':int(q),'report_type':str(fs),'field':'capex_q','op':'UPDATE','before':None,'after':after,'fnguide_value':fg,'source':'dart_capex_ppe_rcip','as_of':'2026-11-08','rcept_no':rcepts[0] if rcepts else None,'rcept_nos':rcepts,'raw_paths':paths,'account_evidence':accounts,'period_rule':reason,'kpi_residual':key in residual}
        if fg is not None:
            fg_seen += 1
            if close(after,fg,str(code)): fg_match += 1
        if fg is not None and not close(after,fg,str(code)):
            holds.append({**rec,'reason':'FNGUIDE_MISMATCH'})
            counts['fnguide_mismatch_hold']+=1
        else:
            plan.append(rec); counts[f'planned_q{q}']+=1
    c.close()
    out={'read_only':True,'db_writes':0,'scope':'2025Q3-2026Q2 NULL capex_q only','calculation':'e702808 period helper + R-ID/R-CAPINT/narrow R-CIP','residual_file':args.residual_file,'selection_meta':dict(selection_meta),'counts':dict(counts),'planned_cells':len(plan),'kpi_residual_hits':sum(x['kpi_residual'] for x in plan),'fnguide_rows':fg_seen,'fnguide_matches':fg_match,'fnguide_match_rate':(fg_match/fg_seen if fg_seen else None),'plan':plan,'holds':len(holds)}
    outp=ROOT/'research_outputs'/args.output; outp.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
    holdp=ROOT/'research_outputs'/args.hold_output; holdp.write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in holds))
    print(json.dumps({k:out[k] for k in ('counts','planned_cells','kpi_residual_hits','fnguide_rows','fnguide_matches','fnguide_match_rate','holds')},ensure_ascii=False))
if __name__=='__main__': main()

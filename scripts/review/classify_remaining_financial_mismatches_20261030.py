#!/usr/bin/env python3
"""Read-only classification of the remaining field-verification gaps."""
import argparse, json, re, sys
from collections import Counter, defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db

ISBS={'revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity'}
def classify(r):
    text=' '.join(str(x or '') for x in r)
    if any(x in text.lower() for x in ('fx','foreign','환율','외화')): return 'FX'
    if any(x in text for x in ('재작성','restated','재무재작성')): return '재작성'
    if any(x in text.lower() for x in ('unit','scale','eok','억원','단위')): return '단위'
    if any(x in text for x in ('정책','예외','리츠','해당 없음')): return '정책 차이로 설명된 예외'
    if any(x in text for x in ('account','계정','선택','parent','지배','OFS','CFS')): return '계정 선택'
    if any(x in text for x in ('fnguide','FnGuide','raw')): return 'FnGuide 쪽 오류 의심'
    return '값 오류'

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--run-id',default='field_verif_20261030_205050'); ap.add_argument('--output',default='research_outputs/remaining_financial_mismatches_20261030.json'); a=ap.parse_args()
    c=connect_primary_db(readonly=True,timeout=900)
    rows=[tuple(x) for x in c.execute('''SELECT stock_code,year,quarter,report_type,field,db_value,fnguide_value,status,cause,fnguide_source FROM financial_field_verification WHERE run_id=%s''',(a.run_id,)).fetchall()]
    gaps=[r for r in rows if r[7] not in ('확정(3소스)','확정(2소스)','확정')]
    def area(r): return 'IS·BS' if r[4] in ISBS else 'CapEx' if r[4]=='capex' else 'other'
    isbs=[r for r in gaps if area(r)=='IS·BS']; cap=[r for r in gaps if area(r)=='CapEx']
    def summarize(items):
        groups=defaultdict(list)
        for r in items: groups[classify(r[7:])].append(r)
        return {k:{'cells':len(v),'examples':[{'stock_code':x[0],'year':x[1],'quarter':x[2],'report_type':x[3],'field':x[4],'db_value':x[5],'fnguide_value':x[6],'status':x[7],'cause':x[8],'fnguide_source':x[9]} for x in v[:2]]} for k,v in sorted(groups.items(),key=lambda kv:-len(kv[1]))}
    cap_status=Counter(('DB 없음' if r[7]=='미확인(DB 없음)' else '불일치/기타') for r in cap)
    metric=c.execute("SELECT total_cells,confirmed FROM data_quality_metrics_daily WHERE run_id=%s AND kpi_scope='일반·고정분모' AND area='손익·재무상태' ORDER BY measured_at DESC LIMIT 1",(a.run_id,)).fetchone()
    total=int(metric[0]) if metric else 51350; confirmed=int(metric[1]) if metric else 0; remaining=total-confirmed
    cap_metric=c.execute("SELECT total_cells,confirmed,db_missing FROM data_quality_metrics_daily WHERE run_id=%s AND kpi_scope='일반·고정분모' AND area='CapEx' ORDER BY measured_at DESC LIMIT 1",(a.run_id,)).fetchone()
    out={'read_only':True,'db_writes':0,'run_id':a.run_id,
         'isbs':{'gap_cells':len(isbs),'by_field_year_fs':{ '|'.join(map(str,k)):v for k,v in Counter((r[4],r[1],r[3]) for r in isbs).items()},'cause_summary':summarize(isbs)},
         'capex':{'gap_cells':len(cap),'status_counts':dict(cap_status),'cause_summary':summarize(cap),'fixed_denominator':{'total_cells':cap_metric[0] if cap_metric else None,'confirmed':cap_metric[1] if cap_metric else None,'db_missing':cap_metric[2] if cap_metric else None}},
         'conversion':{'isbs_fixed_denominator':total,'isbs_one_cell_percentage_points':100/total,'isbs_confirmed':confirmed,'isbs_remaining_cells':remaining,'target_99_999_requires_zero_remaining':remaining>0}}
    Path(a.output).write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str),encoding='utf-8'); print(json.dumps({'output':a.output,'isbs_gaps':len(isbs),'capex_gaps':len(cap),'isbs_remaining':remaining,'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()

#!/usr/bin/env python3
"""C-50 read-only audit of missing cash-flow ledger rows."""
import gzip, json, sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
RAW=Path('/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt')
OUT=ROOT/'research_outputs/sessionC_cf_missing_rows_20261107.json'

def tup(r): return tuple(r[i] for i in range(len(r)))

def main():
    c=connect_primary_db(readonly=True,timeout=900)
    # This is the broad ledger-row gap; the KPI intersection is separately keyed below.
    gap_sql='''select f.stock_code,f.year,f.quarter,f.is_annual,coalesce(f.report_type,'CFS') report_type,
      f.data_source from financial_data f left join cash_flow_data cf on
      cf.stock_code=f.stock_code and cf.year=f.year and cf.quarter=f.quarter and
      cf.is_annual=f.is_annual and coalesce(cf.report_type,'CFS')=coalesce(f.report_type,'CFS')
      where cf.id is null and f.stock_code in ('008120','288180')'''
    gaps=[dict(zip(['stock_code','year','quarter','is_annual','report_type','financial_data_source'],tup(r))) for r in c.execute(gap_sql).fetchall()]
    by=Counter((x['year'],x['quarter'],x['report_type'],x['financial_data_source'] or '<null>') for x in gaps)
    targets=[]
    for code,y,q,fs in [('008120',2023,0,'CFS'),('008120',2024,0,'CFS'),('008120',2025,0,'CFS'),('288180',2026,1,'CFS')]:
        rows=c.execute('select id,stock_code,year,quarter,is_annual,report_type,data_source,operating_cf,investing_cf,financing_cf,operating_cf_q,investing_cf_q,financing_cf_q from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type=%s',(code,y,q,fs)).fetchall()
        targets.append({'stock_code':code,'year':y,'quarter':q,'report_type':fs,'cash_flow_rows':[dict(zip(['id','stock_code','year','quarter','is_annual','report_type','data_source','operating_cf','investing_cf','financing_cf','operating_cf_q','investing_cf_q','financing_cf_q'],tup(r))) for r in rows]})
    # Settlement-month evidence and requested DART acc_mt handoff.
    settlement=[dict(zip(['stock_code','stock_name','settlement_month'],tup(r))) for r in c.execute("select stock_code,stock_name,settlement_month from stock_universe where stock_code in ('338100','020710','013990','043610','000910')").fetchall()]
    # D&A cross-tab is executed against the current live snapshot, not copied from C-49.
    dafile=ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261106_after_dedup.json'; dkeys=json.loads(dafile.read_text())['areas']['감가상각']['keys'] if dafile.exists() else []
    snaps=c.execute("select stock_code,year,quarter,report_type,raw_data_json,fetched_at from financial_source_snapshot where data_source='fnguide' and raw_data_json is not null").fetchall(); latest={}
    for r in snaps:
        k=(str(r[0]),int(r[1]),int(r[2]),str(r[3]))
        if k not in latest or str(r[5])>str(latest[k][1]):
            try: latest[k]=(json.loads(r[4]),r[5])
            except Exception: latest[k]=({},r[5])
    cross=Counter(); over=[]; marker_tot=Counter()
    for x in dkeys:
        field=x.get('field'); table='cash_flow_data' if field in ('depreciation','depreciation_q') else 'financial_data'; col='depreciation_q' if field=='depreciation_q' else ('depreciation' if field=='depreciation' else 'depreciation_amortization')
        z=c.execute(f"select id,{col},data_source from {table} where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id desc limit 1",(x['stock_code'],x['year'],x['quarter'],x['report_type'])).fetchone()
        if not z or not z[2]: continue
        ds=str(z[2]); marker='restated_q' if 'restated_q' in ds else ('q2_fix84' if 'q2_fix84' in ds else ('fnguide_direct' if 'fnguide_direct' in ds else None))
        if not marker: continue
        marker_tot[marker]+=1; snap=latest.get((str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type']))); obj=snap[0] if snap else {}
        fg=obj.get('depreciation_q') if col=='depreciation_q' else obj.get('depreciation_amortization',obj.get('depreciation'))
        b='fg_missing' if fg in (None,'') else ('within_2m' if abs(float(z[1] or 0)-float(fg))<=2000000 else 'over_2m'); cross[(marker,b)]+=1
        if marker=='fnguide_direct' and b=='over_2m': over.append({'row_id':z[0],'stock_code':x['stock_code'],'year':x['year'],'quarter':x['quarter'],'field':field,'db':z[1],'snapshot':fg,'data_source':ds,'fetched_at':snap[1] if snap else None,'cause':'stale_or_overwrite_review'})
    # Explicit function/line evidence for the root cause.
    causes={'legacy_dart_recollect.py':{'process_stock_year':'563-637','update_cf_annual':'492-531','finding':'annual-only writer; no quarterly CF insertion; existing-row predicate is keyed by annual flag and report_type'},'data_collector.py':{'_fetch_financials_sync':'1190-1270','finding':'financial ingest path plans/saves financial_data only; cash flow is not created here'},'collectors/dart_collector.py':{'_fetch_cf_sync':'652-704','finding':'CFS/OFS loop appends parsed results but persistence is delegated; exceptions are swallowed'} }
    out={'read_only':True,'db_writes':0,'gap_total':len(gaps),'gap_by_year_quarter_report_source':[{'year':k[0],'quarter':k[1],'report_type':k[2],'financial_data_source':k[3],'count':v} for k,v in sorted(by.items())],'kpi_intersection_note':'세션1 지정 residual key 파일이 아직 없어 고정분모 교집합은 미발행; 008120/288180 직접 검증은 아래 targets','targets':targets,'root_causes':causes,'operating_dry_run':{'status':'not_run','reason':'INSERT 승인 전; 운영 경로는 legacy process_stock_year/data_collector path로 재실행 설계만 제시','expected_rows':['008120 2023/2024/2025 CFS annual + D-6/Q4 fields from raw','288180 2026Q1 CFS 3M/YTD fields from raw'],'write_prohibited':True},'settlement_month_handoff':settlement,'dart_acc_mt_request':{'requested_codes':['338100','020710','013990','043610','000910'],'one_call_per_stock':True,'status':'session1 handoff'},'da_protected_cross_tab':{'protected_total':sum(cross.values()),'marker_totals':dict(marker_tot),'counts':{f'{k[0]}:{k[1]}':v for k,v in sorted(cross.items())},'fnguide_direct_over_2m':over,'fg_missing_total':sum(v for (m,b),v in cross.items() if b=='fg_missing'),'mapping_note':'원천 필드 매핑은 depreciation_q 또는 depreciation_amortization 우선으로 대조'},'raw_paths':['/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt/008120/2024_0_CFS.json.gz','/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt/288180/2026_1_CFS.json.gz']}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)); print(json.dumps({'output':str(OUT),'gap_total':len(gaps),'da_protected':sum(cross.values())},ensure_ascii=False))
if __name__=='__main__': main()

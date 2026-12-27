#!/usr/bin/env python3
import argparse, gzip, json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--output',required=True); a=ap.parse_args()
    c=connect_primary_db(readonly=True)
    result={'readonly':True}
    result['task1']={'na_cells':int(c.execute("SELECT COUNT(*) FROM financial_field_verification WHERE cause LIKE 'PRELISTING%' OR cause LIKE 'DELISTED%'").fetchone()[0])}
    raw_root=Path(__file__).resolve().parents[3] / 'data_raw' / 'krx_openapi'
    raw_by_code={}
    raw_dates={}
    raw_days=set()
    for market in ('stk','ksq'):
        for fp in sorted((raw_root / f'sto_{market}_bydd_trd').glob('*.json.gz')):
            day=fp.stem[:8]
            raw_days.add(day)
            with gzip.open(fp,'rt',encoding='utf-8') as raw:
                rows=json.load(raw)
            for row in rows:
                code=str(row.get('ISU_CD') or '')
                if code:
                    raw_by_code.setdefault(code,set()).add(day)
                    raw_dates.setdefault((code,market),set()).add(day)
    result['task2']={'raw_file_counts':{m:len(list((raw_root/f'sto_{m}_bydd_trd').glob('*.json.gz'))) for m in ('stk','ksq')},'codes':{},'measurement_exceptions':[
        {'stock_code':'224810','reason':'delisted_2018_preferred_stock_no_current_universe_or_2021_plus_price'},
        {'stock_code':'250030','reason':'pre_listing_history_before_2026-10-15_is_not_an_STK_KSQ_comparison_target'}]}
    for code in ('224810','250030'):
        p=c.execute("SELECT substr(date::text,1,10),open,high,low,close,volume FROM price_history WHERE stock_code=? AND date>='2021-01-01' AND close>0 ORDER BY date",(code,)).fetchall()
        h=c.execute("SELECT effective_from,effective_to,stock_name,market,security_type,is_tradable,source FROM security_master_history WHERE stock_code=? ORDER BY effective_from",(code,)).fetchall()
        u=c.execute("SELECT * FROM stock_universe WHERE stock_code=?",(code,)).fetchall()
        result['task2']['codes'][code]={'price_rows':len(p),'price_min':p[0][0] if p else None,'price_max':p[-1][0] if p else None,'history':[dict(x) for x in h],'stock_universe':[dict(x) for x in u],'raw_dates':sorted(raw_by_code.get(code,set())),'raw_stk_dates':sorted(raw_dates.get((code,'stk'),set())),'raw_ksq_dates':sorted(raw_dates.get((code,'ksq'),set()))}
    # Full-population count: positive-close price rows in 2021+ with no same-day STK/KSQ raw row.
    universe=c.execute("SELECT DISTINCT stock_code FROM stock_universe WHERE stock_type IN ('보통주','우선주')").fetchall()
    total_missing_codes=set(); missing_rows=0
    for code,day,listed in c.execute("""SELECT p.stock_code,substr(p.date::text,1,10),u.listed_date::text
        FROM price_history p JOIN stock_universe u ON u.stock_code=p.stock_code
        WHERE u.stock_type IN ('보통주','우선주') AND p.date>=u.listed_date AND p.close>0""").fetchall():
        day8=day.replace('-','')
        if day8 in raw_days and day8 not in raw_by_code.get(str(code),set()):
            total_missing_codes.add(str(code)); missing_rows+=1
    result['task2']['full_population']={'stock_universe_common_preferred_count':len(universe),'price_rows_after_listed_date_missing_on_raw_day':missing_rows,'distinct_codes_with_such_rows':len(total_missing_codes)}
    result['task3']={'financial_data_by_source':[dict(x) for x in c.execute("SELECT data_source,COUNT(*) n,MIN(updated_at),MAX(updated_at) FROM financial_data WHERE lower(COALESCE(data_source,'')) LIKE '%fnguide_eok%' GROUP BY data_source ORDER BY data_source").fetchall()], 'gate_rule':'raw DART value blocks FnGuide before +fnguide_eok is appended'}
    Path(a.output).write_text(json.dumps(result,ensure_ascii=False,default=str,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,default=str))
if __name__=='__main__': main()

#!/usr/bin/env python3
"""Repair COGSFILL1 NULL-only candidates using one PG read and retained DART files."""
import argparse, csv, gzip, json, os, sys
from collections import Counter
from pathlib import Path

ROOT = Path('/Volumes/Realtek_NVME/stock_dashboard')
RAW = ROOT / 'data_raw/dart_fnltt'

def amount(v):
    if v in (None, '', '-'): return None
    try: return abs(float(str(v).replace(',', '')))
    except (TypeError, ValueError): return None

def load(path):
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        data=json.load(f); return data.get('list', []) if isinstance(data,dict) else data

def raw_index():
    return {(p.parent.name, int(p.name[:4]), int(p.name[5]), p.name[7:-8]): p
            for p in RAW.glob('*/*_*.json.gz') if len(p.name.split('_')) == 3}

def q4_standalone(idx, code, year, basis):
    annual = idx.get((code, year, 0, basis)); q3 = idx.get((code, year, 3, basis))
    if not annual or not q3: return None, 'missing annual or Q3 raw'
    def find(path, key):
        for x in load(path):
            if x.get('sj_div') == 'IS' and ((x.get('account_id') in ('ifrs-full_CostOfSales','dart_CostOfSales')) or '매출원가' in (x.get('account_nm') or '')):
                return amount(x.get(key))
        return None
    a, c = find(annual, 'thstrm_amount'), find(q3, 'thstrm_add_amount')
    if a is None or c is None: return None, 'missing annual thstrm or Q3 cumulative'
    return a - c, None

def gate(row, after):
    if after is None: return 'missing after'
    if after < 0 or after > float(row['revenue']): return 'outside revenue bounds'
    gp = row.get('gross_profit')
    if gp is not None and abs(float(row['revenue']) - after - float(gp)) > 2_000_000: return 'gross_profit residual'
    return None

def process(rows, db_rows, idx):
    byid = {int(r[0]): r for r in db_rows}; out=[]; drops=Counter(); groups=Counter()
    cache={}
    for src in rows:
        rid=int(src['row_id']); r=byid.get(rid)
        if not r: drops['missing row_id']+=1; continue
        _, code, year, quarter, annual, basis, cost_existing, revenue, gross = r
        if r[6] is not None: drops['cost_of_sales no longer NULL']+=1; continue
        q = int(quarter) if quarter is not None else int(src['quarter'] or 0)
        ann = bool(annual); after=None; reason=None
        if q == 4 and not ann: after,reason=q4_standalone(idx,str(code),int(year),str(basis))
        else:
            path=idx.get((str(code),int(year),0 if ann else q,str(basis)))
            if path:
                if path not in cache: cache[path]=load(path)
                vals=[amount(x.get('thstrm_amount')) for x in cache[path] if x.get('sj_div')=='IS' and ((x.get('account_id') in ('ifrs-full_CostOfSales','dart_CostOfSales')) or '매출원가' in (x.get('account_nm') or ''))]
                after=next((v for v in vals if v is not None),None)
            if after is None: reason='missing retained cost line'
        row={'row_id':rid,'stock_code':str(code),'year':int(year),'quarter':q,'is_annual':ann,'report_type':str(basis),'table':'financial_data','op':'UPDATE_NULL_ONLY','field':'cost_of_sales','before':'','after':after,'source':'DART retained raw','source_job':'COGSFILL3','update_mode':'UPDATE_NULL_ONLY','evidence_path':'','evidence_basis':str(basis)}
        if reason is None: reason=gate({'revenue':revenue,'gross_profit':gross},after)
        if reason: drops[reason]+=1; continue
        row['evidence_path']=str(idx.get((str(code),int(year),0 if ann else q,str(basis))) or '') if not (q==4 and not ann) else str(idx.get((str(code),int(year),0,str(basis))))
        out.append(row); groups[(q,ann,str(basis))]+=1
    return out,drops,groups

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--input-dir',required=True); ap.add_argument('--output-dir',required=True); a=ap.parse_args()
    sys.path.insert(0,str(ROOT/'runtime')); import db_compat
    rows=[]
    for p in sorted(Path(a.input_dir).glob('owner_shard_*.csv')):
        with p.open(newline='') as f: rows.extend(csv.DictReader(f))
    ids=[int(r['row_id']) for r in rows]; conn=db_compat.connect_primary_db(); cur=conn.cursor()
    cur.execute('SELECT id,stock_code,year,quarter,is_annual,report_type,cost_of_sales,revenue,gross_profit FROM financial_data WHERE id = ANY(%s)',(ids,))
    db_rows=[(r[0],r[1],r[2],r[3],r[4],r[5],r[6],r[7],r[8]) for r in cur.fetchall()]
    idx=raw_index(); fixed,drops,groups=process(rows,db_rows,idx); out=Path(a.output_dir); out.mkdir(parents=True,exist_ok=True)
    fields=list(fixed[0]) if fixed else ['row_id','stock_code','year','quarter','is_annual','report_type','table','op','field','before','after','source','source_job','update_mode','evidence_path','evidence_basis']
    for n in range(0,len(fixed),2000):
        with (out/f'owner_shard_{n//2000+1:02d}.csv').open('w',newline='') as f: w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(fixed[n:n+2000])
    import resource
    rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss; rss_gb=rss/(1024**3 if sys.platform == 'darwin' else 1024**2)
    print('INPUT_ROWS',len(rows)); print('PG_ROWS',len(db_rows)); print('FIXED_ROWS',len(fixed)); print('DROP_REASONS',json.dumps(drops,sort_keys=True)); print('GROUPS',json.dumps({str(k):v for k,v in sorted(groups.items())},sort_keys=True)); print('RSS_GB',round(rss_gb,3))
    conn.close()
if __name__=='__main__': main()

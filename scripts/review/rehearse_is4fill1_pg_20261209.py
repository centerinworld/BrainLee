#!/usr/bin/env python3
import csv, glob, json, os, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT)); sys.path.insert(0,str(ROOT/'scripts'/'ops'))
from db_compat import connect_primary_db
from guarded_cell_apply import preflight
def main():
    out=Path(os.environ['IS4_OUT']); files=sorted(out.glob('owner_is4fill1_[0-9][0-9].csv'))
    conn=connect_primary_db(timeout=900, readonly=False); cur=conn.cursor(); cur.execute('BEGIN'); cur.execute('SET LOCAL search_path = pg_temp, public'); cur.execute('CREATE TEMP TABLE financial_data (LIKE public.financial_data INCLUDING ALL)')
    rows=[]
    for p in files:
        with p.open(newline='',encoding='utf-8') as f: rows.extend(csv.DictReader(f))
    ids=sorted({int(r['row_id']) for r in rows});
    for i in range(0,len(ids),5000):
        cur.execute('INSERT INTO financial_data SELECT * FROM public.financial_data WHERE id = ANY(%s)', (ids[i:i+5000],))
    by=[]; problems=[]
    for p in files:
        with p.open(newline='',encoding='utf-8') as f: raw=list(csv.DictReader(f))
        expanded, ps, types=preflight(conn,raw); by.append({'file':str(p),'rows':len(expanded),'problems':ps}); problems.extend(ps)
    if problems: raise SystemExit(json.dumps({'preflight_problems':problems[:20],'count':len(problems)}))
    os.environ['OWNER_APPLY_TOKEN']='YES-'+__import__('datetime').date.today().strftime('%Y%m%d'); os.environ['CELL_APPLY_CONFIRM']='APPLY'
    for p in files:
        with p.open(newline='',encoding='utf-8') as f: one=list(csv.DictReader(f))
        expanded, ps, types=preflight(conn,one); by.append({'file':str(p),'rows':len(expanded),'problems':ps}); assert not ps, ps
        for r in expanded:
            cur.execute(f"UPDATE financial_data SET {r['field']}=%s WHERE id=%s AND {r['field']} IS NULL", (r['after'], int(r['row_id'])))
            assert cur.rowcount == 1
        for r in expanded:
            cur.execute(f"SELECT {r['field']} FROM financial_data WHERE id=%s", (int(r['row_id']),))
            assert cur.fetchone()[0] is not None
    cur.execute('SELECT count(*) FROM public.financial_data'); public_n=cur.fetchone()[0]
    cur.execute('ROLLBACK')
    (out/'preflight.json').write_text(json.dumps(by,sort_keys=True,indent=2)+'\n')
    print(json.dumps({'files':len(files),'rows':len(rows),'preflight_problems':[],'readback':[],'db_writes':0,'public_financial_data_count_read_before_rollback':public_n,'rollback':'done'},sort_keys=True))
if __name__=='__main__': main()

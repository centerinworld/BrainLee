#!/usr/bin/env python3
from __future__ import annotations
import argparse, hashlib, html, json, re, shutil, sqlite3
from pathlib import Path
from .html_policy import sanitize_html
def _verify(b):
    m=json.loads((b/'manifest.json').read_text())
    for n,h in m['files'].items():
        p=b/n
        if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest()!=h: raise ValueError(f'sha256 mismatch: {n}')
    return m
def _connect(db):
    if db: return sqlite3.connect(db)
    from db_compat import connect_primary_db; return connect_primary_db(timeout=30)
def _placeholder(conn):
    return '?' if conn.__class__.__module__.split('.')[0] == 'sqlite3' else '%s'
def _read(b,n):
    p=b/n; return [json.loads(x) for x in p.read_text().splitlines() if x] if p.exists() else []
def _upsert(c,t,r,key,sqlite_mode):
    cols=list(r); vals=[r[x] for x in cols]; mark='?' if sqlite_mode else '%s'; marks=','.join(mark for _ in vals); upd=','.join(f'{x}=excluded.{x}' for x in cols if x not in key); tail=f' DO UPDATE SET {upd}' if upd else ' DO NOTHING'; c.execute('INSERT INTO '+t+' ('+','.join(cols)+') VALUES ('+marks+') ON CONFLICT ('+','.join(key)+')'+tail,vals)
def _asset_row(b,r):
    p=b/'news_assets'/r['content_sha256']
    if not p.is_file(): raise ValueError(f'missing asset payload: {r["content_sha256"]}')
    out=b/'imported_assets'/r['content_sha256']; out.parent.mkdir(exist_ok=True)
    if not out.exists(): shutil.copyfile(p,out)
    r=dict(r); r['local_path']=str(out); return r
def _offline_html(body, paths):
    body=body or ''
    i=iter(paths)
    body=re.sub(r'(<img\b[^>]*\bsrc\s*=\s*["\'])https?://[^"\']+', lambda m:m.group(1)+next(i, ''), body, flags=re.I)
    return sanitize_html(body)
def _write_import_viewer(b, items, categories, links, assets):
    out=b/'imported_viewer'; out.mkdir(exist_ok=True)
    bycat={r['news_item_id']:r for r in categories}; byasset={}
    for link in links:
        asset=next((a for a in assets if a['content_sha256']==link['content_sha256']),None)
        if asset: byasset.setdefault(link['news_item_id'],[]).append(asset)
    rows=[]
    for item in items:
        cat=bycat.get(item['id'], {})
        rows.append('<tr><td><a href="item-{}.html">{}</a></td><td>{}</td><td>{}</td><td>{}</td></tr>'.format(
            html.escape(str(item['id'])), html.escape(str(item['id'])),
            html.escape(str(item.get('title') or '')), html.escape(str(cat.get('category_code') or '')),
            html.escape(str(cat.get('criteria_type') or ''))))
        body=sanitize_html(item.get('body_html') or item.get('summary') or '')
        rendered=[]
        for asset in byasset.get(item['id'],[]):
            path=html.escape(str(asset['local_path']))
            if (asset.get('kind') or 'image') == 'pdf':
                rendered.append('<p><a href="{}">PDF 열기</a></p>'.format(path))
            else:
                rendered.append('<img src="{}" alt="">'.format(path))
        (out/'item-{}.html'.format(item['id'])).write_text(
            '<!doctype html><meta charset="utf-8"><title>{}</title><h1>{}</h1>'
            '<p>Category: {} | Basis: {}</p>{}{}'.format(
                html.escape(str(item.get('title') or '')), html.escape(str(item.get('title') or '')),
                html.escape(str(cat.get('category_code') or '')), html.escape(str(cat.get('criteria_type') or '')),
                body, ''.join(rendered)), encoding='utf-8')
    (out/'viewer.html').write_text(
        '<!doctype html><meta charset="utf-8"><title>Imported closed-net news viewer</title>'
        '<table><thead><tr><th>ID</th><th>Title</th><th>Category</th><th>Basis</th></tr></thead><tbody>'
        + ''.join(rows) + '</tbody></table>\n', encoding='utf-8')
def import_delta(db,bundle,apply=False,connection_factory=None):
    b=Path(bundle); m=_verify(b); c=connection_factory() if connection_factory else _connect(db); mark='?' if db else _placeholder(c)
    if c.execute('SELECT 1 FROM closed_net_applied_bundle WHERE bundle_id='+mark,(m['bundle_id'],)).fetchone(): raise ValueError('replay refused')
    prior=c.execute('SELECT watermark_to FROM closed_net_applied_bundle ORDER BY watermark_to DESC LIMIT 1').fetchone()
    if prior and prior[0]!=m['watermark_from']: raise ValueError('watermark gap refused')
    if not apply: c.close(); return {'bundle_id':m['bundle_id'],'dry_run':True,'row_counts':m['row_counts']}
    try:
        sm=(mark == '?')
        for r in _read(b,'news_source.jsonl'): _upsert(c,'news_source',r,['name'],sm)
        item_rows=_read(b,'news_items.jsonl')
        for r in item_rows: _upsert(c,'news_item',r,['link_hash'],sm)
        for r in _read(b,'news_category_criteria.jsonl'): _upsert(c,'news_category_criteria',r,['category_code'],sm)
        for r in _read(b,'news_item_category.jsonl'): _upsert(c,'news_item_category',r,['news_item_id'],sm)
        asset_rows=[_asset_row(b,r) for r in _read(b,'news_asset.jsonl')]
        for r in asset_rows: _upsert(c,'news_asset',r,['content_sha256'],sm)
        for r in _read(b,'indicator_delta.jsonl'): _upsert(c,'global_macro_data',r,['indicator_code','date'],sm)
        item_links=_read(b,'news_item_asset.jsonl')
        for r in item_links: _upsert(c,'news_item_asset',r,['news_item_id','content_sha256'],sm)
        paths={}
        for l in _read(b,'news_item_asset.jsonl'):
            a=next((x for x in asset_rows if x['content_sha256']==l['content_sha256']),None)
            if a: paths.setdefault(l['news_item_id'],[]).append(a['local_path'])
        for r in item_rows:
            if 'body_html' in r:
                body=_offline_html(r.get('body_html'), paths.get(r['id'], []))
                c.execute('UPDATE news_item SET body_html='+mark+' WHERE link_hash='+mark,(body,r['link_hash']))
        _write_import_viewer(b, item_rows, _read(b,'news_item_category.jsonl'), item_links, asset_rows)
        c.execute('INSERT INTO closed_net_applied_bundle VALUES ('+','.join([mark]*3)+')',(m['bundle_id'],m['watermark_from'],m['watermark_to'])); c.commit()
    except Exception: c.rollback(); raise
    finally: c.close()
    return {'bundle_id':m['bundle_id'],'dry_run':False,'row_counts':m['row_counts']}
def main():
    a=argparse.ArgumentParser(); a.add_argument('--db'); a.add_argument('--bundle',required=True); a.add_argument('--apply',action='store_true'); print(json.dumps(import_delta(**vars(a.parse_args())),sort_keys=True))
if __name__=='__main__': main()

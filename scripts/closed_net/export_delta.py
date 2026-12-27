#!/usr/bin/env python3
from __future__ import annotations
import argparse, hashlib, html, json, re, shutil
from datetime import datetime, timezone, date, timedelta
from pathlib import Path
from .html_policy import sanitize_html
from news.classification import classify
def _connect(db=None):
    if db:
        import sqlite3; return sqlite3.connect(db)
    from db_compat import connect_primary_db; return connect_primary_db(readonly=True, timeout=30)
def _rows(conn,sql,args=()):
    c=conn.cursor(); c.execute(sql,args); cols=[d[0] for d in c.description]; return [dict(zip(cols,r)) for r in c.fetchall()]
def _json(v): return v.isoformat() if hasattr(v,'isoformat') else (v.decode() if isinstance(v,(bytes,bytearray)) else v)
def _placeholder(conn):
    return '?' if conn.__class__.__module__.split('.')[0] == 'sqlite3' else '%s'
def _has_table(conn, name):
    try:
        c=conn.cursor(); c.execute("SELECT 1 FROM "+name+" LIMIT 0"); return True
    except Exception: return False
def _dump(p,rows):
    with p.open('w',encoding='utf-8') as f:
        for r in rows: f.write(json.dumps({k:_json(v) for k,v in r.items()},ensure_ascii=False,sort_keys=True)+'\n')
def _viewer_html(items, categories):
    by_item={r['news_item_id']: r for r in categories}
    assets_by_item={}
    # The viewer deliberately uses bundle-relative paths: it is opened from the
    # extracted TAR and must never make a network request.
    # (The caller attaches the asset rows after the legacy category-only call.)
    rows=[]
    for item in items:
        c=by_item.get(item['id'], {})
        basis='{}: {} ({})'.format(c.get('criteria_type') or '', c.get('matched_keyword') or '', c.get('rule_version') or '')
        rows.append('<tr><td><a href="item-{}.html">{}</a></td><td>{}</td><td>{}</td><td>{}</td></tr>'.format(
            html.escape(str(item['id'])),
            html.escape(str(item['id'])), html.escape(str(item.get('title') or '')),
            html.escape(str(c.get('category_code') or '')), html.escape(basis)))
    return ('<!doctype html><meta charset="utf-8"><title>Closed-net news viewer</title>'
            '<h1>News export</h1><p>Category and classification basis are shown for every exported article.</p>'
            '<table><thead><tr><th>ID</th><th>Title</th><th>Category</th><th>Basis</th></tr></thead><tbody>'
            + ''.join(rows) + '</tbody></table>\n')

def _item_viewer_html(item, category, assets):
    # Do not copy source markup into the viewer: source links are intentionally
    # reduced to readable text and assets are emitted below as local paths.
    body = sanitize_html(item.get('body_html') or item.get('summary') or '')
    links=[]
    for a in assets:
        rel='news_assets/'+a['content_sha256']
        if (a.get('kind') or 'image') == 'pdf':
            links.append('<p><a href="{}">PDF 열기</a></p>'.format(rel))
        else:
            links.append('<img src="{}" alt="" />'.format(rel))
    return '<!doctype html><meta charset="utf-8"><title>{}</title><h1>{}</h1><p>Category: {} | Basis: {}</p>{}{}'.format(
        html.escape(str(item.get('title') or '')), html.escape(str(item.get('title') or '')),
        html.escape(str(category.get('category_code') or '')), html.escape(str(category.get('criteria_type') or '')),
        body, ''.join(links))

def _complete_categories(items, sources, categories):
    """Return a read-only, complete classification view for the exported items."""
    by_item = {r['news_item_id']: dict(r) for r in categories}
    by_source = {r['id']: r for r in sources}
    for item in items:
        if item['id'] in by_item:
            continue
        result = classify(by_source.get(item.get('source_id'), {}), item.get('title'), item.get('summary'))
        by_item[item['id']] = {
            'news_item_id': item['id'],
            'category_code': result['category_code'],
            'source_group': result['source_group'],
            'topic_category': result['topic_category'],
            'criteria_type': result['criteria_type'],
            'matched_keyword': result['matched_keyword'],
            'rule_version': result['rule_version'],
        }
    return list(by_item.values())
def export_delta(db,out,since_watermark,bundle_id=None,max_bytes=500*1024*1024,connection_factory=None,min_created=None):
    out=Path(out); out.mkdir(parents=True,exist_ok=True); (out/'state').mkdir(exist_ok=True); wm=Path(since_watermark).read_text().strip() if Path(since_watermark).exists() else ''; bid=bundle_id or datetime.now(timezone.utc).strftime('delta-%Y%m%dT%H%M%SZ'); conn=connection_factory() if connection_factory else _connect(db); q='?' if db else _placeholder(conn)
    since=wm or '1970-01-01T00:00:00+00:00'  # first run: PostgreSQL rejects '' as timestamptz
    # min_created: only articles published (else collected) at/after this instant; old rows touched by backfill are skipped.
    W=f'updated_at > {q}'+(f' AND COALESCE(published_at, created_at) >= {q}' if min_created else ''); P=(since,)+((min_created,) if min_created else ())
    items=_rows(conn,f'SELECT * FROM news_item WHERE {W} ORDER BY id',P); ids=[r['id'] for r in items]
    sources=_rows(conn,f'SELECT * FROM news_source WHERE id IN (SELECT DISTINCT source_id FROM news_item WHERE {W}) ORDER BY id',P) if ids else []
    links=_rows(conn,f'SELECT * FROM news_item_asset WHERE news_item_id IN (SELECT id FROM news_item WHERE {W}) ORDER BY news_item_id,content_sha256',P) if ids else []
    shas=[r['content_sha256'] for r in links]; assets=_rows(conn,'SELECT * FROM news_asset WHERE content_sha256 IN ('+','.join([q]*len(shas))+') ORDER BY content_sha256',shas) if shas else []
    c=conn.cursor(); c.execute('SELECT * FROM global_macro_data LIMIT 0'); cols=[d[0] for d in c.description]; rev=next((x for x in ('updated_at','collected_at') if x in cols),None)
    if rev: indicators=_rows(conn,f'SELECT * FROM global_macro_data WHERE {rev} > {q} ORDER BY indicator_code,date',(max(since,min_created) if min_created else since,))
    else:
        try: cutoff=(date.fromisoformat(wm[:10])-timedelta(days=45)).isoformat()
        except ValueError: cutoff='1900-01-01'
        indicators=_rows(conn,f'SELECT * FROM global_macro_data WHERE date > {q} ORDER BY indicator_code,date',(cutoff,))
    criteria=_rows(conn,'SELECT * FROM news_category_criteria') if ids and _has_table(conn,'news_category_criteria') else []
    has_categories = _has_table(conn, 'news_item_category')
    categories=_rows(conn,'SELECT * FROM news_item_category WHERE news_item_id IN ('+','.join([q]*len(ids))+')',ids) if ids and has_categories else []
    if has_categories:
        categories=_complete_categories(items, sources, categories)
    known_criteria={r.get('category_code') for r in criteria}
    for category in categories:
        if category['category_code'] not in known_criteria:
            criteria.append({
                'category_code': category['category_code'],
                'source_group': category['source_group'],
                'topic_category': category['topic_category'],
                'criteria_text': 'deterministic source include/exclude rules',
                'criteria_type': category['criteria_type'],
                'rule_version': category['rule_version'],
            })
    rows={'news_source.jsonl':sources,'news_items.jsonl':items,'news_category_criteria.jsonl':criteria,'news_item_category.jsonl':categories,'news_asset.jsonl':assets,'news_item_asset.jsonl':links,'indicator_delta.jsonl':indicators}; temp=out/('.'+bid); temp.mkdir(exist_ok=True); files={}
    for n,data in rows.items(): p=temp/n; _dump(p,data); files[n]=hashlib.sha256(p.read_bytes()).hexdigest()
    viewer=temp/'viewer.html'; viewer.write_text(_viewer_html(items, categories), encoding='utf-8'); files['viewer.html']=hashlib.sha256(viewer.read_bytes()).hexdigest()
    bycat={r['news_item_id']:r for r in categories}; byasset={}
    for link in links: byasset.setdefault(link['news_item_id'], []).append(next((a for a in assets if a['content_sha256']==link['content_sha256']), {'content_sha256':link['content_sha256']}))
    for item in items:
        p=temp/('item-{}.html'.format(item['id'])); p.write_text(_item_viewer_html(item, bycat.get(item['id'],{}), byasset.get(item['id'],[])), encoding='utf-8'); files[p.name]=hashlib.sha256(p.read_bytes()).hexdigest()
    adir=temp/'news_assets'; adir.mkdir()
    for a in assets:
        src=Path(a['local_path']); target=adir/a['content_sha256']
        if src.exists(): shutil.copyfile(src,target); files[str(target.relative_to(temp))]=hashlib.sha256(target.read_bytes()).hexdigest()
    stamps=[str(r['updated_at']) for r in items if r.get('updated_at')]
    if rev: stamps.extend(str(r[rev]) for r in indicators if r.get(rev))
    wm_to=max([wm] + stamps) if stamps else datetime.now(timezone.utc).isoformat()
    m={'bundle_id':bid,'created_at':datetime.now(timezone.utc).isoformat(),'watermark_from':wm,'watermark_to':wm_to,'row_counts':{k:len(v) for k,v in rows.items()},'files':files}; bundle=out/bid; temp.rename(bundle); (bundle/'manifest.json').write_text(json.dumps(m,indent=2,sort_keys=True)+'\n'); (out/'state'/'watermark').write_text(wm_to+'\n'); conn.close(); return bundle
def main():
    a=argparse.ArgumentParser(); a.add_argument('--db'); a.add_argument('--out',required=True); a.add_argument('--since-watermark',required=True); a.add_argument('--bundle-id'); a.add_argument('--min-created',help='ISO time; only articles collected at/after it'); x=vars(a.parse_args()); x['min_created']=x.pop('min_created'); print(export_delta(**x))
if __name__=='__main__': main()

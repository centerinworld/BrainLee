import hashlib, json, sqlite3

from scripts.closed_net.check_external_assets import scan
from scripts.closed_net.export_delta import export_delta
from scripts.closed_net.import_delta import import_delta
from scripts.closed_net.html_policy import sanitize_html
from scripts.closed_net.check_external_assets import scan_html

SCHEMA = '''
CREATE TABLE news_source(id INTEGER PRIMARY KEY,name TEXT UNIQUE,url TEXT,source_type TEXT,active INTEGER,include_keywords TEXT,exclude_keywords TEXT);
CREATE TABLE news_item(id INTEGER PRIMARY KEY,source_id INTEGER,link TEXT,link_hash TEXT UNIQUE,title TEXT,summary TEXT,body_html TEXT,status TEXT,published_at TEXT,original_url TEXT,created_at TEXT,updated_at TEXT,news_category TEXT,news_category_basis TEXT);
CREATE TABLE news_category_criteria(category_code TEXT PRIMARY KEY,source_group TEXT,topic_category TEXT,criteria_text TEXT,criteria_type TEXT,rule_version TEXT);
CREATE TABLE news_item_category(news_item_id INTEGER PRIMARY KEY,category_code TEXT,source_group TEXT,topic_category TEXT,criteria_type TEXT,matched_keyword TEXT,rule_version TEXT);
CREATE TABLE news_asset(content_sha256 TEXT PRIMARY KEY,mime TEXT,bytes INTEGER,local_path TEXT,kind TEXT);
CREATE TABLE news_item_asset(news_item_id INTEGER,content_sha256 TEXT,PRIMARY KEY(news_item_id,content_sha256));
CREATE TABLE global_macro_data(indicator_code TEXT,date TEXT,value REAL,prev_value REAL,change_pct REAL,UNIQUE(indicator_code,date));
CREATE TABLE closed_net_applied_bundle(bundle_id TEXT PRIMARY KEY,watermark_from TEXT,watermark_to TEXT);
'''

def make_db(path, files):
    c = sqlite3.connect(path); c.executescript(SCHEMA)
    c.execute("insert into news_source values (1,'fixture','https://source.test','rss',1,'','')")
    c.execute("insert into news_category_criteria values ('rss/markets','rss','markets','rates','keyword','v1')")
    assets=[]
    for n, kind, mime, payload in files:
        p=path.parent/n; p.write_bytes(payload); sha=hashlib.sha256(payload).hexdigest(); assets.append((sha,kind,p,mime))
    body='<p>offline article</p><img src="https://cdn.test/photo.png"><a href="https://origin.test/story">read</a><div style="background:url(https://cdn.test/bg.png)"></div>'
    c.execute("insert into news_item values (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (1,1,'https://origin.test/story','h1','Blog fixture','summary',body,'pending','2026-12-13','https://origin.test/story','2026-12-13','2026-12-13T01:00:00Z','markets','rates'))
    c.execute("insert into news_item_category values (1,'rss/markets','rss','markets','keyword','rates','v1')")
    for sha,kind,p,mime in assets:
        c.execute("insert into news_asset values (?,?,?,?,?)",(sha,mime,p.stat().st_size,str(p),kind)); c.execute("insert into news_item_asset values (?,?)",(1,sha))
    c.commit(); return c

def test_news_e2e_assets_viewer_categories_and_offline_import(tmp_path):
    src=tmp_path/'src.db'; dst=tmp_path/'dst.db'; make_db(src,[('photo.bin','image','image/png',b'PNG'),('document.pdf','pdf','application/pdf',b'%PDF')])
    sqlite3.connect(dst).executescript(SCHEMA)
    wm=tmp_path/'watermark'; wm.write_text(''); out=tmp_path/'out'; bundle=export_delta(src,out,wm,bundle_id='day1')
    manifest=json.loads((bundle/'manifest.json').read_text())
    assert manifest['row_counts']['news_asset.jsonl']==2 and all((bundle/n).is_file() for n in ('viewer.html','item-1.html'))
    assert '<a href="http' not in (bundle/'item-1.html').read_text() and 'PDF 열기' in (bundle/'item-1.html').read_text()
    import_delta(dst,bundle,apply=True)
    imported_viewer=(bundle/'imported_viewer'/'viewer.html').read_text()
    imported_item=(bundle/'imported_viewer'/'item-1.html').read_text()
    assert 'item-1.html' in imported_viewer and 'PDF 열기' in imported_item
    assert 'http://' not in imported_item and 'https://' not in imported_item
    check=sqlite3.connect(dst); body=check.execute('select body_html from news_item').fetchone()[0]
    assert not scan(str(dst)); assert 'https://' not in body and '/imported_assets/' in body
    assert check.execute('select category_code from news_item_category').fetchone()[0]=='rss/markets'
    assert check.execute('select kind from news_asset where kind="pdf"').fetchone()[0]=='pdf'

def test_delta_only_contains_changed_item_on_second_day(tmp_path):
    src=tmp_path/'src.db'; make_db(src,[('a.png','image','image/png',b'A')]); wm=tmp_path/'wm'; wm.write_text(''); out=tmp_path/'out'
    first=export_delta(src,out,wm,bundle_id='day1'); wm.write_text(json.loads((first/'manifest.json').read_text())['watermark_to'])
    c=sqlite3.connect(src); c.execute("update news_item set title='changed',updated_at='2026-12-14T01:00:00Z' where id=1"); c.commit()
    second=export_delta(src,out,wm,bundle_id='day2'); m=json.loads((second/'manifest.json').read_text())
    assert m['row_counts']['news_items.jsonl']==1 and m['row_counts']['news_asset.jsonl']==1

def test_policy_keeps_anchor_text_and_removes_meta_refresh_and_css_urls():
    value = sanitize_html('<a href="https://origin.test/story">read</a><meta http-equiv="refresh" content="0;url=https://x.test"><style>@import url(https://x.test/a);body{background:url(https://x.test/b)}</style><form action="https://x.test"><img src="https://x.test/i"></form>')
    assert 'read' in value
    assert 'https://' not in value and 'http://' not in value
    assert '[이미지 원본 미보관]' in value

def test_checker_detects_meta_refresh_and_clean_sanitized_html(tmp_path):
    path = tmp_path / 'item-1.html'
    path.write_text('<meta http-equiv="refresh" content="0;url=https://x.test">')
    assert scan_html(tmp_path)
    path.write_text(sanitize_html(path.read_text()))
    assert scan_html(tmp_path) == []



def test_checker_attribute_order_protocol_relative_and_css_import(tmp_path):
    from scripts.closed_net.check_external_assets import scan_text
    from scripts.closed_net.html_policy import sanitize_html
    cases = ['<meta content="0;url=https://x.test" http-equiv="refresh">', '<img src="//cdn.test/a.png">',
             '<style>@import "https://x.test/a.css";</style>', '<a href="https://o.test/s">t</a>',
             '<div style="background:url(//x.test/a.png)">t</div>', '<img srcset="/a.png 1x, https://x.test/b.png 2x">']
    for c in cases:
        assert scan_text(c), c
        assert not scan_text(sanitize_html(c)), (c, sanitize_html(c))
    assert 'read' in sanitize_html('<a href="https://o.test/s">read</a>')


def test_policy_strips_video_poster_and_meta_without_crash():
    from scripts.closed_net.check_external_assets import scan_text
    out = sanitize_html('<meta charset="utf-8"><video poster="https://x.test/p.jpg"></video>')
    assert not scan_text(out)

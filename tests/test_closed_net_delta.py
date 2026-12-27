import sqlite3, json
from scripts.closed_net.export_delta import export_delta
from scripts.closed_net.import_delta import import_delta
SCHEMA='''CREATE TABLE news_source(id INTEGER PRIMARY KEY,name TEXT UNIQUE,url TEXT,source_type TEXT,active INTEGER,include_keywords TEXT,exclude_keywords TEXT); CREATE TABLE news_item(id INTEGER PRIMARY KEY,source_id INTEGER,link TEXT,link_hash TEXT UNIQUE,title TEXT,summary TEXT,body_html TEXT,status TEXT,published_at TEXT,original_url TEXT,created_at TEXT,updated_at TEXT); CREATE TABLE news_asset(content_sha256 TEXT PRIMARY KEY,mime TEXT,bytes INTEGER,local_path TEXT); CREATE TABLE news_item_asset(news_item_id INTEGER,content_sha256 TEXT,PRIMARY KEY(news_item_id,content_sha256)); CREATE TABLE global_macro_data(indicator_code TEXT,date TEXT,value REAL,prev_value REAL,change_pct REAL,UNIQUE(indicator_code,date)); CREATE TABLE closed_net_applied_bundle(bundle_id TEXT PRIMARY KEY,watermark_from TEXT,watermark_to TEXT);'''
def db(p):
 c=sqlite3.connect(p); c.executescript(SCHEMA); c.execute("INSERT INTO news_source VALUES (1,'s','https://s','rss',1,'','')"); c.commit(); return c
def add(c,root,day,i):
 p=root/f'a{i}'; p.write_bytes(bytes([65+i])*20); c.execute('INSERT INTO news_item VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',(i,1,'u'+str(i),'h'+str(i),'t','','','pending',day,'u'+str(i),day,day+'T00:00:00Z')); c.execute('INSERT INTO news_asset VALUES (?,?,?,?)',(f'sha{i}','image/png',20,str(p))); c.execute('INSERT INTO news_item_asset VALUES (?,?)',(i,f'sha{i}')); c.commit()
def test_roundtrip_delta_assets_and_replay_tamper(tmp_path):
 src=tmp_path/'src.db'; dst=tmp_path/'dst.db'; c=db(src); a=tmp_path/'a'; a.mkdir(); add(c,a,'2026-12-12',1); w=tmp_path/'w'; w.write_text('2026-12-11T00:00:00Z'); o=tmp_path/'o'; b1=export_delta(src,o,w,bundle_id='d1'); assert len(list((b1/'news_assets').iterdir()))==1; db(dst).close(); import_delta(dst,b1,apply=True); add(c,a,'2027-12-13',2); w.write_text(json.loads((b1/'manifest.json').read_text())['watermark_to']); b2=export_delta(src,o,w,bundle_id='d2'); assert len(list((b2/'news_assets').iterdir()))==1; import_delta(dst,b2,apply=True)
 check=sqlite3.connect(dst); assert check.execute('SELECT content_sha256 FROM news_asset ORDER BY content_sha256').fetchall()==[('sha1',),('sha2',)]; check.close()
 try: import_delta(dst,b1,apply=True); assert False
 except ValueError as e: assert 'replay' in str(e)
 (b2/'news_items.jsonl').write_text('tamper\n')
 try: import_delta(dst,b2,apply=True); assert False
 except ValueError as e: assert 'sha256' in str(e)
def test_gap_refused(tmp_path):
 src=tmp_path/'s.db'; dst=tmp_path/'d.db'; c=db(src); a=tmp_path/'a'; a.mkdir(); add(c,a,'2026-12-12',1); w=tmp_path/'w'; w.write_text(''); b=export_delta(src,tmp_path/'o',w,bundle_id='b'); db(dst).close(); import_delta(dst,b,apply=True); m=json.loads((b/'manifest.json').read_text()); m['bundle_id']='b2'; m['watermark_from']='wrong'; (b/'manifest.json').write_text(json.dumps(m));
 try: import_delta(dst,b)
 except ValueError as e: assert 'gap' in str(e)
 else: assert False
def test_dry_run_does_not_ddl(tmp_path):
 src=tmp_path/'s.db'; dst=tmp_path/'d.db'; c=db(src); a=tmp_path/'a'; a.mkdir(); add(c,a,'2026-12-12',1); w=tmp_path/'w'; w.write_text(''); b=export_delta(src,tmp_path/'o',w,bundle_id='dry'); c=db(dst); c.execute('DROP TABLE closed_net_applied_bundle'); c.commit()
 try: import_delta(dst,b)
 except sqlite3.OperationalError as e: assert 'closed_net_applied_bundle' in str(e)
 else: assert False

def test_injected_sqlite_connection_factory_uses_sqlite_placeholders(tmp_path):
 src=tmp_path/'s.db'; dst=tmp_path/'d.db'; c=db(src); a=tmp_path/'a'; a.mkdir(); add(c,a,'2026-12-12',1); w=tmp_path/'w'; w.write_text('');
 factory=lambda: sqlite3.connect(src)
 b=export_delta(None,tmp_path/'o',w,bundle_id='factory',connection_factory=factory)
 db(dst).close()
 import_delta(None,b,apply=True,connection_factory=lambda: sqlite3.connect(dst))
 assert sqlite3.connect(dst).execute('SELECT count(*) FROM news_item').fetchone()[0] == 1


def test_first_export_uses_timestamp_safe_watermark(tmp_path):
    import sqlite3
    from scripts.closed_net import export_delta as ed
    db = tmp_path / "d.sqlite"
    c = sqlite3.connect(db)
    c.executescript("create table news_item(id integer primary key, source_id int, updated_at text);"
                    "create table news_source(id integer primary key);"
                    "create table news_item_asset(news_item_id int, content_sha256 text);"
                    "create table news_asset(content_sha256 text, mime text, bytes int, local_path text);"
                    "create table global_macro_data(indicator_code text, date text);")
    seen = []
    orig = ed._rows
    def spy(conn, sql, params=()):
        seen.append(params); return orig(conn, sql, params)
    ed._rows = spy
    try:
        ed.export_delta(str(db), tmp_path / "out", str(tmp_path / "nowm"))
    finally:
        ed._rows = orig
    assert seen[0] == ("1970-01-01T00:00:00+00:00",)

def test_export_viewer_header_contains_category_and_basis_and_is_manifest_hashed(tmp_path):
    src=tmp_path/'s.db'; c=db(src); a=tmp_path/'a'; a.mkdir(); add(c,a,'2026-12-12',1)
    c.executescript("CREATE TABLE news_category_criteria (category_code TEXT, criteria_text TEXT); CREATE TABLE news_item_category (news_item_id INTEGER, category_code TEXT, source_group TEXT, topic_category TEXT, criteria_type TEXT, matched_keyword TEXT, rule_version TEXT);")
    c.execute("INSERT INTO news_item_category VALUES (1,'source:rss/markets','rss','markets','keyword','rates','v1')"); c.commit()
    w=tmp_path/'w'; w.write_text(''); b=export_delta(src,tmp_path/'o',w,bundle_id='viewer')
    viewer=(b/'viewer.html').read_text()
    assert 'Category' in viewer and 'Basis' in viewer and 'source:rss/markets' in viewer and 'keyword: rates (v1)' in viewer
    assert json.loads((b/'manifest.json').read_text())['files']['viewer.html']

def test_export_completes_category_basis_for_every_item(tmp_path):
    src=tmp_path/'s.db'; c=db(src); a=tmp_path/'a'; a.mkdir(); add(c,a,'2026-12-12',1); add(c,a,'2026-12-12',2)
    c.executescript("CREATE TABLE news_category_criteria (category_code TEXT PRIMARY KEY, source_group TEXT, topic_category TEXT, criteria_text TEXT, criteria_type TEXT, rule_version TEXT); CREATE TABLE news_item_category (news_item_id INTEGER PRIMARY KEY, category_code TEXT, source_group TEXT, topic_category TEXT, criteria_type TEXT, matched_keyword TEXT, rule_version TEXT);")
    c.execute("UPDATE news_source SET include_keywords='[\"rates\"]'"); c.commit()
    w=tmp_path/'w'; w.write_text(''); b=export_delta(src,tmp_path/'o',w,bundle_id='complete')
    manifest=json.loads((b/'manifest.json').read_text())
    assert manifest['row_counts']['news_items.jsonl'] == manifest['row_counts']['news_item_category.jsonl'] == 2
    viewer=(b/'viewer.html').read_text()
    assert viewer.count('source:rss/general') == 2
    assert viewer.count('source:') >= 2

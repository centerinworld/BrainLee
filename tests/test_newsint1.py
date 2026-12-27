from pathlib import Path
from news.archive import archive_url, _safe_html
from news.api import build_router
from news import collectors

def test_archiver_rewrites_three_images_and_removes_scripts(tmp_path):
    fixture=Path(__file__).parent / "fixtures/news/article_3_images.html"
    pages={"https://site.test/a": fixture.read_text()}
    images={f"https://site.test/{name}.jpg": name.encode()*4 for name in ("one","two","three")}
    class R:
        def __init__(self, content, status=200, headers=None): self.content=content; self.text=content.decode() if isinstance(content,bytes) else content; self.status_code=status; self.headers=headers or {"content-type":"image/jpeg"}
        def raise_for_status(self): assert self.status_code < 400
    def fetch(url, **kw): return R(pages[url].encode() if url in pages else images[url])
    out=archive_url("https://site.test/a", tmp_path, fetch=fetch)
    assert out["status"] == "archived" and len(out["assets"]) == 3
    assert "script" not in out["body_html"] and "offline body text" in out["body_html"] and out["body_html"].count("/api/news/asset/") == 3
    assert "href=" not in out["body_html"] and "http://" not in out["body_html"]
    assert all(Path(a["local_path"]).is_file() for a in out["assets"])

def test_api_contracts():
    class Repo:
        def list_items(self, limit): return [{"id":1}]
        def get_item(self, item_id): return {"id":item_id}
        def list_sources(self): return []
    paths={r.path for r in build_router(Repo()).routes}
    assert {"/items", "/items/{item_id}", "/sources", "/coverage", "/asset/{sha256}"} <= paths

def test_archiver_handles_lazy_srcset_relative_and_blocked(tmp_path):
    page = '<article><p>본문</p><img data-src="/img/a.jpg" srcset="/img/a.jpg 1x, /img/b.jpg 2x"><a href="https://out.test">링크</a></article>'
    class R:
        status_code=200; headers={"content-type":"image/jpeg"}
        def __init__(self, content): self.content=content; self.text=content.decode()
        def raise_for_status(self): pass
    def fetch(url, **kwargs): return R(page.encode() if url.endswith("/p") else b"image")
    out=archive_url("https://site.test/p", tmp_path, fetch=fetch)
    assert out["body_html"].count("/api/news/asset/") == 1
    assert "링크" in out["body_html"] and "out.test" not in out["body_html"]
    blocked=type("B", (), {"status_code":403, "headers":{}, "raise_for_status":lambda self:None})()
    assert archive_url("https://site.test/pay", tmp_path, fetch=lambda *a, **k: blocked)["status"] == "body_unavailable"

def test_rss_collector_normalizes_and_hashes(monkeypatch):
    class R:
        content=b"<rss><channel><item><title>T</title><link>https://x/a</link><description>S</description></item></channel></rss>"
    monkeypatch.setattr(collectors.requests, "get", lambda *a, **k: R())
    row=collectors.collect_rss([{"name":"x", "url":"https://x/feed"}])[0]
    assert row["title"] == "T" and len(row["link_hash"]) == 64

def test_government_and_overseas_collectors_keep_source_type(monkeypatch):
    class R:
        content=b"<rss><channel><item><title>T</title><link>https://x/a</link></item></channel></rss>"
    monkeypatch.setattr(collectors.requests, "get", lambda *a, **k: R())
    assert collectors.collect_government([{"name":"g", "url":"https://g"}])[0]["source_type"] == "government"
    assert collectors.collect_overseas([{"name":"o", "feed_url":"https://o"}])[0]["source_type"] == "overseas"

def test_repository_upsert_sql_contract():
    from news.repository import NewsRepository
    class C:
        def cursor(self): return self
        def execute(self, *args): self.sql=args[0]
        def fetchone(self): return (7,)
        def fetchall(self): return []
    repo=NewsRepository(C())
    assert repo.upsert_item({"link":"u", "link_hash":"h", "title":"t"}, 1) == 7

def test_scheduler_news_loop_is_registered_and_start_tracks_threads():
    source = Path(__file__).parents[1] / "scheduler.py"
    text = source.read_text()
    start = text.index("    def start(")
    stop = text.index("    def stop(", start)
    start_body = text[start:stop]
    loop = text[text.index("    def _loop_news_offline_archive", start):stop]
    assert "(\"뉴스오프라인아카이브\", self._loop_news_offline_archive)" in start_body
    assert "self._threads.append(t)" in start_body
    assert "jobs" not in loop
    assert "while not self._stop_event.is_set()" in loop

def test_scheduler_news_loop_invokes_ingest(monkeypatch):
    import scheduler
    calls=[]
    class Stop:
        def __init__(self): self.n=0
        def is_set(self): self.n += 1; return self.n > 1
    class Conn:
        def close(self): calls.append("close")
    class S:
        _stop_event=Stop()
        def _wait_secs(self, seconds): calls.append(seconds)
    monkeypatch.setattr(scheduler, "connect_primary_db", lambda: Conn())
    monkeypatch.setattr(scheduler, "_run_job_safe", lambda name, fn: (calls.append(name), fn())[1])
    monkeypatch.setattr("news.ingest.ensure_schema", lambda conn: None)
    monkeypatch.setattr("news.backfill.run_batch", lambda conn, limit: None)
    monkeypatch.setattr("news.ingest.run_once", lambda conn: calls.append("run_once"))
    scheduler.CollectionScheduler._loop_news_offline_archive(S())
    assert calls[:2] == ["뉴스오프라인아카이브", "run_once"]

def test_ingest_run_once_isolates_source_failure_and_logs_assets(tmp_path):
    from news.ingest import run_once
    class Repo:
        def __init__(self): self.sources=[{"id":1,"name":"ok","url":"u","source_type":"rss"},{"id":2,"name":"bad","url":"b","source_type":"rss"}]; self.items=[]; self.assets=[]
        def list_sources(self): return self.sources
        def upsert_source(self, s): return s.get("id", 4)
        def upsert_item(self, i, sid): self.items.append((i,sid)); return 9
        def add_asset(self, i, a): self.assets.append(a)
    class Conn:
        def __init__(self): self.logs=[]
        def cursor(self): return self
        def execute(self, sql, args): self.logs.append((sql,args))
        def commit(self): pass
    repo=Repo(); conn=Conn()
    def collect(sources):
        if sources[0]["name"] == "bad": raise RuntimeError("feed down")
        return [{"link":"https://site.test/a","link_hash":"h","title":"T"}]
    def archive(url, **kw):
        return {"status":"archived","body_html":"<img src='/api/news/asset/x'>","assets":[{"sha256":"a"*64,"mime":"image/jpeg","bytes":3,"local_path":str(tmp_path/('a'*64))}]}
    out=run_once(conn, repository=repo, collectors={"rss":collect}, archive=archive, asset_dir=tmp_path)
    assert out["archived"] == 1 and out["error"] == 1 and len(repo.items) == 1 and len(repo.assets) == 1
    assert sum("news_ingest_log" in sql for sql,_ in conn.logs) == 2

def test_seed_loads_rows_before_apply_and_maps_legacy_columns(tmp_path, monkeypatch):
    import importlib.util, sqlite3
    db = tmp_path / "legacy.sqlite"
    with sqlite3.connect(db) as c:
        c.execute("create table rss_sources (id integer, name text, url text)")
        c.execute("create table feed_items (id integer, source_id integer, link text, title text, summary text)")
        c.execute("insert into rss_sources values (3, 'Feed', 'https://feed.test')")
        c.execute("insert into feed_items values (8, 3, 'https://site.test/a', 'Title', 'Summary')")
    class Cursor:
        def __init__(self): self.sql=[]; self.next_id=10
        def execute(self, sql, args=()):
            self.sql.append((sql,args))
        def fetchone(self): return (self.next_id,)
    class Conn:
        def __init__(self): self.cur=Cursor(); self.commits=0
        def cursor(self): return self.cur
        def commit(self): self.commits += 1
        def close(self): pass
    conn=Conn(); monkeypatch.setattr("db_compat.connect_primary_db", lambda: conn)
    path = Path(__file__).parents[1] / "scripts/migrate_news_sqlite.py"
    spec=importlib.util.spec_from_file_location("seed_news", path); mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    monkeypatch.setattr("sys.argv", [str(path), str(db), "--apply"])
    mod.main()
    assert any("news_source" in sql for sql,_ in conn.cur.sql)
    assert any("news_item" in sql and args[1] == "https://site.test/a" for sql,args in conn.cur.sql)


def test_ingest_skips_already_archived_items(tmp_path):
    from news import ingest
    class Repo:
        def __init__(self): self.fetched=[]; self.items=[]
        def list_sources(self): return [{"id":1,"name":"s","url":"u","source_type":"rss"}]
        def upsert_source(self, s): return 1
        def has_item(self, h): return h == "old"
        def upsert_item(self, i, sid): self.items.append(i); return 1
        def add_asset(self, i, a): pass
    class Conn:
        def cursor(self): return self
        def execute(self, *a): pass
        def commit(self): pass
    repo=Repo(); calls=[]
    rows=[{"link":"https://x/old","link_hash":"old"},{"link":"https://x/new","link_hash":"new"}]
    def arch(url, data_dir): calls.append(url); return {"status":"archived","assets":[]}
    ingest.run_once(Conn(), archive=arch, collectors={"rss": lambda s: rows}, repository=repo)
    assert calls == ["https://x/new"]


def test_scheduler_loop_ensures_schema_before_ingest(monkeypatch):
    import scheduler
    from news import ingest
    order=[]
    class C:
        def close(self): pass
    monkeypatch.setattr(scheduler, "connect_primary_db", lambda: C())
    monkeypatch.setattr(ingest, "ensure_schema", lambda c: order.append("schema"))
    monkeypatch.setattr(ingest, "run_once", lambda c: order.append("run"))
    monkeypatch.setattr("news.backfill.run_batch", lambda c, limit: None)
    monkeypatch.setattr(scheduler, "_run_job_safe", lambda name, fn: fn())
    s=scheduler.CollectionScheduler.__new__(scheduler.CollectionScheduler)
    class Ev:
        n=0
        def is_set(self): Ev.n+=1; return Ev.n>1
    s._stop_event=Ev(); s._wait_secs=lambda n: None
    s._loop_news_offline_archive()
    assert order == ["schema","run"]

def test_naver_blog_fixture_lists_and_archives_lazy_images(tmp_path, monkeypatch):
    monkeypatch.setattr("news.blog_naver._render_pdf", lambda body, title, output: (_ for _ in ()).throw(RuntimeError("no renderer in unit test")))
    from news.blog_naver import list_posts, archive_blog_url
    root = Path(__file__).parent / "fixtures/news"
    class R:
        def __init__(self, text, content=None): self.text=text; self.content=(content if content is not None else text.encode()); self.status_code=200; self.headers={"content-type":"image/jpeg"}
        def raise_for_status(self): pass
    images={f"https://img.test/{n}.jpg": n.encode()*3 for n in ("one","two","three")}
    def fetch(url, **kwargs):
        if url.endswith(".xml"): return R((root/"blog_list.xml").read_text())
        if url.startswith("https://m.blog"): return R((root/"blog_mobile.html").read_text())
        if url.endswith("/1"): return R((root/"blog_post.html").read_text())
        return R("", images[url])
    assert len(list_posts(fetch=fetch)) == 2
    out=archive_blog_url("https://blog.naver.com/orangeshirts/1", tmp_path, fetch=fetch)
    assert out["status"] == "archived" and len(out["assets"]) == 3
    assert out["body_html"].count("/api/news/asset/") == 3

def test_blog_source_is_seeded_and_selected_by_ingest():
    from news.blog_naver import seed_source
    class Repo:
        def upsert_source(self, source): self.source=source; return 4
    repo=Repo(); assert seed_source(repo) == 4
    assert repo.source["source_type"] == "blog"

def test_blog_archive_rate_limits_post_frame_and_images(monkeypatch, tmp_path):
    from news.blog_naver import archive_blog_url
    root = Path(__file__).parent / "fixtures/news"
    calls = []
    class R:
        def __init__(self, text, content=None): self.text=text; self.content=content if content is not None else text.encode(); self.status_code=200; self.headers={"content-type":"image/jpeg"}
        def raise_for_status(self): pass
    images={f"https://img.test/{n}.jpg": n.encode()*3 for n in ("one","two","three")}
    def fetch(url, **kwargs):
        calls.append(url)
        if url.startswith("https://m.blog"): return R((root/"blog_mobile.html").read_text())
        if url.endswith("/1"): return R((root/"blog_post.html").read_text())
        return R("", images[url])
    sleeps=[]
    monkeypatch.setattr("news.blog_naver.time.sleep", sleeps.append)
    archive_blog_url("https://blog.naver.com/orangeshirts/1", tmp_path, fetch=fetch)
    assert len(calls) == 5 and sleeps == [0.25, 0.25, 0.25, 0.25]

def test_naver_smarteditor_sources_are_original_and_pdf(monkeypatch, tmp_path):
    from news.blog_naver import archive_blog_url
    html = '<article><img data-lazy-src="https://postfiles.pstatic.net/x.jpg?type=w80_blur"><img data-linkdata=\'{"imageUrl":"https://img.test/meta.jpg?type=w80"}\'></article>'
    class R:
        status_code = 200; headers = {"content-type": "image/jpeg"}
        def __init__(self, text=b""): self.text = text.decode() if isinstance(text, bytes) else text; self.content = text or b"x" * 3
        def raise_for_status(self): pass
    def fetch(url, **kwargs):
        if url.endswith('/1'): return R(html.encode())
        assert 'type=' not in url
        return R(b'jpg')
    monkeypatch.setattr('news.blog_naver._render_pdf', lambda body, title, output: output.write_bytes(b'%PDF-1.4\n' + b'x' * 2100 + b'\n%%EOF'))
    out = archive_blog_url('https://blog.naver.com/orangeshirts/1', tmp_path, fetch=fetch)
    assert len(out['assets']) == 3
    assert out['body_html'].count('/api/news/asset/') == 2
    assert any(a['kind'] == 'pdf' and a['mime'] == 'application/pdf' for a in out['assets'])

def test_blog_pdf_failure_preserves_images_and_records_error(monkeypatch, tmp_path):
    from news.blog_naver import archive_blog_url
    root = Path(__file__).parent / 'fixtures/news'
    class R:
        status_code = 200; headers = {'content-type': 'image/jpeg'}
        def __init__(self, text, content=None): self.text=text; self.content=content if content is not None else text.encode()
        def raise_for_status(self): pass
    def fetch(url, **kwargs):
        if url.startswith('https://m.blog'): return R((root/'blog_mobile.html').read_text())
        if url.endswith('/1'): return R((root/'blog_post.html').read_text())
        return R('', b'image')
    monkeypatch.setattr('news.blog_naver._render_pdf', lambda *a, **k: (_ for _ in ()).throw(RuntimeError('renderer unavailable')))
    out = archive_blog_url('https://blog.naver.com/orangeshirts/1', tmp_path, fetch=fetch)
    assert out['status'] == 'archived' and out['pdf_error'] == 'renderer unavailable'
    assert len(out['assets']) == 3 and all(a['kind'] == 'image' for a in out['assets'])

def test_run_once_seeds_blog_before_listing():
    from news.ingest import run_once
    class Repo:
        def __init__(self): self.seeded=False
        def upsert_source(self, source): self.seeded=True; return 4
        def list_sources(self): assert self.seeded; return []
    class Conn:
        def commit(self): pass
    run_once(Conn(), repository=Repo(), collectors={"blog": lambda s: []})


def test_migration_preserves_published_body_and_marks_missing_body_pending(tmp_path, monkeypatch):
    import importlib.util, sqlite3
    db = tmp_path / "legacy.sqlite"
    with sqlite3.connect(db) as c:
        c.execute("create table rss_sources (id integer, name text, url text, category text)")
        c.execute("create table feed_items (id integer, source_id integer, link text, title text, summary text, content text, published_at text)")
        c.execute("insert into rss_sources values (3, 'Gov', 'https://gov.test', 'government')")
        c.executemany("insert into feed_items values (?, ?, ?, ?, ?, ?, ?)", [(8,3,'https://site.test/a','A','S','<p>B</p>','2026-01-02T03:04:05Z'), (9,3,'https://site.test/b','B','S',None,'2026-01-03T03:04:05Z')])
    class Cur:
        def __init__(self): self.sql=[]
        def execute(self, sql, args=()): self.sql.append((sql,args))
        def fetchone(self): return (10,)
    class Conn:
        def __init__(self): self.cur=Cur()
        def cursor(self): return self.cur
        def commit(self): pass
        def close(self): pass
    conn=Conn(); monkeypatch.setattr("db_compat.connect_primary_db", lambda: conn)
    path = Path(__file__).parents[1] / "scripts/migrate_news_sqlite.py"
    spec=importlib.util.spec_from_file_location("seed_news2", path); mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    monkeypatch.setattr("sys.argv", [str(path), str(db), "--apply"]); mod.main()
    inserts=[args for sql,args in conn.cur.sql if "INSERT INTO news_item" in sql]
    assert inserts[0][5:] == ("<p>B</p>", "archived", "2026-01-02T03:04:05Z", "https://site.test/a")
    assert inserts[1][5:] == (None, "pending", "2026-01-03T03:04:05Z", "https://site.test/b")
    assert any(args[-1] == "government" for sql,args in conn.cur.sql if "INSERT INTO news_source" in sql)


def test_backfill_archives_pending_batch():
    from news.backfill import run_batch
    class C:
        def __init__(self): self.calls=[]
        def execute(self, sql, args=()): self.calls.append((sql,args)); return self
        def fetchall(self): return [(7, "https://site.test/a", "rss")]
    class Conn:
        def __init__(self): self.c=C()
        def cursor(self): return self.c
        def commit(self): pass
    def fetch(url, **kwargs):
        class R:
            status_code=200; text="<article>body</article>"; content=b"body"; headers={}
            def raise_for_status(self): pass
        return R()
    out=run_batch(Conn(), fetch=fetch, sleep_seconds=0)
    assert out == {"selected":1,"archived":1,"skipped":0,"errors":0}


def test_backfill_selects_archived_blog_rows_without_assets(monkeypatch):
    from news.backfill import run_batch
    class C:
        def __init__(self): self.calls=[]
        def execute(self, sql, args=()): self.calls.append((sql,args)); return self
        def fetchall(self): return [(51, "https://blog.naver.com/legacy/51", "blog")]
    class Conn:
        def __init__(self): self.c=C()
        def cursor(self): return self.c
        def commit(self): pass
    def fetch(url, **kwargs):
        class R:
            status_code=200; text="<article>legacy</article>"; content=b"legacy"; headers={}
            def raise_for_status(self): pass
        return R()
    conn = Conn()
    calls = []
    monkeypatch.setattr("news.backfill.archive_blog_url", lambda url, **kwargs: calls.append(url) or {"status": "archived", "body_html": "<article>legacy</article>", "assets": []})
    out = run_batch(conn, limit=51, fetch=fetch, sleep_seconds=0)
    assert out == {"selected": 1, "archived": 1, "skipped": 0, "errors": 0}
    assert "source_type='blog'" in conn.c.calls[0][0]
    assert "news_item_asset" in conn.c.calls[0][0]
    assert calls == ["https://blog.naver.com/legacy/51"]


def test_backfill_escapes_percent_literal_for_psycopg():
    from news.backfill import run_batch

    class Cursor:
        def __init__(self): self.sql = ""
        def execute(self, sql, args=()): self.sql = sql; return self
        def fetchall(self): return []

    class Conn:
        def __init__(self): self.cursor_obj = Cursor()
        def cursor(self): return self.cursor_obj
        def commit(self): pass

    conn = Conn()
    run_batch(conn, limit=1, sleep_seconds=0)
    assert "LIKE 'pdf:%%'" in conn.cursor_obj.sql


def test_inspect_reports_legacy_schema_counts_and_optional_tables(tmp_path):
    import sqlite3
    from scripts.migrate_news_sqlite import inspect
    db = tmp_path / "legacy.sqlite"
    with sqlite3.connect(db) as conn:
        conn.executescript("""
            CREATE TABLE rss_sources (id INTEGER, name TEXT, url TEXT, type TEXT);
            CREATE TABLE feed_items (link TEXT, title TEXT, body TEXT, image_urls TEXT);
            CREATE TABLE calendar (id INTEGER);
            CREATE TABLE telegram_posts (id INTEGER);
            INSERT INTO rss_sources VALUES (1, 'RSS', 'https://rss.test', 'rss');
            INSERT INTO rss_sources VALUES (2, 'Mystery', 'https://x.test', 'mystery');
            INSERT INTO feed_items VALUES ('https://x/1', 'A', '<p>body</p>', 'a.jpg,b.jpg');
            INSERT INTO feed_items VALUES ('https://x/2', 'B', NULL, NULL);
        """)
        result = inspect(conn)
    assert result["feed_items"] == 2
    assert result["rss_sources"] == 2
    assert result["feed_items_with_images"] == 1
    assert result["feed_items_with_body"] == 1
    assert result["unmapped_source_count"] == 1
    assert {"calendar", "telegram_posts"} <= set(result["tables"])


def test_scheduler_news_loop_runs_bounded_backfill_after_ingest(monkeypatch):
    import scheduler
    order = []
    class C:
        def close(self): pass
    monkeypatch.setattr(scheduler, "connect_primary_db", lambda: C())
    monkeypatch.setattr("news.ingest.ensure_schema", lambda c: order.append("schema"))
    monkeypatch.setattr("news.ingest.run_once", lambda c: order.append("run") or {})
    monkeypatch.setattr("news.backfill.run_batch", lambda c, limit: order.append(("backfill", limit)))
    monkeypatch.setattr(scheduler, "_run_job_safe", lambda name, fn: fn())
    s = scheduler.CollectionScheduler.__new__(scheduler.CollectionScheduler)
    class Ev:
        n = 0
        def is_set(self): Ev.n += 1; return Ev.n > 1
    s._stop_event = Ev(); s._wait_secs = lambda n: None
    s._loop_news_offline_archive()
    assert order == ["schema", "run", ("backfill", 150)]


def test_migration_accepts_explicit_legacy_option(tmp_path, monkeypatch, capsys):
    import sqlite3
    from scripts import migrate_news_sqlite
    db = tmp_path / "legacy.sqlite"
    with sqlite3.connect(db) as conn:
        conn.execute("create table feed_items (id integer)")
        conn.execute("create table rss_sources (id integer)")
    monkeypatch.setattr("sys.argv", ["migrate_news_sqlite.py", "--legacy", str(db)])
    migrate_news_sqlite.main()
    assert '"feed_items": 0' in capsys.readouterr().out


def test_backfill_stores_pdf_asset_with_pdf_kind(monkeypatch):
    from news.backfill import run_batch
    class C:
        def __init__(self): self.calls=[]
        def execute(self, sql, args=()): self.calls.append((sql,args)); return self
        def fetchall(self): return [(7, "https://blog.naver.com/x/7", "blog")]
    class Conn:
        def __init__(self): self.c=C()
        def cursor(self): return self.c
        def commit(self): pass
    conn = Conn()
    assets = [{"sha256": "a"*64, "mime": "image/png", "bytes": 1, "local_path": "p/a", "kind": "image"},
              {"sha256": "b"*64, "mime": "application/pdf", "bytes": 3000, "local_path": "p/b", "kind": "pdf"}]
    monkeypatch.setattr("news.backfill.archive_blog_url", lambda url, **kw: {"status": "archived", "body_html": "<p>x</p>", "assets": assets})
    run_batch(conn, limit=1, sleep_seconds=0)
    ins = [a for s, a in conn.c.calls if "INSERT INTO news_asset" in s]
    assert [x[4] for x in ins] == ["image", "pdf"]
    assert all("kind" in s and "DO UPDATE SET kind" in s for s, a in conn.c.calls if "INSERT INTO news_asset" in s)


def test_backfill_orders_blog_rows_before_pending_rss(monkeypatch):
    from news.backfill import run_batch
    seen = []
    class C:
        def execute(self, sql, args=()): seen.append(sql); return self
        def fetchall(self): return []
    class Conn:
        def cursor(self): return C()
        def commit(self): pass
    run_batch(Conn(), limit=5, sleep_seconds=0)
    assert "ORDER BY (s.source_type='blog') DESC, i.id" in seen[0]


def test_news_mail_loop_runs_without_name_errors(monkeypatch):
    import scheduler
    waits=[]
    monkeypatch.setattr(scheduler, "_run_job_safe", lambda name, fn: fn())
    monkeypatch.setattr("scripts.closed_net.send_daily_bundle.send_daily", lambda *a, **k: waits.append("sent"))
    s=scheduler.CollectionScheduler.__new__(scheduler.CollectionScheduler)
    class Ev:
        n=0
        def is_set(self): Ev.n+=1; return Ev.n>1
    s._stop_event=Ev(); s._wait_secs=lambda n: waits.append(n)
    s._loop_news_mail_delta()
    assert waits and waits[-1] in (30, 3600)

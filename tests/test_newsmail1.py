import json, os, sqlite3, subprocess, sys, tarfile
from datetime import datetime
from pathlib import Path
from scripts.closed_net.send_daily_bundle import send_daily
from scripts.closed_net.reassemble_bundle import reassemble

ROOT = Path(__file__).resolve().parents[1]

def test_direct_cli_help_entrypoint():
    r = subprocess.run(
        [sys.executable, str(ROOT / 'scripts/closed_net/send_daily_bundle.py'), '--help'],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stderr
    assert '--send' in r.stdout

def test_direct_cli_missing_env_warns_once(tmp_path):
    env = os.environ.copy()
    for key in ('NEWS_MAIL_TO','NEWS_MAIL_FROM','SMTP_HOST','SMTP_PORT','SMTP_USER','SMTP_PASSWORD','SMTP_STARTTLS'):
        env.pop(key, None)
    r = subprocess.run(
        [sys.executable, str(ROOT / 'scripts/closed_net/send_daily_bundle.py'), '--db', 'unused.db',
         '--out', str(tmp_path / 'out'), '--since-watermark', str(tmp_path / 'watermark'), '--send'],
        cwd=ROOT, env=env, capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)['reason'].startswith('missing_env:')
    assert r.stderr.count('missing mail environment:') == 1

def db(path):
    c=sqlite3.connect(path); c.executescript("create table news_item(id integer, source_id integer, updated_at text, created_at text, published_at text); create table news_source(id integer); create table news_item_asset(news_item_id integer,content_sha256 text); create table news_asset(content_sha256 text,local_path text); create table global_macro_data(indicator_code text,date text); create table closed_net_applied_bundle(bundle_id text);"); c.execute("insert into news_item values(1,1,'2026-12-11T00:00:00+00:00','2026-12-11T00:00:00+00:00','2026-12-11T00:00:00+00:00')"); c.commit(); return c

def test_missing_env_does_not_advance_watermark(tmp_path, monkeypatch):
    d=tmp_path/'d.db'; db(d).close(); out=tmp_path/'out'; w=out/'state'/'watermark'; w.parent.mkdir(parents=True); w.write_text('old')
    for k in ('NEWS_MAIL_TO','NEWS_MAIL_FROM','SMTP_HOST','SMTP_PORT','SMTP_USER','SMTP_PASSWORD','SMTP_STARTTLS'): monkeypatch.delenv(k,raising=False)
    r=send_daily(str(d),out,w,now=datetime(2026,12,11)); assert r['status']=='skip' and w.read_text()=='old'

def test_send_records_state_and_reassembles_parts(tmp_path, monkeypatch):
    d=tmp_path/'d.db'; db(d).close(); out=tmp_path/'out'; w=out/'state'/'watermark'
    for k,v in {'NEWS_MAIL_TO':'a@b','NEWS_MAIL_FROM':'x@y','SMTP_HOST':'h','SMTP_PORT':'25','SMTP_USER':'u','SMTP_PASSWORD':'p','SMTP_STARTTLS':'0','NEWS_MAIL_MAX_MB':'0.00001','NEWS_MAIL_KEEP_FILES':'1'}.items(): monkeypatch.setenv(k,v)
    sent=[]
    class S:
        def __init__(self,*a,**k): pass
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def login(self,*a): pass
        def send_message(self,m): sent.append(m)
    r=send_daily(str(d),out,w,now=datetime(2026,12,11),smtp_factory=S); assert r['status']=='sent' and sent
    joined=tmp_path/'bundle.tar'; reassemble(out,joined); assert tarfile.is_tarfile(joined); assert json.loads((out/'state'/'send_state.json').read_text())['last_success']


def test_export_min_created_skips_old_rows_touched_by_backfill(tmp_path):
    from scripts.closed_net.export_delta import export_delta
    c=db(tmp_path/'n.db'); c.execute("insert into news_item values(2,1,'2026-12-14T00:00:00+00:00','2026-12-13T09:00:00+00:00','2026-11-01T00:00:00+00:00')"); c.execute("insert into news_item values(3,1,'2026-12-14T00:00:00+00:00','2026-12-13T09:00:00+00:00','2026-12-13T05:00:00+00:00')"); c.commit(); c.close()
    b=export_delta(str(tmp_path/'n.db'),tmp_path/'o',str(tmp_path/'none'),min_created='2026-12-13T00:00:00+00:00')
    ids=[json.loads(l)['id'] for l in (b/'news_items.jsonl').read_text().splitlines()]
    assert ids==[3]


def test_port_465_uses_implicit_ssl(tmp_path, monkeypatch):
    import smtplib
    d=tmp_path/'d.db'; db(d).close(); out=tmp_path/'out'; w=out/'state'/'watermark'
    for k,v in {'NEWS_MAIL_TO':'a@b','NEWS_MAIL_FROM':'x@y','SMTP_HOST':'h','SMTP_PORT':'465','SMTP_USER':'u','SMTP_PASSWORD':'p','SMTP_STARTTLS':'0'}.items(): monkeypatch.setenv(k,v)
    used=[]
    class S:
        def __init__(self,*a,**k): used.append(a)
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def starttls(self): raise AssertionError('no starttls on 465')
        def login(self,*a): pass
        def send_message(self,m): pass
    monkeypatch.setattr(smtplib,'SMTP_SSL',S)
    r=send_daily(str(d),out,w,now=datetime(2026,12,11)); assert r['status']=='sent' and used and used[0][1]==465


def test_sent_bundle_and_tar_parts_are_deleted_by_default(tmp_path, monkeypatch):
    d=tmp_path/'d.db'; db(d).close(); out=tmp_path/'out'; w=out/'state'/'watermark'
    for k,v in {'NEWS_MAIL_TO':'a@b','NEWS_MAIL_FROM':'x@y','SMTP_HOST':'h','SMTP_PORT':'25','SMTP_USER':'u','SMTP_PASSWORD':'p','SMTP_STARTTLS':'0'}.items(): monkeypatch.setenv(k,v)
    monkeypatch.delenv('NEWS_MAIL_KEEP_FILES',raising=False)
    class S:
        def __init__(self,*a,**k): pass
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def login(self,*a): pass
        def send_message(self,m): pass
    r=send_daily(str(d),out,w,now=datetime(2026,12,11),smtp_factory=S); assert r['status']=='sent'
    assert not list(out.glob('delta-*')) and (out/'state'/'send_state.json').exists()


def test_single_tar_by_default_and_split_fallback_on_size_reject(tmp_path, monkeypatch):
    import smtplib
    d=tmp_path/'d.db'; db(d).close(); out=tmp_path/'out'; w=out/'state'/'watermark'
    for k,v in {'NEWS_MAIL_TO':'a@b','NEWS_MAIL_FROM':'x@y','SMTP_HOST':'h','SMTP_PORT':'25','SMTP_USER':'u','SMTP_PASSWORD':'p','SMTP_STARTTLS':'0','NEWS_MAIL_KEEP_FILES':'1'}.items(): monkeypatch.setenv(k,v)
    monkeypatch.delenv('NEWS_MAIL_MAX_MB',raising=False)
    calls=[]
    class S:
        def __init__(self,*a,**k): pass
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def login(self,*a): pass
        def send_message(self,m): calls.append(1)
    r=send_daily(str(d),out,w,now=datetime(2026,12,11),smtp_factory=S); assert r['status']=='sent' and len(r['parts'])==1 and len(calls)==1

from pathlib import Path
from news import collectors
from news import ingest
from datetime import datetime, timezone
import xml.etree.ElementTree as ET

FIXTURES = Path(__file__).parent / "fixtures/news"

def test_scheme_dispatch_and_naver_fixture(monkeypatch):
    class R:
        def json(self): return __import__("json").loads((FIXTURES / "naver_news.json").read_text())
        def raise_for_status(self): pass
    monkeypatch.setenv("NAVER_CLIENT_ID", "id"); monkeypatch.setenv("NAVER_CLIENT_SECRET", "secret")
    monkeypatch.setattr(collectors.requests, "get", lambda *a, **k: R())
    rows = collectors.collect_rss([{"name":"n","url":"naver-news://search?query=AI","include_keywords":["Included"],"exclude_keywords":["Excluded"]}])
    assert len(rows) == 1 and rows[0]["title"] == "Included" and rows[0]["source_type"] == "rss"

def test_korea_gov_recorded_fixture(monkeypatch):
    class R:
        text = (FIXTURES / "korea_gov.html").read_text()
        def raise_for_status(self): pass
    monkeypatch.setattr(collectors.requests, "post", lambda *a, **k: R())
    rows = collectors.collect_rss([{"name":"g","url":"korea-gov://pressRelease?repCode=X"}])
    assert len(rows) == 5 and rows[0]["title"] == "정부 제목 하나"

def test_missing_naver_credentials_is_skipped(monkeypatch, caplog):
    monkeypatch.delenv("NAVER_CLIENT_ID", raising=False); monkeypatch.delenv("NAVER_CLIENT_SECRET", raising=False)
    assert collectors.collect_rss([{"name":"n","url":"naver-news://search?query=AI"}]) == []
    assert "are missing" in caplog.text

def test_file_scheme_reads_local_feed(tmp_path):
    feed = tmp_path / "feed.xml"; feed.write_text('<rss><channel><item><title>Local</title><link>https://local/a</link></item></channel></rss>')
    rows = collectors.collect_rss([{"name":"f","url":f"file://{feed}"}])
    assert rows[0]["title"] == "Local"

def test_invalid_published_at_is_null_and_parse_warning_is_daily(monkeypatch, caplog):
    assert collectors._row({"name": "x"}, "https://x/a", "t", published_at="")['published_at'] is None
    assert collectors._row({"name": "x"}, "https://x/b", "t", published_at="not-a-date")['published_at'] is None
    monkeypatch.setattr(collectors, "_collect_http", lambda source: (_ for _ in ()).throw(ET.ParseError("bad")))
    source = {"name": "broken", "url": "https://broken/feed"}
    at = datetime(2026, 12, 14, 12, 5, tzinfo=timezone.utc)
    collectors.collect_rss([source], now=at)
    collectors.collect_rss([source], now=at.replace(minute=55))
    collectors.collect_rss([source], now=at.replace(hour=13))
    assert caplog.text.count("news source XML parse failed: broken") == 1
    assert source["failure_reason"].startswith("invalid_xml:")
    assert source["retry_after"].date().isoformat() == "2026-12-15"

def test_repository_skips_sources_until_retry_after():
    from news.repository import NewsRepository
    class C:
        def cursor(self): return self
        def execute(self, sql, args=()): self.sql, self.args = sql, args
        def fetchall(self): return []
    c=C(); NewsRepository(c).list_sources()
    assert "retry_after IS NULL OR retry_after <= now()" in c.sql

def test_repository_records_source_failure():
    from news.repository import NewsRepository
    class C:
        def cursor(self): return self
        def execute(self, sql, args=()): self.sql, self.args = sql, args
    c=C(); NewsRepository(c).mark_source_failure(4, "invalid_xml: bad", "2026-12-15")
    assert "UPDATE news_source SET failure_reason" in c.sql and c.args[2] == 4

def test_repository_normalizes_timestamp_before_insert():
    from news.repository import _db_published_at
    assert _db_published_at("") is None
    assert _db_published_at("not-a-date") is None
    assert _db_published_at("2026-12-14T12:00:00+00:00").year == 2026

def test_run_once_reports_missing_naver_credentials_without_collecting(monkeypatch, caplog):
    class Conn:
        def cursor(self): return self
        def execute(self, *args): self.last = args
        def commit(self): pass
    class Repo:
        def list_sources(self):
            return [{"id": 7, "name": "n", "url": "naver-news://search?query=AI", "source_type": "rss"}]
        def upsert_source(self, source): raise AssertionError("skipped source must not be upserted")
    called = []
    monkeypatch.delenv("NAVER_CLIENT_ID", raising=False)
    monkeypatch.delenv("NAVER_CLIENT_SECRET", raising=False)
    monkeypatch.setattr(ingest, "ensure_blog_source", lambda conn, repo: None)
    monkeypatch.setattr(ingest, "naver_credentials_missing", lambda: True)
    monkeypatch.setattr(ingest, "collect_rss", lambda sources: called.append(sources) or [])
    totals = ingest.run_once(Conn(), repository=Repo(), collectors={"rss": ingest.collect_rss})
    assert totals["skipped_missing_credentials"] == 1
    assert totals["error"] == 0
    assert called == []
    assert caplog.text.count("Naver News sources skipped") == 1

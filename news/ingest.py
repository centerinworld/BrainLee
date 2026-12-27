"""One complete, resilient news ingest pass."""
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
from .archive import archive_url
from .collectors import collect_rss, collect_government, collect_overseas, naver_credentials_missing
from .blog_naver import collect_blog, archive_blog_url, seed_source
from .repository import NewsRepository
from .classification import ensure_category_schema, classify_item
import logging

log = logging.getLogger(__name__)

SCHEMA_PATH = Path(__file__).parents[1] / "scripts/migrations/20261212_news.sql"

def ensure_schema(conn):
    cur = conn.cursor()
    for statement in SCHEMA_PATH.read_text().split(";"):
        if statement.strip(): cur.execute(statement)
    conn.commit()
    ensure_category_schema(conn)

def ensure_blog_source(conn, repository=None):
    """Idempotently register the configured Naver blog and commit the seed."""
    repo = repository or NewsRepository(conn)
    source_id = seed_source(repo)
    conn.commit()
    return source_id

def run_once(conn, *, archive=archive_url, collectors=None, asset_dir="data/news_assets", repository=None, archivers=None):
    repo = repository or NewsRepository(conn)
    ensure_blog_source(conn, repo)
    collectors = collectors or {"rss": collect_rss, "government": collect_government, "overseas": collect_overseas, "blog": collect_blog}
    archivers = archivers or {"blog": archive_blog_url}
    totals = {"fetched": 0, "archived": 0, "skipped": 0, "error": 0, "skipped_missing_credentials": 0}
    missing_credentials_warning_emitted = False
    for source in repo.list_sources():
        started = datetime.now(timezone.utc); counts = {"fetched": 0, "archived": 0, "skipped": 0}; error = None
        pdf_errors = []
        try:
            if source["url"].startswith("naver-news:") and naver_credentials_missing():
                if not missing_credentials_warning_emitted:
                    log.warning("Naver News sources skipped: NAVER_CLIENT_ID/NAVER_CLIENT_SECRET are missing")
                    missing_credentials_warning_emitted = True
                totals["skipped_missing_credentials"] += 1
                continue
            rows = collectors.get(source.get("source_type", "rss"), collectors["rss"])([source]); counts["fetched"] = len(rows)
            if source.get("failure_reason") and hasattr(repo, "mark_source_failure"):
                repo.mark_source_failure(source["id"], source["failure_reason"], source["retry_after"])
            source_id = repo.upsert_source(source)
            for row in rows:
                if hasattr(repo, "has_item") and repo.has_item(row["link_hash"]): continue
                archiver = archivers.get(source.get("source_type"), archive)
                result = archiver(row["link"], data_dir=asset_dir); item = dict(row, original_url=row["link"]); item.update(result)
                if result.get("pdf_error"):
                    item["failure_reason"] = f"pdf: {result['pdf_error']}"
                    pdf_errors.append(item["failure_reason"])
                if result.get("status") != "archived":
                    counts["skipped"] += 1; item_id = repo.upsert_item(item, source_id)
                else:
                    counts["archived"] += 1; item_id = repo.upsert_item(item, source_id)
                    try:
                        classify_item(conn, item_id, source, item.get("title"), item.get("summary"))
                    except Exception as exc:
                        # Test doubles and rolling deployments may not have the additive tables yet.
                        log.warning("news classification unavailable for item %s: %s", item_id, exc)
                    for asset in result.get("assets", []): repo.add_asset(item_id, asset)
        except Exception as exc: error = str(exc); totals["error"] += 1
        for key in counts: totals[key] += counts[key]
        log_error = error or ("; ".join(sorted(set(pdf_errors))) or None)
        conn.cursor().execute("INSERT INTO news_ingest_log(source_id,started_at,finished_at,status,fetched,archived,skipped,error) VALUES (%s,%s,now(),%s,%s,%s,%s,%s)", (source.get("id"), started, "error" if error else "success", counts["fetched"], counts["archived"], counts["skipped"], log_error))
        conn.commit()  # per-source commit: bounded transaction, progress survives restarts
    conn.commit(); return totals

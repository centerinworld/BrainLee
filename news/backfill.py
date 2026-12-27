"""Bounded archive backfill for legacy news items without stored bodies."""
from __future__ import annotations
import time
from .archive import archive_url
from .blog_naver import archive_blog_url


def run_batch(conn, limit=200, *, data_dir="data/news_assets", fetch=None, sleep_seconds=0.25):
    cur = conn.cursor()
    # Legacy Naver blog rows were archived before assets were persisted.  Put
    # them back through the normal bounded archive path once; the asset link
    # makes this selection idempotent on subsequent scheduler runs.
    cur.execute("""SELECT i.id, i.original_url, s.source_type
                    FROM news_item i
                    JOIN news_source s ON s.id=i.source_id
                   WHERE i.status='pending'
                      OR (i.status='archived' AND s.source_type='blog'
                          AND NOT EXISTS (
                              SELECT 1 FROM news_item_asset a
                               JOIN news_asset na ON na.content_sha256=a.content_sha256
                               WHERE a.news_item_id=i.id AND na.kind='pdf')
                          AND NOT (COALESCE(i.failure_reason, '') LIKE 'pdf:%%'
                                   AND i.updated_at > now() - interval '6 hours'))
                   ORDER BY (s.source_type='blog') DESC, i.id LIMIT %s""", (min(int(limit), 200),))
    rows = cur.fetchall()
    done = skipped = errors = 0
    for item_id, url, source_type in rows:
        try:
            kwargs = {"data_dir": data_dir}
            if fetch is not None: kwargs["fetch"] = fetch
            archiver = archive_blog_url if source_type == "blog" else archive_url
            result = archiver(url, **kwargs)
            if result.get("status") != "archived":
                cur.execute("UPDATE news_item SET status=%s, failure_reason=%s, updated_at=now() WHERE id=%s", (result.get("status", "body_unavailable"), result.get("reason", "unknown"), item_id))
                skipped += 1
            else:
                if result.get("pdf_error"):
                    cur.execute("UPDATE news_item SET failure_reason=%s, updated_at=now() WHERE id=%s", (f"pdf: {result['pdf_error']}", item_id))
                cur.execute("UPDATE news_item SET body_html=%s,status='archived',updated_at=now() WHERE id=%s", (result.get("body_html"), item_id))
                for asset in result.get("assets", []):
                    cur.execute("INSERT INTO news_asset(content_sha256,mime,bytes,local_path,kind) VALUES (%s,%s,%s,%s,%s) ON CONFLICT(content_sha256) DO UPDATE SET kind=EXCLUDED.kind", (asset["sha256"], asset["mime"], asset["bytes"], asset["local_path"], asset.get("kind", "image")))
                    cur.execute("INSERT INTO news_item_asset(news_item_id,content_sha256) VALUES (%s,%s) ON CONFLICT DO NOTHING", (item_id, asset["sha256"]))
                done += 1
            if sleep_seconds: time.sleep(sleep_seconds)
        except Exception:
            errors += 1
    conn.commit()
    return {"selected": len(rows), "archived": done, "skipped": skipped, "errors": errors}

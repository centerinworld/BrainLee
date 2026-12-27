"""SQLite source reader. Dry-run is default; --apply is an explicit owner action."""
import argparse, json, sqlite3
from db_compat import connect_primary_db


def _rows(conn, table):
    cur = conn.execute(f"select * from {table}")
    columns = [d[0] for d in cur.description]
    return [dict(zip(columns, row)) for row in cur.fetchall()]


def _pick(row, *names, default=None):
    for name in names:
        if row.get(name) is not None:
            return row[name]
    return default


def _source_type(row):
    value = str(_pick(row, "source_type", "type", "category", "kind", default="rss") or "rss").lower()
    if any(token in value for token in ("gov", "government", "공공", "정부")):
        return "government"
    if any(token in value for token in ("overseas", "foreign", "global", "해외", "미국")):
        return "overseas"
    return "rss" if value in {"", "rss", "feed", "news", "언론"} else "unmapped"


def inspect(conn):
    tables = {r[0] for r in conn.execute("select name from sqlite_master where type='table'")}
    result = {"tables": sorted(tables)}
    for table in ("feed_items", "rss_sources", "calendar", "telegram", "telegram_messages", "telegram_posts"):
        if table in tables:
            result[table] = conn.execute(f"select count(*) from {table}").fetchone()[0]
    if "feed_items" in tables:
        columns = [d[1] for d in conn.execute("pragma table_info(feed_items)")]
        result["feed_items_columns"] = columns
        def present(*names):
            return next((n for n in names if n in columns), None)
        image = present("image_url", "image", "image_urls", "thumbnail_url")
        body = present("body", "content", "article_body", "full_body")
        result["feed_items_with_images"] = (conn.execute(f"select count(*) from feed_items where {image} is not null and trim({image}) <> ''").fetchone()[0] if image else 0)
        result["feed_items_with_body"] = (conn.execute(f"select count(*) from feed_items where {body} is not null and trim({body}) <> ''").fetchone()[0] if body else 0)
    if "rss_sources" in tables:
        source_columns = [d[1] for d in conn.execute("pragma table_info(rss_sources)")]
        type_column = next((n for n in ("source_type", "type", "category", "kind") if n in source_columns), None)
        result["unmapped_source_count"] = 0
        if type_column:
            result["unmapped_source_count"] = sum(_source_type({type_column: value}) == "unmapped" for (value,) in conn.execute(f"select distinct {type_column} from rss_sources"))
    return result


def main():
    p=argparse.ArgumentParser(); p.add_argument("db", nargs="?"); p.add_argument("--legacy"); p.add_argument("--apply", action="store_true"); a=p.parse_args()
    db_path = a.legacy or a.db
    if not db_path:
        p.error("a legacy SQLite path is required")
    with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as c:
        report = inspect(c)
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
        if not a.apply: return
        sources = _rows(c, "rss_sources")
        items = _rows(c, "feed_items")
    conn=connect_primary_db()
    try:
        cur=conn.cursor()
        source_ids = {}
        for row in sources:
            name = _pick(row, "name", "source_name", "title", default="legacy-rss")
            url = _pick(row, "url", "feed_url", "rss_url", default="")
            source_type = _source_type(row)
            if source_type == "unmapped":
                print(json.dumps({"unmapped_source": row}, ensure_ascii=False, default=str))
                source_type = "rss"
            cur.execute("INSERT INTO news_source(name,url,source_type) VALUES (%s,%s,%s) ON CONFLICT(name) DO UPDATE SET url=EXCLUDED.url, source_type=EXCLUDED.source_type RETURNING id", (name, url, source_type))
            source_ids[_pick(row, "id", "source_id", "name", "source_name", "title")] = cur.fetchone()[0]
        default_source_id = next(iter(source_ids.values()), None)
        for row in items:
            link = _pick(row, "link", "url", "original_url")
            if not link:
                continue
            source_key = _pick(row, "source_id", "rss_source_id", "source", "source_name")
            source_id = source_ids.get(source_key, default_source_id)
            if source_id is None:
                continue
            title = _pick(row, "title", "headline", default="")
            summary = _pick(row, "summary", "summary_3line", "description")
            body = _pick(row, "body", "content", "article_body", "full_body")
            published_at = _pick(row, "article_published_at", "published_at", "published", "pub_date", "publishedAt")
            if isinstance(published_at, (int, float)):
                published_at = None
            link_hash = __import__("hashlib").sha256(link.encode()).hexdigest()
            status = "archived" if body else "pending"
            cur.execute("INSERT INTO news_item(source_id,link,link_hash,title,summary,body_html,status,published_at,original_url) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(link_hash) DO NOTHING", (source_id,link,link_hash,title or '',summary,body,status,published_at,link))
        conn.commit()
    finally: conn.close()
if __name__ == "__main__": main()

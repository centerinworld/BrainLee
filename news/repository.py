from __future__ import annotations
from datetime import datetime

def _db_published_at(value):
    if value in (None, ""): return None
    if isinstance(value, datetime): return value
    try: return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError): return None

class NewsRepository:
    """Small DB-API repository; callers own the transaction and connection lifecycle."""
    def __init__(self, connection):
        self.connection = connection

    def list_items(self, limit=50, source_type=None, search=None, offset=0, category=None):
        limit = max(1, min(int(limit), 200))
        offset = max(0, int(offset))
        cur = self.connection.cursor()
        clauses, params = [], []
        if source_type: clauses.append("s.source_type=%s"); params.append(source_type)
        if search: clauses.append("(i.title ILIKE %s OR i.summary ILIKE %s)"); params.extend([f"%{search}%", f"%{search}%"])
        if category: clauses.append("c.category_code=%s"); params.append(category)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        cur.execute("SELECT i.id, i.title, i.summary, i.original_url, i.status, i.published_at, s.name AS source, s.source_type, c.category_code, c.source_group, c.topic_category, c.criteria_type, c.matched_keyword, c.rule_version FROM news_item i JOIN news_source s ON s.id=i.source_id LEFT JOIN news_item_category c ON c.news_item_id=i.id" + where + " ORDER BY i.published_at DESC NULLS LAST, i.id DESC LIMIT %s OFFSET %s", params + [limit, offset])
        return [dict(row) if hasattr(row, "keys") else row for row in cur.fetchall()]

    def get_item(self, item_id):
        cur = self.connection.cursor()
        cur.execute("SELECT i.id, i.title, i.summary, CASE WHEN p.url IS NULL THEN i.body_html ELSE COALESCE(i.body_html,'') || '<p><a href=\"' || p.url || '\">PDF 열기</a></p>' END AS body_html, i.original_url, i.status, i.published_at, s.name AS source, s.source_type, p.url AS pdf_url, c.category_code, c.source_group, c.topic_category, c.criteria_type, c.matched_keyword, c.rule_version FROM news_item i JOIN news_source s ON s.id=i.source_id LEFT JOIN news_item_category c ON c.news_item_id=i.id LEFT JOIN LATERAL (SELECT '/api/news/asset/'||a.content_sha256 AS url FROM news_item_asset ia JOIN news_asset a ON a.content_sha256=ia.content_sha256 WHERE ia.news_item_id=i.id AND a.kind='pdf' LIMIT 1) p ON TRUE WHERE i.id=%s", (item_id,))
        row = cur.fetchone()
        return dict(row) if row is not None and hasattr(row, "keys") else row

    def list_sources(self):
        cur = self.connection.cursor(); cur.execute("SELECT id, name, url, source_type, active, failure_reason, failure_at, retry_after FROM news_source WHERE active AND (retry_after IS NULL OR retry_after <= now()) ORDER BY name")
        return [dict(row) if hasattr(row, "keys") else row for row in cur.fetchall()]

    def mark_source_failure(self, source_id, reason, retry_after):
        cur = self.connection.cursor()
        cur.execute("UPDATE news_source SET failure_reason=%s, failure_at=now(), retry_after=%s WHERE id=%s", (reason, retry_after, source_id))

    def list_categories(self):
        cur = self.connection.cursor(); cur.execute("SELECT category_code, source_group, topic_category, criteria_text, criteria_type, rule_version FROM news_category_criteria ORDER BY category_code")
        return [dict(row) if hasattr(row, "keys") else row for row in cur.fetchall()]

    def coverage(self):
        cur = self.connection.cursor()
        cur.execute("""SELECT s.name AS source, s.source_type, COUNT(*) AS total,
          COUNT(*) FILTER (WHERE i.body_html IS NOT NULL AND i.status='archived') AS full_body
          FROM news_item i JOIN news_source s ON s.id=i.source_id GROUP BY s.name, s.source_type ORDER BY s.name""")
        return [dict(row) if hasattr(row, "keys") else row for row in cur.fetchall()]

    def upsert_source(self, source):
        cur = self.connection.cursor()
        cur.execute("""INSERT INTO news_source(name,url,source_type,include_keywords,exclude_keywords)
          VALUES (%s,%s,%s,%s,%s) ON CONFLICT(name) DO UPDATE SET url=EXCLUDED.url, source_type=EXCLUDED.source_type
          RETURNING id""", (source["name"], source["url"], source.get("source_type", "rss"), source.get("include_keywords", []), source.get("exclude_keywords", [])))
        return cur.fetchone()[0]

    def upsert_item(self, item, source_id):
        cur = self.connection.cursor()
        cur.execute("""INSERT INTO news_item(source_id,link,link_hash,title,summary,body_html,status,failure_reason,published_at,original_url)
          VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(link_hash) DO UPDATE SET title=EXCLUDED.title, summary=EXCLUDED.summary,
          body_html=COALESCE(EXCLUDED.body_html,news_item.body_html), status=EXCLUDED.status, updated_at=now() RETURNING id""",
          (source_id,item["link"],item["link_hash"],item.get("title", ""),item.get("summary"),item.get("body_html"),item.get("status", "pending"),item.get("reason"),_db_published_at(item.get("published_at")),item.get("original_url", item["link"])))
        return cur.fetchone()[0]

    def has_item(self, link_hash):
        cur = self.connection.cursor(); cur.execute("SELECT 1 FROM news_item WHERE link_hash=%s AND status='archived'", (link_hash,))
        return cur.fetchone() is not None

    def add_asset(self, item_id, asset):
        cur = self.connection.cursor()
        cur.execute("INSERT INTO news_asset(content_sha256,mime,bytes,local_path,kind) VALUES (%s,%s,%s,%s,%s) ON CONFLICT(content_sha256) DO UPDATE SET kind=EXCLUDED.kind", (asset["sha256"],asset["mime"],asset["bytes"],asset["local_path"],asset.get("kind", "image")))
        cur.execute("INSERT INTO news_item_asset(news_item_id,content_sha256) VALUES (%s,%s) ON CONFLICT DO NOTHING", (item_id, asset["sha256"]))

"""Deterministic news source/topic classification and bounded backfill."""
from __future__ import annotations
import json

RULE_VERSION = "newscat1-v1"

def _exec(cur, sql, args=()):
    if cur.__class__.__module__.split('.')[0] == 'sqlite3': sql = sql.replace('%s', '?')
    return cur.execute(sql, args)

def _keywords(value):
    if value is None: return []
    if isinstance(value, (list, tuple)): return [str(x).strip() for x in value if str(x).strip()]
    text = str(value).strip()
    if not text: return []
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list): return [str(x).strip() for x in parsed if str(x).strip()]
    except (TypeError, ValueError): pass
    return [x.strip() for x in text.split(",") if x.strip()]

def classify(source, title="", summary=""):
    """Return source group and first matching include-keyword topic with its basis."""
    source_type = str(source.get("source_type") or "rss")
    group = f"source:{source_type}"
    text = f"{title or ''} {summary or ''}".casefold()
    excludes = [x.casefold() for x in _keywords(source.get("exclude_keywords"))]
    includes = _keywords(source.get("include_keywords"))
    if excludes and any(x in text for x in excludes):
        topic, keyword = "other", None
    else:
        keyword = next((x for x in includes if x.casefold() in text), None)
        topic = keyword.casefold().replace(" ", "_") if keyword else "general"
    return {
        "source_group": group, "topic_category": topic,
        "category_code": f"{group}/{topic}", "criteria_type": "keyword" if keyword else "source",
        "matched_keyword": keyword, "rule_version": RULE_VERSION,
    }

def ensure_category_schema(conn):
    statements = [
        "CREATE TABLE IF NOT EXISTS news_category_criteria (category_code TEXT PRIMARY KEY, source_group TEXT NOT NULL, topic_category TEXT NOT NULL, criteria_text TEXT NOT NULL, criteria_type TEXT NOT NULL, rule_version TEXT NOT NULL)",
        "CREATE TABLE IF NOT EXISTS news_item_category (news_item_id BIGINT PRIMARY KEY, category_code TEXT NOT NULL, source_group TEXT NOT NULL, topic_category TEXT NOT NULL, criteria_type TEXT NOT NULL, matched_keyword TEXT, rule_version TEXT NOT NULL)",
    ]
    cur = conn.cursor()
    for sql in statements: _exec(cur, sql)
    if cur.__class__.__module__.split('.')[0] == 'sqlite3':
        for sql in ("ALTER TABLE news_item ADD COLUMN news_category TEXT", "ALTER TABLE news_item ADD COLUMN news_category_basis TEXT"):
            try: _exec(cur, sql)
            except Exception: pass
    else:
        _exec(cur, "ALTER TABLE news_item ADD COLUMN IF NOT EXISTS news_category TEXT")
        _exec(cur, "ALTER TABLE news_item ADD COLUMN IF NOT EXISTS news_category_basis JSONB")
    conn.commit()

def classify_item(conn, item_id, source, title, summary, *, overwrite=False):
    result = classify(source, title, summary)
    cur = conn.cursor()
    if not overwrite:
        _exec(cur, "SELECT 1 FROM news_item_category WHERE news_item_id=%s", (item_id,))
        if cur.fetchone(): return result
    _exec(cur, "INSERT INTO news_category_criteria(category_code,source_group,topic_category,criteria_text,criteria_type,rule_version) VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT(category_code) DO NOTHING", (result["category_code"], result["source_group"], result["topic_category"], f"{result['criteria_type']} rules from news_source include/exclude_keywords", result["criteria_type"], RULE_VERSION))
    _exec(cur, "INSERT INTO news_item_category(news_item_id,category_code,source_group,topic_category,criteria_type,matched_keyword,rule_version) VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(news_item_id) DO UPDATE SET category_code=EXCLUDED.category_code,source_group=EXCLUDED.source_group,topic_category=EXCLUDED.topic_category,criteria_type=EXCLUDED.criteria_type,matched_keyword=EXCLUDED.matched_keyword,rule_version=EXCLUDED.rule_version", (item_id, result["category_code"], result["source_group"], result["topic_category"], result["criteria_type"], result["matched_keyword"], RULE_VERSION))
    _exec(cur, "UPDATE news_item SET news_category=%s, news_category_basis=%s WHERE id=%s AND news_category IS NULL", (result["category_code"], json.dumps(result, ensure_ascii=False, sort_keys=True), item_id))
    return result

def backfill(conn, limit=200):
    cur=conn.cursor(); _exec(cur, "SELECT i.id,i.title,i.summary,s.source_type,s.include_keywords,s.exclude_keywords FROM news_item i JOIN news_source s ON s.id=i.source_id LEFT JOIN news_item_category c ON c.news_item_id=i.id WHERE c.news_item_id IS NULL ORDER BY i.id LIMIT %s", (min(int(limit), 2000),))
    rows=cur.fetchall(); done=0
    for row in rows:
        vals = row if isinstance(row, tuple) else tuple(row.values())
        classify_item(conn, vals[0], {"source_type": vals[3], "include_keywords": vals[4], "exclude_keywords": vals[5]}, vals[1], vals[2]); done += 1
    conn.commit(); return {"selected":len(rows),"classified":done}

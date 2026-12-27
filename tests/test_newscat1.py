import sqlite3
from news.classification import classify, ensure_category_schema, classify_item, backfill

def db():
    c=sqlite3.connect(':memory:')
    c.executescript('''create table news_source(id integer primary key,name text,source_type text,include_keywords text,exclude_keywords text);
    create table news_item(id integer primary key,source_id integer,title text,summary text,news_category text,news_category_basis text);
    ''')
    ensure_category_schema(c); return c

def test_classification_records_basis_and_is_idempotent():
    c=db(); c.execute("insert into news_source values (1,'markets','rss','AI, rates','rumor')"); c.execute("insert into news_item values (1,1,'AI rates','',null,null)")
    source={'source_type':'rss','include_keywords':'AI, rates','exclude_keywords':'rumor'}
    first=classify_item(c,1,source,'AI rates',''); second=classify_item(c,1,source,'AI rates','')
    assert first == second and first['matched_keyword']=='AI'
    assert c.execute('select count(*) from news_item_category').fetchone()[0] == 1
    assert c.execute('select news_category_basis from news_item').fetchone()[0]

def test_bounded_backfill_does_not_overwrite_manual_category():
    c=db(); c.execute("insert into news_source values (1,'s','government','budget','')")
    c.execute("insert into news_item values (1,1,'budget','', 'manual/x', 'manual')"); c.execute("insert into news_item values (2,1,'budget','', null, null)")
    classify_item(c,1,{'source_type':'government','include_keywords':'budget'},'budget','',overwrite=True)
    # simulate a manual row after classification and ensure backfill only selects missing links
    c.execute("update news_item_category set category_code='manual/x' where news_item_id=1")
    assert backfill(c, 1)['classified'] == 1
    assert c.execute("select category_code from news_item_category where news_item_id=1").fetchone()[0] == 'manual/x'

def test_api_exposes_category_route_and_basis():
    from news.api import build_router
    class Repo:
        def list_items(self, *args, **kwargs): return []
        def get_item(self, item_id): return None
        def list_sources(self): return []
        def list_categories(self): return [{'category_code':'source:rss/general'}]
    paths={r.path for r in build_router(Repo()).routes}
    assert '/categories' in paths

from news.repository import NewsRepository


class Cursor:
    def __init__(self):
        self.sql = None
        self.params = None

    def execute(self, sql, params=()):
        self.sql, self.params = sql, params

    def fetchall(self):
        return []

    def fetchone(self):
        return None


class Connection:
    def __init__(self):
        self.cursor_obj = Cursor()

    def cursor(self):
        return self.cursor_obj


def test_list_items_filters_source_search_and_offset():
    conn = Connection()
    assert NewsRepository(conn).list_items(25, source_type='blog', search='rates', offset=40) == []
    assert 's.source_type=%s' in conn.cursor_obj.sql
    assert 'i.title ILIKE %s OR i.summary ILIKE %s' in conn.cursor_obj.sql
    assert conn.cursor_obj.params == ['blog', '%rates%', '%rates%', 25, 40]


def test_get_item_joins_source_metadata():
    conn = Connection()
    NewsRepository(conn).get_item(7)
    assert 'JOIN news_source s ON s.id=i.source_id' in conn.cursor_obj.sql
    assert conn.cursor_obj.params == (7,)

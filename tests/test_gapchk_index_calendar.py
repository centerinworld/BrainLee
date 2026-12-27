import sqlite3

from collect_krx_history import _collected_dates


def test_collected_date_requires_both_domestic_indices():
    conn = sqlite3.connect(':memory:')
    conn.execute('CREATE TABLE price_history (stock_code TEXT, date TEXT)')
    for day in ('2024-01-02', '2024-01-03', '2024-01-04'):
        conn.executemany('INSERT INTO price_history VALUES (?, ?)',
                         [(f'{i:06d}', day) for i in range(500)])
    conn.executemany('INSERT INTO price_history VALUES (?, ?)', [
        ('^KS11', '2024-01-02'), ('^KQ11', '2024-01-02'),
        ('^KS11', '2024-01-03'), ('^KS11', '2024-01-04'),
        ('^KQ11', '2024-01-04')])
    assert _collected_dates(conn) == {'2024-01-02', '2024-01-04'}


def test_collected_date_intersects_stock_and_index_queries():
    conn = sqlite3.connect(':memory:')
    conn.execute('CREATE TABLE price_history (stock_code TEXT, date TEXT)')
    conn.executemany('INSERT INTO price_history VALUES (?, ?)',
                     [(f'{i:06d}', '2024-01-02') for i in range(500)])
    conn.executemany('INSERT INTO price_history VALUES (?, ?)', [
        ('^KS11', '2024-01-02'), ('^KQ11', '2024-01-02'),
        ('^KS11', '2024-01-03'), ('^KQ11', '2024-01-04')])
    assert _collected_dates(conn, '2024-01-02') == {'2024-01-02'}

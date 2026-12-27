from pit_reader import get
import sqlite3

class C:
    def __init__(self,row): self.row=row; self.sql=''
    def execute(self,sql,params): self.sql=sql; self.params=params; return self
    def fetchone(self): return self.row

def test_pit_reader_uses_asof_and_cfs_order():
    c=C(('000001',2024,2,'CFS','revenue',10,'3개월','2024-08-15','r','최초',None))
    got=get(c,'000001','revenue',(2024,2),asof='2024-12-31')
    assert got['report_type']=='CFS' and 'available_at<=?' in c.sql
    assert 'CASE report_type WHEN \'CFS\' THEN 0' in c.sql
    assert 'rcept_dt' in c.sql and 'CAST(rcept_dt AS TEXT)' in c.sql
    assert got['rcept_dt'] == 'r'
    assert got['revision_id'] == 'r'

def test_pit_reader_returns_none_without_fact():
    assert get(C(None),'x','revenue',(2024,1),asof='2024-01-01') is None

def test_pit_reader_can_force_ofs():
    c=C(('000001',2024,2,'OFS','revenue',10,'3개월','2024-08-15','r','최초',None))
    assert get(c,'000001','revenue',(2024,2),fs='OFS')['report_type']=='OFS'


def test_pit_reader_selects_approved_period_kind():
    c=C(('000001',2024,2,'CFS','revenue',10,'3개월','2024-08-15','r','최초',None))
    get(c,'000001','revenue',(2024,2),asof='2024-12-31')
    assert "value_kind=?" in c.sql and '3개월' in c.params


def test_pit_reader_does_not_mix_later_ofs_with_visible_cfs():
    conn = sqlite3.connect(":memory:")
    conn.execute("""CREATE TABLE financial_facts_pit (
        stock_code TEXT, fiscal_year INTEGER, fiscal_quarter INTEGER,
        report_type TEXT, field TEXT, value REAL, value_kind TEXT,
        available_at TEXT, rcept_dt TEXT, source_rcept_no TEXT,
        source_report TEXT, valid_until TEXT)""")
    conn.executemany("INSERT INTO financial_facts_pit VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", [
        ("000480", 2024, 1, "CFS", "revenue", 10, "3개월", "2024-05-15", "2024-05-15", "c1", "최초", None),
        ("000480", 2024, 1, "OFS", "revenue", 9, "3개월", "2024-09-15", "2024-09-15", "o1", "최초", None),
    ])
    row = get(conn, "000480", "revenue", (2024, 1), asof="2024-10-01")
    assert row["value"] == 10
    assert row["report_type"] == "CFS"

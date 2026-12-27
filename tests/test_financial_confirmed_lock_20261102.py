"""DB-level lock contract; uses a temporary PostgreSQL schema and rolls back all DDL/data."""
import os, pathlib, psycopg, pytest, uuid

SQL=pathlib.Path(__file__).parents[1]/'scripts/migrations/financial_confirmed_lock_20261102.sql'

def _make_schema(c):
    s='lock_test_20261102_' + uuid.uuid4().hex[:8]; c.execute(f'CREATE SCHEMA {s}'); c.execute(f'SET LOCAL search_path TO {s},public')
    c.execute('CREATE TABLE financial_data(stock_code text,year int,quarter int,report_type text,revenue numeric,operating_profit numeric,net_income numeric,total_equity numeric)')
    c.execute(SQL.read_text())
    return s

def test_financial_confirmed_lock_trigger_contract():
    dsn=os.getenv('POSTGRES_DATABASE_URL') or os.getenv('DATABASE_URL')
    if not dsn: pytest.skip('PostgreSQL DSN unavailable')
    dsn=dsn.replace('postgresql+psycopg://','postgresql://')
    with psycopg.connect(dsn) as c:
      with c.transaction():
        _make_schema(c)
        c.execute("INSERT INTO financial_confirmed_lock VALUES ('A',2025,1,'CFS','revenue',1000000000,1000000000,'r1')")
        c.execute("INSERT INTO financial_data VALUES ('A',2025,1,'CFS',1000000000,10,20,30)")
        c.execute("UPDATE financial_data SET revenue=2000000000 WHERE stock_code='A'")
        assert c.execute("SELECT revenue FROM financial_data WHERE stock_code='A'").fetchone()[0]==1000000000
        assert c.execute('SELECT count(*) FROM financial_write_protection_log').fetchone()[0]==1
        c.execute("UPDATE financial_data SET operating_profit=11 WHERE stock_code='A'")
        c.execute("SET LOCAL app.confirmed_override='approval-test'"); c.execute("UPDATE financial_data SET revenue=2000000000 WHERE stock_code='A'")
        assert c.execute("SELECT revenue FROM financial_data WHERE stock_code='A'").fetchone()[0]==2000000000

def test_financial_confirmed_lock_insert_blocked():
    dsn=os.getenv('POSTGRES_DATABASE_URL') or os.getenv('DATABASE_URL')
    if not dsn: pytest.skip('PostgreSQL DSN unavailable')
    dsn=dsn.replace('postgresql+psycopg://','postgresql://')
    with psycopg.connect(dsn) as c:
      with c.transaction():
        _make_schema(c)
        c.execute("INSERT INTO financial_confirmed_lock VALUES ('B',2025,1,'CFS','revenue',1000000000,1000000000,'r1')")
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute("INSERT INTO financial_data VALUES ('B',2025,1,'CFS',2000000000,10,20,30)")

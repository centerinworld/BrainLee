import pytest

from pit_financial_loader import get, financials


class C:
    def execute(self, sql, params):
        self.sql, self.params = sql, params
        return self

    def fetchone(self):
        return ('000001', 2024, 2, 'CFS', 'capex', 10, '3개월', '2024-08-15', 'r', '최초', None)


def test_pit_loader_requires_asof():
    with pytest.raises(ValueError):
        get(C(), '000001', 'capex', (2024, 2))


def test_pit_loader_preserves_pit_shape_and_capex():
    conn = C()
    row = get(conn, '000001', 'capex', (2024, 2), asof='2024-12-31')
    assert row['field'] == 'capex' and row['value'] == 10
    assert 'available_at<=?' in conn.sql


def test_financials_requires_asof():
    with pytest.raises(ValueError):
        financials(C(), '000001', ['revenue'], (2024, 2))

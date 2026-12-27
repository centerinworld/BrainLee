from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import models
import processor
from database import Base


class _ConfigConn:
    def __init__(self, preferred=None):
        self.preferred = preferred

    def execute(self, sql, params):
        if "shares_issued" in sql:
            return self
        return self

    def fetchone(self):
        return (None,)

    def close(self):
        return None


def _session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[models.FinancialData.__table__])
    return sessionmaker(bind=engine)()


def _row(db, report_type, *, annual=True, revenue=100_000_000):
    db.add(models.FinancialData(
        stock_code="TEST", year=2025, quarter=4 if annual else 1,
        is_annual=annual, report_type=report_type, revenue=revenue,
        operating_profit=10_000_000, net_income=8_000_000,
        total_assets=100_000_000, total_liabilities=60_000_000,
        total_equity=40_000_000,
    ))
    db.commit()


def test_financial_summary_falls_back_to_ofs_when_cfs_is_absent():
    # A6 (2026-11-18): CFS is tried first per exact period; OFS is used only
    # when no CFS row exists for that period.
    db = _session()
    _row(db, "OFS")
    with patch("db_compat.connect_primary_db", return_value=_ConfigConn()):
        result = processor.get_financial_summary(db, "TEST", data_type="annual")
    assert len(result) == 1 and result[0]["revenue"] == 1.0


def test_financial_summary_explicit_ofs_does_not_mix_cfs():
    db = _session()
    _row(db, "CFS", revenue=900_000_000)
    with patch("db_compat.connect_primary_db", return_value=_ConfigConn()):
        result = processor.get_financial_summary(db, "TEST", data_type="annual", report_type="OFS")
    assert result == []

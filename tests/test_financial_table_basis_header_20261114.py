"""financial-table: 실제 적용된 재무제표 기준(basis_out)을 알린다.

A6 (2026-11-18): default CFS applies the documented per-period CFS→OFS
fallback; explicit OFS stays authoritative.
"""
import sqlite3

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import db_compat
import models
import processor


@pytest.fixture()
def session(monkeypatch):
    eng = create_engine("sqlite:///:memory:")
    models.FinancialData.__table__.create(eng)
    s = sessionmaker(bind=eng)()

    def add(code, rt, annual=True, quarter=0, rev=None):
        rev = rev if rev is not None else (2e11 if rt == "CFS" else 1e11)   # 연결/별도 값이 달라야 행 값으로 구분된다
        s.add(models.FinancialData(stock_code=code, year=2024, quarter=quarter, is_annual=annual, report_type=rt,
                                   revenue=rev, operating_profit=1e10, net_income=5e9,
                                   total_assets=5e11, total_liabilities=2e11, total_equity=3e11))

    add("AAA", "CFS"); add("AAA", "OFS")      # 일반 종목: 둘 다 있음
    add("BBB", "OFS")                          # 별도만 있음
    add("HLD", "CFS"); add("HLD", "OFS")      # 지주사: preferred OFS
    add("QMX", "CFS", annual=False, quarter=1); add("QMX", "OFS", annual=False, quarter=2)   # 연간 없음, 분기 CFS+OFS 혼재
    add("QCF", "CFS", annual=False, quarter=1)                                                # 연간 없음, 분기 CFS만
    s.commit()

    pref = {"HLD": "OFS"}

    class _Conn:
        def __init__(self): self._c = sqlite3.connect(":memory:")
        def execute(self, sql, params=()):
            code = params[0] if params else None
            if "stock_collection_config" in sql:
                return _R((pref[code],) if code in pref else None)
            return _R((None,))
        def close(self): pass

    class _R:
        def __init__(self, row): self.row = row
        def fetchone(self): return self.row

    monkeypatch.setattr(db_compat, "connect_primary_db", lambda *a, **k: _Conn())
    yield s
    s.close()


def _basis(session, code, rt):
    b = {}
    processor.get_financial_summary(session, code, data_type="annual", report_type=rt, basis_out=b)
    return b


def test_plain_stock_uses_requested_basis(session):
    assert _basis(session, "AAA", "CFS")["used"] == "CFS"
    assert _basis(session, "AAA", "OFS")["used"] == "OFS"


def test_missing_cfs_falls_back_to_ofs_for_that_period(session):
    b = {}
    rows = processor.get_financial_summary(session, "BBB", data_type="annual", report_type="CFS", basis_out=b)
    assert b["requested"] == "CFS" and b["used"] == "OFS"
    assert len(rows) == 1 and rows[0]["revenue"] == 1000.0  # CFS 부재 기간만 OFS (억원)


def _rev(session, code, rt):
    rows = processor.get_financial_summary(session, code, data_type="annual", report_type=rt)
    return [r["revenue"] for r in rows]


def test_preferred_ofs_does_not_override_cfs_request(session):
    b = _basis(session, "HLD", "CFS")
    assert b["requested"] == "CFS" and b["used"] == "CFS" and b["preferred"] == "OFS"
    assert _basis(session, "HLD", "OFS")["used"] == "OFS"
    cfs, ofs = _rev(session, "HLD", "CFS"), _rev(session, "HLD", "OFS")
    assert cfs and ofs and cfs != ofs and cfs[0] == 2 * ofs[0]   # 지주사도 CFS 요청은 연결값(별도값의 2배 픽스처)


def test_quarter_fallback_reports_mixed_when_rows_mix_bases(session):
    b = {}
    rows = processor.get_financial_summary(session, "QMX", data_type="annual", report_type="CFS", basis_out=b)
    assert b["requested"] == "CFS" and b["used"] == "MIXED"
    # 반환 행은 7fc9185~1과 동일: 필터 없이 분기 행을 모두 읽는다(1Q 연결 2배 값 → 2Q 별도 1배 값, 오래된 순)
    assert [r["period"] for r in rows] == sorted(r["period"] for r in rows) and len(rows) == 2
    assert rows[0]["revenue"] == 2 * rows[1]["revenue"] and rows[1]["revenue"] > 0


def test_quarter_fallback_reports_cfs_when_only_cfs_rows(session):
    b = {}
    rows = processor.get_financial_summary(session, "QCF", data_type="annual", report_type="CFS", basis_out=b)
    assert b["used"] == "CFS" and len(rows) == 1 and rows[0]["revenue"] > 0


def test_basis_out_optional(session):
    rows = processor.get_financial_summary(session, "AAA", data_type="annual", report_type="CFS")
    b = {}
    with_b = processor.get_financial_summary(session, "AAA", data_type="annual", report_type="CFS", basis_out=b)
    assert rows and rows == with_b          # basis_out 유무가 반환값을 바꾸지 않는다

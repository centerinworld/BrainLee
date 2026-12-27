"""ingest_investor_trends: 날짜별 .first() N회 조회를 IN 일괄 조회로 바꾼 뒤에도 동작이 같아야 한다."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import models
from routes import ingest


@pytest.fixture()
def db():
    eng = create_engine("sqlite:///:memory:")
    models.PriceHistory.__table__.create(eng)
    Session = sessionmaker(bind=eng)
    s = Session()
    # 2026-11-12(목)·13(금)은 영업일, 14(토)는 휴장
    for d in ("2026-11-12", "2026-11-13", "2026-11-14"):
        s.add(models.PriceHistory(stock_code="005930", date=d, open=1, high=1, low=1, close=1, volume=1))
    s.add(models.PriceHistory(stock_code="000660", date="2026-11-13", open=1, high=1, low=1, close=1, volume=1))
    s.commit()
    yield s
    s.close()


def _run(db, trends, code="005930"):
    from contextlib import contextmanager

    @contextmanager
    def _lock(*a, **k):
        yield True

    orig = ingest.stock_db_write_lock
    ingest.stock_db_write_lock = _lock
    try:
        return ingest.ingest_investor_trends({"stock_code": code, "trends": trends}, db)
    finally:
        ingest.stock_db_write_lock = orig


def _row(db, code, d):
    return db.query(models.PriceHistory).filter_by(stock_code=code, date=d).one()


def test_updates_trading_days_only_and_skips_missing_price_rows(db):
    res = _run(db, [
        {"date": "2026-11-12", "inst_net_buy": 5, "frn_net_buy": 6, "ind_net_buy": 7,
         "inst_net_buy_amt": 50, "frn_net_buy_amt": 60, "ind_net_buy_amt": 70},
        {"date": "2026-11-13", "inst_net_buy": 1, "inst_net_buy_amt": 10},
        {"date": "2026-11-14", "inst_net_buy": 99},        # 토요일 — 저장 금지
        {"date": "2026-11-11", "inst_net_buy": 98},        # 가격 행 없음 — 행 생성 금지
        {"date": "bad-date", "inst_net_buy": 97},          # 잘못된 날짜 무시
    ])
    assert res == {"status": "success", "updated": 2}
    assert _row(db, "005930", "2026-11-12").inst_net_buy == 5
    assert _row(db, "005930", "2026-11-12").ind_net_buy_amt == 70
    assert _row(db, "005930", "2026-11-13").inst_net_buy == 1
    assert _row(db, "005930", "2026-11-13").frn_net_buy == 0     # 누락 필드는 0
    assert db.query(models.PriceHistory).filter_by(stock_code="005930").count() == 3   # 새 행 없음
    assert _row(db, "000660", "2026-11-13").inst_net_buy in (0, None)                  # 다른 종목 영향 없음


def test_empty_trends_is_noop(db):
    assert _run(db, []) == {"status": "success", "updated": 0}

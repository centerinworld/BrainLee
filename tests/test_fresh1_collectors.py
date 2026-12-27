import asyncio
import importlib.util
import sqlite3
from pathlib import Path

from collectors.public_data import PublicDataCollector


def _krx_row():
    return {
        "ISU_SRT_CD": "005930",
        "ISU_ABBRV": "삼성전자",
        "MKT_TP_NM": "KOSPI",
        "SECT_TP_NM": "전기전자",
        "LIST_DD": "19750611",
        "LIST_SHRS": "5969782550",
        "PARVAL": "100",
    }


def test_async_listed_company_falls_back_to_live_krx(monkeypatch):
    collector = PublicDataCollector(api_key="invalid-public-data-key")

    async def empty_public_api(*_args, **_kwargs):
        return []

    monkeypatch.setattr(collector, "_fetch_all_pages", empty_public_api)

    class Response:
        calls = 0
        def raise_for_status(self):
            return None

        def json(self):
            Response.calls += 1
            row = _krx_row()
            if Response.calls == 2:
                row = {**row, "ISU_SRT_CD": "000660", "ISU_ABBRV": "SK하이닉스"}
            return {"OutBlock_1": [row]}

    monkeypatch.setattr("requests.get", lambda *args, **kwargs: Response())
    rows = asyncio.run(collector.fetch_listed_companies("20261117"))

    assert len(rows) == 2  # KOSPI and KOSDAQ endpoints are both queried.
    assert rows[0]["stock_code"] == "005930"
    assert rows[0]["shares"] == 5969782550.0


def test_stock_prices_retries_empty_public_response(monkeypatch):
    collector = PublicDataCollector(api_key="test")
    calls = 0
    delays = []

    async def empty_then_price(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        if calls < 3:
            return []
        return [{"srtnCd": "005930", "itmsNm": "삼성전자", "clpr": "100"}]

    async def record_sleep(seconds):
        delays.append(seconds)

    monkeypatch.setattr(collector, "_fetch_all_pages", empty_then_price)
    monkeypatch.setattr("collectors.public_data.asyncio.sleep", record_sleep)

    rows = asyncio.run(collector.fetch_stock_prices("20261124"))

    assert calls == 3
    assert delays == [1, 2]
    assert rows[0]["stock_code"] == "005930"
    assert rows[0]["close_price"] == 100.0


def test_legacy_listed_company_collector_saves_krx_fallback(monkeypatch, tmp_path: Path):
    import logging
    monkeypatch.setattr(logging, "FileHandler", lambda *args, **kwargs: logging.StreamHandler())
    path = Path(__file__).parents[1] / "public_data_collector.py"
    spec = importlib.util.spec_from_file_location("fresh1_legacy_public", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader
    spec.loader.exec_module(module)

    class Response:
        calls = 0
        def raise_for_status(self):
            return None

        def json(self):
            Response.calls += 1
            row = _krx_row()
            if Response.calls == 2:
                row = {**row, "ISU_SRT_CD": "000660", "ISU_ABBRV": "SK하이닉스"}
            return {"OutBlock_1": [row]}

    monkeypatch.setattr(module, "_api_call", lambda *args, **kwargs: [])
    monkeypatch.setattr(module.requests, "get", lambda *args, **kwargs: Response())

    conn = sqlite3.connect(tmp_path / "stock.db")
    conn.execute("CREATE TABLE listed_company_info (bas_dt TEXT, stock_code TEXT, stock_name TEXT, market TEXT, sector TEXT, listing_dt TEXT, shares REAL, face_val REAL, UNIQUE(bas_dt, stock_code))")
    conn.execute("CREATE TABLE portfolio (stock_code TEXT, sector TEXT)")
    conn.commit()
    saved = module.collect_listed_company(conn, "20261117")
    count = conn.execute("SELECT COUNT(*) FROM listed_company_info").fetchone()[0]
    conn.close()

    assert saved == 2
    assert count == 2

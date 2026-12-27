"""P0 financial line items and response-ratio regression tests."""
from __future__ import annotations

import gzip
import importlib.util
import json
import sqlite3
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).parents[1]
RAW = Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt")

import db_compat  # noqa: E402
import fin_norm  # noqa: E402
import models  # noqa: E402
import processor  # noqa: E402


def _raw(code: str):
    path = RAW / code / "2025_0_CFS.json.gz"
    if not path.exists():
        pytest.skip(f"saved DART sample missing: {path}")
    return json.loads(gzip.decompress(path.read_bytes()))


def test_three_saved_dart_samples_extract_governed_line_items():
    industrial = fin_norm.canonical_values_from_rows(_raw("005930"), "CFS")
    assert industrial["gross_profit"] == 131370425000000.0
    assert industrial["cost_of_sales"] == 202235513000000.0
    assert industrial["pretax_income"] == 49481471000000.0
    assert industrial["tax_expense"] == 4274666000000.0
    assert industrial.get("interest_expense") is None

    finance_cost_only = fin_norm.canonical_values_from_rows(_raw("047040"), "CFS")
    assert finance_cost_only["gross_profit"] == 238444389836.0
    assert finance_cost_only["pretax_income"] == -1208847277336.0
    assert finance_cost_only.get("interest_expense") is None

    bank = fin_norm.canonical_values_from_rows(_raw("105560"), "CFS")
    assert bank.get("gross_profit") is None and bank.get("cost_of_sales") is None
    assert bank["pretax_income"] == 8183146000000.0
    assert bank["tax_expense"] == 2342431000000.0
    assert bank["interest_expense"] == 16083007000000.0


def test_data_collector_payload_contains_new_fields(monkeypatch):
    sent = {}

    class Response:
        def raise_for_status(self):
            return None

    import data_collector
    monkeypatch.setattr(data_collector.httpx, "post", lambda url, json=None, timeout=None: (sent.update(json), Response())[1])
    monkeypatch.setattr(data_collector.fin_truth, "source_currency", lambda *args: "KRW")
    collector = object.__new__(data_collector.DataCollector)
    collector.base_url = "http://test"
    rows = pd.DataFrame([
        {"sj_div": "CIS", "account_id": "ifrs-full_Revenue", "account_nm": "매출액", "thstrm_amount": "100"},
        {"sj_div": "CIS", "account_id": "ifrs-full_GrossProfit", "account_nm": "매출총이익", "thstrm_amount": "40"},
        {"sj_div": "CIS", "account_id": "ifrs-full_CostOfSales", "account_nm": "매출원가", "thstrm_amount": "60"},
        {"sj_div": "CIS", "account_id": "ifrs-full_ProfitLossBeforeTax", "account_nm": "세전이익", "thstrm_amount": "20"},
        {"sj_div": "CIS", "account_id": "ifrs-full_IncomeTaxExpenseContinuingOperations", "account_nm": "법인세비용", "thstrm_amount": "5"},
        {"sj_div": "CIS", "account_id": "ifrs-full_InterestExpense", "account_nm": "이자비용", "thstrm_amount": "2"},
    ])
    data_collector.DataCollector._save_financial_data(collector, "000080", 2026, 2, False, rows, report_type="OFS")
    assert {field: sent[field] for field in ("gross_profit", "cost_of_sales", "pretax_income", "tax_expense", "interest_expense")} == {
        "gross_profit": 40.0, "cost_of_sales": 60.0, "pretax_income": 20.0,
        "tax_expense": 5.0, "interest_expense": 2.0,
    }


def test_migration_is_idempotent_and_approval_gated():
    spec = importlib.util.spec_from_file_location(
        "financial_lineitem_migration",
        ROOT / "scripts/ops/migrate_financial_lineitems_20261123.py",
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader
    spec.loader.exec_module(module)
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE financial_data (id INTEGER PRIMARY KEY)")
    conn.execute("CREATE TABLE canonical_financial_data (id INTEGER PRIMARY KEY)")
    assert module.plan(conn)["db_writes"] == 0
    with pytest.raises(ValueError):
        module.apply_migration(conn, "")
    first = module.apply_migration(conn, "ITEMS1-test")
    second = module.apply_migration(conn, "ITEMS1-test")
    assert first["db_writes"] == 12
    assert second["db_writes"] == 0
    for table in module.TABLES:
        cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        assert set(module.COLUMNS) <= cols


def test_response_keys_and_q4_roa_use_q3_assets(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    models.FinancialData.__table__.create(engine)
    session = sessionmaker(bind=engine)()

    class PrimaryRead:
        def execute(self, *args, **kwargs):
            return self
        def fetchone(self):
            return None
        def close(self):
            return None

    monkeypatch.setattr(db_compat, "connect_primary_db", lambda *args, **kwargs: PrimaryRead())
    base = dict(stock_code="ROA", report_type="CFS", data_source="dart",
                total_liabilities=500e8, total_equity=500e8, cash=100e8,
                gross_profit=50e8, cost_of_sales=50e8, pretax_income=30e8,
                tax_expense=5e8, interest_expense=5e8)
    for quarter, assets, ni in ((1, 900e8, 10e8), (2, 950e8, 10e8), (3, 1000e8, 10e8)):
        session.add(models.FinancialData(**base, year=2025, quarter=quarter, is_annual=False,
                                         revenue=100e8, operating_profit=20e8, net_income=ni,
                                         total_assets=assets))
    annual = dict(base)
    annual.update(year=2025, quarter=4, is_annual=True, revenue=400e8,
                  operating_profit=70e8, net_income=70e8, total_assets=1100e8,
                  total_equity=600e8, interest_expense=20e8)
    session.add(models.FinancialData(**annual))
    session.commit()

    rows = processor.get_financial_summary(session, "ROA", data_type="quarter", report_type="CFS")
    q4 = next(row for row in rows if row["period"] == "25년4Q")
    assert {"gross_profit", "cost_of_sales", "pretax_income", "tax_expense", "interest_expense",
            "roa", "debt_ratio", "net_debt", "interest_coverage"} <= q4.keys()
    assert q4["roa"] == pytest.approx(3.8095238, rel=1e-6)
    assert q4["debt_ratio"] == pytest.approx(500 / 600 * 100)
    assert q4["net_debt"] == pytest.approx(400.0)
    assert q4["interest_coverage"] == pytest.approx(2.0)

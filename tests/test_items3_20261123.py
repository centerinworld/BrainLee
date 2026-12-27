"""ITEMS3 response, detail-extractor, migration, and isolation contracts."""
from __future__ import annotations

import gzip
import importlib.util
import json
import math
import sqlite3
import sys
import types
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker

import db_compat
import models
import processor

ROOT = Path(__file__).parents[1]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def test_ebitda_requires_same_period_da_and_payout_requires_cfs_annual(monkeypatch):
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
    session.add(models.FinancialData(
        stock_code="ITEM3", year=2025, quarter=4, is_annual=True, report_type="CFS",
        data_source="dart", revenue=100e8, operating_profit=20e8, net_income=10e8,
        total_assets=150e8, total_liabilities=50e8, total_equity=100e8,
        depreciation_amortization=5e8, total_shares=1_000_000,
        bps=15000, dps=100,
    ))
    session.add(models.FinancialData(
        stock_code="ITEM3-NODA", year=2025, quarter=4, is_annual=True, report_type="CFS",
        data_source="dart", revenue=100e8, operating_profit=20e8, net_income=10e8,
        total_assets=150e8, total_liabilities=50e8, total_equity=100e8,
        total_shares=1_000_000, bps=15000, dps=100,
    ))
    session.add(models.FinancialData(
        stock_code="ITEM3-OFS", year=2025, quarter=4, is_annual=True, report_type="OFS",
        data_source="dart", revenue=100e8, operating_profit=20e8, net_income=10e8,
        total_assets=150e8, total_liabilities=50e8, total_equity=100e8,
        depreciation_amortization=5e8, total_shares=1_000_000, bps=15000, dps=100,
    ))
    session.commit()

    cfs = processor.get_financial_summary(session, "ITEM3", data_type="annual", report_type="CFS")[0]
    assert cfs["bps"] == 15000 and cfs["dps"] == 100
    assert cfs["ebitda"] == pytest.approx(25)
    assert cfs["payout_ratio"] == pytest.approx(10)

    no_da = processor.get_financial_summary(session, "ITEM3-NODA", data_type="annual", report_type="CFS")[0]
    assert no_da["ebitda"] is None

    ofs = processor.get_financial_summary(session, "ITEM3-OFS", data_type="annual", report_type="OFS")[0]
    assert ofs["ebitda"] == pytest.approx(25)
    assert ofs["payout_ratio"] is None
    session.close()


@pytest.mark.parametrize("operating_profit, depreciation_amortization", [
    (float("inf"), 1),
    (1, float("inf")),
    (float("-inf"), 1),
])
def test_ebitda_rejects_non_finite_inputs(operating_profit, depreciation_amortization):
    assert processor._validated_ebitda(operating_profit, depreciation_amortization) is None


def test_financial_table_route_nulls_all_non_finite_numeric_fields(monkeypatch):
    # HEAD intentionally omits this unrelated strategy module; provide only
    # the import seam so this test can load the real FastAPI application.
    rank_accumulation = types.ModuleType("backtest_strategies.rank_accumulation")
    rank_accumulation.run_backtest_rank_accumulation = lambda *args, **kwargs: None
    monkeypatch.setitem(sys.modules, "backtest_strategies.rank_accumulation", rank_accumulation)
    stockeasy_metrics = types.ModuleType("routes.stockeasy_metrics_api")
    from fastapi import APIRouter
    stockeasy_metrics.router = APIRouter()
    monkeypatch.setitem(sys.modules, "routes.stockeasy_metrics_api", stockeasy_metrics)
    for module_name in ("routes.energy_outlook", "routes.semiconductor_memory"):
        optional_router = types.ModuleType(module_name)
        optional_router.router = APIRouter()
        monkeypatch.setitem(sys.modules, module_name, optional_router)
    main = _load("items3_main_financial_route", ROOT / "main.py")
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    models.FinancialData.__table__.create(engine)
    session = sessionmaker(bind=engine)()
    non_finite_fields = (
        "revenue", "operating_profit", "gross_profit", "cost_of_sales",
        "pretax_income", "tax_expense", "interest_expense", "net_income",
        "total_assets", "total_liabilities", "total_equity", "cash",
        "capital_stock", "eps", "bps", "dps",
        "depreciation_amortization", "total_shares",
    )
    for stock_code, marker in (("ITEM3-INF", float("inf")), ("ITEM3-NAN", float("nan"))):
        session.add(models.FinancialData(
            stock_code=stock_code, year=2025, quarter=4,
            is_annual=True, report_type="CFS", data_source="fixture",
            **{field: marker for field in non_finite_fields},
        ))
    session.commit()
    main.app.dependency_overrides[main.get_db] = lambda: session
    try:
        for stock_code in ("ITEM3-INF", "ITEM3-NAN"):
            response = TestClient(main.app).get(
                f"/api/dashboard/financial-table/{stock_code}?type=annual"
            )
            assert response.status_code == 200, response.text
            rows = response.json()
            assert len(rows) == 1
            assert rows[0]["period"] == "2025년"
            numeric = {key: value for key, value in rows[0].items() if key != "period"}
            assert all(math.isfinite(float(value)) for value in numeric.values() if value is not None)
            assert all(rows[0][key] is None for key in (
                "revenue", "op_profit", "gross_profit", "cost_of_sales",
                "pretax_income", "tax_expense", "interest_expense", "net_income",
                "assets", "liabilities", "equity", "cash", "capital", "eps",
                "bps", "dps", "depreciation_amortization", "ebitda",
                "payout_ratio", "roa", "debt_ratio", "net_debt", "interest_coverage",
            ))
    finally:
        main.app.dependency_overrides.pop(main.get_db, None)
        session.close()


def test_cashflow_detail_migration_is_dry_run_by_default_and_gated():
    migration = _load(
        "cash_flow_detail_migration",
        ROOT / "scripts/ops/migrate_cash_flow_detail_20261123.py",
    )
    conn = sqlite3.connect(":memory:")
    assert migration.plan(conn)["db_writes"] == 0
    with pytest.raises(ValueError):
        migration.apply_migration(conn, "")
    applied = migration.apply_migration(conn, "ITEMS3-test")
    assert applied["db_writes"] == 1
    assert set(migration.COLUMNS) <= {row[1] for row in conn.execute("PRAGMA table_info(cash_flow_detail)")}
    assert migration.apply_migration(conn, "ITEMS3-test")["db_writes"] == 0
    legacy = sqlite3.connect(":memory:")
    legacy.execute("CREATE TABLE cash_flow_detail (stock_code TEXT, year INTEGER, quarter INTEGER, report_type TEXT, account_id TEXT, label TEXT, amount_ytd REAL, amount_3m REAL, rcept_no TEXT, source TEXT)")
    legacy.commit()
    upgraded = migration.apply_migration(legacy, "ITEMS3-upgrade")
    assert upgraded["db_writes"] == 1
    assert set(migration.COLUMNS) <= {row[1] for row in legacy.execute("PRAGMA table_info(cash_flow_detail)")}
    legacy.close()
    conn.close()


def test_cashflow_detail_extractor_derives_three_month_amount_without_writes(tmp_path):
    extractor = _load(
        "cash_flow_detail_backfill",
        ROOT / "scripts/ops/backfill_cash_flow_detail_20261123.py",
    )
    raw_root = tmp_path / "dart"
    code_dir = raw_root / "000001"
    code_dir.mkdir(parents=True)

    def write(q, amount):
        payload = [{
            "sj_div": "CF", "account_id": "ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
            "account_nm": "유형자산의 취득", "thstrm_amount": str(amount),
            "rcept_no": f"r{q}",
        }, {"sj_div": "IS", "account_id": "ifrs-full_Revenue", "account_nm": "매출액", "thstrm_amount": "999"}]
        with gzip.open(code_dir / f"2025_{q}_CFS.json.gz", "wt", encoding="utf-8") as fh:
            json.dump(payload, fh)

    write(1, 10)
    write(2, 30)
    result = extractor.build_candidates(raw_root, since_year=2025, until_year=2025)
    assert result["db_writes"] == 0
    q2 = next(row for row in result["candidates"] if row["key"]["quarter"] == 2)
    assert q2["amount_ytd"] == 30 and q2["amount_3m"] == 20
    assert q2["amount_raw"] == 30 and q2["amount_cash_effect"] == -30
    assert q2["amount_raw_3m"] == 20 and q2["amount_cash_effect_3m"] == -20
    assert q2["direction"] == "outflow"
    assert q2["key"]["account_id"].startswith("ifrs-full_Purchase")


@pytest.mark.parametrize("raw, expected", [("4328072250", -4328072250.0), ("-4328072250", -4328072250.0)])
def test_cashflow_sign_rules_accept_positive_and_negative_filed_dividends(raw, expected):
    extractor = _load(
        "cash_flow_sign_rules",
        ROOT / "scripts/ops/backfill_cash_flow_detail_20261123.py",
    )
    row = {
        "sj_div": "CF",
        "account_id": "ifrs-full_DividendsPaidClassifiedAsFinancingActivities",
        "account_nm": "배당금지급",
        "thstrm_amount": raw,
    }
    category, direction = extractor.classify_row(row)
    assert category == "dividends_paid" and direction == "outflow"
    value = float(raw)
    assert (-abs(value) if direction == "outflow" else abs(value)) == expected


def test_cashflow_sign_rules_split_combined_labels_and_preserve_adjustments():
    extractor = _load(
        "cash_flow_sign_rules_split",
        ROOT / "scripts/ops/backfill_cash_flow_detail_20261123.py",
    )
    cases = [
        ("유형자산의 취득", "outflow"),
        ("유형자산의 처분", "inflow"),
        ("차입금의 차입(상환)", "outflow"),
        ("배당금의 지급", "outflow"),
    ]
    for label, expected in cases:
        category, direction = extractor.classify_row({
            "sj_div": "CF", "account_id": "-표준계정코드 미사용-", "account_nm": label,
        })
        assert category in extractor.GOVERNED_ACCOUNTS
        assert direction == expected
    assert extractor.classify_row({
        "sj_div": "CF", "account_id": "dart_AdjustmentsForAssetsLiabilitiesOfOperatingActivities",
        "account_nm": "영업활동으로 인한 자산부채의 변동",
    }) == ("working_capital_change", "filed")
    assert extractor.classify_row({
        "sj_div": "CF", "account_id": "dart_RepaymentsOfLongTermBorrowings",
        "account_nm": "장기차입금의 증가(감소)",
    }) == ("borrowings_proceeds_repayment", "outflow")
    assert extractor.classify_row({
        "sj_div": "CF", "account_id": "ifrs-full_DividendsPaidClassifiedAsFinancingActivities",
        "account_nm": "현금배당",
    }) == ("dividends_paid", "outflow")


def test_items3d_corrected_gross_section_gate_allows_gross_inflows_and_outflows():
    audit = _load(
        "items3d_audit",
        ROOT / "scripts/review/audit_items3d_cash_flow_20261123.py",
    )
    row = {
        "category": "borrowings_proceeds_repayment",
        "raw_file": str(ROOT / "tests/fixtures/does-not-exist.json.gz"),
        "key": {"account_id": "proceeds", "label": "차입금의 차입"},
    }
    # The production gate is exercised with a patched raw reader: proceeds
    # and repayments are both part of gross section size, not a net cap.
    audit.read_raw = lambda _: [
        {"sj_div": "CF", "account_id": audit.SECTION_TOTAL_IDS["financing"], "thstrm_amount": "-20"},
        {"sj_div": "CF", "account_id": "proceeds", "account_nm": "차입금의 차입", "thstrm_amount": "100"},
        {"sj_div": "CF", "account_id": "repayment", "account_nm": "차입금의 상환", "thstrm_amount": "-80"},
    ]
    row.update({"amount_raw": 100})
    result = audit.gross_section_gate(row)
    assert result["pass"] and result["gross_section_size"] == 180


def test_cashflow_detail_endpoint_is_read_only_and_period_filterable(monkeypatch):
    # HEAD intentionally omits optional routers in this isolated clone.
    from fastapi import APIRouter
    for module_name in ("routes.stockeasy_metrics_api", "routes.energy_outlook", "routes.semiconductor_memory"):
        optional_router = types.ModuleType(module_name)
        optional_router.router = APIRouter()
        monkeypatch.setitem(sys.modules, module_name, optional_router)
    main = _load("items3_main_endpoint", ROOT / "main.py")

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE cash_flow_detail (
        stock_code TEXT, year INTEGER, quarter INTEGER, report_type TEXT,
        account_id TEXT, label TEXT, amount_ytd REAL, amount_3m REAL,
        rcept_no TEXT, source TEXT, amount_raw REAL, amount_cash_effect REAL,
        amount_raw_3m REAL, amount_cash_effect_3m REAL, category TEXT, direction TEXT
    )""")
    conn.execute(
        "INSERT INTO cash_flow_detail VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("000001", 2025, 2, "CFS", "a", "유형자산의 취득", 30, 20, "r1", "dart_cf_raw", 30, -30, 20, -20, "ppe_acquisition_disposal", "outflow"),
    )
    conn.commit()
    monkeypatch.setattr(main, "connect_primary_db", lambda *args, **kwargs: conn)
    rows = main.get_cashflow_detail("000001", report_type="CFS", year=2025, quarter=2)
    assert rows == [{
        "stock_code": "000001", "year": 2025, "quarter": 2, "report_type": "CFS",
        "account_id": "a", "label": "유형자산의 취득", "amount_ytd": 30.0,
        "amount_3m": 20.0, "rcept_no": "r1", "source": "dart_cf_raw",
        "amount_raw": 30.0, "amount_cash_effect": -30.0,
        "amount_raw_3m": 20.0, "amount_cash_effect_3m": -20.0,
        "category": "ppe_acquisition_disposal", "direction": "outflow",
    }]
    conn.close()

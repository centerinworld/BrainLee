"""data_collector.collect_fundamentals: DART key for the API call / raw file, fiscal key for financial_data.

Convention (docs/FINANCIAL_STATEMENTS.md section 2-7, fin_norm 3c70e19):
  * raw files under data_raw/dart_fnltt are named by the DART key (bsns_year, report position);
  * financial_data rows are keyed by the fiscal key (fiscal_period.to_fiscal).
collect_fundamentals iterates DART keys (scheduler report_targets come from the report name / bsns_year).
Regression: it passed the DART key where a fiscal key was expected, so
  (a) _save_dart_raw_response converted again -> raw file named bsns_year-1 (008110 2023_1 held bsns_year 2024);
  (b) from_raw read dart_raw_path(DART key) -> the previous year's file / RAW_MISSING;
  (c) the ingest POST carried the DART year -> non-December Q1-Q3 rows under the wrong fiscal year.
"""
import gzip
import json

import pandas as pd
import pytest

import data_collector
import fin_norm

JUNE = "900006"   # June year-end fixture
MARCH = "900003"  # March year-end fixture


@pytest.fixture
def env(monkeypatch, tmp_path):
    months = {JUNE: 6, MARCH: 3}
    monkeypatch.setattr(fin_norm.fiscal_period, "fiscal_month", lambda code, conn=None: months.get(code, 12))
    monkeypatch.setattr(fin_norm.fiscal_period, "is_reit", lambda code, conn=None: False)
    monkeypatch.setattr(fin_norm, "RAW_DART", tmp_path)
    monkeypatch.setattr(data_collector, "_USE_RL", False)

    posted, exists_checked, currency_checked = [], [], []

    class Resp:
        def raise_for_status(self):
            return None

    def post(url, json=None, **kwargs):
        if url.endswith("/api/ingest/fundamentals"):
            posted.append(json)
        return Resp()

    monkeypatch.setattr(data_collector.httpx, "post", post)

    def source_currency(code, y, q, fs):
        # fin_truth reads raw by fiscal key; the file saved for this filing must be the one it finds.
        currency_checked.append((code, y, q, fs, fin_norm.dart_raw_path(code, y, q, fs).exists()))
        return "KRW"

    monkeypatch.setattr(data_collector.fin_truth, "source_currency", source_currency)
    return tmp_path, posted, exists_checked, currency_checked


class FakeDart:
    def __init__(self):
        self.calls = []

    def finstate_all(self, code, year, report, fs_div):
        self.calls.append((code, int(year), report, fs_div))
        return pd.DataFrame([
            {"rcept_no": "20990101000001", "bsns_year": str(year), "reprt_code": report,
             "sj_div": "IS", "account_id": "ifrs-full_Revenue", "account_nm": "매출액",
             "thstrm_amount": "1000"},
        ])


def _collector(exists_checked):
    obj = object.__new__(data_collector.DataCollector)
    obj.dart = FakeDart()
    obj.base_url = "http://test"
    obj._fn_collected = set()
    obj._get_latest_disclosed_quarter = lambda: (2026, 3)

    def financial_exists(code, year, quarter, is_annual=None, data_source="dart"):
        exists_checked.append((code, year, quarter, is_annual))
        return False

    obj._financial_exists = financial_exists
    return obj


def _raw_files(root, code):
    return sorted(p.name for p in (root / code).glob("*.json.gz"))


def _raw_header(root, code, name):
    rows = json.loads(gzip.decompress((root / code / name).read_bytes()))
    return rows[0]["bsns_year"], rows[0]["reprt_code"]


def test_june_year_end_raw_name_is_dart_key_and_ingest_is_fiscal(env):
    root, posted, exists_checked, currency_checked = env
    obj = _collector(exists_checked)
    # DART (2024, 1Q) = 2024-07~09 = fiscal 2025 Q1 (shifted).
    # Q3 of a June year-end ends in March of the fiscal year -> DART (2024, 3Q) = 2024-01~03 = fiscal 2024 Q3 (control).
    obj.collect_fundamentals(JUNE, latest_only=True, report_targets=[(2024, "11013"), (2024, "11014")])

    assert {(c[1], c[2]) for c in obj.dart.calls} == {(2024, "11013"), (2024, "11014")}
    assert _raw_files(root, JUNE) == ["2024_1_CFS.json.gz", "2024_1_OFS.json.gz",
                                      "2024_3_CFS.json.gz", "2024_3_OFS.json.gz"]
    for name in _raw_files(root, JUNE):
        assert _raw_header(root, JUNE, name)[0] == name.split("_")[0]   # raw filename year == bsns_year
    got = {(p["year"], p["quarter"], p["report_type"]) for p in posted}
    assert got == {(2025, 1, "CFS"), (2025, 1, "OFS"), (2024, 3, "CFS"), (2024, 3, "OFS")}
    assert {(y, q) for _, y, q, _ in exists_checked} == {(2025, 1), (2024, 3)}
    assert currency_checked and all(c[4] for c in currency_checked)


def test_march_year_end_raw_name_is_dart_key_and_ingest_is_fiscal(env):
    root, posted, exists_checked, currency_checked = env
    obj = _collector(exists_checked)
    # DART (2025, 반기) = 2025-07~09 = fiscal 2026 Q2; annual (2025, 사업) = fiscal 2025 (q4, unchanged).
    obj.collect_fundamentals(MARCH, latest_only=False, report_targets=[(2025, "11012"), (2025, "11011")])

    assert _raw_files(root, MARCH) == ["2025_2_CFS.json.gz", "2025_2_OFS.json.gz",
                                       "2025_4_CFS.json.gz", "2025_4_OFS.json.gz"]
    for name in _raw_files(root, MARCH):
        assert _raw_header(root, MARCH, name)[0] == "2025"
    got = {(p["year"], p["quarter"], p["is_annual"], p["report_type"]) for p in posted}
    assert got == {(2026, 2, False, "CFS"), (2026, 2, False, "OFS"),
                   (2025, 4, True, "CFS"), (2025, 4, True, "OFS")}
    assert currency_checked and all(c[4] for c in currency_checked)


def test_from_raw_reads_dart_key_file_and_plans_fiscal_key(env):
    root, posted, exists_checked, _ = env
    d = root / JUNE
    d.mkdir(parents=True)
    rows = [{"bsns_year": "2024", "reprt_code": "11013", "account_id": "x"}]
    (d / "2024_1_CFS.json.gz").write_bytes(gzip.compress(json.dumps(rows).encode()))
    # a decoy at the double-converted name must not be read
    (d / "2023_1_OFS.json.gz").write_bytes(gzip.compress(json.dumps([{"bsns_year": "2023"}]).encode()))
    obj = _collector(exists_checked)
    obj.dart = None
    plan = obj.collect_fundamentals(JUNE, dry_run=True, from_raw=True, raw_year=2024, raw_quarter=1)
    assert [(p["year"], p["quarter"], p["dart_year"], p["dart_quarter"], p["report_type"]) for p in plan] == \
        [(2025, 1, 2024, 1, "CFS")]
    assert exists_checked == [(JUNE, 2025, 1, False)]
    assert posted == []


def test_fiscal_key_raw_writer_converts_once(env):
    root, *_ = env
    # quarter_catchup passes the fiscal key: fiscal 2025 Q1 of a June filer is DART 2024_1.
    assert data_collector.DataCollector._save_dart_raw_response(JUNE, 2025, 1, "CFS", [{"a": 1}])
    assert _raw_files(root, JUNE) == ["2024_1_CFS.json.gz"]
    assert not data_collector.DataCollector._save_dart_raw_response_by_dart_key(JUNE, 2024, 1, "CFS", [{"a": 2}])


def test_main_collect_dart_to_db_exists_check_and_write_use_fiscal_key(env, monkeypatch):
    """main._collect_dart_to_db already wrote the fiscal key; its skip check must use the same key."""
    import sys
    import types
    try:
        import main
    except ImportError as exc:  # main.py imports runtime-only modules absent from a bare clone
        pytest.skip(f"main not importable here: {exc}")

    checked, written = [], []

    class Query:
        def filter(self, *conds):
            vals = {c.left.key: getattr(c.right, "value", None) for c in conds}
            if "data_source" in vals:   # the per-report skip check (Q4 derivation queries are annual-year keyed)
                checked.append((vals["year"], vals["quarter"]))
            return self

        def first(self):
            return None

    class DB:
        def query(self, _model):
            return Query()

    fake = types.ModuleType("dart_key_manager")
    fake.RotatingOpenDartReader = FakeDart
    monkeypatch.setitem(sys.modules, "dart_key_manager", fake)
    monkeypatch.setattr(main, "_get_latest_disclosed_quarter", lambda: (2025, 1))
    monkeypatch.setattr(main.crud, "upsert_financial_data", lambda db, fin: written.append((fin.year, fin.quarter)))
    main._collect_dart_to_db(MARCH, DB(), latest_only=True)
    # latest_only -> DART years 2025, 2024 up to (2025, 1Q). DART (2025, 1Q) = fiscal 2026 Q1.
    assert checked == written
    assert sorted(checked) == [(2024, 4), (2025, 1), (2025, 2), (2025, 3), (2026, 1)]

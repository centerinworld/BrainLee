import gzip
import importlib.util
import json
import time
from pathlib import Path


ROOT = Path(__file__).parents[1]
SPEC = importlib.util.spec_from_file_location(
    "daum_finance", ROOT / "scripts/review/fetch_daum_finance_20261122.py"
)
MOD = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
SPEC.loader.exec_module(MOD)
MOD.fp._CACHE = {"at": time.time(), "map": {"005930": 12, "084440": 9}, "reit": set()}


def fixture(name):
    return json.loads((ROOT / "tests/fixtures/daum" / f"{name}.json").read_text())


def test_parser_maps_quarter_and_annual_values_without_faking_parent_ni():
    rows = MOD.parse("005930", fixture("actual_005930"))
    assert ("005930", 2026, 3, "202609", False, 195253209000000.0,
            107440482000000.0, 75136138000000.0, None, "KRW") in rows
    assert ("005930", 2025, 0, "202512", False, 333605938000000.0,
            43601051000000.0, 45206805000000.0, None, "KRW") in rows


def test_parser_preserves_estimate_marker_and_explicit_parent_value():
    row = MOD.parse("005930", fixture("estimate"))[0]
    assert row[1:5] == (2027, 1, "202703", True)
    assert row[8] == 8900000000000.0


def test_parser_uses_fin_norm_for_non_december_fiscal_year():
    rows = MOD.parse("084440", fixture("non_december_084440"))
    assert ("084440", 2026, 1, "202512", False, 1000000000.0,
            100000000.0, 50000000.0, None, "KRW") in rows
    assert ("084440", 2025, 0, "202509", False, 4000000000.0,
            400000000.0, 200000000.0, None, "KRW") in rows


def test_saved_http_captures_all_normalize_to_rows():
    captures = Path(
        "/Volumes/Realtek_NVME/stock_dashboard/runtime/research_outputs/plan_20261120/"
        "FIELDGAP2/captures/daum_http_20261122"
    )
    for code in ("005930", "000660", "035420", "035720", "005380"):
        payload = json.loads(gzip.decompress((captures / f"{code}.json.gz").read_bytes()))
        rows = MOD.parse(code, payload)
        assert rows, code
        assert {row[3] for row in rows} >= {"202512", "202609"}


def test_period_key_accepts_daum_date_shapes():
    assert MOD._period_key("2026-09-01") == "202609"
    assert MOD._period_key("2026.09.01T00:00:00") == "202609"
    assert MOD._period_key("2026/9/1") == "202609"


def test_same_day_raw_is_reused_without_network(monkeypatch, tmp_path):
    day = "20261122"
    monkeypatch.setattr(MOD, "RAW", tmp_path)
    payload = fixture("actual_005930")
    quarter_path, annual_path = MOD._paths("005930", day)
    quarter_path.parent.mkdir(parents=True)
    quarter_path.write_bytes(gzip.compress(json.dumps(payload).encode()))

    class NoNetwork:
        def get(self, *args, **kwargs):
            raise AssertionError("network must not be used when same-day raw exists")

    got, network_used = MOD.fetch("005930", day, NoNetwork())
    assert got == payload
    assert network_used is False
    assert annual_path.exists()

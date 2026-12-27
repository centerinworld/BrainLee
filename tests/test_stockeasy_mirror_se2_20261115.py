import importlib.util
import json
import sqlite3
from types import SimpleNamespace
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


def load_script(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


snapshot = load_script("stockeasy_1520_snapshot_se2", "scripts/ops/stockeasy_1520_snapshot.py")
mirror = load_script("check_stockeasy_mirror_se2", "scripts/ops/check_stockeasy_mirror.py")


def _report(out_dir):
    """점검 스크립트는 실행한 날짜로 저장한다(history.jsonl 제외 json 1개)."""
    [path] = out_dir.glob("*.json")
    return path


def test_snapshot_reads_etf_code_from_raw_json_not_missing_column():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE stockeasy_trade_history (strategy TEXT, raw_json TEXT)")
    conn.execute("INSERT INTO stockeasy_trade_history VALUES (?, ?)", ("momentum", json.dumps({"etf_code": "069500"})))

    assert snapshot.load_trade_etf_codes(conn) == {"069500"}


def test_snapshot_schema_mismatch_fails_closed_without_etf_code_query():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE stockeasy_trade_history (strategy TEXT, etf_code TEXT)")

    with pytest.raises(snapshot.SchemaIncompatibleError, match="raw_json"):
        snapshot.load_trade_etf_codes(conn)


def test_duplicate_sell_uses_real_created_at_column_and_entry_identity():
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE peak_trade (strategy TEXT, stock_code TEXT, holding_id INTEGER, "
        "tx_type TEXT, created_at TEXT)"
    )
    conn.executemany(
        "INSERT INTO peak_trade VALUES (?, ?, ?, ?, ?)",
        [
            ("peak", "005930", 10, "sell", "2026-11-15 10:00:00"),
            ("peak", "005930", 10, "sell", "2026-11-16 10:05:00"),
            ("peak", "005930", 11, "sell", "2026-11-15 10:06:00"),
        ],
    )

    result, status, time_col = mirror.duplicate_sell_measurement(conn)

    assert result == {
        "dup_by_holding_id": {"peak": 1},
        "dup_legacy_no_holding_id": {},
        "total": {"peak": 1},
        "holding_quantity_mode": "count_fallback",
    }
    assert status == "measured"
    assert time_col == "created_at"


def test_missing_trade_time_is_not_measurable():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE peak_trade (strategy TEXT, stock_code TEXT, tx_type TEXT)")

    result, status, time_col = mirror.duplicate_sell_measurement(conn)

    assert result is None
    assert status == "not_measurable"
    assert time_col is None


def test_legacy_null_holding_id_two_holdings_same_stock_day_is_not_duplicate():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE peak_trade (strategy TEXT, stock_name TEXT, holding_id INTEGER, tx_type TEXT, created_at TEXT)")
    conn.execute("CREATE TABLE peak_holding (id INTEGER, strategy TEXT, stock_name TEXT, sold_at TEXT)")
    conn.executemany("INSERT INTO peak_holding VALUES (?, ?, ?, ?)", [
        (92, "peak", "한화", "2026-11-15 15:00:00"),
        (96, "peak", "한화", "2026-11-15 15:01:00"),
    ])
    conn.executemany("INSERT INTO peak_trade VALUES (?, ?, ?, ?, ?)", [
        ("peak", "한화", None, "sell", "2026-11-15 15:02:00"),
        ("peak", "한화", None, "sell", "2026-11-15 15:03:00"),
    ])
    result, status, _ = mirror.duplicate_sell_measurement(conn)
    assert status == "measured"
    assert result["dup_legacy_no_holding_id"] == {}
    assert result["total"] == {}


def test_legacy_null_holding_id_single_without_matching_holding_does_not_count():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE peak_trade (strategy TEXT, stock_name TEXT, holding_id INTEGER, tx_type TEXT, created_at TEXT)")
    conn.execute("CREATE TABLE peak_holding (id INTEGER, strategy TEXT, stock_name TEXT, sold_at TEXT)")
    conn.execute("INSERT INTO peak_trade VALUES (?, ?, ?, ?, ?)", ("peak", "없는종목", None, "sell", "2026-11-15 15:02:00"))
    result, status, _ = mirror.duplicate_sell_measurement(conn)
    assert status == "measured"
    assert result["dup_by_holding_id"] == {}
    assert result["dup_legacy_no_holding_id"] == {}
    assert result["total"] == {}


def test_legacy_null_holding_id_two_without_matching_holding_counts_one():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE peak_trade (strategy TEXT, stock_name TEXT, holding_id INTEGER, tx_type TEXT, created_at TEXT)")
    conn.execute("CREATE TABLE peak_holding (id INTEGER, strategy TEXT, stock_name TEXT, sold_at TEXT)")
    conn.executemany("INSERT INTO peak_trade VALUES (?, ?, ?, ?, ?)", [
        ("peak", "없는종목", None, "sell", "2026-11-15 15:02:00"),
        ("peak", "없는종목", None, "sell", "2026-11-15 15:03:00"),
    ])
    result, status, _ = mirror.duplicate_sell_measurement(conn)
    assert status == "measured"
    assert result["dup_legacy_no_holding_id"] == {"peak": 1}
    assert result["total"] == {"peak": 1}


def test_holding_id_sell_twice_is_one_duplicate():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE peak_trade (strategy TEXT, stock_code TEXT, holding_id INTEGER, tx_type TEXT, created_at TEXT)")
    conn.execute("CREATE TABLE peak_holding (id INTEGER, strategy TEXT, stock_code TEXT, sold_at TEXT)")
    conn.executemany("INSERT INTO peak_trade VALUES (?, ?, ?, ?, ?)", [
        ("peak", "005930", 10, "sell", "2026-11-14 15:02:00"),
        ("peak", "005930", 10, "sell", "2026-11-15 15:03:00"),
    ])
    result, status, _ = mirror.duplicate_sell_measurement(conn)
    assert status == "measured"
    assert result["dup_by_holding_id"] == {"peak": 1}
    assert result["total"] == {"peak": 1}


def test_snapshot_invalid_json_reports_row_id():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE stockeasy_trade_history (raw_json TEXT)")
    conn.execute("INSERT INTO stockeasy_trade_history VALUES (?)", ("{bad",))
    with pytest.raises(snapshot.SchemaIncompatibleError, match=r"row id 1"):
        snapshot.load_trade_etf_codes(conn)


def test_site_failure_is_not_measurable_and_does_not_fill_zero(tmp_path, monkeypatch):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE peak_holding (stock_code TEXT, stock_name TEXT, buy_price REAL, source_price REAL, strategy TEXT, is_active INTEGER)")
    conn.execute("CREATE TABLE peak_trade (strategy TEXT, stock_code TEXT, holding_id INTEGER, tx_type TEXT, created_at TEXT)")
    conn.execute("CREATE TABLE virtual_guard_log (strategy TEXT, guard TEXT, decision TEXT, logged_at TEXT)")
    monkeypatch.setattr(mirror, "connect_primary_db", lambda readonly=True: conn)
    monkeypatch.setattr(mirror, "fetch_strategy_api", lambda _strategy: None)
    monkeypatch.setattr(mirror, "OUT", tmp_path)

    mirror.main()
    payload = json.loads(_report(tmp_path).read_text())

    assert all(v["measurement_status"] == "not_measurable" for v in payload["strategies"].values())
    assert all(v["source_gap_pct"] is None for v in payload["strategies"].values())


def test_tx_at_precedes_created_at_and_reports_created_at_fallback(tmp_path, monkeypatch):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE peak_trade (strategy TEXT, stock_code TEXT, tx_type TEXT, tx_at TEXT, created_at TEXT)")
    conn.execute("CREATE TABLE peak_holding (stock_code TEXT, stock_name TEXT, buy_price REAL, source_price REAL, strategy TEXT, is_active INTEGER)")
    conn.execute("CREATE TABLE virtual_guard_log (strategy TEXT, guard TEXT, decision TEXT, logged_at TEXT)")
    conn.executemany("INSERT INTO peak_trade VALUES (?, ?, ?, ?, ?)", [
        ("peak", "005930", "sell", "2026-11-15 02:03:00", "2026-11-14 17:03:22"),
        ("peak", "000660", "sell", None, "2026-11-15 10:00:00"),
    ])
    monkeypatch.setattr(mirror, "connect_primary_db", lambda readonly=True: conn)
    monkeypatch.setattr(mirror, "fetch_strategy_api", lambda _strategy: {"holdings": []})
    monkeypatch.setattr(mirror, "OUT", tmp_path)
    mirror.main()
    payload = json.loads(_report(tmp_path).read_text())
    assert payload["dup_sells_time_column"] == "tx_at"
    assert payload["dup_sells_time_fallback_rows"] == 1


def test_legacy_schema_without_holding_id_uses_all_trade_rows():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE peak_trade (strategy TEXT, stock_name TEXT, tx_type TEXT, tx_at TEXT)")
    conn.execute("CREATE TABLE peak_holding (id INTEGER, strategy TEXT, stock_name TEXT, sold_at TEXT)")
    conn.executemany("INSERT INTO peak_trade VALUES (?, ?, ?, ?)", [
        ("peak", "한화", "sell", "2026-11-15 15:02:00"),
        ("peak", "한화", "sell", "2026-11-15 15:03:00"),
    ])
    result, status, _ = mirror.duplicate_sell_measurement(conn)
    assert status == "measured"
    assert result["dup_legacy_no_holding_id"] == {"peak": 1}


def test_missing_site_buy_price_is_not_measurable_not_zero(tmp_path, monkeypatch):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE peak_holding (stock_code TEXT, stock_name TEXT, buy_price REAL, source_price REAL, strategy TEXT, is_active INTEGER)")
    conn.execute("CREATE TABLE peak_trade (strategy TEXT, stock_code TEXT, tx_type TEXT, created_at TEXT)")
    conn.execute("CREATE TABLE virtual_guard_log (strategy TEXT, guard TEXT, decision TEXT, logged_at TEXT)")
    conn.execute("INSERT INTO peak_holding VALUES ('005930', '삼성전자', 100, NULL, 'peak', 1)")
    monkeypatch.setattr(mirror, "connect_primary_db", lambda readonly=True: conn)
    monkeypatch.setattr(mirror, "fetch_strategy_api", lambda _strategy: {"holdings": [{"stock_code": "005930", "name": "삼성전자", "buy_price": None}]})
    monkeypatch.setattr(mirror, "OUT", tmp_path)
    mirror.main()
    payload = json.loads(_report(tmp_path).read_text())
    item = payload["strategies"]["peak"]
    assert item["entry_gap_pct"] == []
    assert item["source_gap_pct"] == []
    assert item["not_measurable_holdings"] == ["005930"]
    assert item["source_parity_pct"] is None
    assert item["match_100"] is False


def test_zero_site_buy_price_is_not_measurable_not_divided(tmp_path, monkeypatch):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE peak_holding (stock_code TEXT, stock_name TEXT, buy_price REAL, source_price REAL, strategy TEXT, is_active INTEGER)")
    conn.execute("CREATE TABLE peak_trade (strategy TEXT, stock_code TEXT, tx_type TEXT, created_at TEXT)")
    conn.execute("CREATE TABLE virtual_guard_log (strategy TEXT, guard TEXT, decision TEXT, logged_at TEXT)")
    conn.execute("INSERT INTO peak_holding VALUES ('005930', '삼성전자', 100, 100, 'peak', 1)")
    monkeypatch.setattr(mirror, "connect_primary_db", lambda readonly=True: conn)
    monkeypatch.setattr(mirror, "fetch_strategy_api", lambda _strategy: {
        "holdings": [{"stock_code": "005930", "name": "삼성전자", "buy_price": 0}]
    })
    monkeypatch.setattr(mirror, "OUT", tmp_path)
    mirror.main()
    item = json.loads(_report(tmp_path).read_text())["strategies"]["peak"]
    assert item["not_measurable_holdings"] == ["005930"]
    assert item["entry_gap_pct"] == []
    assert item["source_gap_pct"] == []
    assert item["match_100"] is False


def test_empty_success_snapshots_do_not_sell_but_site_sell_history_confirms(monkeypatch):
    import peak_monitor as peak

    key = "value_mirror"
    peak._EXIT_MISS_COUNTS.clear()
    calls = []

    def fake_get(path):
        if path.startswith("/api/trend/holdings"):
            return [{"stock_name": "한화", "is_active": 1, "buy_price": 1000, "current_price": 900, "quantity": 1}]
        if path == "/api/trend/performance":
            return {"strategies": {key: {"cash": 1_000_000}}}
        return None

    def fake_post(path, payload):
        calls.append((path, payload))
        return {"status": "ok"}

    monkeypatch.setattr(peak, "api_get", fake_get)
    monkeypatch.setattr(peak, "api_post", fake_post)
    monkeypatch.setattr(peak, "api_post_background", lambda *_args: None)

    first = peak.sync_mirror("value", [], [], "2026-10-19 23:01", source_quality="empty_success")
    second = peak.sync_mirror("value", [], [], "2026-10-19 23:11", source_quality="empty_success")
    assert first["sold"] == second["sold"] == 0
    assert peak._EXIT_MISS_COUNTS == {}

    confirmed = peak.sync_mirror(
        "value", [], [{"name": "한화", "sell_price": 850}],
        "2026-10-19 23:21", source_quality="empty_success",
    )
    assert confirmed["sold"] == 1
    assert [path for path, _ in calls] == ["/api/trend/sell"]


@pytest.mark.parametrize(
    ("source_price", "expected_parity", "expected_match"),
    [(100.4, 100.0, True), (100.6, 0.0, False)],
)
def test_match_100_requires_holdings_and_source_parity_with_half_percent_tolerance(
    source_price, expected_parity, expected_match, tmp_path, monkeypatch
):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE peak_holding (stock_code TEXT, stock_name TEXT, buy_price REAL, source_price REAL, strategy TEXT, is_active INTEGER)")
    conn.execute("CREATE TABLE peak_trade (strategy TEXT, stock_code TEXT, tx_type TEXT, created_at TEXT)")
    conn.execute("CREATE TABLE virtual_guard_log (strategy TEXT, guard TEXT, decision TEXT, logged_at TEXT)")
    conn.execute("INSERT INTO peak_holding VALUES ('005930', '삼성전자', 100, ?, 'peak', 1)", (source_price,))
    monkeypatch.setattr(mirror, "connect_primary_db", lambda readonly=True: conn)
    monkeypatch.setattr(mirror, "fetch_strategy_api", lambda _strategy: {
        "holdings": [{"stock_code": "005930", "name": "삼성전자", "buy_price": 100}]
    })
    monkeypatch.setattr(mirror, "OUT", tmp_path)

    mirror.main()
    item = json.loads(_report(tmp_path).read_text())["strategies"]["peak"]
    assert item["match_pct_holdings"] == 100.0
    assert item["source_parity_pct"] == expected_parity
    assert item["match_100"] is expected_match
    assert item["execution_gap_pct"] == item["entry_gap_pct"]


def test_quantity_aware_duplicate_detection_only_exceeds_holding_quantity():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE peak_trade (strategy TEXT, stock_code TEXT, holding_id INTEGER, tx_type TEXT, tx_at TEXT, quantity REAL)")
    conn.execute("CREATE TABLE peak_holding (id INTEGER, strategy TEXT, stock_code TEXT, sold_at TEXT, quantity REAL)")
    conn.executemany("INSERT INTO peak_trade VALUES (?, ?, ?, ?, ?, ?)", [
        ("peak", "005930", 10, "sell", "2026-11-15 10:00:00", 50),
        ("peak", "005930", 10, "sell", "2026-11-15 10:01:00", 50),
        ("peak", "000660", 11, "sell", "2026-11-15 10:00:00", 60),
        ("peak", "000660", 11, "sell", "2026-11-15 10:01:00", 50),
    ])
    conn.executemany("INSERT INTO peak_holding VALUES (?, ?, ?, ?, ?)", [
        (10, "peak", "005930", "2026-11-15 10:02:00", 100),
        (11, "peak", "000660", "2026-11-15 10:02:00", 100),
    ])
    result, _, _ = mirror.duplicate_sell_measurement(conn)
    assert result["holding_quantity_mode"] == "quantity_aware"
    assert result["dup_by_holding_id"] == {"peak": 1}


def test_route_empty_and_positive_dup_sells(tmp_path, monkeypatch):
    import routes.paper_trading as route
    monkeypatch.setattr(route, "MIRROR_AUDIT_DIR", tmp_path)
    strategies = {k: {"site_ok": True, "match_pct": 100.0, "source_gap_pct": []} for k in ("peak_mirror", "momentum_mirror", "value_mirror", "momentum_v2_mirror")}
    (tmp_path / "empty.json").write_text(json.dumps({"strategies": strategies, "dup_sells": {}}))
    assert route.stockeasy_mirror_status()["status"] == "healthy"
    (tmp_path / "positive.json").write_text(json.dumps({"strategies": {}, "dup_sells": {"peak": 2}}))
    assert route.stockeasy_mirror_status()["status"] == "attention"


def test_route_surfaces_match_100_and_uses_half_percent_health_gate(tmp_path, monkeypatch):
    import routes.paper_trading as route
    monkeypatch.setattr(route, "MIRROR_AUDIT_DIR", tmp_path)
    strategies = {
        k: {"site_ok": True, "match_pct": 100.0, "match_pct_holdings": 100.0,
            "source_parity_pct": 100.0, "match_100": True, "source_gap_pct": [0.4]}
        for k in ("peak_mirror", "momentum_mirror", "value_mirror", "momentum_v2_mirror")
    }
    (tmp_path / "new.json").write_text(json.dumps({"strategies": strategies, "dup_sells": {}}))
    result = route.stockeasy_mirror_status()
    assert result["status"] == "healthy"
    assert all(row["match_100"] for row in result["rows"])


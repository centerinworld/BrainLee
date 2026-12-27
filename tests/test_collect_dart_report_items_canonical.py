import copy
import json
import sqlite3
from pathlib import Path

import scripts.collect_dart_report_items as collector


FIXTURE = Path(__file__).parent / "fixtures" / "dart_900100_2026_11014_cfs.json"


class FakeDartClient:
    exhausted = False

    def __init__(self, payload):
        self.payload = payload

    def get_json(self, endpoint, params):
        return self.payload


def collect(payload, fs_div="CFS"):
    conn = sqlite3.connect(":memory:")
    collector.init_tables(conn)
    saved = collector.collect_for_stock(
        conn, FakeDartClient(payload), "900100", "corp", [2026], ["11014"], [fs_div], set(), force=True
    )
    return conn, saved


def test_collect_for_stock_skips_usd_fixture_without_saving_krw_amounts(capsys):
    payload = json.loads(FIXTURE.read_text())
    conn, saved = collect(payload)

    assert saved == 0
    assert conn.execute("SELECT COUNT(*) FROM dart_report_items_quarterly").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM dart_bs_items").fetchone()[0] == 0
    assert conn.execute("SELECT status FROM dart_report_item_collection_log").fetchone()[0] == "skipped_non_krw"
    assert "non-KRW currency=USD" in capsys.readouterr().out


def test_collect_for_stock_uses_preferred_core_rules_for_krw():
    payload = copy.deepcopy(json.loads(FIXTURE.read_text()))
    for row in payload["list"]:
        row["currency"] = "KRW"

    conn, saved = collect(payload, fs_div="CFS")
    rows = conn.execute(
        "SELECT metric_name, value FROM dart_report_items_quarterly ORDER BY metric_name"
    ).fetchall()

    assert saved == 11
    assert collector.core_rules("OFS")[2].account_ids[0] == "ifrs-full_ProfitLoss"
    core = {name: value for name, value in rows if name in {"net_income", "operating_profit", "revenue"}}
    assert core == {
        "net_income": -4125245.0,
        "operating_profit": -1102377.0,
        "revenue": 1356211.0,
    }

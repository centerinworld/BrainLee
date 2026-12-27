import sqlite3
from pathlib import Path

import pytest

from collectors import dram_spot_collector as collector
from collectors.dram_spot_collector import (
    DRAM_SOURCE_URL,
    NAND_SOURCE_URL,
    parse_spot_html,
    upsert_memory_price_rows,
)


FIXTURES = Path(__file__).resolve().parents[1] / "research_outputs" / "trendforce_samples"


def test_trendforce_fixtures_parse_spot_tables_and_numeric_arrows():
    dram_date, dram = parse_spot_html(
        (FIXTURES / "dram_spot.html").read_text(encoding="utf-8"), "dram", DRAM_SOURCE_URL
    )
    nand_date, nand = parse_spot_html(
        (FIXTURES / "flash_spot.html").read_text(encoding="utf-8"), "nand", NAND_SOURCE_URL
    )

    assert dram_date == "2026-11-20"
    assert nand_date == "2026-11-09"
    assert len(dram) == 19
    assert len(nand) == 10
    ddr4 = next(row for row in dram if row["item"] == "DDR4 16Gb (2Gx8) 3200")
    assert ddr4["session_avg"] == 78.625
    assert ddr4["session_change_pct"] == -0.16
    assert next(row for row in dram if row["item"].startswith("DDR5 16Gb"))["session_change_pct"] == 0.0
    assert next(row for row in nand if row["item"] == "TLC 512Gb")["session_change_pct"] == -11.67


def test_memory_snapshot_upsert_is_idempotent_on_sqlite():
    conn = sqlite3.connect(":memory:")
    row = {
        "price_date": "2026-11-20", "market": "dram", "segment": "spot",
        "item": "DDR5 test", "daily_high": 2, "daily_low": 1,
        "session_high": 2, "session_low": 1, "session_avg": 1.5,
        "session_change_pct": 0.5, "source_url": "fixture://dram",
    }
    assert upsert_memory_price_rows(conn, [row], collected_at="2026-11-22T10:00:00") == 1
    row["session_avg"] = 1.75
    assert upsert_memory_price_rows(conn, [row], collected_at="2026-11-22T18:30:00") == 1
    assert conn.execute("SELECT COUNT(*) FROM memory_price_daily").fetchone()[0] == 1
    assert conn.execute("SELECT session_avg, collected_at FROM memory_price_daily").fetchone() == (1.75, "2026-11-22T18:30:00")


def test_missing_source_update_date_fails_closed():
    html = """
    <table><tr><th>Item</th><th>High</th><th>Low</th><th>Average</th></tr>
    <tr><td>DDR5 16Gb</td><td>2</td><td>1</td><td>1.5</td></tr></table>
    """
    with pytest.raises(ValueError, match="no source update date"):
        parse_spot_html(html, "dram", DRAM_SOURCE_URL)


def test_collection_records_and_raises_on_partial_market_failure(monkeypatch):
    pages = {
        "dram": (FIXTURES / "dram_spot.html").read_text(encoding="utf-8"),
        "nand": (FIXTURES / "flash_spot.html").read_text(encoding="utf-8"),
    }
    monkeypatch.setattr(collector, "_fetch_html", lambda url: pages["dram" if "dram" in url else "nand"])
    monkeypatch.setattr(collector, "_log", lambda *args, **kwargs: None)
    original = collector.parse_spot_html

    def fail_nand(html, market, source_url):
        if market == "nand":
            raise ValueError("fixture parse failure")
        return original(html, market, source_url)

    monkeypatch.setattr(collector, "parse_spot_html", fail_nand)
    with pytest.raises(collector.MemorySpotCollectionError, match="nand=parse"):
        collector.collect_memory_prices(mirror_legacy=False)


def test_failure_log_closes_connection_on_error(monkeypatch):
    class BrokenConnection:
        closed = False

        def execute(self, *args, **kwargs):
            raise RuntimeError("write failed")

        def close(self):
            self.closed = True

    conn = BrokenConnection()
    monkeypatch.setattr(collector, "connect_primary_db", lambda **kwargs: conn)
    collector._log("failed", 0, "test")
    assert conn.closed is True

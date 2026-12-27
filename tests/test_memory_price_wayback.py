from pathlib import Path
import json

import pytest

from scripts.ops import memory_price_wayback_backfill as backfill
from memory_price_datacenter import (
    DRAM_SPOT_WAYBACK_URL,
    NAND_CONTRACT_WAYBACK_URL,
    build_datacenter_payload,
    forward_estimate_band,
    interpolate_reported_points,
    parse_wayback_page,
)


FIXTURES = Path(__file__).resolve().parents[1] / "research_outputs" / "trendforce_samples" / "wayback"


def test_wayback_parser_reads_rdimm32_and_wafer_rows_from_saved_style_pages():
    dram_html = """
    <table>
      <tr><th>Item</th><th>Weekly High</th><th>Weekly Low</th><th>Session Average</th><th>Average Change</th></tr>
      <tr><td>DDR5 RDIMM 32GB 4800/5600</td><td>2120</td><td>1830</td><td>1950</td><td>▼ -3.70 %</td></tr>
    </table>
    """
    nand_html = """
    <h3>NAND Flash Wafer Contract Price</h3>
    <table>
      <tr><th>Item</th><th>Weekly High</th><th>Weekly Low</th><th>Session Average</th><th>Average Change</th></tr>
      <tr><td>512Gb TLC</td><td>19</td><td>12</td><td>14.267</td><td>▼ -11.67 %</td></tr>
      <tr><td>256Gb TLC</td><td>20</td><td>16.8</td><td>18.142</td><td>▼ -1.21 %</td></tr>
    </table>
    """
    dram = parse_wayback_page(dram_html, captured_at="2026-11-20T00:00:00Z", source_url=DRAM_SPOT_WAYBACK_URL)
    nand = parse_wayback_page(nand_html, captured_at="2026-11-19T00:00:00Z", source_url=NAND_CONTRACT_WAYBACK_URL)
    assert [(r["product"], r["session_avg"], r["source"]) for r in dram] == [
        ("ddr5_rdimm_32gb_spot", 1950.0, "wayback")
    ]
    assert {r["product"] for r in nand} == {"nand_wafer_tlc_512gb", "nand_wafer_tlc_256gb"}
    assert all(r["segment"] == "wafer_contract" for r in nand)


def test_saved_2025_flash_fixture_contains_parseable_wafer_history_rows():
    html = (FIXTURES / "trendforce_flash_2025.html").read_text(encoding="utf-8")
    rows = parse_wayback_page(html, captured_at="2025-04-01", source_url=NAND_CONTRACT_WAYBACK_URL)
    assert {r["product"] for r in rows} >= {"nand_wafer_tlc_512gb", "nand_wafer_tlc_256gb"}


def test_saved_layouts_use_source_last_update_and_stable_item_names():
    home_2020 = parse_wayback_page(
        (FIXTURES / "dramexchange_home_2020.html").read_text(encoding="utf-8"),
        captured_at="2020-02-20", source_url=backfill.DRAMEXCHANGE_HOME_WAYBACK_URL,
    )
    dram_2025 = parse_wayback_page(
        (FIXTURES / "trendforce_dram_2025.html").read_text(encoding="utf-8"),
        captured_at="2025-04-15", source_url=DRAM_SPOT_WAYBACK_URL,
    )
    assert {row["item"] for row in home_2020} == {"MLC 64Gb", "TLC 512Gb", "TLC 256Gb"}
    assert {row["price_date"] for row in home_2020} == {"2020-02-19"}
    assert {row["item"] for row in dram_2025} >= {"DDR5 16Gb (2Gx8) 4800/5600", "DDR4 16Gb (2Gx8) 3200"}
    assert all(row["price_date_source"] == "last_update" for row in dram_2025)


def test_retry_policy_uses_long_backoff_and_circuit_breaker_without_real_sleep():
    class Response:
        status_code = 503
        text = ""
        def raise_for_status(self):
            raise backfill.requests.HTTPError("busy")

    class Session:
        def get(self, *args, **kwargs):
            raise backfill.requests.ConnectionError("refused")

    sleeps = []
    limiter = backfill._PoliteRequester(
        Session(), min_interval=0, max_retries=6, sleep_fn=sleeps.append,
        monotonic_fn=lambda: 0, random_fn=lambda: 0,
        circuit_breaker_failures=3, circuit_breaker_pause=600,
    )
    with pytest.raises(backfill.requests.ConnectionError):
        limiter.get("https://example.test")
    assert 30.0 in sleeps and 60.0 in sleeps and 600.0 in sleeps


def test_staging_loader_and_gap_report_merge_without_database(tmp_path, capsys):
    path = tmp_path / "rows.csv"
    path.write_text(
        "price_date,market,segment,item,daily_high,daily_low,session_high,session_low,session_avg,session_change_pct,source_url,source\n"
        "2026-11-01,dram,spot,DDR5 16Gb (2Gx8) 4800/5600,,,,,1.0,,fixture://x,wayback\n"
        "2026-11-10,dram,spot,DDR5 16Gb (2Gx8) 4800/5600,,,,,2.0,,fixture://x,wayback\n",
        encoding="utf-8",
    )
    class UnavailableDB:
        def execute(self, *args, **kwargs):
            raise RuntimeError("offline")
    report = backfill.gap_report(staging_path=path, conn=UnavailableDB())
    assert report[0]["item"] == "DDR5 16Gb 4800/5600"
    assert report[0]["points"] == 2
    assert report[0]["largest_gaps_days"] == [9]
    assert json.loads(capsys.readouterr().out)[0]["points"] == 2


def test_interpolation_never_extrapolates_without_forecast_band():
    estimated = interpolate_reported_points([
        {"date": "2025-09-30", "value": 255},
        {"date": "2025-12-31", "value": 450},
        {"date": "2026-03-31", "value": 1135},
    ])
    assert estimated
    assert all("2025-09-30" < row["date"] < "2026-03-31" for row in estimated)
    assert not any(row["date"] > "2026-03-31" for row in estimated)

    forward = forward_estimate_band(
        start_date="2026-03-31", start_value=1135, end_date="2026-09-30", qoq_low=0.13, qoq_high=0.18,
        parameter_source="fixture: approved forecast band",
    )
    assert forward[-1]["date"] == "2026-09-30"
    assert all(row["estimate_low"] <= row["value"] <= row["estimate_high"] for row in forward)


def test_datacenter_payload_keeps_observed_reported_and_estimated_kinds_distinct():
    observed = [{
        "price_date": "2026-11-20", "market": "dram", "item": "DDR5 RDIMM 32GB 4800/5600",
        "session_avg": 1950.0, "session_change_pct": -3.7, "source": "wayback",
        "source_name": "Wayback snapshot", "source_url": DRAM_SPOT_WAYBACK_URL,
    }]
    refs = [
        {"date": "2025-09-30", "product": "server_ddr5_rdimm_64gb_contract", "price": 255.0,
         "kind": "reported", "source_name": "Report A", "source_url": "https://example.test/a", "confidence": "medium"},
        {"date": "2025-12-31", "product": "server_ddr5_rdimm_64gb_contract", "price": 450.0,
         "kind": "reported", "source_name": "Report B", "source_url": "https://example.test/b", "confidence": "medium"},
        {"date": "2026-03-31", "product": "server_ddr5_rdimm_64gb_contract", "price": 1135.0,
         "kind": "reported", "source_name": "Compensation price", "source_url": "https://example.test/c", "confidence": "high"},
        {"date": "2026-09-30", "product": "server_ddr5_rdimm_64gb_contract", "price": 1500.0,
         "kind": "forecast", "source_name": "Forecast", "source_url": "https://example.test/f", "confidence": "low",
         "qoq_low": 0.13, "qoq_high": 0.18, "band_source": "fixture: approved forecast band"},
    ]
    payload = build_datacenter_payload(observed, refs)
    spot = next(p for p in payload["products"] if p["product"] == "ddr5_rdimm_32gb_spot")
    contract = next(p for p in payload["products"] if p["product"] == "server_ddr5_rdimm_64gb_contract")
    assert {point["kind"] for point in spot["series"]} == {"observed"}
    assert {point["kind"] for point in contract["series"]} == {"reported", "forecast", "estimated"}
    assert any(point.get("basis") == "forecast_qoq_band" for point in contract["series"] if point["kind"] == "estimated")
    assert all(point["kind"] in {"observed", "reported", "forecast", "estimated"} for product in payload["products"] for point in product["series"])


def test_empty_datacenter_payload_has_no_placeholder_products():
    payload = build_datacenter_payload([], [])
    assert payload["products"] == []


def test_apply_requires_confirmation_ref_and_row_cap_and_audits_readback():
    row = {
        "price_date": "2026-11-20", "market": "dram", "segment": "spot", "item": "DDR5 RDIMM 32GB",
        "daily_high": 2.0, "daily_low": 1.0, "session_high": 2.0, "session_low": 1.0,
        "session_avg": 1.5, "session_change_pct": 0.2, "source_url": "fixture://wayback", "source": "wayback",
    }
    import sqlite3
    conn = sqlite3.connect(":memory:")
    with pytest.raises(ValueError, match="confirm-apply"):
        backfill.run([row], apply=True, approval_ref="test", conn=conn)
    with pytest.raises(ValueError, match="max-rows"):
        backfill.run([row], apply=True, confirm_apply=True, approval_ref="test", max_rows=0, conn=conn)
    assert backfill.run([row], apply=True, confirm_apply=True, approval_ref="test", conn=conn) == 1
    assert conn.execute("SELECT verification_status FROM memory_price_write_audit").fetchone()[0] == "verified"


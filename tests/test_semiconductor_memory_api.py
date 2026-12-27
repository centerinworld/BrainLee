import pytest

from routes.semiconductor_memory import build_memory_price_payload
from memory_price_datacenter import REFERENCE_SEED_ROWS


def _row(day, value, change=0.0):
    return {
        "price_date": day, "market": "dram", "segment": "spot", "item": "DDR5 test",
        "daily_high": value + 1, "daily_low": value - 1,
        "session_high": value + 1, "session_low": value - 1,
        "session_avg": value, "session_change_pct": change,
        "source_url": "fixture://dram",
    }


def test_api_shape_includes_history_and_honest_fallback_note():
    payload = build_memory_price_payload(
        [_row("2026-11-20", 60.667, 0.0)],
        dram_export_unit=[{"date": "2026-10-01", "value": 8.1}],
        memory_export_unit=[{"date": "2026-10-01", "value": 9.2}],
    )
    row = payload["dram"][0]
    assert payload["as_of"] == "2026-11-20"
    assert row["price"] == 60.667
    assert row["history_points"] == 1
    assert row["history"] == [{"date": "2026-11-20", "value": 60.667}]
    assert row["first_date"] == "2026-11-20"
    assert row["history_note"] == "일별 스냅샷을 2026-11-20 부터 누적 중"
    assert payload["proxy"]["dram_export_unit"] == [{"date": "2026-10-01", "value": 8.1}]


def test_api_shape_keeps_up_to_800_history_points():
    rows = [_row(f"2026-08-{(i % 31) + 1:02d}", float(i)) for i in range(100)]
    payload = build_memory_price_payload(rows)
    row = payload["dram"][0]
    assert row["history_points"] == 100
    assert len(row["history"]) == 100


def test_api_shape_canonicalizes_proven_aliases_and_exposes_numeric_gap_contract():
    rows = [
        {**_row("2026-01-01", 1.0), "item": "MLC 64Gb 8GBx8", "market": "nand"},
        {**_row("2026-01-04", 2.0), "item": "MLC 64Gb", "market": "nand"},
    ]
    payload = build_memory_price_payload(rows)
    row = payload["nand"][0]
    assert row["item"] == "MLC 64Gb"
    assert row["max_gap_days"] == 3
    assert row["gaps"] == row["history_gaps"]


def test_legacy_snapshot_provenance_is_unknown_and_sparse_history_is_exposed():
    rows = [_row("2026-11-01", 60.0), _row("2026-11-04", 61.0)]
    payload = build_memory_price_payload(rows)
    row = payload["dram"][0]
    assert row["source"] == "unknown"
    assert row["history_gap_count"] == 1
    assert row["history_gaps"] == [{
        "from": "2026-11-01", "to": "2026-11-04", "days_apart": 3,
        "missing_days": 2, "cadence_days": 1,
    }]
    assert row["sparse_history"] is True


def test_api_shape_exposes_datacenter_series_kinds_and_source_confidence():
    observed = [{
        "price_date": "2026-11-20", "market": "dram", "item": "DDR5 RDIMM 32GB 4800/5600",
        "session_avg": 1950.0, "session_change_pct": -3.7, "source": "wayback",
        "source_name": "Wayback", "source_url": "https://www.trendforce.com/price/dram/dram_spot",
    }]
    refs = [{
        "date": "2025-09-30", "product": "server_ddr5_rdimm_64gb_contract", "price": 255.0,
        "kind": "reported", "source_name": "Public report", "source_url": "https://example.test/report",
        "confidence": "medium", "note": "reported point",
    }, {
        "date": "2025-12-31", "product": "server_ddr5_rdimm_64gb_contract", "price": 450.0,
        "kind": "reported", "source_name": "Public report 2", "source_url": "https://example.test/report2",
        "confidence": "medium", "note": "reported point",
    }]
    payload = build_memory_price_payload(
        observed,
        datacenter_observed_rows=observed,
        reference_rows=refs,
    )
    datacenter = payload["datacenter"]
    spot = next(p for p in datacenter["products"] if p["product"] == "ddr5_rdimm_32gb_spot")
    contract = next(p for p in datacenter["products"] if p["product"] == "server_ddr5_rdimm_64gb_contract")
    assert spot["series"][0]["kind"] == "observed"
    assert {p["kind"] for p in contract["series"]} == {"reported", "estimated"}
    reported = next(p for p in contract["series"] if p["kind"] == "reported")
    assert reported["source_url"] == "https://example.test/report"
    assert reported["confidence"] == "medium"
    assert all(p["kind"] in {"observed", "reported", "estimated"} for product in datacenter["products"] for p in product["series"])


def test_contract_latest_never_uses_forecast_and_lists_it_separately():
    payload = build_memory_price_payload([], reference_rows=REFERENCE_SEED_ROWS)
    contract = next(p for p in payload["datacenter"]["products"] if p["product"] == "server_ddr5_rdimm_64gb_contract")

    assert contract["latest"] == 927
    assert contract["latest_date"] == "2026-03-31"
    assert contract["latest_kind"] in {"observed", "reported", "settled"}
    assert contract["change_pct"] == pytest.approx((927 - 450) / 450 * 100)
    assert [(row["date"], row["value"], row["kind"]) for row in contract["forecasts"]] == [
        ("2026-09-30", 1500, "forecast"),
    ]


def test_datacenter_legacy_observation_never_defaults_to_wayback():
    observed = [{
        "price_date": "2026-01-01", "market": "dram", "item": "DDR5 RDIMM 32GB",
        "session_avg": 100.0,
    }, {
        "price_date": "2026-01-10", "market": "dram", "item": "DDR5 RDIMM 32GB",
        "session_avg": 110.0,
    }]
    payload = build_memory_price_payload(observed, datacenter_observed_rows=observed)
    product = next(p for p in payload["datacenter"]["products"] if p["product"] == "ddr5_rdimm_32gb_spot")
    assert {point["source"] for point in product["series"]} == {"unknown"}
    assert product["history_gap_count"] == 1
    assert product["sparse_history"] is True


def test_api_marks_and_orders_data_center_representatives_before_other_items():
    rows = []
    items = [
        ("DDR4 16Gb (2Gx8) 3200", "dram"),
        ("SLC 128Gb", "nand"),
        ("TLC 256Gb", "nand"),
        ("DDR5 RDIMM 32GB 4800/5600", "dram"),
        ("MLC 64Gb", "nand"),
        ("DDR5 16Gb (2Gx8) eTT", "dram"),
        ("TLC 512Gb", "nand"),
        ("DDR5 16Gb (2Gx8) 4800/5600", "dram"),
    ]
    for index, (item, market) in enumerate(items):
        for day in range(5):
            row = _row(f"2026-10-{index + day + 1:02d}", 50 + day)
            row.update(item=item, market=market)
            rows.append(row)
    payload = build_memory_price_payload(rows)
    assert [row["item"] for row in payload["dram"][:4]] == [
        "DDR5 RDIMM 32GB 4800/5600",
        "DDR5 16Gb (2Gx8) 4800/5600",
        "DDR5 16Gb (2Gx8) eTT",
        "DDR4 16Gb (2Gx8) 3200",
    ]
    assert [row["item"] for row in payload["nand"][:3]] == [
        "MLC 64Gb",
        "TLC 512Gb",
        "TLC 256Gb",
    ]
    assert all(row["representative"] is True for row in payload["dram"][:4] + payload["nand"][:3])
    other = next(row for row in payload["nand"] if row["item"] == "SLC 128Gb")
    assert other["representative"] is False
    assert other["section"] == "other"


def test_api_exposes_own_observation_count_for_sparse_rows():
    rows = [_row("2026-11-01", 60.0), _row("2026-11-14", 61.0)]
    payload = build_memory_price_payload(rows, dram_export_unit=[{"date": "2026-11-01", "value": 8.0}])
    row = payload["dram"][0]
    assert row["observation_count"] == 2
    assert row["history_points"] == 2
    assert row["representative"] is False
    assert payload["proxy"]["dram_export_unit"]

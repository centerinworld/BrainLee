import sqlite3

import pytest

from routes import semiconductor_memory as api
from scripts.ops.seed_memory_price_reference import apply_seed
from memory_price_datacenter import REFERENCE_SEED_ROWS, build_datacenter_payload


def test_reference_seed_contains_only_verified_contract_facts_and_hides_superseded_or_compensation_rows():
    assert len(REFERENCE_SEED_ROWS) == 6
    assert [(row["date"], row["price"], row["kind"]) for row in REFERENCE_SEED_ROWS] == [
        ("2025-09-30", 255, "reported"),
        ("2025-12-31", 450, "reported"),
        ("2026-03-31", 927, "reported"),
        ("2026-03-31", 700, "forecast"),
        ("2026-03-31", 1135, "compensation_reference"),
        ("2026-09-30", 1500, "forecast"),
    ]
    assert REFERENCE_SEED_ROWS[2]["confidence"] == "high"
    assert REFERENCE_SEED_ROWS[3]["superseded"] is True
    payload = build_datacenter_payload([], REFERENCE_SEED_ROWS)
    product = payload["products"][0]
    assert [point["value"] for point in product["series"] if point["kind"] in {"reported", "forecast"}] == [255, 450, 927, 1500]
    assert {point["value"] for point in product["reference_points"]} == {255, 450, 927, 700, 1135, 1500}
    assert "불일치" in product["conflict_note"]


def test_low_confidence_conflicting_candidate_is_still_rejected():
    payload = build_datacenter_payload([], [{
        "date": "2026-03-31", "product": "server_ddr5_rdimm_64gb_contract", "price": 927,
        "kind": "reported", "source_name": "conflicting candidate", "source_url": "https://example.test/c",
        "confidence": "low", "note": "Conflicting public range",
    }])
    assert payload["products"] == []
    assert payload["excluded_reference_count"] == 1


def test_seed_apply_has_confirmation_cap_transaction_audit_and_readback():
    row = {
        "date": "2026-11-20", "product": "server_ddr5_rdimm_64gb_contract", "price": 100.0,
        "unit": "USD/module", "kind": "reported", "source_name": "fixture source",
        "source_url": "fixture://source", "confidence": "high", "note": "verified fixture",
    }
    conn = sqlite3.connect(":memory:")
    with pytest.raises(ValueError, match="approval_ref"):
        apply_seed(conn, [row])
    assert apply_seed(conn, [row], approval_ref="approval-fixture", max_rows=1) == 1
    assert conn.execute("SELECT verification_status FROM memory_price_write_audit").fetchone()[0] == "verified"
    assert conn.execute("SELECT price FROM memory_price_reference").fetchone()[0] == 100.0


def test_route_propagates_unexpected_database_failure_and_does_not_cache(monkeypatch):
    class BrokenConnection:
        def execute(self, *args, **kwargs):
            raise RuntimeError("database connection down")

        def close(self):
            pass

    key = ("semiconductor-memory-prices",)
    api.endpoint_swr_cache._items.pop(key, None)
    monkeypatch.setattr(api, "connect_primary_db", lambda **kwargs: BrokenConnection())
    with pytest.raises(RuntimeError, match="database connection down"):
        api.get_memory_prices()
    assert key not in api.endpoint_swr_cache._items

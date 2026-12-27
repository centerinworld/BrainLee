import json

from scripts.review.fetch_dart_priority_queue_20261107 import load_priority_items


def test_priority_queue_file_precedes_capex_missing(tmp_path):
    queue = tmp_path / "queue.json"
    queue.write_text(json.dumps({"rows": [{"stock_code": "104830", "year": 2026,
                                             "quarter": 2, "report_type": "CFS"}]}))
    capex = tmp_path / "capex.json"
    capex.write_text(json.dumps({"all_cells": [{"stock_code": "000001", "year": 2025,
                                                  "quarter": 0, "report_type": "CFS",
                                                  "classification": "dart_raw_missing"}]}))
    rows = load_priority_items(queue, [capex], [])
    assert rows[0]["stock_code"] == "104830"
    assert rows[1]["stock_code"] == "000001"


def test_explicit_104830_priority_is_first(tmp_path):
    queue = tmp_path / "queue.json"
    queue.write_text(json.dumps({"rows": [
        {"stock_code": "000001", "year": 2026, "quarter": 2, "report_type": "CFS"},
        {"stock_code": "104830", "year": 2026, "quarter": 2, "report_type": "CFS"},
    ]}))
    assert load_priority_items(queue, [])[0]["stock_code"] == "104830"


def test_explicit_104830_is_present_when_input_queues_are_empty(tmp_path):
    assert load_priority_items(tmp_path / "missing.json", [])[0] == {
        "stock_code": "104830", "year": 2026, "quarter": 2,
        "report_type": "CFS", "reason": "manual_cash_flow_first_day",
    }


def test_priority_queue_deduplicates_same_raw_key(tmp_path):
    queue = tmp_path / "queue.json"
    queue.write_text(json.dumps({"rows": [
        {"stock_code": "104830", "year": 2026, "quarter": 2, "report_type": "CFS"},
        {"stock_code": "104830", "year": 2026, "quarter": 2, "report_type": "CFS"},
    ]}))
    assert len(load_priority_items(queue, [], [])) == 1


def test_20261108_capex_queue_is_loaded_and_deduplicated(tmp_path):
    queue = tmp_path / "queue.json"
    queue.write_text(json.dumps({"rows": [{"stock_code": "000001", "year": 2026,
                                             "quarter": 2, "report_type": "CFS"}]}))
    capex_queue = tmp_path / "capex_20261108.json"
    capex_queue.write_text(json.dumps({"queue": [
        {"stock_code": "000001", "year": 2026, "quarter": 2, "report_type": "CFS"},
        {"stock_code": "000002", "year": 2026, "quarter": 1, "report_type": "OFS"},
    ]}))
    rows = load_priority_items(queue, [], [capex_queue])
    assert [(x["stock_code"], x["year"], x["quarter"], x["report_type"]) for x in rows] == [
        ("104830", 2026, 2, "CFS"),
        ("000001", 2026, 2, "CFS"),
        ("000002", 2026, 1, "OFS"),
    ]

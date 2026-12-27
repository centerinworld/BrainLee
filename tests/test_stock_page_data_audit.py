from __future__ import annotations

from datetime import date
from pathlib import Path

from scripts.ops import stock_page_data_audit as audit


def test_business_days_and_sparse_data():
    assert audit.business_days_since(date(2026, 11, 23), date(2026, 11, 29)) == 4
    row = audit.audit_payload("stock-insight", {"credit_balance": [{"date": "2026-06-19", "qty": 10}]}, 200, date(2026, 11, 29))
    assert row.age_business_days == 115
    assert row.freshness_basis == "event_date_only"
    assert not any(flag.startswith("stale >3 business days") for flag in row.flags)
    assert any("collection freshness not assessed" in flag for flag in row.flags)
    assert any(flag.startswith("chart/data points <8") for flag in row.flags)


def test_credit_balance_has_separate_staleness_check_without_event_false_positive():
    payload = {"credit_balance": [{"date": "2026-06-19", "qty": 10}]}
    event_row = audit.audit_payload("stock-insight", payload, 200, date(2026, 11, 29))
    credit_row = audit.audit_credit_balance(payload, 200, date(2026, 11, 29))
    assert event_row.freshness_basis == "event_date_only"
    assert not any("stale" in flag for flag in event_row.flags)
    assert credit_row.latest_date == "2026-06-19"
    assert credit_row.age_business_days == 115
    assert any(flag.startswith("credit_balance stale >5 business days") for flag in credit_row.flags)


def test_major_holder_report_date_is_not_collection_freshness():
    row = audit.audit_payload(
        "major-holders",
        {"current_holders": [{"repror": "A", "rcept_dt": "2020-01-02"}]},
        200,
        date(2026, 11, 29),
    )
    assert row.latest_date == "2020-01-02"
    assert row.freshness_basis == "event_date_only"
    assert not any("stale >3 business days" in flag for flag in row.flags)


def test_field_aliases_catch_major_holder_mismatch_without_false_positive():
    good = {"current_holders": [{"repror": "A", "stkqy": 100, "stkrt": 5.0}]}
    assert not audit.field_mismatches("major-holders", good)
    bad = {"current_holders": [{"name": "A", "quantity": 100}]}
    assert any("holder name" in item for item in audit.field_mismatches("major-holders", bad))


def test_credit_cross_source_inconsistency_and_provisional_hs():
    flags = audit.correctness_flags("172670", {
        "stock-insight": {"credit_balance_meta": {"denominator_shares": 1000}, "credit_balance": [{"qty": 100, "ratio_pct": 20}]},
        "major-holders": {},
        "hs-signals": {"hs_items": [{"mapping_status": "provisional"}]},
    })
    assert any("credit ratio inconsistent" in item for item in flags)
    assert "provisional HS/export mapping present" in flags


def test_audit_stock_fetches_all_required_get_sections_and_writes_report(tmp_path: Path):
    calls = []

    def fake_fetch(path, base_url, timeout):
        calls.append(path)
        if "stock-insight" in path:
            return 200, {"credit_balance": [{"date": "2026-11-27", "qty": 1}], "credit_balance_meta": {"denominator_shares": 100}}
        if "major" in path:
            return 200, {"current_holders": [{"repror": "Holder", "stkqy": 10, "stkrt": 1.0}]}
        if "hs/signals" in path:
            return 200, {"hs_items": [{"date": "2026-11-27", "mapping_status": "exact"}]}
        return 200, {"date": "2026-11-27", "rows": [{"date": "2026-11-27"}] * 8}

    result = audit.audit_stock("172670", ["explicit"], fetcher=fake_fetch, today=date(2026, 11, 29))
    assert len(result.endpoints) == 9
    assert "/api/dashboard/stock-bundle/172670" in calls
    assert "/api/kiwoom/summary/172670" in calls
    assert "/hs/api/signals/company/172670" in calls
    output = audit.write_report([result], {"explicit": ["172670"]}, tmp_path / "audit.md", date(2026, 11, 29))
    text = output.read_text(encoding="utf-8")
    assert "Aggregate: freshness-eligible sections stale >3 business days" in text
    assert "172670" in text


def test_fetch_json_never_changes_method(monkeypatch):
    seen = {}

    class Response:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self): return b'{"ok": true}'

    def fake_open(request, timeout):
        seen["method"] = request.method
        seen["url"] = request.full_url
        return Response()

    monkeypatch.setattr(audit, "urlopen", fake_open)
    assert audit.fetch_json("/api/x")[0] == 200
    assert seen == {"method": "GET", "url": "http://127.0.0.1:8000/api/x"}


def test_credit_audit_tolerates_rows_without_dates():
    from scripts.ops.stock_page_data_audit import audit_credit_balance
    payload = {"credit_balance": [{"as_of": None}, {"date": None}]}
    audit_credit_balance(payload, 200)


def test_credit_audit_parses_compact_yyyymmdd_dates():
    from datetime import date
    from scripts.ops.stock_page_data_audit import _date_from, audit_credit_balance
    assert _date_from("20261130") == date(2026, 11, 30)
    item = audit_credit_balance({"credit_balance": [{"as_of": "20261130", "date": "20261130"}]}, 200, date(2026, 12, 1))
    assert item.latest_date == "2026-11-30"


def test_credit_audit_zero_balance_uses_collected_at():
    from datetime import date
    from scripts.ops.stock_page_data_audit import audit_credit_balance
    rows = [
        {"as_of": "20261006", "qty": 11.0, "collected_at": "2026-12-01 18:45:13+09"},
        {"as_of": "20261007", "qty": 0.0, "collected_at": "2026-12-01 18:45:13+09"},
    ]
    item = audit_credit_balance({"credit_balance": rows}, 200, date(2026, 12, 1))
    assert item.age_business_days <= 1
    assert not any("stale" in f for f in item.flags)


def test_credit_audit_zero_balance_but_not_collected_stays_stale():
    from datetime import date
    from scripts.ops.stock_page_data_audit import audit_credit_balance
    rows = [{"as_of": "20260619", "qty": 0.0, "collected_at": "2026-06-20 18:25:02"}]
    item = audit_credit_balance({"credit_balance": rows}, 200, date(2026, 12, 1))
    assert any("stale" in f for f in item.flags)


def test_credit_audit_nonzero_old_balance_stays_stale():
    from datetime import date
    from scripts.ops.stock_page_data_audit import audit_credit_balance
    rows = [{"as_of": "20261007", "qty": 50.0, "collected_at": "2026-12-01 18:45:13+09"}]
    item = audit_credit_balance({"credit_balance": rows}, 200, date(2026, 12, 1))
    assert any("stale" in f for f in item.flags)


def test_hs_signals_contract_matches_real_response_keys():
    from scripts.ops.stock_page_data_audit import field_mismatches
    real = {"message": "ok", "detail": {"stock_code": "000150", "export_mapping_exists": True,
                                          "signal": "insufficient_data", "products": []}}
    assert field_mismatches("hs-signals", real) == []

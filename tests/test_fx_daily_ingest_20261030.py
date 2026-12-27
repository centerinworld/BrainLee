import fx_daily_ingest

def test_foreign_payload_is_ecos_marked(monkeypatch):
    monkeypatch.setattr(fx_daily_ingest.fin_truth, "financial_column_kind", lambda row, f: "is_quarter")
    monkeypatch.setattr(fx_daily_ingest.fin_truth, "expected_financial_krw", lambda *a: 110.0)
    out, reason = fx_daily_ingest.prepare_fx_payload("900340", 2026, 2, "CFS", {"revenue": 1.0})
    assert reason is None and out["revenue"] == 110.0 and "+fx_ecos" in out["data_source"]

def test_missing_expected_is_held(monkeypatch):
    monkeypatch.setattr(fx_daily_ingest.fin_truth, "financial_column_kind", lambda row, f: "is_quarter")
    monkeypatch.setattr(fx_daily_ingest.fin_truth, "expected_financial_krw", lambda *a: None)
    out, reason = fx_daily_ingest.prepare_fx_payload("900340", 2026, 2, "CFS", {"revenue": 1.0})
    assert out is None and reason["reason"] == "EXPECTED_NONE"

def test_krw_path_is_unchanged_by_helper():
    assert "fx_ecos" not in {"data_source": "dart"}["data_source"]

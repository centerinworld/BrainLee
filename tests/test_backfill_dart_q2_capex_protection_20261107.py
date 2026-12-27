import scripts.backfill_dart_q2_financials as backfill


def test_q2_capex_routes_to_safe_update(monkeypatch):
    seen = {}
    monkeypatch.setattr(backfill, "safe_update", lambda conn, table, row_id, updates: seen.update(
        conn=conn, table=table, row_id=row_id, updates=updates
    ) or {"updated": True})
    result = backfill._safe_q2_capex_update("conn", 42, 123)
    assert result["updated"] is True
    assert seen == {"conn": "conn", "table": "cash_flow_data", "row_id": 42, "updates": {"capex": 123}}


def test_q2_null_capex_does_not_call_writer(monkeypatch):
    called = []
    monkeypatch.setattr(backfill, "safe_update", lambda *args: called.append(args))
    assert backfill._safe_q2_capex_update("conn", 42, None)["reason"] == "null_input"
    assert called == []

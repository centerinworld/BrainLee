from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_key_indicator_eco_uses_service_python():
    src = (ROOT / "scheduler.py").read_text()
    assert "[sys.executable, f\"{root}/backend/eco_fetch_only.py\"]" in src
    assert "backend\" / \".venv\"" not in src


def test_stock_page_views_ddl_is_postgres_compatible():
    src = (ROOT / "collectors" / "kiwoom_margin_collector.py").read_text()
    assert "last_viewed_at DATETIME" not in src
    assert "last_viewed_at TIMESTAMP NOT NULL" in src
    assert "collected_at DATETIME" not in src
    assert "collected_at TIMESTAMP" in src


def test_margin_row_preserves_shr_and_remn_evidence():
    from collectors.kiwoom_margin_collector import _parse_margin_row
    row = _parse_margin_row({"dt": "20261128", "remn": "502000", "shr_rt": "0.92", "remn_rt": "5.01"})
    assert row["credit_ratio"] == 5.01
    assert '"shr_rt":"0.92"' in row["raw_json"]
    assert '"remn_rt":"5.01"' in row["raw_json"]


def test_margin_collector_commits_per_stock():
    src = (ROOT / "collectors" / "kiwoom_margin_collector.py").read_text()
    assert "if i % 20 == 0" not in src
    assert "            saved += 1\n            # 종목마다 즉시 커밋" in src


def test_margin_filter_ignores_raw_json_and_keeps_zero_asof():
    import collectors.kiwoom_margin_collector as m

    row = m._parse_margin_row({"dt": "20261127", "remn": "0", "amt": "0", "shr_rt": "0.00", "remn_rt": "0.00"})
    assert isinstance(row["raw_json"], str)
    src = (ROOT / "collectors" / "kiwoom_margin_collector.py").read_text()
    assert 'if k not in ("dt", "raw_json")' in src
    assert "parsed_rows[:1]" in src


def test_margin_fetch_keeps_recent_zero_rows_after_repayment(monkeypatch):
    """Balance repaid to zero: newest zero rows must be kept so as-of advances."""
    import collectors.kiwoom_margin_collector as m

    class _Resp:
        status_code = 200
        content = b"x"

        def json(self):
            return {"crd_trde_trend": [
                {"dt": "20261130", "remn": "0", "amt": "0", "new": "0", "rpya": "0", "remn_rt": "0.00"},
                {"dt": "20261127", "remn": "0", "amt": "0", "new": "0", "rpya": "0", "remn_rt": "0.00"},
                {"dt": "20261007", "remn": "120", "amt": "5", "new": "0", "rpya": "10", "remn_rt": "0.01"},
                {"dt": "20261006", "remn": "0", "amt": "0", "new": "0", "rpya": "0", "remn_rt": "0.00"},
            ]}

    class _Col:
        base_url = "http://x"

        def ensure_token(self):
            return True

        def _auth_headers(self, api_id=None):
            return {}

    monkeypatch.setattr(m.requests, "post", lambda *a, **k: _Resp())
    monkeypatch.setattr(m.api_limiter, "wait", lambda *a, **k: True)
    rows, api_id, _ = m._fetch_history(_Col(), "000430")
    dts = [r["dt"] for r in rows]
    assert "20261130" in dts and "20261127" in dts and "20261007" in dts
    assert "20261006" not in dts

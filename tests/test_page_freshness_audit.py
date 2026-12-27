from datetime import date

from scripts.ops.page_freshness_audit import extract_dates, latest_date


def test_extract_dates_only_uses_date_like_keys_and_nested_values():
    payload = {"updated_at": "2026-11-18T09:00:00", "name": "2099-01-01", "items": [{"기준일": "2026/11/19"}, {"asof": "2026.11.17"}]}
    assert sorted(extract_dates(payload)) == [date(2026, 11, 17), date(2026, 11, 18), date(2026, 11, 19)]
    assert latest_date(payload) == date(2026, 11, 19)


def test_latest_date_handles_missing_or_invalid_values():
    assert extract_dates({"updated": "not-a-date", "value": "2026-01-01"}) == []
    assert latest_date([]) is None


def test_unsafe_get_paths_are_never_requested(monkeypatch):
    import scripts.ops.page_freshness_audit as m

    calls = []

    def fake_urlopen(req, timeout=0):
        calls.append(req.full_url)
        raise OSError("blocked in test")

    monkeypatch.setattr(m, "urlopen", fake_urlopen)
    rows = m.audit(["/api/commands/analyze/x", "/api/foo/refresh", "/api/safe/list"], timeout=1)
    assert [c for c in calls if "analyze" in c or "refresh" in c] == []
    assert any(r[0] == "/api/safe/list" for r in rows)
    assert [r[1] for r in rows if r[0] != "/api/safe/list"] == ["SKIP", "SKIP"]


def test_is_unsafe_path_samples():
    import scripts.ops.page_freshness_audit as m

    assert m.is_unsafe_path("/api/commands/refresh-cashflow/005930")
    assert m.is_unsafe_path("/api/gems/run")
    assert not m.is_unsafe_path("/api/market-indicators/investor-trend?days=60")
    assert not m.is_unsafe_path("/api/etf-check/tab2")


def test_template_literal_paths_discovered():
    import scripts.ops.page_freshness_audit as m

    found = m.PATH_RE.findall("fetch(API(`/api/foo/${code}`))")
    assert found and found[0][1] == "/api/foo/${code}"


def test_discovery_preserves_hs_mount_prefix(monkeypatch, tmp_path):
    import scripts.ops.page_freshness_audit as m

    frontend = tmp_path / "frontend" / "src"
    frontend.mkdir(parents=True)
    (frontend / "App.jsx").write_text(
        "fetch(HS_API('/api/analysis2/trade-triggers'))", encoding="utf-8"
    )
    monkeypatch.setattr(m, "FRONTEND", frontend)
    assert "/hs/api/analysis2/trade-triggers" in m.discover_get_paths()
    assert "/api/analysis2/trade-triggers" not in m.discover_get_paths()

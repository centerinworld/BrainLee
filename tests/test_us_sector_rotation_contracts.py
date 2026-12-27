"""Offline contracts for the US sector-rotation response envelope."""

import routes.us_sector_rotation as mod


class _Conn:
    def execute(self, sql):
        assert "MAX(date)" in sql
        return self

    def fetchone(self):
        return {"as_of": "2026-11-18"}

    def close(self):
        pass


def test_leadership_exposes_latest_price_date(monkeypatch):
    monkeypatch.setattr(mod, "_conn", lambda: _Conn())
    monkeypatch.setattr(
        mod,
        "_score_sector_us",
        lambda conn, key, universe: {
            "sector": key, "score": 1, "rs4w": 0, "rs12w": 0,
            "phase": "Leading", "label": mod.SECTOR_ETF[key]["label"],
            "color": mod.SECTOR_ETF[key]["color"],
            "detail": {},
        },
    )
    monkeypatch.setattr(mod, "_leader_picks_us", lambda *args, **kwargs: [])
    payload = mod._leadership_payload("sp500")
    assert payload["meta"]["as_of"] == "2026-11-18"


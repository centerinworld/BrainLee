from __future__ import annotations
import importlib.util
from pathlib import Path

ROOT = Path(__file__).parents[1]

def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); assert spec.loader
    spec.loader.exec_module(module); return module

def test_prior_session_negative_quote_is_not_exposed():
    module = _load("alt1_kiwoom", ROOT / "routes/kiwoom.py")
    stale = {"last_price":6370,"change_rate":-6.73,"updated_at":"2026-11-18 11:47:47+09"}
    assert module._usable_realtime_quote(stale, today="2026-11-19") is None
    fresh = {**stale,"last_price":7080,"change_rate":9.6,"updated_at":"2026-11-19 09:01:00+09"}
    assert module._usable_realtime_quote(fresh, today="2026-11-19")["change_rate"] == 9.6

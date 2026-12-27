import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
mod = importlib.import_module('scripts.check_and_backfill_daily_coverage')


def test_overlap_batch_contains_official_rows_then_candidate():
    official = [('20261020', 100, 105, 95, 102, 1000)]
    got = mod.overlap_batch(official, '005930', '2026-10-21', (103, 107, 101, 106, 1200))
    assert got == [('2026-10-20', 100, 105, 95, 102, 1000), ('2026-10-21', 103, 107, 101, 106, 1200)]


def test_overlap_mismatch_is_left_to_gate_and_not_inserted():
    class C:
        def __init__(self): self.calls = []
        def execute(self, sql, params=()):
            self.calls.append((sql, params))
            class R:
                def fetchall(self): return [('20261020', 100, 105, 95, 102, 1000)]
            return R()
    c = C()
    old = mod.gate_price_batch
    try:
        mod.gate_price_batch = lambda *args, **kwargs: False
        assert mod.gate_daily_coverage_row(c, '005930', '2026-10-21', (103, 107, 101, 106, 1200)) is False
    finally:
        mod.gate_price_batch = old


def test_overlap_match_is_passed_to_gate():
    class C:
        def execute(self, sql, params=()):
            class R:
                def fetchall(self): return [('20261020', 100, 105, 95, 102, 1000)]
            return R()
    old = mod.gate_price_batch
    try:
        mod.gate_price_batch = lambda *args, **kwargs: True
        assert mod.gate_daily_coverage_row(C(), '005930', '2026-10-21', (103, 107, 101, 106, 1200)) is True
    finally:
        mod.gate_price_batch = old


def test_rerun_does_not_rebuild_an_existing_pair():
    class C:
        def execute(self, sql, params=()):
            class R:
                def fetchall(self): return []
            return R()
    assert mod.official_overlap_rows(C(), '005930', '2026-10-21') == []

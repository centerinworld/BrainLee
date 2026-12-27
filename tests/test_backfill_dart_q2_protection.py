import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "backfill_dart_q2_financials", ROOT / "scripts/backfill_dart_q2_financials.py"
)
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


def test_repair_marked_row_is_protected():
    assert MOD.protected_data_source_marker("legacy+fnguide_direct_da_q_20261030")
    assert MOD.protected_data_source_marker("restated_20261021") == "restated"
    assert MOD.protected_data_source_marker("dart_q2_verified") is None


def test_null_incoming_value_keeps_existing_value():
    assert MOD.coalesce_existing(87_865_000_000, None) == 87_865_000_000
    assert MOD.coalesce_existing(None, 123) == 123


def test_protected_marker_list_covers_approved_repair_families():
    sources = (
        "fnguide_direct", "r1_rounded", "n1_fix", "fx_v4a", "restated_match",
        "ofs_fill", "q2_fix84_20261030", "official_fill_krx", "da_direct_q_20261029",
    )
    assert all(MOD.protected_data_source_marker(source) for source in sources)


class _Result:
    def __init__(self, row):
        self.row = row

    def first(self):
        return self.row


class _Conn:
    def __init__(self, source):
        self.source = source
        self.calls = []

    def execute(self, sql, params=None):
        self.calls.append((str(sql), params))
        if str(sql).lstrip().upper().startswith("SELECT"):
            return _Result((7, self.source))
        return _Result(None)


def test_upsert_skips_protected_financial_row_without_update():
    conn = _Conn("legacy+r1_rounded_20261029")
    result = MOD._upsert_financial(conn, "012750", 2026, "CFS", {"revenue": 1})
    assert result["action"] == "skipped_protected"
    assert len(conn.calls) == 1


def test_upsert_financial_update_uses_coalesce_for_nulls():
    conn = _Conn("dart_q2_verified")
    result = MOD._upsert_financial(conn, "012750", 2026, "CFS", {"revenue": None})
    assert result["action"] == "updated"
    # A NULL-only recollection is a no-op; it must not invoke a write helper
    # with an empty update map (and must never manufacture a D&A write).
    assert not any("UPDATE" in sql.upper() for sql, _ in conn.calls)

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
from audit_new_listing_registration import audit_registration


def test_boundary_alphanumeric_spac_duplicate_retired():
    fixture = {
        "symbols": [
            {"code": "0007J0", "listed_from": "2026-01-10"},
            {"code": "123450", "listed_from": "2026-02-01", "retired_from": "2026-03-01"},
        ],
        "universe": [{"code": "0007J0", "date": "2026-01-10"}],
        "history": [
            {"code": "0007J0", "effective_from": "2026-01-10", "effective_to": None},
            {"code": "123450", "effective_from": "2026-02-01", "effective_to": "2026-03-01"},
        ],
        "price": [
            {"code": "0007J0", "trade_date": "2026-01-10"},
            {"code": "123450", "trade_date": "2026-03-01"},
            {"code": "123450", "trade_date": "2026-02-15"},
            {"code": "123450", "trade_date": "2026-02-15"},
        ],
    }
    result = audit_registration(fixture)
    assert result["read_only"] is True
    assert result["counts"] == {"missing": 1, "premature": 0, "duplicate": 1, "retired": 1}
    assert result["gaps"]["missing"] == [{"code": "123450", "store": "universe", "detail": "no rows"}]


def test_missing_and_premature_are_sorted_and_idempotent():
    fixture = {"symbols": [{"code": "ABC123", "listed_from": "2026-05-02"}], "universe": [], "history": [], "price": [{"code": "ABC123", "trade_date": "2026-05-01"}]}
    first = audit_registration(fixture)
    second = audit_registration(json.loads(json.dumps(fixture)))
    assert first == second
    assert first["counts"]["missing"] == 2
    assert first["counts"]["premature"] == 1

"""Shared fail-closed invariants for CapEx correction candidates."""
def validate_capex_candidate(before, after, fnguide, *, is_fx=False):
    assert after is not None and float(after) >= 0, 'capex_after_negative'
    assert fnguide is not None, 'fnguide_required'
    tol=max(2_000_000.0, abs(float(fnguide))*.005) if is_fx else 2_000_000.0
    assert abs(float(after)-float(fnguide)) <= tol, 'capex_fnguide_tolerance'
    if before is not None:
        assert abs(float(after)-float(fnguide)) < abs(float(before)-float(fnguide)), 'capex_moves_away_from_fnguide'
    return True

from collectors.fnguide_financial_collector import _remember_error


def test_error_samples_are_bounded_and_typed():
    stats = {"errors": 0}
    for i in range(30):
        _remember_error(stats, f"{i:06d}", "CFS", ValueError("bad row " + "x" * 400))
    _remember_error(stats, "000001", "OFS", KeyError("rev"))
    assert len(stats["error_samples"]) == 12
    assert stats["error_types"] == {"ValueError": 30, "KeyError": 1}
    assert len(stats["error_samples"][0]["error"]) <= 175

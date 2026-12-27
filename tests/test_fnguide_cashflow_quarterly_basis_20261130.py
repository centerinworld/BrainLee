from collectors.fnguide_financial_collector import _fnguide_standalone_cashflow_data


def test_quarterly_cashflow_writer_converts_cumulative_to_standalone():
    qmap = {
        1: {"operating_cf": 100, "capex": -10},
        2: {"operating_cf": 250, "capex": -35},
        3: {"operating_cf": 390, "capex": -50},
    }
    assert _fnguide_standalone_cashflow_data(qmap[1], 1, qmap) == qmap[1]
    assert _fnguide_standalone_cashflow_data(qmap[2], 2, qmap) == {
        "operating_cf": 150, "capex": -25,
    }
    assert _fnguide_standalone_cashflow_data(qmap[3], 3, qmap) == {
        "operating_cf": 140, "capex": -15,
    }


def test_quarterly_cashflow_writer_skips_noncontiguous_quarter(caplog):
    qmap = {1: {"operating_cf": 100}, 3: {"operating_cf": 390}}
    assert _fnguide_standalone_cashflow_data(qmap[3], 3, qmap) is None
    assert "missing contiguous Q2 before Q3" in caplog.text


def test_snapshot_payload_is_not_normalized_in_place():
    q1 = {"operating_cf": 100}
    q2 = {"operating_cf": 250}
    qmap = {1: q1, 2: q2}
    written = _fnguide_standalone_cashflow_data(q2, 2, qmap)
    assert written["operating_cf"] == 150
    assert q2["operating_cf"] == 250

from collectors.kiwoom_credit_daily import classify_response


def test_complete_credit_response():
    status, rows = classify_response({"crd_trde_trend": [{"dt": "20261030", "remn": "1", "amt": "2", "remn_rt": "3"}]}, "20261030")
    assert status == "COMPLETE" and len(rows) == 1


def test_missing_credit_response_is_incomplete():
    status, rows = classify_response({"crd_trde_trend": []}, "20261030")
    assert status == "INCOMPLETE" and rows == []


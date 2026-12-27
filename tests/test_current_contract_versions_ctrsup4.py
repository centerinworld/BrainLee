from signal_engine import current_contract_versions


def row(rid, day, title="계약", **kw):
    return {"rcept_no": rid, "disclosed_at": day, "stock_code": "347700",
            "report_nm": title, "counterparty": "Buyer", **kw}


def ids(rows):
    return [r["rcept_no"] for r in current_contract_versions(rows)]


def test_original_correction_correction_keeps_latest():
    rows = [row("1", "20260101"), row("2", "20260102", "[기재정정] 계약", is_correction=1, corrects_rcept_no="1"), row("3", "20260103", "[기재정정] 계약", is_correction=1, corrects_rcept_no="2")]
    assert ids(rows) == ["3"]


def test_original_termination_drops_chain():
    assert ids([row("1", "20260101"), row("2", "20260102", "계약 해지", is_termination=1, corrects_rcept_no="1")]) == []


def test_orphan_correction_stands_alone_but_orphan_termination_is_ignored():
    assert ids([row("2", "20260102", "[기재정정] 계약", is_correction=1, corrects_rcept_no="missing")]) == ["2"]
    assert ids([row("9", "20260102", "계약 해지", is_termination=1, corrects_rcept_no="missing")]) == []


def test_two_originals_same_day_are_both_current():
    assert ids([row("1", "20260101"), row("2", "20260101")]) == ["1", "2"]


def test_untargeted_order_correction_uses_counterparty_identity():
    original = row("1", "20260101", "장기공급계약", counterpart="Buyer")
    correction = row("2", "20260102", "[기재정정] 장기공급계약",
                     counterpart="Buyer", is_correction=1)
    assert ids([original, correction]) == ["2"]

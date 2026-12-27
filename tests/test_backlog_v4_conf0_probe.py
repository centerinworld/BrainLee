from scripts.review.probe_backlog_v4_standard_conf0_20261021 import _is_contract_balance_false_positive


def test_contract_balance_is_not_order_backlog():
    assert _is_contract_balance_false_positive("기말 계약 잔액 32,967,636")


def test_real_order_backlog_is_not_rejected_by_contract_guard():
    assert not _is_contract_balance_false_positive("수주총액 기납품액 수주잔고 10 3 7")

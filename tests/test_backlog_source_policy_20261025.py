from collectors.dart_backlog_collector import _extract_backlog, classify_backlog_source


def test_contract_balance_is_separate_from_order_backlog():
    assert classify_backlog_source("기말 계약잔액 32,967,636") == "contract_balance"


def test_explicit_order_backlog_remains_operational_kind():
    assert classify_backlog_source("수주총액 기납품액 수주잔고 10 3 7") == "order_backlog"


def test_mixed_excerpt_is_held_for_review():
    assert classify_backlog_source("수주잔고와 계약잔액을 함께 표시") == "mixed_review"


def test_unclassified_excerpt_is_not_promoted():
    assert classify_backlog_source("관련 금액은 별도 공시") == "unknown"


def test_foreign_currency_hold_preserves_source_kind():
    metric = _extract_backlog(
        "(단위: USD) 기말 계약잔액 6,557,760"
    )
    assert metric.backlog_amount_krw is None
    assert metric.source_kind == "contract_balance"


def test_construction_contract_balance_is_separate_policy_bucket():
    assert classify_backlog_source("기말공사계약잔액 12,345") == "construction_contract_balance"


def test_contract_liability_is_not_backlog():
    assert classify_backlog_source("기말 계약부채 1,296,667") == "contract_liability"

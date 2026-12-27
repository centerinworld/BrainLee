from collectors.dart_collector import is_total_shares_account


def test_total_shares_mapping_accepts_total_issued_label():
    assert is_total_shares_account("발행주식수")
    assert is_total_shares_account("유통주식수")


def test_total_shares_mapping_rejects_capital_change_components():
    assert not is_total_shares_account("전기 전환우선주 행사시 발행주식수 착오정정")
    assert not is_total_shares_account("전환사채 전환청구시 발행주식수")

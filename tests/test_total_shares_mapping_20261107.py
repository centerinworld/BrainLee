from collectors.dart_collector import _parse_fin_df


def test_capital_change_share_component_is_not_total_shares():
    class Row:
        def __init__(self, values): self.values = values
        def get(self, key, default=None): return self.values.get(key, default)

    # The parser accepts a DataFrame-like object; a tiny pandas frame keeps the
    # test aligned with the production input contract.
    import pandas as pd
    df = pd.DataFrame([{
        "sj_nm": "자본변동표", "account_nm": "전기 전환우선주 행사시 발행주식수 착오정정",
        "account_id": "", "thstrm_amount": "489209",
    }])
    assert _parse_fin_df(df)["total_shares"] is None

def test_zero_share_placeholder_stays_null():
    import pandas as pd
    df = pd.DataFrame([{
        "sj_nm": "재무상태표", "account_nm": "발행주식수",
        "account_id": "", "thstrm_amount": "0",
    }])
    assert _parse_fin_df(df)["total_shares"] is None

def test_zero_eps_placeholder_stays_null():
    import pandas as pd
    df = pd.DataFrame([{
        "sj_nm": "손익계산서", "account_nm": "당기순이익",
        "account_id": "ifrs-full_ProfitLoss", "thstrm_amount": "1",
    }, {
        "sj_nm": "손익계산서", "account_nm": "기본주당순이익",
        "account_id": "ifrs-full_BasicEarningsLossPerShare", "thstrm_amount": "0",
    }])
    assert _parse_fin_df(df)["eps"] is None

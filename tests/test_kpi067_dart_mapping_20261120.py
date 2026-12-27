import pandas as pd

from collectors.dart_collector import _parse_fin_df


def test_continuing_operations_is_not_operating_profit_fallback():
    df = pd.DataFrame([
        {
            "sj_nm": "포괄손익계산서",
            "account_id": "ifrs-full_ProfitLossFromContinuingOperations",
            "account_nm": "연결계속영업이익(손실)",
            "thstrm_amount": "-7824038000",
        },
    ])
    assert _parse_fin_df(df)["operating_profit"] is None


def test_kpi067_prefers_top_level_operating_profit_and_parent_equity():
    df = pd.DataFrame([
        {
            "sj_nm": "포괄손익계산서",
            "account_id": "dart_OperatingIncomeLoss",
            "account_nm": "영업이익(손실)",
            "thstrm_amount": "-6454499530",
        },
        {
            "sj_nm": "포괄손익계산서",
            "account_id": "ifrs-full_ProfitLossFromContinuingOperations",
            "account_nm": "연결계속영업이익(손실)",
            "thstrm_amount": "-7824038000",
        },
        {
            "sj_nm": "재무상태표",
            "account_id": "ifrs-full_Equity",
            "account_nm": "자본총계",
            "thstrm_amount": "293980681007",
        },
        {
            "sj_nm": "재무상태표",
            "account_id": "ifrs-full_EquityAttributableToOwnersOfParent",
            "account_nm": "지배기업 소유주지분",
            "thstrm_amount": "293601005107",
        },
        {
            "sj_nm": "재무상태표",
            "account_id": "ifrs-full_NoncontrollingInterests",
            "account_nm": "비지배지분",
            "thstrm_amount": "379675900",
        },
    ])
    parsed = _parse_fin_df(df)
    assert parsed["operating_profit"] == -6454499530
    assert parsed["total_equity"] == 293601005107

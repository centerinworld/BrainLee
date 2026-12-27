from scripts.review.build_eps_multi_sign_fix_20261107 import choose_eps

def test_basic_total_wins_over_continuing():
    rows=[{'account_id':'ifrs-full_BasicEarningsLossPerShare','thstrm_amount':'10'},
          {'account_id':'ifrs-full_BasicEarningsLossPerShareFromContinuingOperations','thstrm_amount':'9'}]
    x=choose_eps(rows); assert x['value']==10 and x['formula']=='basic_total.thstrm_amount'

def test_continuing_plus_discontinued_when_total_absent():
    rows=[{'account_id':'ifrs-full_BasicEarningsLossPerShareFromContinuingOperations','thstrm_amount':'-2'},
          {'account_id':'ifrs-full_BasicEarningsLossPerShareFromDiscontinuedOperations','thstrm_amount':'5'}]
    x=choose_eps(rows); assert x['value']==3

def test_diluted_is_excluded():
    assert choose_eps([{'account_id':'ifrs-full_DilutedEarningsLossPerShare','thstrm_amount':'7'}]) is None

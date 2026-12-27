from routes.market_radar import _calculate_ttm_eps_per


def test_per_ttm_uses_ttm_net_income_and_asof_shares_not_latest_eps():
    ttm_net_income_krw = 40_000_000_000
    shares_asof = 10_000_000
    current_price = 20_000
    latest_single_quarter_eps = 500

    eps_ttm, per_ttm = _calculate_ttm_eps_per(
        current_price, ttm_net_income_krw, shares_asof
    )

    assert eps_ttm == 4_000
    assert per_ttm == 5.0
    assert per_ttm != round(current_price / latest_single_quarter_eps, 1)


def test_ttm_per_is_none_without_shares_or_with_nonpositive_eps():
    assert _calculate_ttm_eps_per(20_000, 40_000_000_000, None) == (None, None)
    assert _calculate_ttm_eps_per(20_000, -40_000_000_000, 10_000_000) == (-4000, None)

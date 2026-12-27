from datetime import date

from routes import peer_compare as pc

TODAY = date(2026, 11, 21)


def test_catalog_has_three_defaults_with_valuation_and_consensus():
    keys = [m["key"] for m in pc.METRIC_CATALOG]
    assert len(keys) == len(set(keys))
    defaults = [m["key"] for m in pc.METRIC_CATALOG if m["default"]]
    # 밸류에이션·컨센서스 + 이익률 + 성장성(이익증가율) 기본 노출
    assert defaults == ["per", "pbr", "tp_upside", "op_margin", "net_margin", "ttm_opm", "roe",
                        "rev_growth", "op_growth", "ni_growth", "ttm_rev_growth", "ttm_op_growth"]
    groups = {m["group"] for m in pc.METRIC_CATALOG if m["default"]}
    assert {"밸류에이션", "컨센서스", "수익성·이익률", "성장성·이익증가율"} <= groups
    assert all(m["better"] in ("low", "high", None) for m in pc.METRIC_CATALOG)


def test_consensus_uses_latest_report_per_firm_within_window():
    rows = [
        ("A증권", "2026-11-04", 120000.0),
        ("A증권", "2026-10-01", 100000.0),    # same firm, older -> ignored
        ("B증권", "2026-09-30", 80000.0),
        ("C증권", "2026-05-01", 999999.0),    # outside 90d
        ("D증권", "2026-11-01", 0.0),         # invalid
    ]
    r = pc.consensus_target_stats(rows, 100000.0, TODAY)
    assert r == {"tp_avg": 100000, "tp_high": 120000, "tp_low": 80000, "tp_count": 2, "tp_upside": 0.0,
                 "tp_latest_date": "2026-11-04"}
    assert pc.consensus_target_stats([], 100.0, TODAY)["tp_upside"] is None
    assert pc.consensus_target_stats(rows, None, TODAY)["tp_upside"] is None


def test_price_flow_metrics():
    series = [("2025-11-20", 50.0), ("2026-05-20", 80.0), ("2026-08-20", 90.0), ("2026-10-21", 95.0), ("2026-11-20", 100.0)]
    r = pc.price_flow_metrics(series, 100.0)
    assert r["ret_1m"] == round((100 / 95 - 1) * 100, 2)
    assert r["ret_12m"] == 100.0
    assert r["hi52_gap"] == 0.0
    assert pc.price_flow_metrics([], 100.0)["ret_1m"] is None


def test_compute_metrics_valuation_growth_and_none_safety():
    annual = [
        {"year": 2024, "revenue": 800e8, "operating_profit": 40e8, "net_income": 30e8, "total_equity": 400e8,
         "total_liabilities": 200e8, "dps": 500.0, "roe": 7.0},
        {"year": 2025, "revenue": 1000e8, "operating_profit": 80e8, "net_income": 60e8, "total_equity": 500e8,
         "total_liabilities": 250e8, "dps": 1000.0, "roe": 12.0},
    ]
    fwd = [{"period": "2025.12", "is_estimate": 0, "eps_원": 1.0, "ev_ebitda": 9.0},
           {"period": "2026.12E", "is_estimate": 1, "eps_원": 2000.0, "ev_ebitda": 5.5,
            "revenue_growth_pct": 20.0, "operating_profit_growth_pct": 50.0},
           {"period": "2027.12E", "is_estimate": 1, "eps_original": 1, "eps_원": 3000.0, "ev_ebitda": 3.0}]
    m = pc.compute_metrics(price=20000.0, uni={"per": 25.0, "pbr": 2.0, "roe": 11.0, "roa": 5.0, "market_cap": 5000.0},
                           annual=annual, fwd_rows=fwd,
                           targets=[("A", "2026-11-04", 25000.0), ("B", "2026-10-30", 30000.0)], series=[], today=TODAY)
    assert m["per"] == 25.0 and m["pbr"] == 2.0
    assert m["fwd_per"] == 10.0                       # 20000 / 2000 (nearest estimate year)
    assert m["ev_ebitda"] == 5.5
    assert m["op_margin"] == 8.0 and m["net_margin"] == 6.0
    assert m["rev_growth"] == 25.0 and m["op_growth"] == 100.0
    assert m["debt_ratio"] == 50.0
    assert m["div_yield"] == 5.0
    assert m["psr"] == 5.0                            # 5000억 / 1000억
    assert m["fwd_rev_growth"] == 20.0
    assert m["tp_upside"] == 37.5                     # avg 27500 / 20000
    empty = pc.compute_metrics(price=None, uni={}, annual=[], fwd_rows=[], targets=[], series=[], today=TODAY)
    assert all(v in (None, 0) for v in empty.values())


def test_negative_per_is_excluded():
    m = pc.compute_metrics(price=100.0, uni={"per": -5.0, "pbr": 0.0}, annual=[], fwd_rows=[], targets=[], series=[], today=TODAY)
    assert m["per"] is None and m["pbr"] is None


def _q(y, q, rev, op, ni):
    return {"year": y, "quarter": q, "revenue": rev, "operating_profit": op, "net_income": ni}


def test_ttm_metrics_sum_growth_and_valuation():
    qs = [_q(2026, 2, 300e8, 30e8, 24e8), _q(2026, 1, 250e8, 25e8, 20e8), _q(2025, 4, 250e8, 20e8, 16e8),
          _q(2025, 3, 200e8, 25e8, 20e8),                                   # current TTM: rev 1000, op 100, ni 80
          _q(2025, 2, 200e8, 20e8, 12e8), _q(2025, 1, 200e8, 10e8, 8e8), _q(2024, 4, 150e8, 10e8, 5e8),
          _q(2024, 3, 150e8, 10e8, 5e8)]                                    # prior: rev 700, op 50
    m = pc.ttm_metrics(qs, 1600.0)                                          # 시총 1600억
    assert m["ttm_revenue"] == 1000.0 and m["ttm_op"] == 100.0 and m["ttm_ni"] == 80.0
    assert m["ttm_opm"] == 10.0 and m["ttm_net_margin"] == 8.0
    assert m["ttm_per"] == 20.0 and m["ttm_psr"] == 1.6
    assert m["ttm_rev_growth"] == round((1000 / 700 - 1) * 100, 2)
    assert m["ttm_op_growth"] == 100.0
    assert m["ttm_period"] == "2025Q3~2026Q2"


def test_ttm_requires_four_consecutive_complete_quarters():
    gap = [_q(2026, 2, 1, 1, 1), _q(2026, 1, 1, 1, 1), _q(2025, 3, 1, 1, 1), _q(2025, 2, 1, 1, 1)]   # 2025Q4 missing
    assert pc.ttm_metrics(gap, 100.0)["ttm_revenue"] is None
    nulls = [_q(2026, 2, 1, None, 1), _q(2026, 1, 1, 1, 1), _q(2025, 4, 1, 1, 1), _q(2025, 3, 1, 1, 1)]
    assert pc.ttm_metrics(nulls, 100.0)["ttm_op"] is None
    assert pc.ttm_metrics([], 100.0)["ttm_period"] is None


def test_ttm_loss_making_has_no_per_and_no_op_growth_from_negative_base():
    qs = [_q(2026, 2, 100e8, -10e8, -5e8), _q(2026, 1, 100e8, -10e8, -5e8), _q(2025, 4, 100e8, -10e8, -5e8),
          _q(2025, 3, 100e8, -10e8, -5e8), _q(2025, 2, 100e8, -5e8, -5e8), _q(2025, 1, 100e8, -5e8, -5e8),
          _q(2024, 4, 100e8, -5e8, -5e8), _q(2024, 3, 100e8, -5e8, -5e8)]
    m = pc.ttm_metrics(qs, 500.0)
    assert m["ttm_per"] is None and m["ttm_op_growth"] is None and m["ttm_rev_growth"] == 0.0


def test_growth_cagr_margin_change_and_quarter_yoy():
    annual = [
        {"year": 2022, "revenue": 500e8, "operating_profit": 25e8, "net_income": 20e8, "total_equity": 1, "total_liabilities": 1, "dps": None, "roe": None},
        {"year": 2023, "revenue": 600e8, "operating_profit": 30e8, "net_income": 24e8, "total_equity": 1, "total_liabilities": 1, "dps": None, "roe": None},
        {"year": 2024, "revenue": 800e8, "operating_profit": 40e8, "net_income": 30e8, "total_equity": 1, "total_liabilities": 1, "dps": None, "roe": None},
        {"year": 2025, "revenue": 1000e8, "operating_profit": 80e8, "net_income": 60e8, "total_equity": 1, "total_liabilities": 1, "dps": None, "roe": None},
    ]
    qs = [_q(2026, 2, 300e8, 30e8, 24e8), _q(2026, 1, 250e8, 25e8, 20e8), _q(2025, 4, 250e8, 20e8, 16e8),
          _q(2025, 3, 200e8, 25e8, 20e8), _q(2025, 2, 200e8, 20e8, 12e8), _q(2025, 1, 200e8, 10e8, 8e8)]
    fwd = [{"period": "2026.12E", "is_estimate": 1, "eps_원": 100.0, "net_income_growth_pct": 12.5, "eps_growth_pct": 9.0}]
    m = pc.compute_metrics(price=100.0, uni={"market_cap": 100.0}, annual=annual, fwd_rows=fwd, targets=[], series=[],
                           today=TODAY, quarters=qs)
    assert m["ni_growth"] == 100.0 and m["op_margin_chg"] == round(8.0 - 5.0, 2)
    assert m["rev_cagr_3y"] == round(((1000 / 500) ** (1 / 3) - 1) * 100, 2)   # 2025 vs 2022 (3 years apart)
    assert m["q_rev_yoy"] == 50.0 and m["q_op_yoy"] == 50.0 and m["q_ni_yoy"] == 100.0   # 2026Q2 vs 2025Q2: 300/200, 30/20, 24/12
    assert m["fwd_ni_growth"] == 12.5 and m["fwd_eps_growth"] == 9.0


def _a(y, rev, op, ni, eq=500e8, assets=1000e8, dps=None):
    return {"year": y, "revenue": rev, "operating_profit": op, "net_income": ni, "total_equity": eq,
            "total_liabilities": 500e8, "total_assets": assets, "dps": dps, "roe": None}


def test_annual_year_gap_blocks_growth_but_keeps_levels():
    gap = [_a(2023, 800e8, 40e8, 30e8), _a(2025, 1000e8, 80e8, 60e8)]       # 2024 missing
    m = pc.compute_metrics(price=100.0, uni={"market_cap": 100.0}, annual=gap, fwd_rows=[], targets=[], series=[], today=TODAY)
    assert m["rev_growth"] is None and m["op_growth"] is None and m["op_margin_chg"] is None
    assert m["op_margin"] == 8.0 and m["net_margin"] == 6.0


def test_roe_roa_from_annual_with_positive_denominators_no_silent_fallback():
    m = pc.compute_metrics(price=100.0, uni={"roe": 9.9, "roa": 4.4, "market_cap": 1.0},
                           annual=[_a(2025, 1000e8, 80e8, 60e8, eq=500e8, assets=1000e8)], fwd_rows=[], targets=[], series=[], today=TODAY)
    assert m["roe"] == 12.0 and m["roa"] == 6.0
    neg = pc.compute_metrics(price=100.0, uni={"roe": 9.9, "roa": 4.4, "market_cap": 1.0},
                             annual=[_a(2025, 1000e8, 80e8, 60e8, eq=-1.0, assets=0)], fwd_rows=[], targets=[], series=[], today=TODAY)
    assert neg["roe"] is None and neg["roa"] is None                         # 분모가 양수가 아니면 비움(KRX 값으로 대체하지 않음)


def test_zero_dps_is_zero_yield_and_nonpositive_revenue_has_no_margin():
    z = pc.compute_metrics(price=100.0, uni={"market_cap": 1.0}, annual=[_a(2025, 1000e8, 80e8, 60e8, dps=0.0)],
                           fwd_rows=[], targets=[], series=[], today=TODAY)
    assert z["div_yield"] == 0.0
    nr = pc.compute_metrics(price=100.0, uni={"market_cap": 1.0}, annual=[_a(2025, -5.0, 1.0, 1.0)],
                            fwd_rows=[], targets=[], series=[], today=TODAY)
    assert nr["op_margin"] is None and nr["net_margin"] is None and nr["psr"] is None


def test_past_year_estimates_are_not_used_for_forward_metrics():
    fwd = [{"period": "2025.12E", "is_estimate": 1, "eps_원": 5.0, "ev_ebitda": 99.0},          # 이미 지난 연도 → 제외
           {"period": "2026.12E", "is_estimate": 1, "eps_원": 10.0, "ev_ebitda": 4.0}]
    m = pc.compute_metrics(price=100.0, uni={}, annual=[], fwd_rows=fwd, targets=[], series=[], today=TODAY)
    assert m["fwd_per"] == 10.0 and m["ev_ebitda"] == 4.0
    old_only = pc.compute_metrics(price=100.0, uni={}, annual=[], fwd_rows=fwd[:1], targets=[], series=[], today=TODAY)
    assert old_only["fwd_per"] is None


def test_consensus_blank_firm_excluded_same_day_duplicates_averaged_and_latest_date():
    rows = [("A증권", "2026-11-04", 100.0), ("A증권", "2026-11-04", 200.0),          # 같은 날 → 평균 150
            ("", "2026-11-03", 999.0), (None, "2026-11-03", 999.0),                    # 증권사 불명 → 제외
            ("B 증권", "2026-10-20", 90.0), ("B증권", "2026-10-25", 110.0)]            # 공백 정규화, 최신 일자 110
    r = pc.consensus_target_stats(rows, 100.0, TODAY)
    assert r["tp_count"] == 2 and r["tp_avg"] == 130 and r["tp_latest_date"] == "2026-11-04"
    assert pc.consensus_target_stats(list(reversed(rows)), 100.0, TODAY) == r        # 조회 순서와 무관

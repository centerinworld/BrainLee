from scripts.review.record_price_quality_metric_daily_20261026 import (
    boundary_failure_counts,
    freshness_failure_counts,
    quality_warning,
    WARNING_THRESHOLD,
    status_gap_is_explained,
    _official_comparison,
    is_explained_suspended_marker,
)


def test_price_quality_warning_is_strictly_above_threshold():
    assert quality_warning(WARNING_THRESHOLD) is False
    assert quality_warning(WARNING_THRESHOLD + 1) is True


def test_current_budget_is_not_warning():
    assert quality_warning(42) is False


def test_boundary_failure_uses_main_table_against_krx():
    rows = [
        {'main': None, 'krx_official': [1, 1, 1, 1, 1], 'matches_main_krx': False},
        {'main': [1, 1, 1, 1, 1], 'krx_official': [2, 2, 2, 2, 2], 'matches_main_krx': False},
        {'main': [3, 3, 3, 3, 3], 'krx_official': [3, 3, 3, 3, 3], 'matches_main_krx': True},
        {'main': [4, 4, 4, 4, 4], 'krx_official': None, 'matches_main_krx': False},
    ]
    assert boundary_failure_counts(rows) == {
        'main_missing': 1,
        'main_vs_krx_mismatch': 1,
        'krx_missing': 1,
        'failed_union': 2,
    }


def test_trading_halt_exception_is_removed_from_freshness_failures():
    missing = [{'stock_code': '084180', 'date': '2026-10-01'},
               {'stock_code': '196490', 'date': '2026-10-07'}]
    assert freshness_failure_counts(missing, [('084180', '2026-10-01')]) == {
        'raw_missing': 2, 'explained_exception': 1, 'failed': 1,
    }


def test_disclosure_aware_gap_keeps_liquidation_trading_as_failure():
    assert status_gap_is_explained('HALTED', '2026-09-30', '2026-10-01') is True
    assert status_gap_is_explained('DELISTED', '2026-09-30', '2026-10-01') is True
    assert status_gap_is_explained('LIQUIDATION_TRADING', '2026-10-06', '2026-10-07') is False
    assert status_gap_is_explained('TRADING', '2026-10-06', '2026-10-07') is False


class _ComparisonConn:
    def execute(self, sql, params=()):
        if 'FROM stock_price_daily' in sql:
            return _Rows([('005930', 101, 111, 91, 106, 11)])
        if 'FROM price_history' in sql:
            return _Rows([(100, 110, 90, 105, 10)])
        raise AssertionError(sql)


class _Rows:
    def __init__(self, rows): self.rows = rows
    def fetchall(self): return self.rows
    def fetchone(self): return self.rows[0] if self.rows else None


def test_one_official_mismatch_is_counted_by_field_without_constant():
    missing, mismatches = _official_comparison(_ComparisonConn(), {'005930'}, ['20261027'])
    assert missing == []
    assert mismatches == [{'stock_code': '005930', 'date': '2026-10-27',
                           'fields': ['open', 'high', 'low', 'close', 'volume']}]


def test_suspended_zero_ohlc_marker_is_an_explained_boundary_exception():
    official = (0, 0, 0, 3380, 0)
    main = (3380, 3380, 3380, 3380, 0)
    assert is_explained_suspended_marker(official, main, True) is True
    assert boundary_failure_counts([
        {'main': list(main), 'krx_official': list(official),
         'matches_main_krx': False, 'explained_suspended_marker': True},
    ])['failed_union'] == 0


def test_zero_ohlc_marker_is_krx_evidence_even_without_interval_row():
    official = (0, 0, 0, 3380, 0)
    assert is_explained_suspended_marker(official, None, False) is True
    assert is_explained_suspended_marker(official, (3370, 3370, 3370, 3370, 0), True) is False

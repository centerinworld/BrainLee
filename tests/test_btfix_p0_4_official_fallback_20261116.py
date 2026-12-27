from btfix_p0_4 import load_index_series, load_pit_universe_prices


class Conn:
    def execute(self, sql, params=()):
        class Result:
            def __init__(self, rows):
                self.rows = rows

            def fetchall(self):
                return self.rows

        if "security_master_history" in sql:
            return Result([("000001",)])
        if "FROM price_history" in sql:
            return Result([])
        if "FROM stock_price_daily" in sql:
            return Result([("000001", "20240102", 123.0)])
        raise AssertionError(sql)


class IndexConn:
    def execute(self, sql, params=()):
        class Result:
            def __init__(self, rows):
                self.rows = rows

            def fetchall(self):
                return self.rows

        if "FROM price_history" in sql:
            return Result([])
        if "FROM stock_price_daily" in sql:
            return Result([("20240102", 2500.0)])
        raise AssertionError(sql)


def test_official_daily_price_fills_price_history_mirror_hole():
    prices, counts, universe, exits = load_pit_universe_prices(Conn(), ["2024-01-02"])
    assert prices == {"2024-01-02": {"000001": 123.0}}
    assert counts == {"2024-01-02": 1}
    assert universe == {"2024-01-02": {"000001"}}
    assert exits["true_gap_count"] == 0
    assert exits["sources"]["stock_price_daily_fills"] == 1


def test_official_daily_price_fills_index_mirror_hole():
    result = load_index_series(IndexConn(), "KOSPI", ["2024-01-02"])
    assert result["values"] == [2500.0]
    assert "stock_price_daily.close_price fallback" in result["source"]


class MixedIndexConn:
    def execute(self, sql, params=()):
        class Result:
            def __init__(self, rows):
                self.rows = rows

            def fetchall(self):
                return self.rows

        if "FROM price_history" in sql:
            return Result([
                ("20240102", 100.0),
                ("20240104", 300.0),
            ])
        if "FROM stock_price_daily" in sql:
            return Result([
                ("20240102", 999.0),  # must not replace canonical 100
                ("20240103", 200.0),
                ("20240104", 888.0),  # must not replace canonical 300
            ])
        raise AssertionError(sql)


def test_official_fallback_fills_only_missing_dates_and_preserves_canonical():
    result = load_index_series(
        MixedIndexConn(), "KOSPI", ["2024-01-02", "2024-01-03", "2024-01-04"]
    )
    assert result["values"] == [100.0, 200.0, 300.0]

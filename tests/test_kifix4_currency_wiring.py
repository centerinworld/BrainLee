from collectors.yahoo_macro_collector import COUNTRY_CURRENCY_CATEGORIES, YAHOO_MACRO


def test_kifix4_country_currency_mappings_are_production_yahoo_series():
    expected = {"AU_USD_AUD": "AUDUSD=X", "CA_USD_CAD": "CAD=X"}
    assert {code: ticker for ticker, code in YAHOO_MACRO if code in expected} == expected
    assert {row[0]: row[7] for row in COUNTRY_CURRENCY_CATEGORIES} == expected
    assert all(row[6] == "YAHOO" and row[8] == "DAILY" for row in COUNTRY_CURRENCY_CATEGORIES)


def test_kifix4_category_seed_supports_execute_only_connection(monkeypatch):
    import collectors.yahoo_macro_collector as yahoo

    class FakeConnection:
        def __init__(self):
            self.executed = []

        def execute(self, sql, params):
            self.executed.append((sql, params))

        def commit(self):
            pass

        def close(self):
            pass

    conn = FakeConnection()
    monkeypatch.setattr(yahoo, "connect_primary_db", lambda: conn)
    monkeypatch.setattr(yahoo, "_log", lambda *args, **kwargs: None)
    monkeypatch.setattr(yahoo, "YAHOO_MACRO", [])

    assert yahoo.collect_yahoo_macro() == 0
    assert [params for _, params in conn.executed] == COUNTRY_CURRENCY_CATEGORIES


def test_kifix5_real_entrypoint_fetches_au_ca_with_stubbed_yahoo_and_writer(monkeypatch):
    import collectors.yahoo_macro_collector as yahoo

    class FakeFrame:
        empty = True

        def reset_index(self):
            return self

        def iterrows(self):
            return iter(())

    class FakeTicker:
        fetched = []

        def __init__(self, ticker):
            self.ticker = ticker
            FakeTicker.fetched.append(ticker)

        def history(self, **kwargs):
            return FakeFrame()

    class FakeYFinance:
        Ticker = FakeTicker

    class FakeConnection:
        def __init__(self):
            self.sql = []

        def executemany(self, sql, params):
            self.sql.append((sql, list(params)))

        def execute(self, sql, params):
            self.sql.append((sql, params))

        def commit(self):
            pass

        def close(self):
            pass

    conn = FakeConnection()
    monkeypatch.setitem(__import__("sys").modules, "yfinance", FakeYFinance)
    monkeypatch.setattr(yahoo, "connect_primary_db", lambda: conn)
    monkeypatch.setattr(yahoo, "_log", lambda *args, **kwargs: None)

    assert yahoo.collect_yahoo_macro(lookback_days=1) == 0
    assert {ticker for ticker, _ in yahoo.YAHOO_MACRO if ticker in FakeTicker.fetched} >= {
        "AUDUSD=X", "CAD=X"
    }

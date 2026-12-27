from collectors import naver_mobile_api as n


def test_to_num_and_hangul():
    assert n.to_num("5.69배") == 5.69 and n.to_num("31,809원") == 31809.0 and n.to_num("+15,381") == 15381.0
    assert n.to_num("-10,956") == -10956.0 and n.to_num("45.86%") == 45.86
    assert n.to_num("N/A") is None and n.to_num("") is None and n.to_num(None) is None
    assert n.hangul_to_eok("1,057조 5,918억") == 10575918.0
    assert n.hangul_to_eok("5,920억") == 5920.0 and n.hangul_to_eok("") is None


def test_parse_integration_sample():
    d = {"itemCode": "005930", "stockName": "삼성전자", "totalInfos": [
        {"code": "per", "value": "5.69배"}, {"code": "eps", "value": "31,809원"}, {"code": "pbr", "value": "1.95배"},
        {"code": "bps", "value": "92,903원"}, {"code": "cnsPer", "value": "3.97배"}, {"code": "dividendYieldRatio", "value": "0.92%"},
        {"code": "marketValue", "value": "1,057조 5,918억"}, {"code": "foreignRate", "value": "45.90%"},
        {"code": "highPriceOf52Weeks", "value": "380,000"}, {"code": "dividend", "value": "N/A"}]}
    r = n.parse_integration(d)
    assert r["per"] == 5.69 and r["eps"] == 31809.0 and r["pbr"] == 1.95 and r["cns_per"] == 3.97
    assert r["market_cap_억"] == 10575918.0 and r["dps"] is None and r["high52"] == 380000.0


def test_parse_market_value_and_trend_and_validation():
    rows = n.parse_market_value_stocks([{"itemCode": "005930", "stockName": "삼성전자", "closePrice": "180,900",
                                         "closePriceRaw": "180900", "fluctuationsRatio": "-8.13",
                                         "accumulatedTradingVolume": "17,706,899", "accumulatedTradingValue": "3,267,336",
                                         "marketValue": "10,575,918", "tradeStopType": {"name": "NORMAL"}}, {"stockName": "코드없음"}])
    assert len(rows) == 1 and rows[0]["close"] == 180900.0 and rows[0]["market_cap"] == 10575918.0 and rows[0]["trading_value"] == 3267336.0
    t = n.parse_trend([{"bizdate": "20261120", "foreignerPureBuyQuant": "-2,299,994", "organPureBuyQuant": "-1,915,397",
                        "individualPureBuyQuant": "+4,051,865", "foreignerHoldRatio": "45.86%", "closePrice": "180,900"},
                       {"bizdate": "bad"}])
    assert len(t) == 1 and t[0]["date"] == "2026-11-20" and t[0]["frn_net_qty"] == -2299994.0 and t[0]["ind_net_qty"] == 4051865.0
    assert n.get_integration("abc") is None and n.get_stock_trend("12") == []


def test_failures_return_empty_not_raise(monkeypatch):
    monkeypatch.setattr(n.requests, "get", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("net")))
    monkeypatch.setattr(n.time, "sleep", lambda s: None)
    assert n.get_integration("005930") is None and n.get_all_market_value("KOSPI") == [] and n.get_index_trend() is None


def test_malformed_payloads_do_not_raise():
    assert n.parse_integration(None)["per"] is None and n.parse_integration({"totalInfos": "x"})["per"] is None
    assert n.parse_market_value_stocks("bad") == [] and n.parse_market_value_stocks([1, None, {"itemCode": "005930"}])[0]["code"] == "005930"
    assert n.parse_trend({"a": 1}) == [] and n.parse_trend([1, {"bizdate": "20261120"}])[0]["date"] == "2026-11-20"


def test_partial_pagination_is_rejected(monkeypatch):
    monkeypatch.setattr(n.time, "sleep", lambda s: None)

    def page(market, p, size=n.PAGE_SIZE):
        if p == 1:
            return [{"code": f"A{i:05d}"} for i in range(100)], 250
        if p == 2:
            return [{"code": f"B{i:05d}"} for i in range(100)], 250
        return [], 250                                    # 3페이지 실패
    monkeypatch.setattr(n, "get_market_value_page", page)
    assert n.get_all_market_value("KOSPI") == []


def test_complete_pagination_returns_deduped_rows(monkeypatch):
    monkeypatch.setattr(n.time, "sleep", lambda s: None)
    data = {1: [{"code": f"A{i:05d}"} for i in range(100)], 2: [{"code": f"B{i:05d}"} for i in range(50)]}
    monkeypatch.setattr(n, "get_market_value_page", lambda m, p, size=n.PAGE_SIZE: (list(data[p]), 150))
    assert len(n.get_all_market_value("KOSPI")) == 150
    data[2][0] = {"code": "A00000"}                       # 중복 코드 → 종목 수 불일치 → 거부
    assert n.get_all_market_value("KOSPI") == []

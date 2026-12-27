from collectors import fnguide_financial_collector as collector


def test_income_comparison_lines_map_annual_and_quarterly(monkeypatch):
    headers = [{"YYMM": "2025/12", "CD": "Y25"}]
    qheaders = [{"YYMM": "2025/03", "CD": "Q25"}]
    rows = [
        {"NAME": "매출총이익", "Y25": "100", "Q25": "25"},
        {"NAME": "매출원가", "Y25": "60", "Q25": "15"},
        {"NAME": "법인세비용차감전계속사업이익", "Y25": "30", "Q25": "8"},
        {"NAME": "법인세비용", "Y25": "5", "Q25": "2"},
    ]

    def fake_json(endpoint, code, freq, basis):
        if endpoint == "getFinIncome":
            return (headers if freq == "Y" else qheaders, rows)
        return ([], [])

    monkeypatch.setattr(collector, "_fnguide_json", fake_json)
    result = collector.fetch_fnguide_all("005930", "CFS")

    assert result["annual"][2025]["gross_profit"] == 100 * 1e8
    assert result["annual"][2025]["cost_of_sales"] == 60 * 1e8
    assert result["annual"][2025]["pretax_income"] == 30 * 1e8
    assert result["annual"][2025]["tax_expense"] == 5 * 1e8
    assert result["quarterly"][2025][1]["gross_profit"] == 25 * 1e8
    assert result["quarterly"][2025][1]["tax_expense"] == 2 * 1e8


def test_income_lines_keep_ofs_basis_and_quarter_mapping(monkeypatch):
    calls = []
    headers = [{"YYMM": "2024/12", "CD": "Y24"}]
    qheaders = [
        {"YYMM": "2024/03", "CD": "Q24_1"},
        {"YYMM": "2024/06", "CD": "Q24_2"},
        {"YYMM": "2024/09", "CD": "Q24_3"},
    ]
    rows = [{"NAME": "매출총이익", "Y24": "100", "Q24_1": "20", "Q24_2": "30", "Q24_3": "40"}]

    def fake_json(endpoint, code, freq, basis):
        calls.append((endpoint, freq, basis))
        if endpoint == "getFinIncome":
            return (headers if freq == "Y" else qheaders, rows)
        return ([], [])

    monkeypatch.setattr(collector, "_fnguide_json", fake_json)
    result = collector.fetch_fnguide_all("000660", "OFS")

    assert {basis for _, _, basis in calls} == {"P"}
    assert result["annual"][2024]["gross_profit"] == 100 * 1e8
    assert result["quarterly"][2024][1]["gross_profit"] == 20 * 1e8
    assert result["quarterly"][2024][2]["gross_profit"] == 30 * 1e8
    assert result["quarterly"][2024][3]["gross_profit"] == 40 * 1e8
    assert 4 not in result["quarterly"][2024]

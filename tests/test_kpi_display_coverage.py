from scripts.review.kpi_display_coverage import displayed_field_coverage, classify_all_diff_cells, dart_confirmed_coverage, dart_source_rows, rows_from_connection, _snapshot_field_is_comparable, _interest_source_is_comparable


def test_unverifiable_dart_013_is_separate_from_headline_counts(tmp_path):
    import csv
    from scripts.review.kpi_display_coverage import summarize_coverage, load_unverifiable_dart_013
    path = tmp_path / "unverifiable.csv"
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["stock_code", "year", "quarter", "is_annual", "report_type", "basis", "field"])
        writer.writeheader(); writer.writerow({"stock_code": "A", "year": 2025, "quarter": 0, "is_annual": True, "report_type": "CFS", "basis": "CFS", "field": "revenue"})
    row = {"stock_code": "A", "year": 2025, "quarter": 0, "is_annual": True, "report_type": "CFS", "basis": "CFS", "field": "revenue", "value": None}
    summary = summarize_coverage(displayed_field_coverage([row], [], fields=("revenue",), unverifiable_dart_013_keys=load_unverifiable_dart_013(path)))
    assert summary["overall"]["unverifiable_dart_013"] == 0
    assert summary["overall"]["cells_total"] == 1
    assert summary["overall"]["NULL"] == 1

    q4 = tmp_path / "unverifiable_q4.csv"
    with q4.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["stock_code", "year", "quarter", "is_annual", "report_type", "basis", "field"])
        writer.writeheader(); writer.writerow({"stock_code": "B", "year": 2025, "quarter": 4, "is_annual": "False", "report_type": "CFS", "basis": "CFS", "field": "revenue"})
    q4row = {"stock_code": "B", "year": 2025, "quarter": 4, "is_annual": False, "report_type": "CFS", "basis": "CFS", "field": "revenue", "value": None}
    q4summary = summarize_coverage(displayed_field_coverage([q4row], [], fields=("revenue",), unverifiable_dart_013_keys=load_unverifiable_dart_013(q4)))
    assert q4summary["overall"]["unverifiable_dart_013"] == 0


def test_unverifiable_dart_013_bad_path_raises():
    import pytest
    from scripts.review.kpi_display_coverage import load_unverifiable_dart_013
    with pytest.raises(ValueError, match="unable to read unverifiable DART 013 CSV"):
        load_unverifiable_dart_013("/definitely/missing/unverifiable.csv")


def test_unverifiable_dart_013_owns_unverifiable_bucket():
    from scripts.review.kpi_display_coverage import summarize_coverage
    rows = [{"field": "revenue", "period": "2025A", "cells_total": 2,
             "verified": 0, "differ": 0, "unverifiable": 1,
             "unverifiable_dart_013": 1, "NULL": 0}]
    summary = summarize_coverage(rows)
    assert summary["overall"]["cells_total"] == 2
    assert summary["overall"]["verified"] + summary["overall"]["differ"] + summary["overall"]["unverifiable"] + summary["overall"]["NULL"] + summary["overall"]["unverifiable_dart_013"] == 2


def test_displayed_field_coverage_200k_cells_with_50k_unverifiable_keys_under_five_seconds():
    import time
    from scripts.review.kpi_display_coverage import displayed_field_coverage
    rows = [{"stock_code": f"S{i:06d}", "year": 2025, "quarter": 0,
             "is_annual": True, "report_type": "CFS", "basis": "CFS",
             "field": "revenue", "value": None} for i in range(200_000)]
    keys = {((row["stock_code"], 2025, 0, True, "CFS", "CFS"), "revenue")
            for row in rows[:50_000]}
    started = time.perf_counter()
    result = displayed_field_coverage(rows, [], fields=("revenue",),
                                      unverifiable_dart_013_keys=keys)
    elapsed = time.perf_counter() - started
    assert sum(item["cells_total"] for item in result) == 200_000
    assert sum(item["unverifiable_dart_013"] for item in result) == 0
    assert elapsed < 5, f"coverage took {elapsed:.3f}s"


def _write_raw(path, rows):
    import gzip, json
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(json.dumps(rows).encode()))


def test_dart_extended_fields_use_owner_raw_line_selection_and_missing_file(monkeypatch, tmp_path):
    import scripts.review.kpi_display_coverage as coverage
    class N:
        RAW_DART = tmp_path
        @staticmethod
        def dart_key_for_fiscal(code, year, quarter): return year, quarter
        @staticmethod
        def dart_raw_path(code, year, quarter, fs): return tmp_path / str(code) / f"{year}_{quarter}_{fs}.json.gz"
        @staticmethod
        def raw_currency(*args): return "KRW"
    monkeypatch.setitem(__import__("sys").modules, "fin_norm", N)
    monkeypatch.setitem(__import__("sys").modules, "fin_norm", N)
    rows = [
        {"sj_div": "IS", "account_id": "ifrs-full_GrossProfit", "thstrm_amount": "11"},
        {"sj_div": "IS", "account_id": "ifrs-full_CostOfSales", "thstrm_amount": "12"},
        {"sj_div": "IS", "account_id": "ifrs-full_ProfitLossBeforeTax", "thstrm_amount": "13"},
        {"sj_div": "IS", "account_id": "ifrs-full_IncomeTaxExpense", "thstrm_amount": "14"},
        {"sj_div": "BS", "account_id": "ifrs-full_CashAndCashEquivalents", "thstrm_amount": "15"},
        {"sj_div": "IS", "account_id": "ifrs-full_BasicEarningsLossPerShare", "thstrm_amount": "16"},
    ]
    _write_raw(tmp_path / "A/2025_0_CFS.json.gz", rows)
    fields = ("gross_profit", "cost_of_sales", "pretax_income", "tax_expense", "cash", "eps")
    display = [{"stock_code": "A", "year": 2025, "quarter": 0, "is_annual": True, "report_type": "CFS", "basis": "CFS", "field": f, "value": i + 11} for i, f in enumerate(fields)]
    result = dart_confirmed_coverage(display, [], raw_root=tmp_path, fields=fields)
    assert result["total"]["dart_confirmed"] == 6
    missing = dict(display[0], stock_code="M")
    assert dart_confirmed_coverage([missing], [], raw_root=tmp_path, fields=("gross_profit",))["total"]["without_any_source"] == 1


def test_dart_extended_reuses_parsed_payload_for_each_field(monkeypatch, tmp_path):
    import scripts.review.kpi_display_coverage as coverage
    import json
    class N:
        RAW_DART = tmp_path
        @staticmethod
        def dart_key_for_fiscal(code, year, quarter): return year, quarter
        @staticmethod
        def dart_raw_path(code, year, quarter, fs): return tmp_path / str(code) / f"{year}_{quarter}_{fs}.json.gz"
        @staticmethod
        def raw_currency(*args): return "KRW"
    monkeypatch.setitem(__import__("sys").modules, "fin_norm", N)
    rows = [{"sj_div": "IS", "account_id": "ifrs-full_GrossProfit", "thstrm_amount": "11"}]
    _write_raw(tmp_path / "A/2025_0_CFS.json.gz", rows)
    display = [{"stock_code": "A", "year": 2025, "quarter": 0, "is_annual": True,
                "report_type": "CFS", "basis": "CFS", "field": "gross_profit", "value": 11}]
    calls = 0
    original = coverage.json.loads
    def counted(payload, *args, **kwargs):
        nonlocal calls
        calls += 1
        return original(payload, *args, **kwargs)
    monkeypatch.setattr(coverage.json, "loads", counted)
    coverage.dart_confirmed_coverage(display * 3, [], raw_root=tmp_path, fields=("gross_profit",))
    assert calls == 1


def test_extended_match_mismatch_and_no_raw_file_each_field(monkeypatch, tmp_path):
    import scripts.review.kpi_display_coverage as coverage
    class N:
        RAW_DART = tmp_path
        @staticmethod
        def dart_key_for_fiscal(code, year, quarter): return year, quarter
        @staticmethod
        def dart_raw_path(code, year, quarter, fs): return tmp_path / str(code) / f"{year}_{quarter}_{fs}.json.gz"
        @staticmethod
        def raw_currency(*args): return "KRW"
    monkeypatch.setitem(__import__("sys").modules, "fin_norm", N)
    fields = ("gross_profit", "cost_of_sales", "pretax_income", "tax_expense", "cash", "eps")
    ids = {"gross_profit":"ifrs-full_GrossProfit", "cost_of_sales":"ifrs-full_CostOfSales", "pretax_income":"ifrs-full_ProfitLossBeforeTax", "tax_expense":"ifrs-full_IncomeTaxExpense", "cash":"ifrs-full_CashAndCashEquivalents", "eps":"ifrs-full_BasicEarningsLossPerShare"}
    _write_raw(tmp_path / "A/2025_0_CFS.json.gz", [{"sj_div":"BS" if f == "cash" else "IS", "account_id":ids[f], "thstrm_amount":"10"} for f in fields])
    rows = [{"stock_code":"A", "year":2025, "quarter":0, "is_annual":True, "report_type":"CFS", "basis":"CFS", "field":f, "value":10} for f in fields]
    rows[1]["value"] = 9_000_000
    rows.append(dict(rows[0], stock_code="M"))
    result = dart_confirmed_coverage(rows, [], raw_root=tmp_path, fields=fields)
    assert result["fields"]["cost_of_sales"]["dart_differ"] == 1
    assert result["fields"]["gross_profit"]["dart_confirmed"] == 1
    assert result["fields"]["gross_profit"]["without_any_source"] == 1
    assert result["fields"]["gross_profit"]["raw_file_missing"] == 1


def test_extended_eps_requires_exact_krw_match(monkeypatch, tmp_path):
    import scripts.review.kpi_display_coverage as coverage
    class N:
        RAW_DART = tmp_path
        @staticmethod
        def dart_key_for_fiscal(code, year, quarter): return year, quarter
        @staticmethod
        def dart_raw_path(code, year, quarter, fs): return tmp_path / str(code) / f"{year}_{quarter}_{fs}.json.gz"
        @staticmethod
        def raw_currency(*args): return "KRW"
    monkeypatch.setitem(__import__("sys").modules, "fin_norm", N)
    _write_raw(tmp_path / "A/2025_0_CFS.json.gz", [{
        "sj_div": "IS", "account_id": "ifrs-full_BasicEarningsLossPerShare", "thstrm_amount": "10"
    }])
    row = {"stock_code": "A", "year": 2025, "quarter": 0, "is_annual": True,
           "report_type": "CFS", "basis": "CFS", "field": "eps", "value": 10.5}
    result = coverage.dart_confirmed_coverage([row], [], raw_root=tmp_path, fields=("eps",))
    assert result["fields"]["eps"]["dart_differ"] == 1
    assert result["fields"]["eps"]["dart_confirmed"] == 0


def test_legacy_headline_scope_is_unchanged_when_extended_tier_is_added():
    from scripts.review.kpi_display_coverage import summarize_coverage, DART_CONFIRMED_FIELDS, DART_EXTENDED_FIELDS
    legacy = [{"field": f, "period": "2025A", "cells_total": 1, "verified": 1, "differ": 0, "unverifiable": 0, "NULL": 0} for f in DART_CONFIRMED_FIELDS]
    extended = legacy + [{"field": f, "period": "2025A", "cells_total": 1, "verified": 0, "differ": 0, "unverifiable": 1, "NULL": 0} for f in DART_EXTENDED_FIELDS]
    before = summarize_coverage(legacy)["overall"]
    after = summarize_coverage([r for r in extended if r["field"] in DART_CONFIRMED_FIELDS])["overall"]
    assert before == after

def test_dart_non_krw_currency_is_unverifiable_and_not_emitted(monkeypatch, tmp_path):
    import scripts.review.kpi_display_coverage as coverage
    class N:
        RAW_DART = tmp_path
        @staticmethod
        def dart_key_for_fiscal(code, year, quarter): return year, quarter
        @staticmethod
        def raw_currency(code, year, quarter, fs): return "USD"
        @staticmethod
        def raw(code, year, quarter, fs, field, col="thstrm_amount"): return 123
    (tmp_path / "A").mkdir()
    (tmp_path / "A/2026_3_CFS.json.gz").touch()
    monkeypatch.setitem(__import__("sys").modules, "fin_norm", N)
    row = {"stock_code": "A", "year": 2026, "quarter": 3, "is_annual": False,
           "report_type": "CFS", "basis": "CFS", "field": "revenue", "value": 123}
    tier = coverage.dart_confirmed_coverage([row], [], raw_root=tmp_path, fields=("revenue",))
    assert tier["total"]["without_any_source"] == 1
    assert tier["unverifiable_reasons"]["fx_not_krw"] == 1
    assert coverage.dart_source_rows([row], [], raw_root=tmp_path, fields=("revenue",)) == []


def test_dart_matching_source_row_is_still_emitted(monkeypatch, tmp_path):
    import scripts.review.kpi_display_coverage as coverage

    class N:
        RAW_DART = tmp_path
        @staticmethod
        def dart_key_for_fiscal(code, year, quarter): return year, quarter
        @staticmethod
        def raw(code, year, quarter, fs, field, col="thstrm_amount"):
            return 101 if quarter == 0 else 40

    (tmp_path / "A").mkdir()
    (tmp_path / "A/2024_0_CFS.json.gz").touch()
    (tmp_path / "A/2024_3_CFS.json.gz").touch()
    monkeypatch.setitem(__import__("sys").modules, "fin_norm", N)
    row = {"stock_code": "A", "year": 2024, "quarter": 4, "is_annual": False,
           "report_type": "CFS", "basis": "CFS", "field": "operating_profit", "value": 61}
    assert len(coverage.dart_source_rows([row], [dict(row)], raw_root=tmp_path,
                                         fields=("operating_profit",))) == 1


def test_dart_large_value_mismatch_is_emitted_and_classified_as_differ(monkeypatch, tmp_path):
    import scripts.review.kpi_display_coverage as coverage

    class N:
        RAW_DART = tmp_path
        @staticmethod
        def dart_key_for_fiscal(code, year, quarter): return year, quarter
        @staticmethod
        def raw(code, year, quarter, fs, field, col="thstrm_amount"):
            return 101 if quarter == 0 else 40

    (tmp_path / "A").mkdir()
    (tmp_path / "A/2024_0_CFS.json.gz").touch()
    (tmp_path / "A/2024_3_CFS.json.gz").touch()
    monkeypatch.setitem(__import__("sys").modules, "fin_norm", N)
    row = {"stock_code": "A", "year": 2024, "quarter": 4, "is_annual": False,
           "report_type": "CFS", "basis": "CFS", "field": "operating_profit", "value": 70_000_000}
    source_rows = coverage.dart_source_rows([row], [], raw_root=tmp_path,
                                            fields=("operating_profit",))
    assert len(source_rows) == 1
    assert source_rows[0]["value"] == 61
    assert displayed_field_coverage([row], source_rows, fields=("operating_profit",))[0]["differ"] == 1


def test_dart_mismatch_is_emitted_and_classified_as_differ(monkeypatch, tmp_path):
    class N:
        RAW_DART = tmp_path
        @staticmethod
        def dart_key_for_fiscal(code, year, quarter): return year, quarter
        @staticmethod
        def raw(code, year, quarter, fs, field, col="thstrm_amount"):
            return 3_000_000_000 if col == "thstrm_amount" else 1_000_000_000

    (tmp_path / "A").mkdir()
    (tmp_path / "A/2024_0_CFS.json.gz").touch()
    (tmp_path / "A/2024_3_CFS.json.gz").touch()
    monkeypatch.setitem(__import__("sys").modules, "fin_norm", N)
    row = {"stock_code": "A", "year": 2024, "quarter": 4, "is_annual": False,
           "report_type": "CFS", "basis": "CFS", "field": "operating_profit", "value": 1_500_000_000}
    dart_rows = dart_source_rows([row], [], raw_root=tmp_path)
    assert len(dart_rows) == 1
    result = displayed_field_coverage([row], dart_rows, fields=("operating_profit",))
    assert result[0]["verified"] == 0
    assert result[0]["differ"] == 1
    assert result[0]["unverifiable"] == 0


def test_snapshot_loader_includes_four_income_fields_and_derives_q4():
    class Conn:
        class Result(list):
            def fetchall(self):
                return self

        def execute(self, query, params=None):
            if "information_schema.columns" in query:
                return self.Result((field,) for field in ("gross_profit", "cost_of_sales", "pretax_income", "tax_expense"))
            if "FROM financial_data" in query:
                return self.Result()
            if "FROM financial_field_verification" in query:
                return self.Result()
            if "FROM financial_source_snapshot" in query:
                return self.Result([
                        ("A", 2025, 0, True, "CFS", None, None, None, '{"gross_profit": 100.0, "cost_of_sales": 200.0, "pretax_income": 80.0, "tax_expense": 20.0}', "2026-02-15"),
                        ("A", 2025, 3, False, "CFS", None, None, None, '{"gross_profit": 60.0, "cost_of_sales": 120.0, "pretax_income": 50.0, "tax_expense": 12.0}', "2026-02-15"),
                ])
            if "FROM financial_extra_accounts" in query:
                return self.Result()
            if "FROM security_share_history" in query:
                return self.Result()
            raise AssertionError(query)

    _, sources, _ = rows_from_connection(Conn())
    q4 = {(row["field"], row["value"]) for row in sources if row["quarter"] == 4}
    assert q4 == {("gross_profit", 40.0), ("cost_of_sales", 80.0), ("pretax_income", 30.0), ("tax_expense", 8.0)}


def test_dart_q4_annual_minus_q3_and_float32(monkeypatch, tmp_path):
    class N:
        RAW_DART = tmp_path
        @staticmethod
        def dart_key_for_fiscal(code, year, quarter): return year, quarter
        @staticmethod
        def raw(code, year, quarter, fs, field, col="thstrm_amount"):
            return {(0, "thstrm_amount"): 300_000_000, (3, "thstrm_add_amount"): 100_000_000}[quarter, col]
    (tmp_path / "A").mkdir(); (tmp_path / "A/2024_0_CFS.json.gz").touch(); (tmp_path / "A/2024_3_CFS.json.gz").touch()
    monkeypatch.setitem(__import__("sys").modules, "fin_norm", N)
    row = {"stock_code":"A", "year":2024, "quarter":4, "is_annual":False, "report_type":"CFS", "basis":"CFS", "field":"revenue", "value":200_000_000.5}
    result = dart_confirmed_coverage([row], [], raw_root=tmp_path)
    assert result["cells"][0]["dart_value"] == 200_000_000
    assert result["total"]["dart_confirmed"] == 1


def test_dart_q3_uses_that_quarters_three_month_value_and_mismatch_differs(monkeypatch, tmp_path):
    class N:
        RAW_DART = tmp_path
        @staticmethod
        def dart_key_for_fiscal(code, year, quarter): return year, quarter
        @staticmethod
        def raw(code, year, quarter, fs, field, col="thstrm_amount"):
            assert quarter == 3
            assert col == "thstrm_amount"
            return 300

    (tmp_path / "A").mkdir()
    (tmp_path / "A/2026_3_CFS.json.gz").touch()
    monkeypatch.setitem(__import__("sys").modules, "fin_norm", N)
    row = {"stock_code": "A", "year": 2026, "quarter": 3, "is_annual": False,
           "report_type": "CFS", "basis": "CFS", "field": "revenue", "value": 3_000_000}
    dart_rows = dart_source_rows([row], [], raw_root=tmp_path, fields=("revenue",))
    assert dart_rows[0]["value"] == 300
    result = displayed_field_coverage([row], dart_rows, fields=("revenue",))
    assert result[0]["verified"] == 0
    assert result[0]["differ"] == 1
    assert result[0]["unverifiable"] == 0


def test_dart_q4_balance_sheet_uses_period_end_thstrm(monkeypatch, tmp_path):
    class N:
        RAW_DART = tmp_path
        @staticmethod
        def dart_key_for_fiscal(code, year, quarter): return year, quarter
        @staticmethod
        def raw(code, year, quarter, fs, field, col="thstrm_amount"):
            assert col == "thstrm_amount"
            return {0: 700, 4: 400}[quarter]
    (tmp_path / "A").mkdir(); (tmp_path / "A/2024_0_CFS.json.gz").touch(); (tmp_path / "A/2024_4_CFS.json.gz").touch()
    monkeypatch.setitem(__import__("sys").modules, "fin_norm", N)
    row = {"stock_code":"A", "year":2024, "quarter":4, "is_annual":False,
           "report_type":"CFS", "basis":"CFS", "field":"total_equity", "value":700}
    result = dart_confirmed_coverage([row], [], raw_root=tmp_path)
    assert result["cells"][0]["dart_value"] == 700
    assert result["total"]["dart_confirmed"] == 1


def test_dart_q4_balance_sheet_uses_annual_file_when_values_differ(monkeypatch, tmp_path):
    class N:
        RAW_DART = tmp_path
        @staticmethod
        def dart_key_for_fiscal(code, year, quarter): return year, quarter
        @staticmethod
        def raw(code, year, quarter, fs, field, col="thstrm_amount"):
            return {0: 900, 4: 400}[quarter]
    (tmp_path / "A").mkdir(); (tmp_path / "A/2024_0_CFS.json.gz").touch(); (tmp_path / "A/2024_4_CFS.json.gz").touch()
    monkeypatch.setitem(__import__("sys").modules, "fin_norm", N)
    row = {"stock_code":"A", "year":2024, "quarter":4, "is_annual":False,
           "report_type":"CFS", "basis":"CFS", "field":"total_equity", "value":900}
    result = dart_confirmed_coverage([row], [], raw_root=tmp_path)
    assert result["cells"][0]["dart_value"] == 900
    assert result["total"]["dart_confirmed"] == 1


def test_dart_cfs_net_income_uses_parent_account(monkeypatch, tmp_path):
    import fin_norm
    assert fin_norm.preferred_financial_account_ids("net_income", "CFS")[0] == "ifrs-full_ProfitLossAttributableToOwnersOfParent"

    class N:
        RAW_DART = tmp_path

        @staticmethod
        def dart_key_for_fiscal(code, year, quarter):
            return year, quarter

        @staticmethod
        def raw(code, year, quarter, fs, field, col="thstrm_amount"):
            account_id = {
                ("CFS", "net_income"): "ifrs-full_ProfitLossAttributableToOwnersOfParent",
                ("OFS", "net_income"): "ifrs-full_ProfitLoss",
            }[(fs, field)]
            assert account_id == ("ifrs-full_ProfitLossAttributableToOwnersOfParent"
                                  if fs == "CFS" else "ifrs-full_ProfitLoss")
            return {"ifrs-full_ProfitLossAttributableToOwnersOfParent": 90,
                    "ifrs-full_ProfitLoss": 100}[account_id]

    monkeypatch.setitem(__import__("sys").modules, "fin_norm", N)
    (tmp_path / "A").mkdir()
    (tmp_path / "A/2024_0_CFS.json.gz").touch()
    row = {"stock_code": "A", "year": 2024, "quarter": 0, "is_annual": True,
           "report_type": "CFS", "basis": "CFS", "field": "net_income", "value": 90}
    result = dart_confirmed_coverage([row], [], raw_root=tmp_path)
    assert result["cells"][0]["dart_value"] == 90
    assert result["total"]["dart_confirmed"] == 1


def test_dart_annual_uses_next_year_restated_prior_amount(monkeypatch, tmp_path):
    class N:
        RAW_DART = tmp_path

        @staticmethod
        def dart_key_for_fiscal(code, year, quarter):
            return year, quarter

        @staticmethod
        def raw(code, year, quarter, fs, field, col="thstrm_amount"):
            return {(2020, "thstrm_amount"): 100, (2021, "frmtrm_amount"): 120}[(year, col)]

    (tmp_path / "A").mkdir()
    (tmp_path / "A/2020_0_CFS.json.gz").touch()
    (tmp_path / "A/2021_0_CFS.json.gz").touch()
    monkeypatch.setitem(__import__("sys").modules, "fin_norm", N)
    row = {"stock_code": "A", "year": 2020, "quarter": 0, "is_annual": True,
           "report_type": "CFS", "basis": "CFS", "field": "revenue", "value": 120}
    result = dart_confirmed_coverage([row], [], raw_root=tmp_path)
    assert result["cells"][0]["dart_value"] == 120


def test_dart_annual_uses_next_year_restated_prior_amount_for_2023_plus(monkeypatch, tmp_path):
    class N:
        RAW_DART = tmp_path

        @staticmethod
        def dart_key_for_fiscal(code, year, quarter):
            return year, quarter

        @staticmethod
        def raw(code, year, quarter, fs, field, col="thstrm_amount"):
            return {(2023, "thstrm_amount"): 200, (2024, "frmtrm_amount"): 230}[(year, col)]

    (tmp_path / "A").mkdir()
    (tmp_path / "A/2023_0_CFS.json.gz").touch()
    (tmp_path / "A/2024_0_CFS.json.gz").touch()
    monkeypatch.setitem(__import__("sys").modules, "fin_norm", N)
    row = {"stock_code": "A", "year": 2023, "quarter": 0, "is_annual": True,
           "report_type": "CFS", "basis": "CFS", "field": "revenue", "value": 230}
    result = dart_confirmed_coverage([row], [], raw_root=tmp_path)
    assert result["cells"][0]["dart_value"] == 230


def test_dart_annual_falls_back_without_next_year_file(monkeypatch, tmp_path):
    class N:
        RAW_DART = tmp_path

        @staticmethod
        def dart_key_for_fiscal(code, year, quarter):
            return year, quarter

        @staticmethod
        def raw(code, year, quarter, fs, field, col="thstrm_amount"):
            assert col == "thstrm_amount"
            return 300

    (tmp_path / "A").mkdir()
    (tmp_path / "A/2020_0_CFS.json.gz").touch()
    monkeypatch.setitem(__import__("sys").modules, "fin_norm", N)
    row = {"stock_code": "A", "year": 2020, "quarter": 0, "is_annual": True,
           "report_type": "CFS", "basis": "CFS", "field": "revenue", "value": 300}
    result = dart_confirmed_coverage([row], [], raw_root=tmp_path)
    assert result["cells"][0]["dart_value"] == 300


def test_dart_requires_same_basis_and_missing_raw_is_unverifiable(monkeypatch, tmp_path):
    class N:
        RAW_DART = tmp_path
        @staticmethod
        def dart_key_for_fiscal(code, year, quarter): return year, quarter
        @staticmethod
        def raw(*args, **kwargs): return 10
    monkeypatch.setitem(__import__("sys").modules, "fin_norm", N)
    row = {"stock_code":"A", "year":2024, "quarter":0, "is_annual":True, "report_type":"CFS", "basis":"CFS", "field":"net_income", "value":10}
    source = [{**row, "report_type":"OFS", "basis":"OFS", "value":10}]
    result = dart_confirmed_coverage([row], source, raw_root=tmp_path)
    assert result["total"] == {"dart_confirmed": 0, "dart_differ": 0, "without_any_source": 1}


def test_cash_requires_explicit_fnguide_account_identity():
    assert not _snapshot_field_is_comparable("cash", {"cash": 100})
    assert not _snapshot_field_is_comparable("cash", {"cash": 100, "_provenance": {"source_account_id": "aggregate_cash"}})
    assert _snapshot_field_is_comparable("cash", {"cash": 100, "_provenance": {"source_account_id": "ifrs-full_CashAndCashEquivalents"}})


def test_non_cash_snapshot_fields_keep_scalar_identity():
    assert _snapshot_field_is_comparable("eps", {"eps": 1})


def test_interest_requires_fnguide_row_key_in_addition_to_pg_account():
    assert not _interest_source_is_comparable("ifrs-full_InterestExpense", "이자비용")
    assert _interest_source_is_comparable("ifrs-full_InterestExpense", "이자비용", "row-1")
    assert not _interest_source_is_comparable("dart_InterestExpenseFinanceExpense", "이자비용", "row-1")


def test_differing_value_is_not_verified():
    rows = displayed_field_coverage(
        [{"field": "revenue", "period": "2024A", "value": 10_000_000}],
        [{"field": "revenue", "period": "2024A", "value": 20_000_001}],
    )
    assert rows[0]["verified"] == 0
    assert rows[0]["differ"] == 1


def test_per_share_is_unverifiable_without_share_change_evidence():
    row = {"stock_code": "001290", "year": 2025, "quarter": 4, "is_annual": True, "field": "bps", "value": 9018}
    source = {**row, "value": 1803.58, "snapshot_date": "2026-02-15"}
    assert displayed_field_coverage([row], [source], fields=("bps",))[0]["unverifiable"] == 1


def test_per_share_is_comparable_only_when_history_has_no_change():
    row = {"stock_code": "001290", "year": 2025, "quarter": 4, "is_annual": True, "field": "bps", "value": 9018}
    source = {**row, "value": 1803.58, "snapshot_date": "2026-02-15"}
    history = [{"stock_code": "001290", "effective_from": "2020-01-01", "effective_to": None, "shares_issued": 100}]
    assert displayed_field_coverage([row], [source], fields=("bps",), share_history=history)[0]["differ"] == 1
    changed = [*history, {"stock_code": "001290", "effective_from": "2026-01-01", "effective_to": None, "shares_issued": 500}]
    assert displayed_field_coverage([row], [source], fields=("bps",), share_history=changed)[0]["unverifiable"] == 1


def test_per_share_history_is_indexed_once_for_repeated_cells():
    from scripts.review import kpi_display_coverage as coverage

    coverage._SHARE_HISTORY_INDEX_CACHE.clear()
    history = [{"stock_code": "A", "effective_from": "2020-01-01", "effective_to": None, "shares_issued": 10}]
    rows = [{"stock_code": "A", "year": year, "quarter": 4, "is_annual": True, "field": "bps", "value": 1}
            for year in range(2022, 2027)]
    sources = [{**row, "source": "fnguide", "value": 2, "snapshot_date": f"{row['year']}-12-31"} for row in rows]
    displayed_field_coverage(rows, sources, fields=("bps",), share_history=history)
    assert len(coverage._SHARE_HISTORY_INDEX_CACHE) == 1


def test_per_share_is_unverifiable_when_snapshot_date_is_unknown_or_before_period():
    row = {"stock_code": "A", "year": 2025, "quarter": 4, "is_annual": True, "field": "eps", "value": 10}
    history = [{"stock_code": "A", "effective_from": "2020-01-01", "effective_to": None, "shares_issued": 100}]
    unknown = {**row, "value": 9}
    before = {**row, "value": 9, "snapshot_date": "2025-01-01"}
    assert displayed_field_coverage([row], [unknown], fields=("eps",), share_history=history)[0]["unverifiable"] == 1
    assert displayed_field_coverage([row], [before], fields=("eps",), share_history=history)[0]["unverifiable"] == 1


def test_per_share_gap_is_never_precision():
    row = {"stock_code": "A", "year": 2025, "quarter": 4, "is_annual": True, "field": "eps", "value": 443}
    source = {**row, "value": 166.84, "snapshot_date": "2026-02-15"}
    history = [{"stock_code": "A", "effective_from": "2020-01-01", "effective_to": None, "shares_issued": 100}]
    assert classify_all_diff_cells([row], [source], share_history=history)[0]["classification"] == "real"


def test_identity_keeps_report_type_and_basis_separate_and_dedupes_duplicates():
    rows = displayed_field_coverage(
        [
            {"stock_code": "005930", "year": 2024, "quarter": 4, "is_annual": False,
             "report_type": "CFS", "basis": "CFS", "id": 1, "field": "revenue", "value": 10},
            {"stock_code": "005930", "year": 2024, "quarter": 4, "is_annual": False,
             "report_type": "CFS", "basis": "CFS", "id": 2, "field": "revenue", "value": 20},
            {"stock_code": "005930", "year": 2024, "quarter": 4, "is_annual": False,
             "report_type": "OFS", "basis": "OFS", "id": 3, "field": "revenue", "value": 30},
        ],
        [
            {"stock_code": "005930", "year": 2024, "quarter": 4, "is_annual": False,
             "report_type": "CFS", "basis": "CFS", "field": "revenue", "value": 20},
            {"stock_code": "005930", "year": 2024, "quarter": 4, "is_annual": False,
             "report_type": "OFS", "basis": "OFS", "field": "revenue", "value": 30},
        ],
    )
    assert sum(row["cells_total"] for row in rows) == 2
    assert sum(row["verified"] for row in rows) == 2


def test_annual_quarter_4_is_period_a_and_real_q4_stays_quarterly():
    rows = [
        {"stock_code": "011170", "year": 2025, "quarter": 4, "is_annual": True,
         "report_type": "OFS", "data_source": "dart", "id": 1, "field": "revenue", "value": 100},
        {"stock_code": "011170", "year": 2025, "quarter": 0, "is_annual": True,
         "report_type": "OFS", "data_source": "fnguide", "id": 2, "field": "revenue", "value": 90},
        {"stock_code": "011170", "year": 2025, "quarter": 4, "is_annual": False,
         "report_type": "OFS", "data_source": "fnguide", "id": 3, "field": "revenue", "value": 25},
    ]
    sources = [
        {"stock_code": "011170", "year": 2025, "quarter": 0, "is_annual": True,
         "report_type": "OFS", "field": "revenue", "value": 90},
        {"stock_code": "011170", "year": 2025, "quarter": 4, "is_annual": False,
         "report_type": "OFS", "field": "revenue", "value": 25},
    ]
    report = displayed_field_coverage(rows, sources)
    assert {(r["period"], r["cells_total"], r["verified"]) for r in report} == {("2025A", 1, 1), ("2025Q4", 1, 1)}


def test_summary_partitions_every_cell():
    from scripts.review.kpi_display_coverage import summarize_coverage
    report = summarize_coverage([{"field": "revenue", "period": "2024A", "cells_total": 4,
                                 "verified": 1, "differ": 1, "unverifiable": 1, "NULL": 1}])
    assert report["overall"]["cells_total"] == 4
    assert report["overall"]["cells_total"] == sum(report["overall"][k] for k in ("verified", "differ", "unverifiable", "NULL"))


def test_ofs_row_with_consolidated_source_is_unverifiable():
    rows = displayed_field_coverage(
        [{"stock_code": "031210", "year": 2026, "quarter": 1, "report_type": "OFS", "field": "revenue", "value": 141_700_000_000}],
        [{"stock_code": "031210", "year": 2026, "quarter": 1, "report_type": "CFS", "basis": "CFS", "field": "revenue", "value": 829_600_000_000}],
    )
    assert rows[0]["unverifiable"] == 1
    assert rows[0]["differ"] == 0


def test_differ_classification_covers_precision_and_real():
    rows = [{"stock_code": "A", "year": 2025, "quarter": 3, "report_type": "CFS", "field": "revenue", "value": 5_847_000_000_000},
            {"stock_code": "B", "year": 2025, "quarter": 3, "report_type": "CFS", "field": "revenue", "value": 1_234_567_891}]
    sources = [{**rows[0], "value": 5_847_025_000_000}, {**rows[1], "value": 1_999_999_999}]
    classes = [x["classification"] for x in classify_all_diff_cells(rows, sources)]
    assert classes == ["precision", "real"]


def test_classification_excludes_ofs_against_consolidated_source():
    rows = [{"stock_code": "031210", "year": 2026, "quarter": 1, "report_type": "OFS", "field": "revenue", "value": 141_700_000_000}]
    sources = [{"stock_code": "031210", "year": 2026, "quarter": 1, "report_type": "CFS", "basis": "CFS", "field": "revenue", "value": 829_600_000_000}]
    assert classify_all_diff_cells(rows, sources) == []


def test_worst_unresolved_has_reason_and_rank():
    from scripts.review.kpi_display_coverage import worst_unresolved
    rows = [{"field": "revenue", "period": "2024A", "unverifiable": 2, "NULL": 3},
            {"field": "eps", "period": "2024A", "unverifiable": 1, "NULL": 0}]
    result = worst_unresolved(rows, [{"field": "revenue", "value": 1}])
    assert result[0]["unresolved"] == 5
    assert result[0]["unverifiable_reason"] == "missing for that period"
    assert result[1]["unverifiable_reason"] == "no FnGuide field at all"


def test_all_new_fields_use_external_sources_and_field_units():
    fields = ("bps", "eps", "cash", "pretax_income", "tax_expense", "cost_of_sales", "gross_profit", "interest_expense")
    rows = [{"stock_code": "A", "year": 2025, "quarter": 0, "is_annual": True,
             "report_type": "CFS", "field": field, "value": 100.0} for field in fields]
    sources = [{**row, "snapshot_date": "2026-02-15", "value": (100.00000001 if row["field"] in {"eps", "bps"} else
                                  100.000001 if row["field"] in {"pretax_income", "tax_expense", "cost_of_sales", "gross_profit", "interest_expense"} else 100.5)}
               for row in rows]
    history = [{"stock_code": "A", "effective_from": "2020-01-01", "effective_to": None, "shares_issued": 100}]
    report = displayed_field_coverage(rows, sources, fields=fields, share_history=history)
    assert sum(item["verified"] for item in report) == 8


def test_per_share_values_do_not_use_monetary_tolerance():
    report = displayed_field_coverage(
        [{"stock_code": "A", "year": 2025, "quarter": 0, "is_annual": True, "report_type": "CFS", "field": "eps", "value": 100.0}],
        [{"stock_code": "A", "year": 2025, "quarter": 0, "is_annual": True, "report_type": "CFS", "field": "eps", "value": 100.1, "snapshot_date": "2026-02-15"}],
        fields=("eps",),
        share_history=[{"stock_code": "A", "effective_from": "2020-01-01", "effective_to": None, "shares_issued": 100}],
    )
    assert report[0]["differ"] == 1


def test_float4_income_fields_allow_rounded_source_within_krw_tolerance():
    report = displayed_field_coverage(
        [{"stock_code": "A", "year": 2026, "quarter": 3, "report_type": "CFS",
          "field": "gross_profit", "value": 606_611_840.0}],
        [{"stock_code": "A", "year": 2026, "quarter": 3, "report_type": "CFS",
          "field": "gross_profit", "value": 607_000_000.0}],
        fields=("gross_profit",),
    )
    assert report[0]["verified"] == 1
    assert report[0]["differ"] == 0


def test_float4_income_fields_reject_rounding_beyond_krw_tolerance():
    report = displayed_field_coverage(
        [{"stock_code": "A", "year": 2026, "quarter": 3, "report_type": "CFS",
          "field": "tax_expense", "value": 2_000_001.0}],
        [{"stock_code": "A", "year": 2026, "quarter": 3, "report_type": "CFS",
          "field": "tax_expense", "value": 0.0}],
        fields=("tax_expense",),
    )
    assert report[0]["verified"] == 0
    assert report[0]["differ"] == 1


# POLICY8 item 2: quarterly dps cells are structurally not applicable.
def _dps_row(code, year, quarter, annual, value, report_type="CFS", row_id=1):
    return {"stock_code": code, "year": year, "quarter": quarter, "is_annual": annual,
            "report_type": report_type, "basis": report_type, "id": row_id,
            "field": "dps", "value": value}


def test_quarterly_null_dps_is_not_applicable_and_in_denominator():
    rows = [_dps_row("A", 2025, q, False, None, row_id=q) for q in (1, 2, 3, 4)]
    rows.append(_dps_row("A", 2025, 0, True, None, row_id=9))
    report = displayed_field_coverage(rows, [], fields=("dps",))
    by_period = {r["period"]: r for r in report}
    assert by_period["2025A"]["cells_total"] == 1
    assert by_period["2025A"]["NULL"] == 1
    assert by_period["2025A"].get("not_applicable", 0) == 0
    for q in (1, 2, 3, 4):
        item = by_period[f"2025Q{q}"]
        assert item["cells_total"] == 0
        assert item["NULL"] == 0
        assert item["not_applicable"] == 1


def test_annual_quarter_4_null_dps_stays_in_scope():
    report = displayed_field_coverage([_dps_row("A", 2025, 4, True, None)], [], fields=("dps",))
    assert report[0]["period"] == "2025A"
    assert report[0]["cells_total"] == 1
    assert report[0]["NULL"] == 1
    assert report[0].get("not_applicable", 0) == 0


def test_quarterly_dps_payer_keeps_quarterly_null_cells_in_scope():
    rows = [_dps_row("P", 2024, 1, False, 361.0, row_id=1),
            _dps_row("P", 2025, 2, False, None, row_id=2),
            _dps_row("P", 2025, 4, False, None, row_id=3)]
    report = displayed_field_coverage(rows, [], fields=("dps",))
    by_period = {r["period"]: r for r in report}
    assert by_period["2025Q2"]["cells_total"] == 1 and by_period["2025Q2"]["NULL"] == 1
    assert by_period["2025Q4"]["cells_total"] == 1 and by_period["2025Q4"]["NULL"] == 1
    assert by_period["2025Q2"].get("not_applicable", 0) == 0


def test_zero_or_out_of_window_quarterly_dps_does_not_make_a_payer():
    # Zero placeholders (seen for 140 companies, incl. known quarterly payers) and
    # values outside 2022-2026 are not evidence of quarterly dividends.
    rows = [_dps_row("Z", 2025, 1, False, 0.0, row_id=1),
            _dps_row("Z", 2025, 2, False, None, row_id=2),
            _dps_row("Y", 2021, 1, False, 100.0, row_id=3),
            _dps_row("Y", 2025, 2, False, None, row_id=4)]
    report = displayed_field_coverage(rows, [], fields=("dps",))
    q2 = {r["period"]: r for r in report}["2025Q2"]
    assert q2["not_applicable"] == 2
    assert q2["NULL"] == 0
    q1 = {r["period"]: r for r in report}["2025Q1"]
    # the non-NULL zero cell stays in scope (only NULLs are reclassified)
    assert q1["cells_total"] == 1
    assert q1["unverifiable"] == 1


def test_not_applicable_only_applies_to_dps():
    rows = [{"stock_code": "A", "year": 2025, "quarter": 2, "is_annual": False, "report_type": "CFS",
             "field": "revenue", "value": None}]
    report = displayed_field_coverage(rows, [], fields=("revenue",))
    assert report[0]["cells_total"] == 1 and report[0]["NULL"] == 1
    assert report[0].get("not_applicable", 0) == 0


def test_summary_reports_not_applicable_outside_cells_total():
    from scripts.review.kpi_display_coverage import summarize_coverage
    rows = [_dps_row("A", 2025, q, False, None, row_id=q) for q in (1, 2, 3)]
    rows.append(_dps_row("A", 2025, 0, True, 500.0, row_id=9))
    report = summarize_coverage(displayed_field_coverage(rows, [{**rows[-1]}], fields=("dps",)))
    overall = report["overall"]
    assert overall["cells_total"] == 1
    assert overall["verified"] == 1
    assert overall["NULL"] == 0
    assert overall["not_applicable"] == 3
    assert overall["coverage_pct"] == 100.0
    assert overall["cells_total"] == sum(overall[k] for k in ("verified", "differ", "unverifiable", "NULL", "unverifiable_dart_013"))
    assert overall["cells_total"] + overall["not_applicable"] == len(rows)
    assert report["fields"][0]["not_applicable"] == 3


def test_summary_accepts_legacy_rows_without_not_applicable():
    from scripts.review.kpi_display_coverage import summarize_coverage
    report = summarize_coverage([{"field": "revenue", "period": "2024A", "cells_total": 1,
                                 "verified": 1, "differ": 0, "unverifiable": 0, "NULL": 0}])
    assert report["overall"]["not_applicable"] == 0


def test_eps_uses_one_won_tolerance_not_two_million(monkeypatch, tmp_path):
    class N:
        RAW_DART = tmp_path
        @staticmethod
        def dart_key_for_fiscal(code, year, quarter): return year, quarter
        @staticmethod
        def dart_raw_path(code, year, quarter, fs): return tmp_path / str(code) / f"{year}_{quarter}_{fs}.json.gz"
        @staticmethod
        def raw_currency(*args): return "KRW"
    monkeypatch.setitem(__import__("sys").modules, "fin_norm", N)
    _write_raw(tmp_path / "A/2025_0_CFS.json.gz", [{"sj_div": "IS", "account_id": "ifrs-full_BasicEarningsLossPerShare", "thstrm_amount": "5000"}])
    ok = {"stock_code": "A", "year": 2025, "quarter": 0, "is_annual": True, "report_type": "CFS", "basis": "CFS", "field": "eps", "value": 5000}
    bad = dict(ok, value=6000)
    res = dart_confirmed_coverage([ok, bad], [], raw_root=tmp_path, fields=("eps",))
    assert res["total"]["dart_confirmed"] == 1

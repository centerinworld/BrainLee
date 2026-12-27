import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name, fname):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "review" / fname)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


al = _load("align_dep", "align_depreciation_annual_20261013.py")
doc = _load("doc_dep", "parse_cf_adj_dep_from_doc_20261013.py")
rules = _load("dep_rules", "depreciation_rules.py")
outliers = _load("dep_outliers", "audit_depreciation_outliers_20261021.py")


def _cf(nm, v):
    return {"sj_div": "CF", "account_nm": nm, "thstrm_amount": v, "frmtrm_amount": v}


def test_dep_sum_adds_depreciation_rows_but_not_amortisation_or_bad_debt():
    rows = [_cf("감가상각비", "1,000"), _cf("사용권자산감가상각비", "300"), _cf("투자부동산감가상각비", "20"),
            _cf("무형자산상각비", "999"), _cf("대손상각비", "888"), _cf("상각후원가측정금융자산의취득", "777"),
            {"sj_div": "BS", "account_nm": "감가상각누계액", "thstrm_amount": "5,000"}]
    assert al.dep_sum(rows, "thstrm_amount") == 1320.0


def test_dep_sum_is_none_without_any_depreciation_row():
    assert al.dep_sum([_cf("무형자산상각비", "5")], "thstrm_amount") is None
    assert al.dep_sum(None, "thstrm_amount") is None


def test_shared_rule_skips_blank_placeholder_values_instead_of_crashing():
    rows = [_cf("감가상각비", "-"), _cf("유형자산상각비", "1,200")]
    assert rules.depreciation_values(rows, lambda row: float(row["thstrm_amount"].replace(",", ""))) == [1200.0]


def test_dep_sum_includes_asset_labels_missing_the_word_감가(_cf=_cf):
    """2026-10-21: '사용권자산상각비' 등은 '감가'가 빠져 있어도 유형·사용권·투자부동산·운휴자산 감가상각이면 포함한다(FnGuide 대조 002380 실측)."""
    rows = [_cf("감가상각비(투자부동산 포함)", "364948047550"), _cf("사용권자산상각비", "32056621203"),
            _cf("운휴자산상각비", "522612333"), _cf("투자부동산상각비", "11"), _cf("유형자산상각비", "22")]
    assert al.dep_sum(rows, "thstrm_amount") == 364948047550.0 + 32056621203.0 + 522612333.0 + 11.0 + 22.0


def test_dep_sum_still_excludes_non_depreciation_상각_rows():
    rows = [_cf("감가상각비", "100"), _cf("계약원가상각비", "7"), _cf("이연수익상각", "4"), _cf("선급토지임차료의상각", "3")]
    assert al.dep_sum(rows, "thstrm_amount") == 100.0


def test_shared_rule_matches_internal_and_doc_label_policy():
    assert rules.is_depreciation_account("사용권자산상각비")
    assert rules.is_depreciation_account("운휴자산상각비")
    assert not rules.is_depreciation_account("무형자산상각비")
    assert not rules.is_depreciation_account("대손상각비")


def test_outlier_audit_separates_fx_from_unverified_cells():
    assert outliers.classify_outlier("900110", {"900110", "900290"}) == "FX_REVIEW_REQUIRED"
    assert outliers.classify_outlier("006200", {"900110", "900290"}) == "UNVERIFIED"


def test_outlier_audit_uses_c14_sum_and_keeps_missing_line_buckets():
    assert outliers.classify_dart_cell("016880", 2021, 0, "OFS", 331227277.0, 4529624334.0)["dart_bucket"] == "DART_SUM_MATCH_NEW"
    mismatch = outliers.classify_dart_cell("006200", 2016, 0, "CFS", 1441616796.0, 15794344948.0)
    assert mismatch["dart_bucket"] == "DART_RESTATED_MATCH"
    assert mismatch["restated_prior_value"] == 15794344948.0
    assert mismatch["restated_two_year_value"] == 15794344948.0
    assert mismatch["comparison_available_count"] == 2
    assert mismatch["source_trace"]
    missing = outliers.classify_dart_cell("006200", 2020, 0, "OFS", 1.0, 140441039.0)
    assert missing["dart_bucket"] == "DART_COMPARATIVE_MATCH"
    assert missing["comparison_available_count"] == 2
    one_sided = outliers.classify_dart_cell("078860", 2020, 0, "OFS", 1.0, 1287216567.0)
    assert one_sided["dart_bucket"] == "DART_COMPARATIVE_MATCH"
    assert one_sided["comparison_available_count"] == 1
    no_evidence = outliers.classify_dart_cell("049470", 2022, 0, "CFS", 1.0, 1815109838.0)
    # 049470은 2021년부터 OFS만 있어 CFS 원문·비교칸은 없지만, 사업보고서 주석으로 확인된다.
    assert no_evidence["dart_bucket"] == "DOC_NOTE_MATCH_NEW"
    assert no_evidence["comparison_available_count"] == 0
    no_line = outliers.classify_dart_cell("031860", 2021, 0, "CFS", 863.0, 816262000.0)
    assert no_line["dart_bucket"] == "DOC_NOTE_MATCH_NEW"
    assert no_line["unit_error_suspected"]


def test_classify_labels_the_known_wrong_definitions():
    assert al.classify(19.39, 1938612344.0, (None, None, None)) == "단위 오류"
    assert al.classify(2.0e10 + 4.0e7, 2.0e10, (None, None, 4.0e7)) == "조정감가+무형상각(D&A) 변형"


def test_doc_table_picks_consolidated_first_and_separate_last():
    rows = [(5.0, 4.0), (3.0, 2.0)]
    assert doc.pick(rows, "CFS", "CFS") == (5.0, 4.0)
    assert doc.pick(rows, "OFS", "OFS") == (3.0, 2.0)
    # a separate-statement cell with only one table found must not borrow the consolidated note
    assert doc.pick([(5.0, 4.0)], "OFS", "OFS") is None


def test_doc_dep_rows_ignore_income_statement_by_nature_tables():
    html = ("<TABLE><TR><TD>(단위 : 원)</TD></TR>"
            "<TR><TD>매출액</TD><TD>100</TD></TR><TR><TD>급여</TD><TD>1</TD></TR><TR><TD>감가상각비</TD><TD>7</TD></TR><TR><TD>법인세비용</TD><TD>2</TD></TR><TR><TD>이자비용</TD><TD>1</TD></TR></TABLE>")
    assert doc.dep_rows(html) == []


class _FakeConn:
    def __init__(self, rows):
        self._rows = rows

    def execute(self, *_a, **_k):
        return self

    def fetchall(self):
        return self._rows


def test_fx_held_reads_all_flagged_stocks_not_a_short_hardcoded_list():
    """2026-10-21: 하드코딩 6종목 목록이 900110·008700을 놓쳐 외화 원통화 값이 그대로 적용된 사고 이후, 전체 질의로 교체했다."""
    conn = _FakeConn([("900120",), ("900110",), ("008700",), ("950250",)])
    assert al.fx_held(conn) == {"900120", "900110", "008700", "950250"}
    conn2 = _FakeConn([("900120",), ("900110",), ("008700",), ("950250",)])
    assert doc.fx_held(conn2) == {"900120", "900110", "008700", "950250"}


def test_doc_dep_rows_picks_up_a_table_with_only_the_asset_label_no_감가():
    """2026-10-21: 표에 '감가상각비' 문구가 전혀 없고 '사용권자산상각비'만 있어도 조정 표로 인식한다."""
    html = ("<TABLE><TR><TD>(단위 : 원)</TD></TR>"
            "<TR><TD>법인세비용</TD><TD>2</TD><TD>1</TD></TR><TR><TD>이자비용</TD><TD>1</TD><TD>1</TD></TR>"
            "<TR><TD>사용권자산상각비</TD><TD>9</TD><TD>8</TD></TR></TABLE>")
    assert doc.dep_rows(html) == [(9.0, 8.0)]


def test_dart_evidence_buckets_release_unverified_but_fx_and_missing_stay():
    """2026-10-25 사용자 승인: DART 원문 근거가 있는 셀만 UNVERIFIED 해제."""
    for bucket in ("DART_SUM_MATCH_NEW", "DART_RESTATED_MATCH", "DART_COMPARATIVE_MATCH", "DOC_NOTE_MATCH_NEW"):
        assert outliers.final_classification("UNVERIFIED", bucket) == "VERIFIED_DART_SOURCE"
    assert outliers.final_classification("UNVERIFIED", "DART_RAW_FILE_MISSING") == "UNVERIFIED"
    assert outliers.final_classification("UNVERIFIED", None) == "UNVERIFIED"
    assert outliers.final_classification("FX_REVIEW_REQUIRED", "DART_SUM_MATCH_NEW") == "FX_REVIEW_REQUIRED"

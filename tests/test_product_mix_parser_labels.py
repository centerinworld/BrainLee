from collectors.dart_product_mix_collector import extract_product_mix, is_non_product_category, is_non_product_label
from scripts.review.compare_product_mix_parser_versions_20261022 import is_suspect_old_rows


def test_non_product_labels_are_not_emitted_as_products():
    for value in ("합 계", "총계"):
        assert is_non_product_label(value)
    for value in ("제품", "상품", "내수", "수출", "국내", "해외", "직접판매"):
        assert not is_non_product_label(value)
    assert not is_non_product_label("정상품목")


def test_suspect_old_pass_detects_aggregate_only_rows():
    assert is_suspect_old_rows([{"product_name": "합계", "revenue": 250.0}])
    assert is_suspect_old_rows([
        {"product_name": "제품A", "revenue": 0.0},
        {"product_name": "합계", "revenue": 250.0},
    ])


def test_existing_total_label_filter_remains_fail_closed():
    assert is_non_product_label("합계")
    assert is_non_product_label("총계")


def test_product_and_goods_are_valid_revenue_categories():
    assert not is_non_product_category("제품")
    assert not is_non_product_category("상품")
    assert is_non_product_category("합계")
    assert is_non_product_category("총계")


def _doc(rows: str) -> str:
    return (
        "<SECTION-2>매출 및 수주상황"
        "<TABLE><TR><TH>품목</TH><TH>매출유형</TH><TH>금액</TH></TR>"
        f"{rows}</TABLE></SECTION-2>"
    )


def test_extract_fixture_type_item_and_export_import_rows():
    rows, status, _ = extract_product_mix(_doc(
        "<TR><TD>제품</TD><TD>승용</TD><TD>내수</TD><TD>100</TD></TR>"
        "<TR><TD>제품</TD><TD>승용</TD><TD>수출</TD><TD>50</TD></TR>"
        "<TR><TD>제품</TD><TD>RV</TD><TD>내수</TD><TD>200</TD></TR>"
        "<TR><TD>합계</TD><TD></TD><TD>합계</TD><TD>350</TD></TR>"
    ))
    assert status == "ok_detailed"
    assert sum(row["revenue"] for row in rows) == 350
    assert {row["product_name"] for row in rows} == {"승용", "RV"}


def test_extract_fixture_three_level_hierarchy_keeps_middle_label():
    rows, status, _ = extract_product_mix(_doc(
        "<TR><TD>제품</TD><TD>반제품</TD><TD>AL샷시외</TD><TD>100</TD></TR>"
        "<TR><TD>상품</TD><TD>반제품</TD><TD>AL샷시외</TD><TD>200</TD></TR>"
    ))
    assert status == "ok_simple"
    assert sum(row["revenue"] for row in rows) == 300
    assert all(" " in row["product_name"] for row in rows)


def test_extract_fixture_subtotal_only_category_is_preserved():
    rows, status, _ = extract_product_mix(_doc(
        "<TR><TD>임가공</TD><TD>소계</TD><TD>250</TD></TR>"
    ))
    assert status == "ok_simple"
    assert sum(row["revenue"] for row in rows) == 250
    assert rows[0]["category"] == "임가공"


def test_extract_fixture_single_label_product_and_total():
    rows, status, _ = extract_product_mix(
        "<SECTION-2>매출 및 수주상황"
        "<TABLE><TR><TH>품목</TH><TH>금액</TH></TR>"
        "<TR><TD>제품</TD><TD>100</TD></TR>"
        "<TR><TD>상품</TD><TD>200</TD></TR>"
        "<TR><TD>합계</TD><TD>300</TD></TR></TABLE></SECTION-2>"
    )
    assert status == "ok_simple"
    assert sum(row["revenue"] for row in rows) == 300
    assert {row["product_name"] for row in rows} == {"제품", "상품"}


def test_explicit_total_row_does_not_enter_product_mix():
    rows, _, _ = extract_product_mix(_doc(
        "<TR><TD>제품A</TD><TD>60</TD></TR>"
        "<TR><TD>제품B</TD><TD>40</TD></TR>"
        "<TR><TD>합계</TD><TD>100</TD></TR>"
    ))
    assert {row["product_name"] for row in rows} == {"제품A", "제품B"}
    assert sum(row["revenue"] for row in rows) == 100


def test_aggregate_label_with_comma_does_not_reenter_subtotal_path():
    rows, _, _ = extract_product_mix(_doc(
        "<TR><TD>제품A</TD><TD>60</TD></TR>"
        "<TR><TD>제품B</TD><TD>40</TD></TR>"
        "<TR><TD>합 계,</TD><TD>100</TD></TR>"
    ))
    assert {row["product_name"] for row in rows} == {"제품A", "제품B"}
    assert sum(row["revenue"] for row in rows) == 100


def test_numeric_coincidence_does_not_delete_a_parsed_row():
    rows, _, _ = extract_product_mix(_doc(
        "<TR><TD>사업부문A</TD><TD>60</TD></TR>"
        "<TR><TD>사업부문B</TD><TD>40</TD></TR>"
        "<TR><TD>매출액</TD><TD>100</TD></TR>"
    ))
    assert {row["product_name"] for row in rows} == {"사업부문A", "사업부문B", "매출액"}
    assert sum(row["revenue"] for row in rows) == 200


def test_001810_total_sales_row_is_not_added_again_as_product():
    rows, _, _ = extract_product_mix(_doc(
        "<TR><TD>제지</TD><TD>제품 백상지,아트지</TD><TD>7004</TD></TR>"
        "<TR><TD>제지</TD><TD>제품 기타지</TD><TD>72492</TD></TR>"
        "<TR><TD>제지</TD><TD>제품 CCP 지</TD><TD>48200</TD></TR>"
        "<TR><TD>제지</TD><TD>상품 상품</TD><TD>20303</TD></TR>"
        "<TR><TD>기타매출</TD><TD>기타매출 기타매출</TD><TD>4473</TD></TR>"
        "<TR><TD>총 매 출 액</TD><TD>총 매 출 액 총 매 출 액</TD><TD>152472</TD></TR>"
    ))
    assert len(rows) == 5
    assert sum(row["revenue"] for row in rows) == 152472
    assert all("총 매 출 액" not in row["product_name"] for row in rows)


def test_type_subtotal_is_kept_only_when_no_detail_rows_exist():
    rows, _, _ = extract_product_mix(_doc(
        "<TR><TD>화장품</TD><TD>제품</TD><TD>100</TD></TR>"
        "<TR><TD>화장품</TD><TD>상품</TD><TD>50</TD></TR>"
        "<TR><TD>화장품</TD><TD>내수</TD><TD>150</TD></TR>"
    ))
    assert {row["product_name"] for row in rows} == {"제품", "상품"}
    assert sum(row["revenue"] for row in rows) == 150


def test_similar_business_segment_values_are_not_treated_as_total():
    rows, _, _ = extract_product_mix(_doc(
        "<TR><TD>사업부문A</TD><TD>100</TD></TR>"
        "<TR><TD>사업부문B</TD><TD>99</TD></TR>"
        "<TR><TD>사업부문C</TD><TD>20</TD></TR>"
    ))
    assert {row["product_name"] for row in rows} == {"사업부문A", "사업부문B", "사업부문C"}
    assert sum(row["revenue"] for row in rows) == 219


def test_extract_fixture_business_segment_revenue_type_preserves_product_and_goods():
    rows, status, _ = extract_product_mix(_doc(
        "<TR><TD>이륜차</TD><TD>제품</TD><TD>16000000000</TD></TR>"
        "<TR><TD>이륜차</TD><TD>상품</TD><TD>500000000</TD></TR>"
        "<TR><TD>용역</TD><TD>서비스</TD><TD>15000000</TD></TR>"
    ))
    assert status == "ok_simple"
    assert sum(row["revenue"] for row in rows) == 16515000000
    assert {row["product_name"] for row in rows} == {"제품", "상품", "서비스"}


def test_extract_fixture_business_segment_region_preserves_domestic_and_foreign():
    rows, status, _ = extract_product_mix(_doc(
        "<TR><TD>제분</TD><TD>국내</TD><TD>1200000000</TD></TR>"
        "<TR><TD>제분</TD><TD>해외</TD><TD>300000000</TD></TR>"
        "<TR><TD>사료</TD><TD>국내</TD><TD>800000000</TD></TR>"
    ))
    assert status == "ok_simple"
    assert sum(row["revenue"] for row in rows) == 2300000000
    assert {row["product_name"] for row in rows} == {"국내", "해외"}


def test_multilabel_subtotals_are_category_fallbacks_not_products():
    # Mirrors the problematic layouts seen in 000100/2025, 000020/2025,
    # 010690/2022 and 003850/2022: the suffix is a subtotal label.
    rows, _, _ = extract_product_mix(_doc(
        "<TR><TD>약품사업부문</TD><TD>유한양행비처방약</TD><TD>100</TD></TR>"
        "<TR><TD>약품사업부문</TD><TD>소 계</TD><TD>150</TD></TR>"
        "<TR><TD>기타 조정</TD><TD>합 계</TD><TD>999</TD></TR>"
    ))
    assert {r["product_name"] for r in rows} == {"유한양행비처방약"}
    assert sum(r["revenue"] for r in rows) == 100


def test_multilabel_total_is_used_only_when_category_has_no_detail():
    rows, _, _ = extract_product_mix(_doc(
        "<TR><TD>임가공</TD><TD>소 계</TD><TD>250</TD></TR>"
    ))
    assert rows == [{"category": "임가공", "product_name": "임가공", "revenue": 250.0}]


def test_region_subtotal_is_dropped_when_leaf_rows_reconstruct_it():
    rows, _, _ = extract_product_mix(_doc(
        "<TR><TD>사업부문</TD><TD>내수</TD><TD>100</TD></TR>"
        "<TR><TD>사업부문</TD><TD>내수 제품</TD><TD>60</TD></TR>"
        "<TR><TD>사업부문</TD><TD>내수 상품</TD><TD>40</TD></TR>"
        "<TR><TD>사업부문</TD><TD>수출</TD><TD>80</TD></TR>"
        "<TR><TD>사업부문</TD><TD>수출 제품</TD><TD>50</TD></TR>"
        "<TR><TD>사업부문</TD><TD>수출 상품</TD><TD>30</TD></TR>"
    ))
    assert {r["product_name"] for r in rows} == {"내수 제품", "내수 상품", "수출 제품", "수출 상품"}
    assert sum(r["revenue"] for r in rows) == 180


def test_zero_leaf_rows_keep_subtotal_fallback():
    rows, _, _ = extract_product_mix(_doc(
        "<TR><TD>지주부문</TD><TD>제품A</TD><TD>0</TD></TR>"
        "<TR><TD>지주부문</TD><TD>제품B</TD><TD>0</TD></TR>"
        "<TR><TD>지주부문</TD><TD>소계</TD><TD>250</TD></TR>"
    ))
    assert any(r["product_name"] == "지주부문" and r["revenue"] == 250.0 for r in rows)


def test_top_level_equal_category_is_dropped_when_components_reconcile():
    rows, _, _ = extract_product_mix(_doc(
        "<TR><TD>제품</TD><TD>A</TD><TD>60</TD></TR>"
        "<TR><TD>상품</TD><TD>B</TD><TD>40</TD></TR>"
        "<TR><TD>영업수익</TD><TD>영업수익</TD><TD>100</TD></TR>"
    ))
    assert {r["product_name"] for r in rows} == {"A", "B"}
    assert sum(r["revenue"] for r in rows) == 100


def test_discontinued_business_total_is_dropped_when_components_exist():
    rows, _, _ = extract_product_mix(_doc(
        "<TR><TD>계속영업사업</TD><TD>제품</TD><TD>120</TD></TR>"
        "<TR><TD>중단영업사업</TD><TD>중단영업사업</TD><TD>120</TD></TR>"
    ))
    assert {r["product_name"] for r in rows} == {"제품"}


def test_023960_discontinued_business_aggregate_fixture():
    rows, _, _ = extract_product_mix(_doc(
        "<TR><TD>계속영업사업</TD><TD>산업설비공사 산업설비플랜트E.P.C</TD><TD>120339</TD></TR>"
        "<TR><TD>계속영업사업</TD><TD>화장품 노보스트라타 등</TD><TD>351</TD></TR>"
        "<TR><TD>계속영업사업</TD><TD>건강식품 스위치온 등</TD><TD>2371</TD></TR>"
        "<TR><TD>계속영업사업</TD><TD>셀론텍 리젠씰, 카티졸 등</TD><TD>14150</TD></TR>"
        "<TR><TD>계속영업사업</TD><TD>기타 젠바디 등</TD><TD>13</TD></TR>"
        "<TR><TD>중단영업사업</TD><TD>중단영업사업</TD><TD>137224</TD></TR>"
    ))
    assert len(rows) == 5
    assert sum(r["revenue"] for r in rows) == 137224


def test_reconciled_subtotal_tolerance_does_not_drop_nearby_real_product():
    rows, _, _ = extract_product_mix(_doc(
        "<TR><TD>제품</TD><TD>영업수익</TD><TD>100</TD></TR>"
        "<TR><TD>제품</TD><TD>영업수익A</TD><TD>60</TD></TR>"
        "<TR><TD>제품</TD><TD>영업수익B</TD><TD>39</TD></TR>"
    ))
    assert {r["product_name"] for r in rows} == {"영업수익", "영업수익A", "영업수익B"}


def test_066700_total_word_inside_product_name_is_preserved():
    rows, _, _ = extract_product_mix(_doc(
        "<TR><TD>용역수입</TD><TD>HELLOGENE TOTAL OMICS</TD><TD>123</TD></TR>"
        "<TR><TD>용역수입</TD><TD>기타</TD><TD>77</TD></TR>"
    ))
    assert {r["product_name"] for r in rows} == {"HELLOGENE TOTAL OMICS", "기타"}
    assert sum(r["revenue"] for r in rows) == 200


def test_080470_aggregate_only_table_keeps_category_value():
    rows, _, _ = extract_product_mix(_doc(
        "<TR><TD>임가공</TD><TD>소계(임가공)</TD><TD>321</TD></TR>"
    ))
    assert rows == [{"category": "임가공", "product_name": "임가공", "revenue": 321.0}]


def test_subtotal_fallback_is_per_category_not_table_wide():
    rows, _, _ = extract_product_mix(_doc(
        "<TR><TD>제품</TD><TD>A</TD><TD>100</TD></TR>"
        "<TR><TD>임가공</TD><TD>소계</TD><TD>250</TD></TR>"
    ))
    assert {(r["category"], r["product_name"], r["revenue"]) for r in rows} == {
        ("제품", "A", 100.0), ("임가공", "임가공", 250.0)
    }


def test_exact_aggregate_name_matrix_and_real_products():
    aggregate = ("전체", "매출계", "매출총액", "부분합계", "전체매출", "합계금액",
                 "total", "TOTAL", "subtotal", "sub-total", "grand total")
    for label in aggregate:
        rows, _, _ = extract_product_mix(_doc(
            f"<TR><TD>농기계</TD><TD>100</TD></TR><TR><TD>{label}</TD><TD>100</TD></TR>"
        ))
        assert {r["product_name"] for r in rows} == {"농기계"}
    rows, _, _ = extract_product_mix(_doc(
        "<TR><TD>농기계</TD><TD>100</TD></TR>"
        "<TR><TD>HELLOGENE TOTAL OMICS</TD><TD>200</TD></TR>"
        "<TR><TD>기타영업수익</TD><TD>300</TD></TR>"
    ))
    assert {r["product_name"] for r in rows} == {"농기계", "HELLOGENE TOTAL OMICS", "기타영업수익"}

from scripts.review.sessionB_capex_extractor_calibration_20261106 import close
import fin_truth

def test_q1_harness_comparison_is_direct_value_contract():
    assert close(100_000_000, 100_000_000)
    assert not close(100_000_000, 200_000_000)

def test_ppe_component_pattern_keeps_non_ppe_excluded():
    rows=[
        {'sj_div':'CF','account_id':'-표준계정코드 미사용-','account_nm':'유형자산의 증가','thstrm_amount':'123'},
        {'sj_div':'CF','account_id':'dart_PurchaseOfIntangibleAssets','account_nm':'무형자산의 증가','thstrm_amount':'999'},
    ]
    assert float(fin_truth.select_cf_total(rows,'capex')['thstrm_amount']) == 123

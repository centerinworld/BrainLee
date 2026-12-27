import gzip, json
from pathlib import Path
from scripts.review.build_q3miss4 import raw_value

def test_flow_uses_thstrm_amount_and_preserves_basis(tmp_path):
    p=tmp_path/'2026_3_CFS.json.gz'; rows=[{"account_id":"ifrs-full_Revenue","account_nm":"매출액","thstrm_amount":"123","thstrm":"999"}]
    with gzip.open(p,'wt') as f: json.dump(rows,f)
    assert raw_value(p,'revenue') == (123.0,'ifrs-full_Revenue')

def test_balance_uses_thstrm(tmp_path):
    p=tmp_path/'2026_3_CFS.json.gz'; rows=[{"account_id":"ifrs-full_Assets","account_nm":"자산총계","thstrm_amount":"999","thstrm":"123"}]
    with gzip.open(p,'wt') as f: json.dump(rows,f)
    assert raw_value(p,'total_assets') == (123.0,'ifrs-full_Assets')

def test_mixed_loss_label_preserves_positive_numeric_sign(tmp_path):
    p=tmp_path/'2026_3_CFS.json.gz'; rows=[{"account_id":"dart_OperatingIncomeLoss","account_nm":"영업이익(손실)","thstrm_amount":"3604020263"}]
    with gzip.open(p,'wt') as f: json.dump(rows,f)
    assert raw_value(p,'operating_profit') == (3604020263.0,'dart_OperatingIncomeLoss')

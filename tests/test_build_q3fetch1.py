import gzip,json
from scripts.review.build_q3fetch1 import pick
def test_revenue_accepts_company_specific_operating_revenue(tmp_path):
    p=tmp_path/'x.json.gz'; data=[{"account_id":"ifrs-full_GrossProfit","account_nm":"영업수익","thstrm_amount":"123"}]
    with gzip.open(p,'wt') as f: json.dump(data,f)
    assert pick(json.load(gzip.open(p,'rt')),'revenue')[:2]==(123.0,'ifrs-full_GrossProfit')

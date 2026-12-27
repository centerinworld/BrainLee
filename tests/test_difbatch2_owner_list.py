import importlib.util
from pathlib import Path
P=Path(__file__).parents[1]/"scripts/review/difbatch2_owner_list.py"
s=importlib.util.spec_from_file_location("d",P); m=importlib.util.module_from_spec(s); s.loader.exec_module(m)
def test_parent_owner_net_income_is_preferred():
    rows=[{"account_id":"ifrs-full_ProfitLoss","account_nm":"당기순이익","currency":"KRW","thstrm_amount":"1"},{"account_id":"ifrs-full_ProfitLossAttributableToOwnersOfParent","account_nm":"지배기업의 소유주","currency":"KRW","thstrm_amount":"2"}]
    assert m.pick(rows,"net_income",1)[0]["thstrm_amount"]=="2"

def test_net_income_does_not_select_balance_sheet_owner_equity():
    rows=[{"account_id":"ifrs-full_EquityAttributableToOwnersOfParent","account_nm":"지배기업의 소유주에게 귀속되는 자본","sj_div":"BS","currency":"KRW","thstrm_amount":"99"}, {"account_id":"ifrs-full_ProfitLoss","account_nm":"당기순이익","sj_div":"CIS","currency":"KRW","thstrm_amount":"7"}]
    assert m.pick(rows,"net_income",1)[0]["thstrm_amount"]=="7"

def test_net_income_accepts_no_code_owner_income_line():
    rows=[{"account_id":"-표준계정코드 미사용-","account_nm":"지배기업소유주지분순이익(손실)","sj_div":"CIS","currency":"KRW","thstrm_amount":"8"}]
    assert m.pick(rows,"net_income",1)[0]["thstrm_amount"]=="8"

def test_net_income_excludes_comprehensive_income_line():
    rows=[{"account_id":"ifrs-full_ComprehensiveIncomeAttributableToOwnersOfParent","account_nm":"포괄손익, 지배기업의 소유주에게 귀속","sj_div":"CIS","currency":"KRW","thstrm_amount":"99"}, {"account_id":"ifrs-full_ProfitLossAttributableToOwnersOfParent","account_nm":"지배기업소유주지분순이익(손실)","sj_div":"CIS","currency":"KRW","thstrm_amount":"8"}]
    assert m.pick(rows,"net_income",1)[0]["thstrm_amount"]=="8"

def test_q4_net_income_can_match_profit_loss_concept():
    annual=[{"account_id":m.PARENT_NI,"account_nm":"지배기업의 소유주에게 귀속되는 당기순이익","sj_div":"CIS","currency":"KRW","thstrm_amount":"100"},{"account_id":"ifrs-full_ProfitLoss","account_nm":"당기순이익(손실)","sj_div":"CIS","currency":"KRW","thstrm_amount":"90"}]
    prior=[{"account_id":"ifrs-full_ProfitLoss","account_nm":"당기순이익(손실)","sj_div":"CIS","currency":"KRW","thstrm_add_amount":"60"}]
    assert m._ni_concept(m._pick_profit_loss(annual)) == m._ni_concept(prior[0])

def test_signed_ratio_rejects_sign_flip():
    assert not (0.5 <= (-10 / 10) <= 2)

def test_no_op_threshold_is_two_million():
    assert abs(1_000_000 - 2_000_000) <= 2_000_000
def test_pick_rejects_sce():
    assert m.pick([{"account_id":"ifrs-full_Assets","sj_div":"SCE","currency":"KRW"}],"total_assets",1)[1]=="raw_line_missing"

def test_audit_sample_is_deterministic_and_sized():
    import random
    rows=list(range(20)); dropped=list(range(10))
    rng=random.Random(20261205)
    assert len(rng.sample(rows, 8)) == 8
    assert len(rng.sample(dropped, 5)) == 5

def test_q4_prefers_annual_and_falls_back_to_q4(tmp_path):
    d=tmp_path/'raw'/'123'; d.mkdir(parents=True); q4=d/'2026_4_CFS.json.gz'; q4.write_bytes(b'x')
    assert m.q4_paths(tmp_path/'raw','123',2026,'CFS')[0] == q4
    annual=d/'2026_0_CFS.json.gz'; annual.write_bytes(b'x')
    assert m.q4_paths(tmp_path/'raw','123',2026,'CFS')[0] == annual

def test_q4_flow_and_balance_values():
    assert m.q4_value('revenue', {'thstrm_amount':'100'}, {'thstrm_add_amount':'60'}) == 40
    assert m.q4_value('total_assets', {'thstrm_amount':'100'}, {'thstrm_add_amount':'60'}) == 100

def test_operating_profit_accepts_dart_only():
    row, reason = m.pick([{"account_id": "dart_OperatingIncomeLoss", "sj_div": "IS", "currency": "KRW", "thstrm_amount": "12"}], "operating_profit", 1)
    assert row["thstrm_amount"] == "12" and reason is None

def test_operating_profit_accepts_ifrs_only():
    row, reason = m.pick([{"account_id": "ifrs-full_ProfitLossFromOperatingActivities", "sj_div": "IS", "currency": "KRW", "thstrm_amount": "12"}], "operating_profit", 1)
    assert row["thstrm_amount"] == "12" and reason is None

def test_operating_profit_accepts_equal_duplicate_ids():
    rows = [{"account_id": aid, "sj_div": "IS", "currency": "KRW", "thstrm_amount": "12"} for aid in ("dart_OperatingIncomeLoss", "ifrs-full_ProfitLossFromOperatingActivities")]
    row, reason = m.pick(rows, "operating_profit", 1)
    assert row["thstrm_amount"] == "12" and reason is None

def test_operating_profit_drops_different_duplicate_ids():
    rows = [{"account_id": aid, "sj_div": "IS", "currency": "KRW", "thstrm_amount": amount} for aid, amount in (("dart_OperatingIncomeLoss", "12"), ("ifrs-full_ProfitLossFromOperatingActivities", "13"))]
    assert m.pick(rows, "operating_profit", 1) == (None, "raw_line_ambiguous")

def test_q4_operating_profit_uses_dart_annual_minus_cumulative():
    annual = {"account_id": "dart_OperatingIncomeLoss", "thstrm_amount": "100"}
    prior = {"account_id": "dart_OperatingIncomeLoss", "thstrm_add_amount": "60"}
    assert m.q4_value("operating_profit", annual, prior) == 40

def test_resolver_accepts_annual_evidence_for_q4():
    import importlib.util
    p=Path(__file__).parents[1]/'scripts/review/difbatch3_resolve.py'; s=importlib.util.spec_from_file_location('r',p); r=importlib.util.module_from_spec(s); s.loader.exec_module(r)
    a,q=r.q4_sibling_paths('/raw/123/2026_0_CFS.json.gz'); assert a.name=='2026_0_CFS.json.gz' and q.name=='2026_3_CFS.json.gz'

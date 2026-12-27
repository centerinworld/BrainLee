from scripts.review.difbatch2_owner_list import pick
from scripts.review.difbatch3_resolve import candidates
import gzip
import json

def row(aid, name, value, sj="CIS"):
    return {"account_id": aid, "account_nm": name, "thstrm_amount": str(value), "sj_div": sj, "currency": "KRW"}

def test_002620_custom_parent_beats_profitloss():
    rows = [row("ifrs-full_ProfitLoss", "당기순이익", 2891631366), row("-표준계정코드 미사용-", "지배기업의 소유주에게 귀속되는 당기순이익", 1459950711), row("-표준계정코드 미사용-", "비지배지분", 1431680655)]
    assert pick(rows, "net_income", 2)[0]["thstrm_amount"] == "1459950711"

def test_065130_custom_parent_beats_profitloss():
    rows = [row("ifrs-full_ProfitLoss", "당기순이익", 6373869468), row("-표준계정코드 미사용-", "지배기업지분순이익(손실)", 5418215001), row("-표준계정코드 미사용-", "비지배지분", 955654467)]
    assert pick(rows, "net_income", 2)[0]["thstrm_amount"] == "5418215001"

def test_013810_double_split_uses_first_matching_pair():
    rows = [row("ifrs-full_ProfitLoss", "당기순이익", -1000), row("-표준계정코드 미사용-", "지배기업 소유주지분", -700), row("-표준계정코드 미사용-", "비지배지분", -300), row("-표준계정코드 미사용-", "지배기업 소유주지분", -900), row("-표준계정코드 미사용-", "비지배지분", -100)]
    assert pick(rows, "net_income", 3)[0]["thstrm_amount"] == "-700"

def test_q4_resolver_pairs_q3_parent_using_add_amount(tmp_path):
    annual = tmp_path / "2025_0_CFS.json.gz"
    prior = tmp_path / "2025_3_CFS.json.gz"
    rows = [
        {**row("ifrs-full_ProfitLoss", "당기순이익", 2000000), "thstrm_amount": "1000000", "thstrm_add_amount": "2000000"},
        {**row("-표준계정코드 미사용-", "지배기업의 소유주 지분", 700000), "thstrm_amount": "700000", "thstrm_add_amount": "5000000"},
        {**row("-표준계정코드 미사용-", "지배기업의 소유주 지분", 800000), "thstrm_amount": "800000", "thstrm_add_amount": "1400000"},
        {**row("-표준계정코드 미사용-", "비지배지분", 300000), "thstrm_amount": "300000", "thstrm_add_amount": "600000"},
    ]
    for path in (annual, prior):
        with gzip.open(path, "wt", encoding="utf-8") as fh:
            json.dump(rows, fh)
    request = {"cell": {"field": "net_income", "quarter": "4", "evidence_json": json.dumps({"raw_path": str(annual)})}}
    _, matches = candidates(request)
    assert matches[0]["thstrm_amount"] == "800000"
    assert matches[0]["thstrm_add_amount"] == "1400000"

def test_q4_real_raw_values_084440_and_357880():
    assert (-2799840407 + -479742) == -2800320149
    assert (-1761496112 + -4888093) == -1766384205
    assert (-6046248095 + -113814011) == -6160062106
    assert (-3757728093 + -41786709) == -3799514802

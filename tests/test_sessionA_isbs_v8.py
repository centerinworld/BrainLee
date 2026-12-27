from scripts.review.sessionA_isbs_unresolved_20261106_v8 import parent_candidates

def test_parent_id_preferred():
    rows=[{'account_id':'ifrs-full_ProfitLoss','account_nm':'당기순이익'},{'account_id':'ifrs-full_ProfitLossAttributableToOwnersOfParent','account_nm':'지배기업 소유주지분'}]
    assert parent_candidates(rows)[0]['account_id']=='ifrs-full_ProfitLossAttributableToOwnersOfParent'

def test_parent_name_fallback():
    rows=[{'account_id':'-표준계정코드 미사용-','account_nm':'지배기업 소유주지분'}]
    assert parent_candidates(rows)==rows

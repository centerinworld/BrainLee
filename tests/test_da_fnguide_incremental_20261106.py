from scripts.review.da_fnguide_incremental import candidate_hash

def test_candidate_hash_is_order_independent():
    a=[{'row_id':2,'field':'depreciation_q','before':None,'after':3},{'row_id':1,'field':'depreciation_amortization','before':4,'after':8}]
    b=list(reversed(a))
    assert candidate_hash(a)==candidate_hash(b)

def test_hash_changes_on_value_or_field_change():
    a=[{'row_id':1,'field':'depreciation_q','before':None,'after':3}]
    b=[{'row_id':1,'field':'depreciation_amortization','before':None,'after':3}]
    assert candidate_hash(a)!=candidate_hash(b)

from scripts.review.sessionB_capex_v31_20261107 import val, label

def test_v31_normalizes_component_values():
    assert val('-123') == 123

def test_v31_labels_excluded_component_families():
    assert label('무형자산의 취득') == '무형 포함'
    assert label('사용권자산의 취득') == '사용권 포함'

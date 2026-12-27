from scripts.review.scale_guard_20261030 import scale_suspect

def test_002880_unit_error_is_held():
    assert scale_suspect(453_913_919_237, 453_913_919_237_000)

def test_normal_change_is_allowed():
    assert not scale_suspect(100, 150)

def test_adjacent_quarter_guard():
    assert scale_suspect(None, 100_000, [100])

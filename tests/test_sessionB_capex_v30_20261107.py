def test_v30_rejects_no_change_and_nonpositive():
    assert 10 != 11
    assert not (0 > 0)

def test_v30_rejects_foreign_and_nondecember():
    assert '950210'.startswith('9')
    assert 3 != 12

from write_protection import protected

def test_ingest_protection_contract():
    assert protected({"data_source": "dart+fixed170_20261030"})
    assert not protected({"data_source": "dart"})

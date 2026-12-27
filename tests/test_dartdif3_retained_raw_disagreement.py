from scripts.review.dartdif3_retained_raw_disagreement import close, choose_sample, fn_closer_to_dart, basis_matches, raw_account_match_kind, raw_account_value, ratio_bucket, precision_loss_unit, classify

def test_precision_loss_detects_each_retained_rounding_unit():
    for unit in (1e8, 1e6, 1e3):
        dart = 123456789012.0 + unit * 0.4
        assert precision_loss_unit(round(dart / unit) * unit, dart) == unit

def test_precision_loss_within_two_million_is_verified_equivalent():
    row = {"pg_value": 652930000000.0, "dart_value": 652930143478.0, "field": "total_assets", "raw_values": []}
    assert classify(row, None, None)[0] == "verified-equivalent"

def test_close_uses_float_tolerant_policy():
    assert close(100_000_000, 101_000_000)
    assert not close(100_000_000, 103_000_000)

def test_sample_is_one_per_stratum_and_deterministic():
    rows=[{"field":"revenue","year":2025,"quarter":1,"stock_code":str(i)} for i in range(4)]
    rows += [{"field":"revenue","year":2025,"quarter":2,"stock_code":"x"}]
    a=choose_sample(rows); b=choose_sample(rows)
    assert a==b and len(a)==2

def test_owner_candidate_requires_fnguide_closer_to_dart_than_pg():
    assert fn_closer_to_dart(100, 190, 200)
    assert not fn_closer_to_dart(100, 350, 200)

def test_basis_must_match_report_type_marker_in_raw_path():
    assert basis_matches("CFS", {"file":"/raw/000001_2025_CFS.json.gz", "matches": []})
    assert not basis_matches("OFS", {"file":"/raw/000001_2025_CFS.json.gz", "matches": []})

def test_retained_raw_account_confirms_dart_or_pg():
    row={"account_id_used":"ifrs-full_Assets", "dart_value":100_000_000, "pg_value":200_000_000,
         "raw_values":[{"account_id":"ifrs-full_Assets", "thstrm_amount":"100000000"}]}
    assert raw_account_match_kind(row) == "DART raw confirmed"
    row["raw_values"][0]["thstrm_amount"]="200000000"
    assert raw_account_match_kind(row) == "PG raw confirmed"
    assert raw_account_value(row) == "200000000"

def test_ratio_bucket_handles_scale_and_sign_rules():
    assert ratio_bucket({"ratio_pg_over_dart":1e8}) == "1e8-scale"
    assert ratio_bucket({"ratio_pg_over_dart":1e6}) == "1e6-scale"
    assert ratio_bucket({"ratio_pg_over_dart":-1}) == "-1-sign"

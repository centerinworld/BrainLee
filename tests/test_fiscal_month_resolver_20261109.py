from scripts.review.fetch_fiscal_month_acc_mt_20261107 import resolve_corp


def test_preferred_and_convertible_names_reuse_common_issuer():
    names = {
        "삼성화재": "corp-samsung",
        "CJ": "corp-cj",
        "현대차": "corp-hyundai",
        "DL이앤씨": "corp-dl",
    }
    for preferred, expected in {
        "삼성화재우": "corp-samsung",
        "CJ4우(전환)": "corp-cj",
        "현대차2우B": "corp-hyundai",
        "DL이앤씨2우(전환)": "corp-dl",
    }.items():
        assert resolve_corp("missing", preferred, {}, names) == expected

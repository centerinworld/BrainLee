from collectors.world_bank_collector import (
    COUNTRY_EXPANSION_CATEGORIES,
    WORLD_BANK_INDICATORS,
)


def test_kifix3_adds_eight_keyless_world_bank_unemployment_series():
    expected = {
        "DE_UNEMPLOYMENT": "DEU",
        "FR_UNEMPLOYMENT": "FRA",
        "GB_UNEMPLOYMENT": "GBR",
        "IN_UNEMPLOYMENT": "IND",
        "BR_UNEMPLOYMENT": "BRA",
        "CA_UNEMPLOYMENT": "CAN",
        "AU_UNEMPLOYMENT": "AUS",
        "CH_UNEMPLOYMENT": "CHE",
    }
    mapped = {code: country for country, indicator, code in WORLD_BANK_INDICATORS
              if code in expected and indicator == "SL.UEM.TOTL.ZS"}
    assert mapped == expected
    assert {row[0] for row in COUNTRY_EXPANSION_CATEGORIES} == set(expected)
    assert all(row[6:9] == ("WORLD_BANK", "SL.UEM.TOTL.ZS", "ANNUAL")
               for row in COUNTRY_EXPANSION_CATEGORIES)

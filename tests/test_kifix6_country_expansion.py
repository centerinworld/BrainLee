from collectors.fred_collector import KIFIX6_COUNTRY_CODES, KIFIX6_FRED_SERIES
from collectors.world_bank_collector import (
    KIFIX6_COUNTRIES, KIFIX6_WORLD_BANK_INDICATORS, KIFIX6_WORLD_BANK_CATEGORIES,
)


def test_kifix6_has_four_fred_series_per_country_plus_euro_area_fixture_contract():
    assert len(KIFIX6_FRED_SERIES) == 45
    assert {row[1].split('_')[0] for row in KIFIX6_FRED_SERIES[:-1]} == set(KIFIX6_COUNTRY_CODES)
    assert KIFIX6_FRED_SERIES[-1] == ("CPHPTT01EZM659N", "EU_CPI_MONTHLY", "yoy")
    assert len({row[0] for row in KIFIX6_FRED_SERIES}) == len(KIFIX6_FRED_SERIES)


def test_kifix6_has_keyless_world_bank_gdp_and_trade_mappings():
    assert len(KIFIX6_COUNTRIES) == 11
    assert len(KIFIX6_WORLD_BANK_INDICATORS) == 22
    assert {row[1] for row in KIFIX6_WORLD_BANK_INDICATORS} == {
        "NY.GDP.MKTP.KD.ZG", "NE.RSB.GNFS.ZS"
    }
    assert len(KIFIX6_WORLD_BANK_CATEGORIES) == 22

from pathlib import Path

from scripts.review.extract_capex_cf_table_v2_20261109 import parse_zip

RAW = Path(__file__).resolve().parents[2] / "data_raw/dart_major_reports/session1_capex_doc_20261109"


def _find(prefix):
    paths = sorted(RAW.glob(prefix + "*.zip"))
    assert paths, prefix
    return paths[0]


def test_real_zip_table_scope_and_unit():
    result = parse_zip(_find("089600_2026_1_OFS"))
    assert result["tables"]
    assert all(t["scope"] in {"OFS", "scope_unknown"} for t in result["tables"])
    assert all(t["unit"] == "원" for t in result["tables"])


def test_real_zip_capex_values():
    result = parse_zip(_find("089600_2026_1_OFS"))
    values = [v for t in result["tables"] for row in t["rows"] for v in row["normalized_values"] if v is not None]
    assert 279_872_000 in values
    assert 113_091_391 in values


def test_real_zip_six_reports_are_parseable():
    prefixes = ["039010_2024_0_CFS", "065650_2023_0_CFS", "089600_2025_0_OFS", "089600_2026_1_OFS", "448900_2023_0_CFS", "448900_2023_0_OFS"]
    results = [parse_zip(_find(p)) for p in prefixes]
    assert all(isinstance(x["tables"], list) for x in results)


def test_excludes_note_and_asset_movement_tables():
    result = parse_zip(_find("448900_2023_0_CFS"))
    assert all("유형자산 변동" not in t["title"] and "주석" not in t["title"] for t in result["tables"])


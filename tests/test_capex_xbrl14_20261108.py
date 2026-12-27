from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.review.build_capex_xbrl14_20261108 import extract


def test_document_parser_extracts_ppe_row_and_unit_tokens():
    p = "/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_doc/078930/2023_20240320001516.zip"
    result = extract(p)
    assert result["rows"]
    assert any("유형자산의 취득" in row["account_nm"] for row in result["rows"])
    assert result["unit_tokens"]


def test_document_parser_extracts_second_sample():
    p = "/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_doc/009310/2026_20260515002773.zip"
    result = extract(p)
    assert result["rows"]
    assert any("유형자산의 취득" in row["account_nm"] for row in result["rows"])

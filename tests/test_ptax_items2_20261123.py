from __future__ import annotations

import gzip
import importlib.util
import json
from pathlib import Path

import pytest

import fin_norm
from statement_account_labels import TAX_EXPENSE_LABELS


_MAPPER_SPEC = importlib.util.spec_from_file_location(
    "dart_statement_account_mapper_for_ptax",
    Path(__file__).parents[1] / "collectors/dart_statement_account_mapper.py",
)
_MAPPER = importlib.util.module_from_spec(_MAPPER_SPEC)
assert _MAPPER_SPEC.loader is not None
_MAPPER_SPEC.loader.exec_module(_MAPPER)
resolve_statement_field = _MAPPER.resolve_statement_field


RAW = Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt")


@pytest.mark.parametrize("label", sorted(TAX_EXPENSE_LABELS))
def test_every_tax_label_extracts_for_custom_account_id(label):
    row = {
        "sj_div": "CIS",
        "account_id": "-표준계정코드 미사용-",
        "account_nm": label,
        "thstrm_amount": "7",
    }

    assert resolve_statement_field(row["account_id"], label) == "tax_expense"
    expected = -7.0 if "수익" in label and "비용" not in label else 7.0
    assert fin_norm.canonical_values_from_rows([row], "CFS")["tax_expense"] == expected


def _rows(code: str, year: int, quarter: int):
    path = RAW / code / f"{year}_{quarter}_CFS.json.gz"
    if not path.exists():
        pytest.fail(f"required saved DART sample missing: {path}")
    payload = json.loads(gzip.decompress(path.read_bytes()))
    return payload.get("list", []) if isinstance(payload, dict) else payload


def _value(rows, account_id, column="thstrm_amount"):
    return next(
        float(str(row[column]).replace(",", ""))
        for row in rows
        if row.get("sj_div") in ("IS", "CIS")
        and row.get("account_id") == account_id
        and row.get(column) not in (None, "", "-")
    )


def test_000040_2024_discontinued_bridge_and_total_pretax_preference():
    rows = _rows("000040", 2024, 0)
    values = fin_norm.canonical_values_from_rows(rows, "CFS")

    assert values["pretax_income"] == -10_634_161_025.0
    assert values["tax_expense"] == 0.0
    assert values["discontinued_ops_income"] == -3_588_122_226.0
    assert values["net_income"] == -11_371_655_937.0  # parent NI semantics stay unchanged
    assert values["pretax_income"] - values["tax_expense"] + values["discontinued_ops_income"] == pytest.approx(
        _value(rows, "ifrs-full_ProfitLoss")
    )

    # The filing contains both the total pretax line and a continuing-operations
    # line; selection is account-scope driven, not based on row order.
    assert any(
        row.get("account_id") == "ifrs-full_ProfitLossFromContinuingOperations"
        for row in rows
    )
    reordered = list(reversed(rows))
    assert fin_norm.canonical_values_from_rows(reordered, "CFS")["pretax_income"] == values["pretax_income"]


def test_000370_2023_negative_tax_is_positive_expense():
    rows = _rows("000370", 2023, 0)
    values = fin_norm.canonical_values_from_rows(rows, "CFS")

    assert _value(rows, "ifrs-full_IncomeTaxExpenseContinuingOperations") < 0
    assert values["tax_expense"] == 94_839_176_542.0
    assert values["tax_expense"] > 0
    assert values["pretax_income"] - values["tax_expense"] == pytest.approx(
        _value(rows, "ifrs-full_ProfitLoss")
    )


def test_000250_2023_q3_uses_same_three_month_column():
    rows = _rows("000250", 2023, 3)
    values = fin_norm.canonical_values_from_rows(rows, "CFS", col="thstrm_amount")

    assert values["pretax_income"] == -9_503_983_488.0
    assert values["tax_expense"] == 835_912_656.0
    assert _value(rows, "ifrs-full_ProfitLoss") == -10_339_896_144.0
    assert values["pretax_income"] - values["tax_expense"] == pytest.approx(
        _value(rows, "ifrs-full_ProfitLoss")
    )
    # The YTD column is deliberately different; no pretax/tax/NI mixing is
    # allowed when the filing's current-period basis is thstrm_amount.
    assert _value(rows, "ifrs-full_ProfitLossBeforeTax", "thstrm_add_amount") != values["pretax_income"]
    assert fin_norm.raw("000250", 2023, 3, "CFS", "pretax_income") == values["pretax_income"]
    assert fin_norm.raw("000250", 2023, 3, "CFS", "tax_expense") == values["tax_expense"]

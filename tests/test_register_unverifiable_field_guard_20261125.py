import json
import sys
from pathlib import Path

import pytest

from scripts.review import register_unverifiable_20261107 as register


def test_registration_rejects_field_outside_kpi_loader_fields(tmp_path, monkeypatch):
    payload = {
        "registration_targets": [{
            "stock_code": "000001", "year": 2026, "quarter": 2,
            "report_type": "CFS", "field": "capex_q",
            "reason_code": "UNVERIFIABLE_DART_013", "evidence": {},
            "approved_basis": "test",
        }]
    }
    source = tmp_path / "registration.json"
    source.write_text(json.dumps(payload))
    monkeypatch.setattr(sys, "argv", ["register_unverifiable_20261107.py", str(source)])
    with pytest.raises(SystemExit, match=r"UNKNOWN_KPI_FIELD: capex_q"):
        register.main()


def test_loader_field_set_contains_capex_but_not_capex_q():
    assert "capex" in register.KPI_FIELDS
    assert "capex_q" not in register.KPI_FIELDS

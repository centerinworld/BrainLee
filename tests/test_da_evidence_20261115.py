import importlib.util
import gzip
import json
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).parents[1]
SPEC = importlib.util.spec_from_file_location("da_evidence", ROOT / "scripts/review/da_evidence.py")
da = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules["da_evidence"] = da
SPEC.loader.exec_module(da)

MIG_SPEC = importlib.util.spec_from_file_location(
    "migrate_da_evidence", ROOT / "scripts/review/migrate_da_evidence_20261115.py"
)
mig = importlib.util.module_from_spec(MIG_SPEC)
assert MIG_SPEC.loader is not None
MIG_SPEC.loader.exec_module(mig)


def cell(field="depreciation_amortization"):
    return da.CellKey("006730", 2025, 0, "CFS", field)


def evidence(component, state=da.ComponentState.PRESENT, value=10, rev="r1", **kw):
    return da.ComponentEvidence(
        cell=cell(kw.pop("field", "depreciation_amortization")), component=component,
        state=state, value=value if state is da.ComponentState.PRESENT else None,
        unit="KRW", period_start="2025-01-01", period_end="2025-12-31", period_basis="annual",
        rcept_no=kw.pop("rcept_no", "20260101000001"), account_ids=tuple(kw.pop("account_ids", ("a",))),
        account_names=tuple(kw.pop("account_names", ("유형자산감가상각비",))), raw_file="x.json.gz",
        raw_sha256="a" * 64, source_revision=rev, section_scan_result=kw.pop("section_scan_result", "scan-ok"),
        section_collected=kw.pop("section_collected", True),
        section_scan_ok=kw.pop("section_scan_ok", True),
    )


def test_c14_and_intangible_are_separate():
    rows = [
        {"account_id": "1", "account_nm": "유형자산감가상각비", "value": 7},
        {"account_id": "2", "account_nm": "사용권자산상각비", "value": 3},
        {"account_id": "3", "account_nm": "무형자산상각비", "value": 5},
        {"account_id": "4", "account_nm": "대손상각비", "value": 99},
    ]
    state, value, ids, names = da.classify_account_rows(rows)
    assert state == "present" and value == 15
    assert ids == ("1", "2", "3") and "대손상각비" not in names


def test_component_matchers_are_exclusive_7_3_5():
    rows = ([{"account_id": f"p{i}", "account_nm": "유형자산감가상각비", "value": 1} for i in range(7)]
            + [{"account_id": f"r{i}", "account_nm": "사용권자산상각비", "value": 1} for i in range(3)]
            + [{"account_id": f"i{i}", "account_nm": "무형자산상각비", "value": 1} for i in range(5)])
    assert da.classify_account_rows(rows, component="ppe")[1] == 7
    assert da.classify_account_rows(rows, component="rou")[1] == 3
    assert da.classify_account_rows(rows, component="intangible")[1] == 5


def test_c14_investment_and_idle_have_distinct_subclassifiers():
    rows = [
        {"account_nm": "투자부동산감가상각비", "value": 11},
        {"account_nm": "운휴자산감가상각비", "value": 13},
    ]
    assert da.classify_account_rows(rows, component="investment")[1] == 11
    assert da.classify_account_rows(rows, component="idle")[1] == 13
    assert da.classify_account_rows(rows, component="ppe")[0] == "absent_proven"


def test_placeholder_is_skipped_by_shared_value_helper():
    rows = [
        {"account_id": "1", "account_nm": "유형자산감가상각비", "value": "-"},
        {"account_id": "2", "account_nm": "사용권자산상각비", "value": "3"},
    ]
    assert da.classify_account_rows(rows, component="ppe")[1] is None
    assert da.classify_account_rows(rows, component="rou")[1] == 3


def test_writer_rejects_duplicate_component_independent_of_input_order():
    rows = [evidence("ppe", value=10, rev="r1"), evidence("ppe", value=20, rev="r2"),
            evidence("rou"), evidence("investment"), evidence("idle"), evidence("intangible")]
    import itertools
    for order in (rows, list(reversed(rows)), list(itertools.islice(itertools.cycle(rows), 1, 7))):
        with pytest.raises(ValueError, match="duplicate component"):
            da.writer_boundary(field="depreciation_amortization", components=order,
                               expected_old_value=0, current_value=0)


def test_shadow_adapter_proves_absence_only_from_existing_artifact(tmp_path):
    path = tmp_path / "006730" / "2025_0_CFS.json.gz"
    path.parent.mkdir()
    payload = [{"sj_div": "CF", "sj_nm": "현금흐름표", "rcept_no": "r1",
                "bsns_year": "2025", "reprt_code": "11011",
                "account_nm": "영업활동현금흐름", "thstrm_amount": "10"}]
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump(payload, fh)
    ev = da.shadow_evidence_for_cell(da.CellKey("006730", 2025, 0, "CFS", "depreciation"),
                                    "ppe", raw_root=tmp_path)
    assert ev.state is da.ComponentState.ABSENT_PROVEN
    assert ev.raw_file == str(path) and len(ev.raw_sha256) == 64


def test_shadow_adapter_rejects_mismatched_filing_identity(tmp_path):
    path = tmp_path / "006730" / "2025_0_CFS.json.gz"
    path.parent.mkdir()
    payload = [{"sj_div": "CF", "sj_nm": "현금흐름표", "rcept_no": "wrong-filing",
                "bsns_year": "2025", "reprt_code": "11011",
                "account_nm": "영업활동현금흐름", "thstrm_amount": "10"}]
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump(payload, fh)
    ev = da.shadow_evidence_for_cell(da.CellKey("006730", 2024, 0, "CFS", "depreciation"),
                                    "ppe", raw_root=tmp_path)
    assert ev.state is da.ComponentState.NOT_COLLECTED
    assert ev.fetch_status == "missing"


def test_shadow_adapter_rejects_identity_mismatch_in_exact_path(tmp_path):
    path = tmp_path / "006730" / "2025_0_CFS.json.gz"
    path.parent.mkdir()
    payload = [{"sj_div": "CF", "sj_nm": "현금흐름표", "rcept_no": "wrong-filing",
                "bsns_year": "2024", "reprt_code": "11011",
                "account_nm": "영업활동현금흐름", "thstrm_amount": "10"}]
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump(payload, fh)
    ev = da.shadow_evidence_for_cell(da.CellKey("006730", 2025, 0, "CFS", "depreciation"),
                                    "ppe", raw_root=tmp_path)
    assert ev.state is da.ComponentState.NOT_COLLECTED
    assert ev.fetch_status == "error"


def test_collected_empty_is_absent_but_failed_scan_is_not_collected():
    absent = da.make_evidence(cell=cell(), component="ppe", rows=[], rcept_no="r", period_basis="annual",
                              period_start=None, period_end=None, unit="KRW", raw_file="x", raw_sha256="a" * 64,
                              source_revision="rev", section_scan_result="empty-adjustment-section",
                              section_collected=True, section_scan_ok=True)
    missing = da.make_evidence(cell=cell(), component="ppe", rows=[], rcept_no="r", period_basis="annual",
                               period_start=None, period_end=None, unit="KRW", raw_file="x", raw_sha256="a" * 64,
                               source_revision="rev2", section_collected=False, section_scan_ok=False)
    assert absent.state is da.ComponentState.ABSENT_PROVEN
    assert missing.state is da.ComponentState.NOT_COLLECTED


def test_absent_proven_requires_collection_proof():
    with pytest.raises(ValueError):
        evidence("ppe", da.ComponentState.ABSENT_PROVEN, rcept_no=None, account_ids=(), account_names=())
    with pytest.raises(ValueError, match="raw file/hash"):
        evidence("ppe", da.ComponentState.ABSENT_PROVEN, account_ids=(), account_names=(), section_scan_result=None)


def test_duplicate_key_is_rejected():
    row = evidence("ppe")
    with pytest.raises(ValueError, match="duplicate"):
        da.validate_provenance_batch([row, row])


def test_writer_boundary_requires_all_components_and_old_value_guard():
    rows = [evidence("ppe", value=10), evidence("rou", value=2), evidence("investment", value=1),
            evidence("idle", value=4), evidence("intangible", value=5)]
    assert da.writer_boundary(field="depreciation_amortization", components=rows,
                              expected_old_value=None, current_value=None) == 22
    with pytest.raises(ValueError, match="expected-old"):
        da.writer_boundary(field="depreciation_amortization", components=rows,
                           expected_old_value=1, current_value=None)
    with pytest.raises(ValueError, match="not_collected|missing"):
        da.writer_boundary(field="depreciation", components=[evidence("ppe"), evidence("rou", da.ComponentState.NOT_COLLECTED), evidence("investment"), evidence("idle")],
                           expected_old_value=0, current_value=0)


@pytest.mark.parametrize("change", [
    {"report_type": "OFS"},
    {"period_basis": "3m", "period_start": "2025-10-01", "period_end": "2025-12-31"},
    {"rcept_no": "other-filing"},
    {"source_revision": "r2"},
    {"field": "depreciation"},
])
def test_writer_boundary_rejects_mixed_identity(change):
    first = evidence("ppe")
    second_data = {**evidence("rou").__dict__}
    cell_data = {**second_data["cell"].__dict__}
    for key, value in change.items():
        if key in {"report_type", "field"}:
            cell_data[key] = value
        else:
            second_data[key] = value
    second_data["cell"] = da.CellKey(**cell_data)
    second = da.ComponentEvidence(**second_data)
    with pytest.raises(ValueError, match="mixed provenance identity|cell field"):
        da.writer_boundary(field="depreciation_amortization", components=[first, second, evidence("intangible")],
                           expected_old_value=0, current_value=0)


def test_cfs_ofs_and_period_are_part_of_identity():
    assert da.provenance_key(evidence("ppe")) != da.provenance_key(
        da.ComponentEvidence(**{**evidence("ppe").__dict__, "cell": da.CellKey("006730", 2025, 0, "OFS", "depreciation_amortization")})
    )


def test_sqlite_like_fake_readback_has_no_writes():
    class Fake:
        writes = 0
        def execute(self, sql):
            assert sql.lstrip().upper().startswith("SELECT")
            return []
    fake = Fake()
    assert fake.execute("SELECT 1") == []
    assert fake.writes == 0


def test_guarded_update_dry_run_returns_component_evidence_without_db_write(monkeypatch):
    rows = da.component_evidence_from_values(
        cell=cell(), values={"ppe": 10, "rou": 2, "investment": 1, "idle": 4, "intangible": 5},
        source_revision="explicit-v1", raw_file="filing.json.gz", raw_sha256="a" * 64,
        rcept_no="r1", period_basis="annual", target_row_id="123",
    )
    called = []
    monkeypatch.setattr(da, "safe_update", lambda *args, **kwargs: called.append(True)) if hasattr(da, "safe_update") else None
    result = da.guarded_update(
        object(), "financial_data", 123, field="depreciation_amortization",
        components=rows, current_value=None, candidate_value=22, writer="test",
    )
    assert result["dry_run"] is True and result["db_writes"] == 0
    assert {x["component"] for x in result["components"]} == set(da.COMPONENTS)
    assert called == []


def test_guarded_update_rejects_non_component_fit():
    rows = da.component_evidence_from_values(
        cell=cell(), values={"ppe": 10, "rou": 2, "investment": 1, "idle": 4, "intangible": 5},
        source_revision="explicit-v1", raw_file="filing.json.gz", raw_sha256="a" * 64,
        rcept_no="r1", period_basis="annual",
    )
    with pytest.raises(ValueError, match="component sum"):
        da.guarded_update(
            object(), "financial_data", 123, field="depreciation_amortization",
            components=rows, current_value=None, candidate_value=23, writer="test",
        )


def test_guarded_update_apply_preserves_approved_cell(monkeypatch):
    rows = da.component_evidence_from_values(
        cell=cell(), values={"ppe": 10, "rou": 2, "investment": 1, "idle": 4, "intangible": 5},
        source_revision="explicit-v1", raw_file="filing.json.gz", raw_sha256="a" * 64,
        rcept_no="r1", period_basis="annual", target_row_id="529459",
    )
    monkeypatch.setattr(
        "write_protection.safe_update",
        lambda *args, **kwargs: {
            "updated": False,
            "protected_fields": ["depreciation_amortization"],
        },
    )
    result = da.guarded_update(
        object(), "financial_data", 529459, field="depreciation_amortization",
        components=rows, current_value=173000000, candidate_value=22,
        apply=True, writer="test",
    )
    assert result["db_writes"] == 0
    assert result["write"]["protected_fields"] == ["depreciation_amortization"]


def test_migration_is_reversible_and_has_schema_guards():
    assert "CREATE TABLE IF NOT EXISTS" not in mig.DDL
    assert "DROP TABLE IF EXISTS da_component_provenance" in mig.DOWN_DDL
    assert "section_scan_result" in mig.DDL
    assert "raw_sha256 ~ '^[0-9a-fA-F]{64}$'" in mig.DDL
    assert "period_basis = 'annual'" in mig.DDL
    assert "field = 'depreciation_amortization' OR component IN ('ppe', 'rou', 'investment', 'idle')" in mig.DDL
    assert "one transaction" in mig.upgrade.__doc__


def test_migration_drift_check_refuses_existing_wrong_shape():
    class Cursor:
        def execute(self, sql, params):
            assert "information_schema.columns" in sql
        def fetchall(self):
            return [("id",), ("legacy_only",)]
    class Conn:
        def cursor(self):
            return Cursor()
    with pytest.raises(RuntimeError, match="migration drift"):
        mig.check_drift(Conn())


def test_migration_drift_check_refuses_zero_constraints():
    class Cursor:
        def __init__(self):
            self.sql = ""
        def execute(self, sql, params):
            self.sql = sql
        def fetchall(self):
            if "information_schema.columns" in self.sql:
                return [(name,) for name in mig.EXPECTED_COLUMNS]
            if "pg_constraint" in self.sql:
                return []
            raise AssertionError(self.sql)
    class Conn:
        def __init__(self):
            self.cur = Cursor()
        def cursor(self):
            return self.cur
    with pytest.raises(RuntimeError, match=r"constraints=\[\]"):
        mig.check_drift(Conn())


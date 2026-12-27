import importlib.util
from pathlib import Path


SCRIPT = Path(__file__).parents[1] / "scripts/review/build_field_verification_20261003.py"
spec = importlib.util.spec_from_file_location("field_verification_kpiscope2", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def row(report_type, status="원인 조사", field="revenue", stock="000001"):
    return (stock, 2025, 4, report_type, field, 1, 1, None, status)


def test_summary_excludes_ofs_when_same_period_has_cfs_but_keeps_ofs_only():
    rows = [row("CFS", "확정(3소스)"), row("OFS"), row("OFS", stock="000002")]
    summary = module.summarize_kpi_scope(
        rows, {"손익·재무상태": {"revenue"}}, {},
    )["손익·재무상태"]
    assert summary["total_cells"] == 2
    assert summary["confirmed"] == 1
    assert summary["investigating"] == 1
    assert summary["out_of_scope_ofs_cfs"] == 1


def test_metric_writer_scope_filter_has_same_policy_and_does_not_drop_cfs():
    kept, excluded = module._metric_scope_rows(
        [row("CFS", "확정(2소스)"), row("OFS"), row("OFS", stock="000002")]
    )
    assert excluded == 1
    assert [r[3] for r in kept] == ["CFS", "OFS"]
    assert kept[0][3] == "CFS"


def test_ofs_only_filer_stays_in_metric_scope():
    kept, excluded = module._metric_scope_rows([row("OFS")])
    assert excluded == 0
    assert kept == [row("OFS")]


def test_unresolved_writer_matches_summary_for_cfs_ofs_pair(tmp_path, monkeypatch):
    rows = [row("CFS", "원인 조사"), row("OFS", "원인 조사")]
    expected = module.summarize_kpi_scope(
        rows, {"손익·재무상태": {"revenue"}}, {},
    )["손익·재무상태"]["actual_remaining"]
    monkeypatch.setattr(module, "UNRESOLVED_KEYS_DIR", tmp_path)

    output = module.write_unresolved_keys(
        "regression", rows, set(), set(),
        scope="일반·전체",
        expected={"손익·재무상태": expected},
    )

    assert output.exists()
    assert expected == 1

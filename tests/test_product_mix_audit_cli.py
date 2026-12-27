import json
import subprocess
import sys


def run_cli(tmp_path, rows):
    inp = tmp_path / "rows.json"
    inp.write_text(json.dumps({"rows": rows}, ensure_ascii=False), encoding="utf-8")
    python = "/Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python"
    return subprocess.run([python, "scripts/review/audit_product_mix.py", str(inp)],
                          capture_output=True, text=True, check=True).stdout.splitlines()


def run_real_cli(tmp_path, rows):
    inp = tmp_path / "rows.json"
    inp.write_text(json.dumps({"rows": rows}, ensure_ascii=False), encoding="utf-8")
    python = "/Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python"
    return subprocess.run([python, "collectors/dart_product_mix_collector.py", "--audit-input", str(inp)],
                          capture_output=True, text=True, check=True).stdout.splitlines()


def row(label, order, **kw):
    return {"label": label, "source_order": order, "source_identity": f"src-{order}",
            "company": "001", "year": 2025, "statement": "sales", "unit": "백만원", **kw}


def test_public_cli_classes_excluded_rows_and_keeps_order(tmp_path):
    out = run_cli(tmp_path, [row("A", 0), row("소계", 1), row("내수", 2),
                             row("직접판매", 3), row("미확인", 4, unit="")])
    got = [json.loads(x) for x in out]
    assert [x["class"] for x in got] == ["product", "aggregate", "geography", "channel", "unknown"]
    assert [x["source_order"] for x in got] == list(range(5))
    assert all(x["class"] != "product" for x in got[1:])


def test_double_total_numeric_coincidence_duplicate_and_malformed_are_held(tmp_path):
    rows = [row("A", 0), row("합계", 1, amount=100), row("총계", 2, amount=100),
            row("B", 3, hierarchy=["내수"], percentage="oops"), row("C", 4)]
    got = [json.loads(x) for x in run_cli(tmp_path, rows)]
    assert got[1]["class"] == "aggregate"
    assert got[1]["held"] is True and "DOUBLE_TOTAL_AMBIGUITY" in got[1]["reason_codes"]
    assert got[2]["held"] is True and "DOUBLE_TOTAL_AMBIGUITY" in got[2]["reason_codes"]
    assert got[3]["reason_codes"][0] == "MALFORMED_PERCENTAGE"
    assert got[2]["held"] is True
    assert got[3]["reason_codes"] == ["MALFORMED_PERCENTAGE"]
    assert got[4]["class"] == "product"


def test_stable_output_and_zero_writes(tmp_path):
    rows = [row("A", 0), row("A", 1, source_identity="src-0")]
    first = run_cli(tmp_path, rows)
    second = run_cli(tmp_path, rows)
    assert first == second
    got = [json.loads(x) for x in first]
    assert got[1]["held"] is True
    assert not list(tmp_path.glob("company_product_mix*"))


def test_real_import_entrypoint_uses_same_read_only_audit(tmp_path):
    rows = [row("합계", 0, amount=10), row("총계", 1, amount=10)]
    assert run_real_cli(tmp_path, rows) == run_cli(tmp_path, rows)

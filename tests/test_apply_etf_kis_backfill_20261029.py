import importlib.util
from pathlib import Path

PATH=Path(__file__).parents[1]/"scripts/review/apply_etf_kis_backfill_20261029.py"
spec=importlib.util.spec_from_file_location("etf_apply", PATH)
mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)


def test_plan_hash_is_deterministic(tmp_path):
    p=tmp_path/"p.json"; p.write_text('{"planned_rows":0,"rows":[]}', encoding="utf-8")
    assert mod.sha256(p)==mod.sha256(p)


def test_approval_is_not_the_old_etf_ref():
    assert mod.APPROVAL == "user_approved_20261028_etf_backfill_75091"

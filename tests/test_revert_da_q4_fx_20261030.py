import importlib.util
from pathlib import Path
import pytest
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('rv',ROOT/'scripts/review/revert_da_q4_fx_20261030.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
def test_targets_include_q4_and_fx():
    rows=[{'row_kind':'derived_q4_q','stock_code':'1'},{'row_kind':'annual','stock_code':'950170'}]
    assert len(m.targets(rows))==2
def test_apply_requires_pass_ref(monkeypatch):
    monkeypatch.setattr(m,'CAND',Path('/definitely/missing'))
    monkeypatch.setattr(m.argparse.ArgumentParser,'parse_args',lambda self:type('A',(),{'apply':True,'claude_pass_ref':None})())
    with pytest.raises(SystemExit,match='CLAUDE_PASS_REF_REQUIRED'): m.main()

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_consumers_use_ledger_reader():
    signal = (ROOT / "signal_data_gate.py").read_text()
    gems = (ROOT / "scripts/ops/gems_topic_deep_research.py").read_text()
    assert "from ledger_reader import read_financial_rows" in signal
    assert "from ledger_reader import read_financials" in gems
    assert "FROM canonical_financial_data" not in signal
    assert "FROM canonical_financial_data" not in gems


def test_canonical_freeze_default_remains_off():
    gate = (ROOT / "data_write_gate.py").read_text()
    assert 'os.environ.get("CANONICAL_WRITE", "0") == "1"' in gate


def test_audit_uses_ledger_tables_for_coverage():
    audit = (ROOT / "scripts/audit_all_page_data_quality.py").read_text()
    assert "FROM financial_data" in audit
    assert "canonical_financial_data" not in audit

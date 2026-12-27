"""Static contract tests for the OFS annual-row applier.

These tests intentionally do not import the live-db script: the production
runtime owns the PostgreSQL driver and these checks must remain write-free.
"""
from pathlib import Path


SOURCE = (Path(__file__).resolve().parents[1] /
          "scripts/review/apply_ofs_insert_20261030.py").read_text(encoding="utf-8")


def test_existing_annual_key_is_skipped_idempotently():
    assert "SELECT id FROM financial_data" in SOURCE
    assert "counts['exists']+=1" in SOURCE
    assert "insert_q=4 if q4_mode else 0" in SOURCE
    assert "insert_annual=not q4_mode" in SOURCE


def test_recompute_mismatch_is_fail_closed():
    assert "recompute_mismatch" in SOURCE
    assert "abs(float(v)-float(x['expected_value']))>2e6" in SOURCE


def test_apply_requires_claude_pass_ref():
    assert "CLAUDE_PASS_REQUIRED" in SOURCE
    assert "if not a.claude_pass_ref" in SOURCE


def test_apply_uses_gate_lock_and_readback_contract():
    assert "gate_financial_row" in SOURCE
    assert "pg_advisory_xact_lock" in SOURCE
    assert "READBACK_FAIL" in SOURCE
    assert "upsert_canonical_financial" in SOURCE


def test_q4_uses_financial_column_kind_not_hardcoded_bs_quarter():
    assert "fin_truth.financial_column_kind({'quarter':4,'is_annual':False},f)" in SOURCE
    assert "kind='bs_quarter'" not in SOURCE


def test_q4_mode_uses_q4_key_and_recompute_hold():
    assert "p.add_argument('--q4'" in SOURCE
    assert "quarter=%s AND is_annual=%s" in SOURCE
    assert "'OFS q4 insert' if q4_mode else 'OFS annual insert'" in SOURCE
    assert "recompute_mismatch" in SOURCE

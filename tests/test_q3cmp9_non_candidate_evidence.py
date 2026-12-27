import pytest

from scripts.research.q3cmp9_external_checks import validate_non_candidate_evidence


def _row(**overrides):
    row = {
        'ready': False,
        'reason': 'fnguide_closer_to_before',
        'raw_path': '/raw/001234/2026_3_CFS.json.gz',
        'raw_sha256': 'a' * 64,
        'account_id': 'ifrs-full_Revenue',
        'raw_match_count': 1,
        'raw_thstrm_amount': '100',
    }
    row.update(overrides)
    return row


def test_non_candidate_evidence_requires_five_complete_receipts():
    assert validate_non_candidate_evidence([_row() for _ in range(5)])


def test_non_candidate_evidence_rejects_missing_receipt():
    with pytest.raises(ValueError, match='raw_sha256'):
        validate_non_candidate_evidence([_row(raw_sha256='') for _ in range(5)])


def test_non_candidate_evidence_rejects_ready_row():
    with pytest.raises(ValueError, match='not a rejected candidate'):
        validate_non_candidate_evidence([_row(ready=True) for _ in range(5)])

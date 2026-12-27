import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("legacy_dart_recollect", ROOT / "scripts/ops/legacy_dart_recollect.py")
legacy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(legacy)


def test_extract_pl_uses_parent_for_cfs_and_total_for_ofs():
    rows = [
        {"sj_nm": "손익계산서", "account_id": "ifrs-full_ProfitLoss", "account_nm": "당기순이익", "thstrm_amount": "21973525914"},
        {"sj_nm": "손익계산서", "account_id": "ifrs-full_ProfitLossAttributableToOwnersOfParent", "account_nm": "지배주주순이익", "thstrm_amount": "21995007012"},
    ]
    assert legacy.extract_pl(rows, "CFS")["net_income"] == 21995007012
    assert legacy.extract_pl(rows, "OFS")["net_income"] == 21973525914


class _Result(list):
    def fetchall(self): return self


class _AuditConn:
    def __init__(self, rows, detail): self.rows, self.detail = rows, detail
    def execute(self, sql, params=()):
        if "updated_at" in sql:
            assert "REPLACE(updated_at, 'T', ' ')::timestamptz" in sql
        return _Result(self.rows if "updated_at" in sql else self.detail)


def test_audit_detects_bad_q4_and_incomplete_group():
    recent = [("000080", 2023, 1, 1)]
    bad = [(1, 0, 10_000_000), (2, 0, 20_000_000), (3, 0, 30_000_000), (4, 0, 1_000_000), (0, 1, 100_000_000)]
    result = legacy.audit_recent_net_income_q4(_AuditConn(recent, bad), 24)
    assert len(result["failures"]) == 1
    assert result["incomplete"] == []
    incomplete = legacy.audit_recent_net_income_q4(_AuditConn(recent, bad[:-1]), 24)
    assert len(incomplete["failures"]) == 0
    assert incomplete["incomplete"][0]["missing"] == ["annual"]

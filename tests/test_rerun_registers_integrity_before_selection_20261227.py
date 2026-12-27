"""재실행 스크립트는 새 suite를 선택하기 전에 무결성 근거를 등록한다 (2026-12-27).

선택을 먼저 하면 전체 감사가 끝날 때까지(중간에 끊기면 계속) 그 전략이 'legacy'가 되어 전략센터 선정에서 빠진다."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import scripts.audit_selected_strategy_price_integrity as integrity  # noqa: E402
import scripts.rerun_all_after_audit_rebuild as rerun_all  # noqa: E402
import scripts.rerun_selected_after_price_repair as rerun_selected  # noqa: E402

SPEC = {"old_suite": "old", "label": "x", "start": "s", "end": "e", "per_stock": 1.0, "parameters": {}}


def _wire(monkeypatch, tmp_path, module, calls):
    counter = iter(range(6))
    monkeypatch.setattr(module, "OUT", tmp_path / "out.json")
    monkeypatch.setattr(module, "_run_one", lambda strategy, spec: {"label": str(next(counter)), "run_hash": "h"})
    monkeypatch.setattr(module, "register_run_set", lambda *a, **k: {"suite_hash": "new"})
    monkeypatch.setattr(module, "select_run", lambda *a, **k: calls.append("select") or {})
    monkeypatch.setattr(module, "audit_selected_integrity", lambda *a, **k: {
        key: 0 for key in ("checked_at", "policy_version", "strategy_count", "passed", "failed", "no_trade_evidence")})
    monkeypatch.setattr(module, "register_suite_integrity",
                        lambda strategy, suite: calls.append(f"integrity {strategy} {suite}"), raising=False)


@pytest.mark.parametrize("module,picker", [(rerun_all, "_all_selected_specs"), (rerun_selected, "_selected_specs")])
def test_integrity_is_registered_before_the_new_suite_is_selected(monkeypatch, tmp_path, module, picker):
    calls = []
    _wire(monkeypatch, tmp_path, module, calls)
    monkeypatch.setattr(module, picker, lambda only: {"v8": [SPEC] * 6})

    module.run({"v8"}, 1)

    assert calls == ["integrity v8 new", "select"]


def test_register_suite_integrity_records_all_three_gates_for_each_period(monkeypatch):
    seen = []
    component = {"run_hash": "h1", "strategy": "v8", "suite_hash": "new", "period": "p",
                 "holding_windows": 3, "contaminated": []}
    monkeypatch.setattr(integrity, "audit", lambda candidates=None, persist=True:
                        {"components": [component]} if candidates == {"v8": "new"} and not persist else None)
    monkeypatch.setattr(integrity, "register_artifact", lambda run_hash, kind, passed, detail: seen.append((run_hash, kind, passed)))

    integrity.register_suite_integrity("v8", "new")

    assert seen == [("h1", "price_integrity", True), ("h1", "survivorship_integrity", True),
                    ("h1", "corporate_action_integrity", True)]

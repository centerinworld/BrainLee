"""순위 수치(W5) 자동 갱신: 전 전략·전 구간·전 순서가 성공했을 때만 새 라벨로 적재한다 (2026-12-27)."""
import json
import sys
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import scripts.refresh_w5_rankings as refresh  # noqa: E402

PERIODS = ("p1", "p2")


def _raw(orders, status="done", periods=PERIODS):
    return {"runs": {p: {o: {"status": status, "ret": 1.0} for o in orders} for p in periods}}


def test_complete_results_have_no_problems():
    expected = {"v2": ["code", "score"], "megatrend": ["fixed"]}
    raw = {"v2": _raw(["code", "score"]), "megatrend": _raw(["fixed"])}

    assert refresh.problems(raw, expected, PERIODS) == []


def test_missing_strategy_period_order_and_failed_runs_are_all_reported():
    expected = {"v2": ["code", "score"], "v5": ["fixed"], "v8": ["fixed"], "vbr": ["fixed"]}
    raw = {"v2": _raw(["code"]), "v5": _raw(["fixed"], periods=("p1",)), "v8": _raw(["fixed"], status="error")}

    found = refresh.problems(raw, expected, PERIODS)

    assert {line.split()[0] for line in found} == {"v2", "v5", "v8", "vbr"}


def test_jobs_cover_every_ranked_strategy_with_its_orders():
    expected = refresh.expected_orders(random_count=12)

    assert len(expected) == 21
    assert expected["megatrend"] == ["fixed"] and expected["sector_focus"] == ["fixed"]
    assert expected["v2"] == ["code", "score"] + [f"random:{k}" for k in range(1, 13)] == expected["v8"]


def test_failed_runs_are_dropped_so_a_second_attempt_retries_them(tmp_path):
    path = tmp_path / "w5a_t_v2.json"
    path.write_text(json.dumps({"runs": {"p1": {"code": {"status": "done"}, "score": {"status": "error"}}}}))

    refresh.drop_failed_runs(path)

    assert json.loads(path.read_text())["runs"] == {"p1": {"code": {"status": "done"}}}


def test_nothing_is_loaded_when_any_result_is_incomplete(tmp_path):
    with mock.patch.object(refresh, "OUTPUTS", tmp_path), mock.patch.object(refresh, "run_jobs"), \
         mock.patch.object(refresh, "run_script") as run_script:
        code = refresh.main(["--tag", "t"])

    assert code == 1
    assert not [c for c in run_script.call_args_list if "load_w5_distribution" in c.args[0]]

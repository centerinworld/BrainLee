"""sector_focus 후보 규칙(시점 기준): 업종 안에서 시총 상위 pool 중 점수 상위 top_n — KOSPI 비교 연구, 2026-12-27."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "research")]

from beat_market_pit_rules_20261227 import ranked_groups  # noqa: E402

INDUSTRY = {"000010": "반도체", "000020": "반도체", "000030": "반도체", "000040": "방산"}


def test_top_scores_are_taken_from_the_largest_caps_of_each_industry():
    # 000030은 점수가 가장 높지만 시총 pool(2) 밖이라 빠진다
    rows = [("20200131", "000010", 9.0, 0.1), ("20200131", "000020", 5.0, 0.5),
            ("20200131", "000030", 1.0, 9.9), ("20200131", "000040", 3.0, -1.0)]

    result = ranked_groups(rows, INDUSTRY, top_n=2, pool=2)

    assert result == {"2020-01-31": {"반도체": ["000020", "000010"], "방산": ["000040"]}}


def test_without_a_pool_every_member_competes_and_unscored_names_are_left_out():
    rows = [("20200131", "000010", 9.0, 0.1), ("20200131", "000020", 5.0, None),
            ("20200131", "000030", 1.0, 9.9), ("20200131", "000040", 3.0, float("nan"))]

    result = ranked_groups(rows, INDUSTRY, top_n=2)

    assert result == {"2020-01-31": {"반도체": ["000030", "000010"]}}

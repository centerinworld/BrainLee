"""섹터 후보를 '그 시점의 업종별 시총 상위'로 만든다 (미래 정보 없이) — KOSPI 비교 연구, 2026-12-27."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "research")]

from beat_market_pit_sector_20261227 import groups_before, usable_industries, pit_groups  # noqa: E402


def test_members_are_the_largest_caps_of_each_industry_on_that_snapshot():
    industry = {"000010": "반도체", "000020": "반도체", "000030": "반도체", "000040": "방산"}
    rows = [("20200131", "000010", 5.0), ("20200131", "000020", 9.0), ("20200131", "000030", 1.0),
            ("20200131", "000040", 3.0), ("20200228", "000030", 20.0), ("20200228", "000010", 5.0),
            ("20200228", "000020", 9.0)]

    result = pit_groups(rows, industry, top_n=2)

    assert result["2020-01-31"] == {"반도체": ["000020", "000010"], "방산": ["000040"]}
    assert result["2020-02-28"] == {"반도체": ["000030", "000020"]}


def test_a_trade_date_only_sees_snapshots_from_earlier_days():
    snapshots = {"2020-01-31": {"a": ["1"]}, "2020-02-28": {"a": ["2"]}}

    assert groups_before(snapshots, "2020-02-28") == {"a": ["1"]}
    assert groups_before(snapshots, "2020-03-02") == {"a": ["2"]}
    assert groups_before(snapshots, "2020-01-31") == {}


def test_market_division_labels_tiny_industries_and_preferred_shares_are_left_out():
    rows = [(f"{n:05d}0", "반도체") for n in range(10)] + [("000015", "반도체"), ("100000", "우량기업부"),
                                                       ("200000", "SPAC(소속부없음)"), ("300000", None),
                                                       ("400000", "출판업")]

    mapping = usable_industries(rows, min_members=10)

    assert set(mapping.values()) == {"반도체"}
    assert "000015" not in mapping and len(mapping) == 10

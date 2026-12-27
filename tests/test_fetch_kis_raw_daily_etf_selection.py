from scripts.review.fetch_kis_raw_daily_20261004 import _rank_missing_etfs


def test_missing_etfs_are_ranked_by_missing_days_first():
    rows = [("A", "2026-06-05"), ("B", "2026-10-20"), ("C", None)]
    ranked = _rank_missing_etfs(rows, "2026-10-27")
    assert list(ranked) == ["A", "C", "B"]
    assert ranked["C"][3] == ranked["A"][3] > ranked["B"][3]


def test_latest_etf_is_skipped_and_partial_history_is_not():
    rows = [("latest", "2026-10-27"), ("partial", "2026-10-20")]
    ranked = _rank_missing_etfs(rows, "2026-10-27")
    assert "latest" not in ranked
    assert "2026-10-21" in ranked["partial"][2]
    assert ranked["partial"][3] == 5

import price_freshness as mod


class C:
    def __init__(self, latest): self.latest=latest
    def execute(self, sql, params=()):
        class R:
            def __init__(self, rows): self.rows=rows
            def fetchall(self): return self.rows
            def fetchone(self): return self.rows[0] if self.rows else None
        if "stock_price_daily" in sql:
            return R([("2026-10-28",), ("2026-10-27",), ("2026-10-26",)])
        return R([(self.latest,)] if self.latest else [])


def test_old_price_is_blocked_after_two_official_days():
    result = mod.stale_price_status(C("2026-10-14"), "033340")
    assert result["stale"] is True
    assert result["reason"] == "stale_price"


def test_recent_price_is_allowed():
    assert mod.stale_price_status(C("2026-10-27"), "000001")["stale"] is False


def test_candidate_annotation_is_non_executable():
    result = mod.annotate_candidate(C("2026-10-14"), {"stock_code": "033340", "executable": True})
    assert result["executable"] is False
    assert result["blocked_reason"] == "stale_price"

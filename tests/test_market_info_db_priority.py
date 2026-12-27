from pathlib import Path


MAIN = Path(__file__).parents[1] / "main.py"


def test_market_info_uses_universe_before_naver_and_rejects_npay_title():
    source = MAIN.read_text(encoding="utf-8")
    start = source.index('def get_market_info(')
    end = source.index('\n# --- 대시보드 및 결과 조회 API ---', start)
    block = source[start:end]
    assert 'FROM stock_universe' in block
    assert 'COUNT(*) + 1' in block
    assert 'if universe:' in block
    assert '"Npay" not in nm and "증권" not in nm' in block


def test_stats_uses_exact_financial_distinct_count_on_postgres():
    source = MAIN.read_text(encoding="utf-8")
    start = source.index('def get_db_stats(')
    end = source.index('\n@app.get("/api/dashboard/collection-runs")', start)
    block = source[start:end]
    assert 'COUNT(DISTINCT stock_code) FROM financial_data' in block


def test_market_info_invalidates_legacy_npay_cache_without_restart():
    source = MAIN.read_text(encoding="utf-8")
    start = source.index('def get_market_info(')
    end = source.index('\n# --- 대시보드 및 결과 조회 API ---', start)
    block = source[start:end]
    assert 'cached_bad' in block
    assert '_market_info_cache.pop(stock_code, None)' in block
    assert 'not cached_bad' in block

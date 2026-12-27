"""Task AV: request-derived response caches cannot grow without a bound."""

from endpoint_swr_cache import BoundedTTLMap


def _assert_limited(cache: BoundedTTLMap, count: int = 200) -> None:
    original = (cache.max_entries, cache.max_bytes, cache.max_entry_bytes)
    try:
        cache.clear()
        cache.max_entries = 8
        cache.max_bytes = 64 * 1024
        cache.max_entry_bytes = 16 * 1024
        for index in range(count):
            # Match the production timestamp/payload tuple shape.
            cache[f"attacker-controlled-key-{index}"] = (0.0, {"rows": [index] * 64})
        assert len(cache) <= 8
        assert cache._bytes <= 64 * 1024
    finally:
        cache.clear()
        cache.max_entries, cache.max_bytes, cache.max_entry_bytes = original


def test_route_response_caches_are_bounded(monkeypatch):
    class _ImportOnlyConn:
        def execute(self, *_args, **_kwargs):
            return self

        def executemany(self, *_args, **_kwargs):
            return self

        def fetchone(self):
            return (None,)

        def fetchall(self):
            return []

        def commit(self):
            pass

        def close(self):
            pass

    # global_macro seeds its static category table at import time. Keep this
    # cache-only test fully offline under the requested dead-Postgres URL.
    import db_compat
    monkeypatch.setattr(db_compat, "connect_primary_db", lambda **_kwargs: _ImportOnlyConn())
    import routes.global_macro as macro
    import routes.market_indicators as indicators
    import routes.tenbagger as tenbagger
    import tenbagger_engine

    for cache in (
        macro._cache,
        indicators._indicator_cache_v5,
        tenbagger._BQ_CACHE,
        tenbagger_engine._ACTION_SIGNALS_CACHE,
    ):
        assert isinstance(cache, BoundedTTLMap)
        _assert_limited(cache)


def test_bounded_cache_rejects_an_oversized_payload():
    cache = BoundedTTLMap(max_entries=8, max_bytes=1024 * 1024, max_entry_bytes=128)
    cache["large"] = (0.0, {"payload": "x" * 10_000})
    assert "large" not in cache
    assert len(cache) == 0

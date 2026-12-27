import unittest

from endpoint_swr_cache import BoundedTTLMap
from routes.company_intelligence import (
    _COMPANY_INTEL_CACHE,
    _PORTFOLIO_COMPARE_CACHE,
)
from routes.extra_signals import _EXTRA_SIGNALS_CACHE
from routes.kiwoom import _KIWOOM_SUMMARY_CACHE


class RouteCacheBoundsTests(unittest.TestCase):
    def test_route_caches_are_bounded_and_evict_oldest_entry(self):
        caches = (
            _KIWOOM_SUMMARY_CACHE,
            _EXTRA_SIGNALS_CACHE,
            _COMPANY_INTEL_CACHE,
            _PORTFOLIO_COMPARE_CACHE,
        )
        for cache in caches:
            with self.subTest(cache=cache):
                self.assertIsInstance(cache, BoundedTTLMap)
                original_max_entries = cache.max_entries
                original_max_bytes = cache.max_bytes
                original_max_entry_bytes = cache.max_entry_bytes
                try:
                    cache.clear()
                    cache.max_entries = 2
                    cache.max_bytes = 1024 * 1024
                    cache.max_entry_bytes = 1024 * 1024
                    cache["old"] = (0.0, {"value": "old"})
                    cache["middle"] = (0.0, {"value": "middle"})
                    cache["new"] = (0.0, {"value": "new"})
                    self.assertNotIn("old", cache)
                    self.assertIn("middle", cache)
                    self.assertIn("new", cache)
                    self.assertLessEqual(len(cache), 2)
                finally:
                    cache.clear()
                    cache.max_entries = original_max_entries
                    cache.max_bytes = original_max_bytes
                    cache.max_entry_bytes = original_max_entry_bytes


if __name__ == "__main__":
    unittest.main()

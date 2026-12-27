import threading
import time
import unittest
from unittest import mock

from endpoint_swr_cache import SWRCache


class SWRCacheTests(unittest.TestCase):
    def test_fresh_value_computes_once(self):
        cache = SWRCache()
        calls = []
        self.assertEqual(cache.get("k", lambda: calls.append(1) or "v", 60), "v")
        self.assertEqual(cache.get("k", lambda: calls.append(1) or "new", 60), "v")
        self.assertEqual(len(calls), 1)

    def test_expired_value_returns_stale_and_refreshes_once(self):
        cache = SWRCache()
        calls = []
        started = threading.Event()
        release = threading.Event()

        def compute():
            calls.append(1)
            if len(calls) == 2:
                started.set()
                release.wait(2)
            return f"v{len(calls)}"

        self.assertEqual(cache.get("k", compute, 0), "v1")
        self.assertEqual(cache.get("k", compute, 0), "v1")
        self.assertEqual(cache.get("k", compute, 0), "v1")
        self.assertTrue(started.wait(1))
        release.set()
        for _ in range(20):
            if cache.get("k", compute, 60) == "v2":
                break
            time.sleep(0.01)
        self.assertEqual(len(calls), 2)

    def test_refresh_exception_keeps_previous_value(self):
        cache = SWRCache()
        self.assertEqual(cache.get("k", lambda: "old", 60), "old")
        self.assertEqual(
            cache.get("k", lambda: (_ for _ in ()).throw(RuntimeError("boom")), 0),
            "old",
        )
        time.sleep(0.05)
        self.assertEqual(cache.get("k", lambda: "still-old", 60), "old")

    def test_failed_unique_cold_keys_do_not_leak_key_locks(self):
        cache = SWRCache(max_entries=3)

        def fail():
            raise RuntimeError("cold failure")

        for i in range(50):
            with self.assertRaisesRegex(RuntimeError, "cold failure"):
                cache.get(f"failed-{i}", fail, 60)

        self.assertLessEqual(len(cache._key_locks), cache._max_entries)
        self.assertEqual(cache._key_locks, {})
        self.assertEqual(cache._key_use_counts, {})

    def test_refresh_thread_start_failure_rolls_back_and_recovers(self):
        cache = SWRCache()
        cache.get("k", lambda: "old", 60)

        with mock.patch.object(threading.Thread, "start", side_effect=RuntimeError("start failure")):
            self.assertEqual(cache.get("k", lambda: "unused", 0), "old")

        with cache._lock:
            self.assertEqual(cache._key_use_counts.get("k", 0), 0)
            self.assertNotIn("k", cache._refreshing)

        self.assertEqual(cache.get("k", lambda: "new", 0), "old")
        for _ in range(100):
            if cache.get("k", lambda: "unexpected", 60) == "new":
                break
            time.sleep(0.01)
        self.assertEqual(cache.get("k", lambda: "unexpected", 60), "new")

    def test_cold_concurrent_computes_once_and_returns_copies(self):
        cache = SWRCache()
        calls = []

        def compute():
            calls.append(1)
            time.sleep(0.2)
            return {"a": [1, 2]}

        out = []
        threads = [threading.Thread(target=lambda: out.append(cache.get("k", compute, 60)))
                   for _ in range(5)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(out), 5)
        out[0]["a"].append(99)
        self.assertEqual(cache.get("k", compute, 60), {"a": [1, 2]})

    def test_lru_eviction_keeps_size_bounded_and_locks_bounded(self):
        cache = SWRCache(max_entries=3)
        for i in range(10):
            self.assertEqual(cache.get(f"k{i}", lambda i=i: i, 60), i)
        self.assertLessEqual(len(cache._items), 3)
        self.assertLessEqual(len(cache._key_locks), 3)

    def test_lru_most_recently_used_survives(self):
        cache = SWRCache(max_entries=2)
        cache.get("old", lambda: "old", 60)
        cache.get("recent", lambda: "recent", 60)
        self.assertEqual(cache.get("old", lambda: "unexpected", 60), "old")
        cache.get("new", lambda: "new", 60)
        self.assertEqual(cache.get("old", lambda: "unexpected", 60), "old")
        self.assertEqual(cache.get("recent", lambda: "unexpected", 60), "unexpected")

    def test_in_flight_refresh_key_is_not_evicted(self):
        cache = SWRCache(max_entries=2)
        cache.get("refreshing", lambda: "old", 60)
        started = threading.Event()
        release = threading.Event()

        def refresh():
            started.set()
            release.wait(2)
            return "new"

        self.assertEqual(cache.get("refreshing", refresh, 0), "old")
        self.assertTrue(started.wait(1))
        cache.get("other", lambda: "other", 60)
        cache.get("third", lambda: "third", 60)
        self.assertIn("refreshing", cache._items)
        release.set()
        for _ in range(100):
            if "refreshing" not in cache._refreshing:
                break
            time.sleep(0.01)
        self.assertEqual(cache.get("refreshing", lambda: "unexpected", 60), "new")

    def test_in_flight_cold_key_lock_is_not_evicted(self):
        cache = SWRCache(max_entries=1)
        started = threading.Event()
        release = threading.Event()

        def compute():
            started.set()
            release.wait(2)
            return "cold"

        thread = threading.Thread(target=lambda: cache.get("cold", compute, 60))
        thread.start()
        self.assertTrue(started.wait(1))
        cache.get("other", lambda: "other", 60)
        self.assertNotIn("cold", cache._items)
        release.set()
        thread.join(1)
        self.assertFalse(thread.is_alive())
        self.assertLessEqual(len(cache._items), 1)

    def test_waiter_refcount_prevents_lock_replacement_during_eviction(self):
        cache = SWRCache(max_entries=2)
        owner_started = threading.Event()
        release_owner = threading.Event()
        waiter_done = threading.Event()
        active = 0
        max_active = 0
        state_lock = threading.Lock()

        def compute_same():
            nonlocal active, max_active
            with state_lock:
                active += 1
                max_active = max(max_active, active)
            try:
                if not owner_started.is_set():
                    owner_started.set()
                    self.assertTrue(release_owner.wait(2))
                return "same"
            finally:
                with state_lock:
                    active -= 1

        owner = threading.Thread(target=lambda: cache.get("same", compute_same, 60))
        waiter = threading.Thread(
            target=lambda: (cache.get("same", compute_same, 60), waiter_done.set())
        )
        owner.start()
        self.assertTrue(owner_started.wait(1))
        waiter.start()

        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            with cache._lock:
                if cache._key_use_counts.get("same") == 2:
                    break
            time.sleep(0.001)
        with cache._lock:
            self.assertEqual(cache._key_use_counts.get("same"), 2)
            original_lock = cache._key_locks["same"]

        for i in range(2, 2 + cache._max_entries + 5):
            cache.get(f"other-{i}", lambda i=i: i, 60)

        with cache._lock:
            self.assertIs(cache._key_locks["same"], original_lock)
            self.assertEqual(cache._key_use_counts["same"], 2)

        release_owner.set()
        owner.join(1)
        waiter.join(1)
        self.assertFalse(owner.is_alive())
        self.assertFalse(waiter.is_alive())
        self.assertTrue(waiter_done.is_set())
        self.assertEqual(max_active, 1)
        self.assertLessEqual(len(cache._items), cache._max_entries)
        self.assertLessEqual(len(cache._key_locks), cache._max_entries)
        self.assertEqual(cache._key_use_counts, {})


if __name__ == "__main__":
    unittest.main()

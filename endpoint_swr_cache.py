"""Small thread-safe stale-while-revalidate cache for read-only endpoints.

- 신선(TTL 이내): 캐시 값을 즉시 반환.
- TTL 초과: 이전 값을 즉시 반환하고 키당 백그라운드 스레드 1개가 갱신.
- 값이 없음(cold): 키별 락으로 동시 최초 요청이 한 번만 계산하고 나머지는 그 결과를 기다려 사용.
- 호출자가 반환 dict/list를 바꿔도 캐시가 오염되지 않도록 항상 deepcopy를 돌려준다.
- 계산 예외: cold면 호출자에게 전파(캐시하지 않음), stale 갱신이면 이전 값을 유지.
"""

from __future__ import annotations

import copy
import functools
import logging
import sys
import threading
import time
from collections import OrderedDict
from typing import Callable, Generic, TypeVar

T = TypeVar("T")
SWR_CACHE_MAX_ENTRIES = 512
SWR_CACHE_MAX_BYTES = 64 * 1024 * 1024
SWR_CACHE_MAX_ENTRY_BYTES = 8 * 1024 * 1024
_MISSING = object()


def estimate_size(value: object, _seen: set[int] | None = None,
                  _depth: int = 0, _budget: list[int] | None = None) -> int:
    """Bounded recursive size estimate for cache admission.

    Cache admission must not turn into an expensive traversal of a large
    screener result.  The first 256 children at each container level are
    sampled and the remaining children are represented by their shallow
    container overhead.
    """
    seen = _seen if _seen is not None else set()
    budget = _budget if _budget is not None else [4096]
    if budget[0] <= 0:
        return 0
    budget[0] -= 1
    ident = id(value)
    if ident in seen:
        return 0
    seen.add(ident)
    size = sys.getsizeof(value, 0)
    if _depth >= 8:
        return size
    if isinstance(value, dict):
        sample = []
        for index, item in enumerate(value.items()):
            if index == 256:
                break
            sample.append(item)
        total = sum(estimate_size(k, seen, _depth + 1, budget) +
                    estimate_size(v, seen, _depth + 1, budget)
                    for k, v in sample)
        return size + total
    if isinstance(value, (list, tuple, set, frozenset)):
        sample = []
        for index, item in enumerate(value):
            if index == 256:
                break
            sample.append(item)
        total = sum(estimate_size(item, seen, _depth + 1, budget)
                    for item in sample)
        return size + total
    return size


class BoundedTTLMap:
    """Bounded map for module-level per-symbol response caches."""
    def __init__(self, max_entries: int, max_bytes: int, max_entry_bytes: int,
                 ttl_seconds: float = 0, persistent_keys=None,
                 logger: logging.Logger | None = None) -> None:
        self.max_entries = max_entries
        self.max_bytes = max_bytes
        self.max_entry_bytes = max_entry_bytes
        self.ttl_seconds = ttl_seconds
        self.persistent_keys = persistent_keys or (lambda key: False)
        self.logger = logger or logging.getLogger(__name__)
        self._items: OrderedDict[object, tuple[float, object, int]] = OrderedDict()
        self._bytes = 0

    def get(self, key: object, default=None):
        item = self._items.get(key)
        if item is None:
            return default
        if (self.ttl_seconds > 0 and not self.persistent_keys(key)
                and time.monotonic() - item[0] > self.ttl_seconds):
            self.pop(key, None)
            return default
        self._items.move_to_end(key)
        return item[1]

    def __contains__(self, key: object) -> bool:
        return self.get(key, _MISSING) is not _MISSING

    def __getitem__(self, key: object):
        value = self.get(key, _MISSING)
        if value is _MISSING:
            raise KeyError(key)
        return value

    def __setitem__(self, key: object, value: object) -> None:
        size = estimate_size(value)
        is_persistent = self.persistent_keys(key)
        if size > self.max_entry_bytes and not is_persistent:
            self.pop(key, None)
            return
        old = self._items.pop(key, None)
        if old:
            self._bytes -= old[2]
        self._items[key] = (time.monotonic(), value, size)
        self._bytes += size
        if is_persistent and size > self.max_entry_bytes:
            self.logger.warning("cache entry %r exceeds max_entry_bytes: %d", key, size)
        while len(self._items) > self.max_entries or self._bytes > self.max_bytes:
            candidate = next((candidate for candidate in self._items
                              if not self.persistent_keys(candidate)), None)
            if candidate is None:
                break
            _, _, old_size = self._items.pop(candidate)
            self._bytes -= old_size

    def pop(self, key: object, default=None):
        item = self._items.pop(key, None)
        if item is None:
            return default
        self._bytes -= item[2]
        return item[1]

    def clear(self) -> None:
        self._items.clear()
        self._bytes = 0

    def __len__(self) -> int:
        return len(self._items)


class SWRCache(Generic[T]):
    def __init__(self, max_entries: int | None = None,
                 max_bytes: int = SWR_CACHE_MAX_BYTES,
                 max_entry_bytes: int = SWR_CACHE_MAX_ENTRY_BYTES) -> None:
        if max_entries is not None and max_entries < 1:
            raise ValueError("max_entries must be positive")
        self._max_entries = (SWR_CACHE_MAX_ENTRIES if max_entries is None
                             else max_entries)
        if max_bytes < 1 or max_entry_bytes < 1:
            raise ValueError("cache byte limits must be positive")
        self._max_bytes = max_bytes
        self._max_entry_bytes = max_entry_bytes
        self._bytes = 0
        self._items: dict[object, tuple[float, T]] = {}
        self._lru: OrderedDict[object, None] = OrderedDict()
        self._refreshing: set[object] = set()
        self._key_locks: dict[object, threading.Lock] = {}
        self._key_use_counts: dict[object, int] = {}
        self._lock = threading.RLock()

    def _touch_locked(self, key: object) -> None:
        self._lru.pop(key, None)
        self._lru[key] = None

    def _store_locked(self, key: object, value: T) -> None:
        size = estimate_size(value)
        if size > self._max_entry_bytes:
            return
        old = self._items.pop(key, None)
        if old is not None:
            self._bytes -= estimate_size(old[1])
        self._items[key] = (time.monotonic(), value)
        self._bytes += size
        self._touch_locked(key)
        self._evict_locked()

    def _evict_locked(self) -> None:
        while len(self._items) > self._max_entries or self._bytes > self._max_bytes:
            for candidate in self._lru:
                if self._key_use_counts.get(candidate, 0) != 0:
                    continue
                self._lru.pop(candidate)
                old = self._items.pop(candidate, None)
                if old is not None:
                    self._bytes -= estimate_size(old[1])
                self._key_locks.pop(candidate, None)
                self._key_use_counts.pop(candidate, None)
                break
            else:
                break

    def _acquire_key_use_locked(self, key: object) -> threading.Lock:
        key_lock = self._key_locks.setdefault(key, threading.Lock())
        self._key_use_counts[key] = self._key_use_counts.get(key, 0) + 1
        return key_lock

    def _release_key_use(self, key: object) -> None:
        with self._lock:
            count = self._key_use_counts.get(key, 0)
            if count <= 1:
                self._key_use_counts.pop(key, None)
            else:
                self._key_use_counts[key] = count - 1
            if (count <= 1 and key not in self._items
                    and key not in self._refreshing):
                self._key_locks.pop(key, None)
            self._evict_locked()

    def get(self, key: object, compute_fn: Callable[[], T], ttl: float) -> T:
        with self._lock:
            item = self._items.get(key)
            if item is not None:
                self._touch_locked(key)
                stored_at, value = item
                if time.monotonic() - stored_at > ttl and key not in self._refreshing:
                    self._refreshing.add(key)
                    self._acquire_key_use_locked(key)
                    try:
                        threading.Thread(
                            target=self._refresh,
                            args=(key, compute_fn),
                            daemon=True,
                            name="EndpointSWRRefresh",
                        ).start()
                    except Exception:
                        self._refreshing.discard(key)
                        self._release_key_use(key)
                return copy.deepcopy(value)
            key_lock = self._acquire_key_use_locked(key)
        try:
            with key_lock:
                with self._lock:
                    item = self._items.get(key)
                if item is not None:
                    with self._lock:
                        self._touch_locked(key)
                    return copy.deepcopy(item[1])
                value = compute_fn()
                with self._lock:
                    self._store_locked(key, value)
                return copy.deepcopy(value)
        finally:
            self._release_key_use(key)

    def _refresh(self, key: object, compute_fn: Callable[[], T]) -> None:
        try:
            with self._lock:
                key_lock = self._key_locks[key]
            with key_lock:
                value = compute_fn()
                with self._lock:
                    self._store_locked(key, value)
        except Exception:
            pass
        finally:
            with self._lock:
                self._refreshing.discard(key)
            self._release_key_use(key)


endpoint_swr_cache: SWRCache[object] = SWRCache()


def _freeze_cache_key(value: object) -> object:
    """Make common FastAPI query values safe and stable as cache-key parts."""
    if isinstance(value, dict):
        return tuple(sorted((str(k), _freeze_cache_key(v)) for k, v in value.items()))
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_cache_key(item) for item in value)
    if isinstance(value, set):
        return tuple(sorted(_freeze_cache_key(item) for item in value))
    try:
        hash(value)
    except TypeError:
        return repr(value)
    return value


def swr_endpoint(key: object, ttl: float):
    """Decorate a synchronous read-only endpoint with a bounded SWR key.

    FastAPI supplies query parameters as keyword arguments. Include them in
    the key so distinct read-only requests never share a cached response.
    """
    if ttl <= 0:
        raise ValueError("ttl must be positive")

    def decorate(func):
        @functools.wraps(func)
        def wrapped(*args, **kwargs):
            cache_key = key
            if kwargs:
                cache_key = (key, _freeze_cache_key(kwargs))
            return endpoint_swr_cache.get(
                cache_key, lambda: func(*args, **kwargs), ttl
            )
        return wrapped
    return decorate

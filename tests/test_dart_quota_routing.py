from dart_key_manager import select_dart_keys, backfill_quota_key


def test_role_pools_are_disjoint(monkeypatch):
    monkeypatch.setattr("dart_key_manager.get_dart_api_keys", lambda: ["a", "b", "c", "d"])
    assert select_dart_keys(["a", "b", "c", "d"], ["KEY2"]) == ["b"]
    assert select_dart_keys(["a", "b", "c", "d"], ["KEY3", "KEY4"]) == ["c", "d"]


def test_missing_role_has_no_fallback(monkeypatch):
    monkeypatch.setattr("dart_key_manager.get_dart_api_keys", lambda: ["a", "b", "c", "d"])
    assert select_dart_keys(["a", "b", "c", "d"], ["KEY2"]) != ["a", "b"]


def test_backfill_rotates_only_key3_key4():
    assert [backfill_quota_key(i) for i in range(4)] == ["KEY3", "KEY4", "KEY3", "KEY4"]

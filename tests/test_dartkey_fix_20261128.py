import importlib

import dart_key_manager


def test_quota_detection_requires_dart_evidence():
    assert dart_key_manager.is_quota_error({"status": "020", "message": "anything"})
    assert not dart_key_manager.is_quota_error(TimeoutError("rate limit while waiting"))
    assert not dart_key_manager.is_quota_error("Max retries exceeded: local quota limit")
    assert not dart_key_manager.is_quota_error({"status": "000", "message": "rate limit"})


def test_rotation_uses_all_four_keys(monkeypatch):
    legacy = importlib.import_module("scripts.ops.legacy_dart_recollect")
    monkeypatch.setattr(legacy, "get_dart_api_keys", lambda: ["k1", "k2", "k3", "k4"])
    legacy._DART_KEYS = []
    legacy._key_exhausted = set()
    legacy._key_calls = []
    selected = []
    for _ in range(4):
        selected.append(legacy._current_key())
        legacy._key_calls[legacy._key_idx] += 1
    assert selected == ["k1", "k2", "k3", "k4"]
    assert legacy._load_dart_keys() == ["k1", "k2", "k3", "k4"]


def test_legacy_key_loader_does_not_line_parse_env(monkeypatch):
    legacy = importlib.import_module("scripts.ops.legacy_dart_recollect")
    monkeypatch.setattr(legacy, "get_dart_api_keys", lambda: ["k1", "k2", "k3", "k4"])
    assert legacy._load_dart_keys() == ["k1", "k2", "k3", "k4"]

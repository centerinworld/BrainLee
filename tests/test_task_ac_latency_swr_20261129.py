"""Offline contracts for Task AC's Gems sector-dossier SWR caches."""

import ast
from pathlib import Path

import endpoint_swr_cache as swr_module
from endpoint_swr_cache import SWRCache

import routes.gems_dossier as gems_dossier


ROOT = Path(__file__).resolve().parents[1]


def _function(name):
    tree = ast.parse((ROOT / "routes/gems_dossier.py").read_text(encoding="utf-8"))
    return next(node for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == name)


def test_sector_dossier_read_routes_use_120_second_swr():
    expected = {
        "get_dossier_index": ("gems", "sector-dossier", "index"),
        "get_dossier": ("gems", "sector-dossier", "detail"),
    }
    for name, key in expected.items():
        node = _function(name)
        decorator = next(d for d in node.decorator_list
                         if isinstance(d, ast.Call)
                         and isinstance(d.func, ast.Name)
                         and d.func.id == "swr_endpoint")
        assert ast.literal_eval(decorator.args[0]) == key
        assert ast.literal_eval(decorator.args[1]) == 120


def test_sector_dossier_cache_keeps_index_and_topic_details_separate(monkeypatch):
    cache = SWRCache()
    monkeypatch.setattr(swr_module, "endpoint_swr_cache", cache)
    calls = []

    def load_rows(topic_key=None):
        calls.append(topic_key)
        if topic_key is None:
            return ([{"topic_key": "alpha", "label": "Alpha"}], [])
        return ([{"topic_key": topic_key, "label": topic_key}], [])

    monkeypatch.setattr(gems_dossier, "_load_rows", load_rows)

    assert gems_dossier.get_dossier_index()["topics"][0]["topic_key"] == "alpha"
    assert gems_dossier.get_dossier_index()["topics"][0]["topic_key"] == "alpha"
    # FastAPI supplies path parameters as keyword arguments; keep that shape
    # here so the topic participates in the SWR key.
    assert gems_dossier.get_dossier(topic_key="alpha")["header"]["runs_done"] == 0
    assert gems_dossier.get_dossier(topic_key="beta")["header"]["runs_done"] == 0
    assert gems_dossier.get_dossier(topic_key="alpha")["header"]["runs_done"] == 0

    assert calls == [None, "alpha", "beta"]
    assert len(cache._items) == 3

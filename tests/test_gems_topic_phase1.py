import importlib.util
from pathlib import Path


SCRIPT = Path(__file__).parents[1] / "scripts" / "ops" / "gems_topic_deep_research.py"
spec = importlib.util.spec_from_file_location("gems_topic_phase1", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_topic_registry_has_22_topics_and_15_phase1_additions():
    assert len(module.TOPICS) == 22
    assert len(module._MISSING_SECTOR_TOPICS) == 15
    assert {"semiconductor", "ai_power", "ship_lng", "battery", "defense", "refining_chem", "bio"} <= set(module.TOPICS)
    assert all(module.TOPICS[k]["keywords"] and module.TOPICS[k]["companies"] for k in module._MISSING_SECTOR_TOPICS)


def test_topic_attempts_are_capped():
    assert module.MAX_TOPIC_ATTEMPTS_PER_RUN == 5

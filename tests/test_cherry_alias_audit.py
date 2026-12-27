import json
import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(os.environ.get("CHERRY_AUDIT_ROOT", Path(__file__).resolve().parents[1]))
SCRIPT = ROOT / "scripts" / "audit_cherry_aliases.py"


def test_entrypoint_categories_are_fail_closed(tmp_path):
    mentions = [
        {"key": "a|1", "name": "LIG넥스원"},
        {"key": "a|2", "name": "Acme Corp"},
        {"key": "a|3", "name": "전망 및 매수 종목 분석 관련 문장"},
        {"key": "a|4", "name": "세아메카닉스"},
        {"key": "a|5", "name": "두산"},
    ]
    universe = [{"stock_code": "079550", "stock_name": "LIG디펜스앤에어로스페이스", "aliases": ["LIG넥스원"]},
                {"stock_code": "000001", "stock_name": "두산"}, {"stock_code": "000002", "stock_name": "두산"}]
    inp, uni, out = (tmp_path / n for n in ("mentions.json", "universe.json", "out.json"))
    inp.write_text(json.dumps(mentions, ensure_ascii=False), encoding="utf-8")
    uni.write_text(json.dumps(universe, ensure_ascii=False), encoding="utf-8")
    before = inp.read_bytes()
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(inp), "--universe", str(uni), "--output", str(out)], cwd=ROOT, text=True, capture_output=True, check=True)
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["counts"] == {"historical_alias": 1, "overseas_non_listed": 1, "extraction_noise": 1, "unresolved": 2}
    assert result["db_writes"] == 0 and json.loads(proc.stdout)["db_writes"] == 0
    assert result["mentions"][0]["suggested_stock_code"] == "079550"
    assert all(row["suggested_stock_code"] is None for row in result["mentions"] if row["category"] != "historical_alias")
    assert inp.read_bytes() == before


def test_output_is_byte_stable(tmp_path):
    mentions = tmp_path / "m.json"; universe = tmp_path / "u.json"
    mentions.write_text(json.dumps([{"name": "미확인회사", "key": "z|2"}, {"name": "해외회사 Inc.", "key": "z|1"}], ensure_ascii=False), encoding="utf-8")
    universe.write_text("[]", encoding="utf-8")
    outputs = []
    for i in range(2):
        out = tmp_path / f"o{i}.json"
        subprocess.run([sys.executable, str(SCRIPT), "--input", str(mentions), "--universe", str(universe), "--output", str(out)], cwd=ROOT, check=True, capture_output=True)
        outputs.append(out.read_bytes())
    assert outputs[0] == outputs[1]


def test_historical_alias_requires_unique_exact_evidence_and_keeps_id(tmp_path):
    mentions = tmp_path / "m.json"; universe = tmp_path / "u.json"; out = tmp_path / "o.json"
    mentions.write_text(json.dumps([
        {"mention_id": "chan|10|old", "key": "chan|10", "name": "옛회사"},
        {"mention_id": "chan|11|amb", "key": "chan|11", "name": "공통명"},
        {"mention_id": "chan|12|fuzzy", "key": "chan|12", "name": "옛회사A"},
    ], ensure_ascii=False), encoding="utf-8")
    universe.write_text(json.dumps([
        {"stock_code": "000001", "stock_name": "현재회사", "aliases": ["옛회사"]},
        {"stock_code": "000002", "stock_name": "첫회사", "aliases": ["공통명"]},
        {"stock_code": "000003", "stock_name": "둘회사", "aliases": ["공통명"]},
    ], ensure_ascii=False), encoding="utf-8")
    subprocess.run([sys.executable, str(SCRIPT), "--input", str(mentions), "--universe", str(universe), "--output", str(out)], cwd=ROOT, check=True)
    rows = {row["mention_id"]: row for row in json.loads(out.read_text(encoding="utf-8"))["mentions"]}
    assert rows["chan|10|old"]["category"] == "historical_alias"
    assert rows["chan|10|old"]["suggested_stock_code"] == "000001"
    assert rows["chan|11|amb"]["category"] == "unresolved"
    assert rows["chan|11|amb"]["suggested_stock_code"] is None
    assert rows["chan|12|fuzzy"]["category"] == "unresolved"


def test_duplicate_mentions_are_preserved_and_deterministically_ordered(tmp_path):
    mentions = tmp_path / "m.json"; universe = tmp_path / "u.json"; out = tmp_path / "o.json"
    raw = [{"mention_id": "b", "key": "z|2", "name": "같은회사"},
           {"mention_id": "a", "key": "z|1", "name": "같은회사"},
           {"mention_id": "c", "key": "z|2", "name": "같은회사"}]
    mentions.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    universe.write_text("[]", encoding="utf-8")
    subprocess.run([sys.executable, str(SCRIPT), "--input", str(mentions), "--universe", str(universe), "--output", str(out)], cwd=ROOT, check=True)
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["total"] == 3
    assert [r["mention_id"] for r in result["mentions"]] == ["a", "b", "c"]
    assert [r["name"] for r in result["mentions"]] == ["같은회사"] * 3


def test_foreign_and_noise_are_classified_without_code_suggestion(tmp_path):
    mentions = tmp_path / "m.json"; universe = tmp_path / "u.json"; out = tmp_path / "o.json"
    mentions.write_text(json.dumps([
        {"mention_id": "1", "key": "k|1", "name": "Acme Corp"},
        {"mention_id": "2", "key": "k|2", "name": "!!!"},
        {"mention_id": "3", "key": "k|3", "name": "주가 전망 및 매수 분석"},
    ], ensure_ascii=False), encoding="utf-8")
    universe.write_text("[]", encoding="utf-8")
    subprocess.run([sys.executable, str(SCRIPT), "--input", str(mentions), "--universe", str(universe), "--output", str(out)], cwd=ROOT, check=True)
    rows = json.loads(out.read_text(encoding="utf-8"))["mentions"]
    assert {r["category"] for r in rows} == {"overseas_non_listed", "extraction_noise"}
    assert all(r["suggested_stock_code"] is None for r in rows)

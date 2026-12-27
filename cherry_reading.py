"""cherry_reading.py — 체리형부 채널 '정독 노트' 적재·집계 (2026-10-17)

research_outputs/cherry_notes/reading/notes_NN.jsonl(묶음마다 1줄, READING_GUIDE.md 형식)을 DB로 옮긴다.
  cherry_reading_notes    묶음(key)별 정독 노트: 유형·출처·업종·요약·인사이트·숫자·중요도
  cherry_reading_company  (key, 회사)별: 종목코드 매칭·태도(stance)·주장 — 회사별 판단 타임라인의 원천
재실행 안전(전량 교체). 실행: PYTHONPATH=runtime_pg_bootstrap:. venv/bin/python3 cherry_reading.py
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from db_compat import connect_primary_db

READ_DIR = Path(__file__).resolve().parent / "research_outputs" / "cherry_notes" / "reading"

# 일부 batch(특히 notes_11)가 READING_GUIDE.md의 영문 업종 키 대신 한글 자유표기를 써서 집계가 쪼개짐 — 표준 키로 정규화
SECTOR_ALIAS = {
    "매크로": "macro", "투자방법론": "method", "화장품·건기식": "consumer", "AI·SW": "it_sw",
    "기타": "other", "조선·해운": "ship", "space": "defense",
}


def _norm_sectors(sectors: list) -> list:
    out = []
    for s in sectors or []:
        s = SECTOR_ALIAS.get(s, s)
        if s not in out:
            out.append(s)
    return out


def _norm(s: str) -> str:
    return re.sub(r"[\s\(\)（）·\.\-_/]", "", (s or "")).upper()


# 글 작성 시점엔 그 이름이었으나 그 뒤 사명이 바뀌어 현재 stock_universe 이름으로는 안 잡히는 경우
NAME_ALIAS = {"LIG넥스원": "079550"}  # → LIG디펜스앤에어로스페이스


def load_notes() -> list[dict]:
    out = {}
    for p in sorted(READ_DIR.glob("notes_*.jsonl")):
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
            except json.JSONDecodeError:
                continue
            if d.get("key"):
                d["_batch"] = p.stem
                out[d["key"]] = d          # 같은 key가 두 번이면 뒤의 것
    return list(out.values())


def build():
    notes = load_notes()
    conn = connect_primary_db(timeout=60)
    try:
        conn.execute("""CREATE TABLE IF NOT EXISTS cherry_reading_notes (
            key TEXT PRIMARY KEY, channel_id TEXT, first_msg_id BIGINT, date TEXT, type TEXT, source TEXT,
            sectors JSONB DEFAULT '[]', summary TEXT, insights JSONB DEFAULT '[]', numbers JSONB DEFAULT '[]',
            importance INTEGER DEFAULT 1, batch TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS cherry_reading_company (
            key TEXT NOT NULL, name TEXT NOT NULL, stock_code TEXT, stance TEXT, claims JSONB DEFAULT '[]',
            date TEXT, importance INTEGER DEFAULT 1, PRIMARY KEY (key, name))""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_crc_code ON cherry_reading_company (stock_code, date)")
        names = {}
        for code, name in conn.execute("SELECT stock_code, stock_name FROM stock_universe WHERE stock_name IS NOT NULL").fetchall():
            names[_norm(name)] = str(code)
        conn.execute("DELETE FROM cherry_reading_notes")
        conn.execute("DELETE FROM cherry_reading_company")
        matched = unmatched = 0
        for d in notes:
            ch, fm = d["key"].rsplit("|", 1)
            imp = int(d.get("importance") or 1)
            conn.execute("""INSERT INTO cherry_reading_notes (key, channel_id, first_msg_id, date, type, source, sectors, summary, insights, numbers, importance, batch)
                            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                         (d["key"], ch, int(fm) if fm.isdigit() else None, d.get("date"), d.get("type"), d.get("source"),
                          json.dumps(_norm_sectors(d.get("sectors")), ensure_ascii=False), d.get("summary"),
                          json.dumps(d.get("insights") or [], ensure_ascii=False), json.dumps(d.get("numbers") or [], ensure_ascii=False),
                          imp, d["_batch"]))
            for co in d.get("companies") or []:
                nm = (co.get("name") or "").strip()
                if not nm:
                    continue
                code = names.get(_norm(nm)) or NAME_ALIAS.get(nm)
                if not code:   # '삼성전자(005930)' 같은 표기
                    m = re.search(r"\b(\d{6})\b", nm)
                    code = m.group(1) if m else None
                matched += bool(code)
                unmatched += not code
                conn.execute("""INSERT INTO cherry_reading_company (key, name, stock_code, stance, claims, date, importance)
                                VALUES (?,?,?,?,?,?,?) ON CONFLICT (key, name) DO NOTHING""",
                             (d["key"], nm, code, co.get("stance"), json.dumps(co.get("claims") or [], ensure_ascii=False), d.get("date"), imp))
        conn.commit()
        print(f"노트 {len(notes)} · 회사 언급 매칭 {matched} / 미매칭 {unmatched}")
    finally:
        conn.close()


if __name__ == "__main__":
    build()

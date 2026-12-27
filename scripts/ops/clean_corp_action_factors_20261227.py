#!/usr/bin/env python3
"""확정 가격 계수 정리 (2026-12-27 사용자 승인). 근거: docs/CORPORATE_ACTION_FACTOR_AUDIT_20261227.md

  python scripts/ops/clean_corp_action_factors_20261227.py             미리보기(읽기 전용)
  python scripts/ops/clean_corp_action_factors_20261227.py --apply     백업 표를 만들고 한 트랜잭션으로 적용
  python scripts/ops/clean_corp_action_factors_20261227.py --rollback  백업 표로 되돌림(이 스크립트가 넣은 행은 삭제)
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402
from price_factor_check import krx_check, matches  # noqa: E402

SRC = ROOT / "research_outputs" / "corporate_action_factor_audit_20261227"
BACKUP = "corporate_action_events_backup_factor_audit_20261227"
TAG = "factor_audit_20261227"
COLS = ("id,stock_code,event_date,event_type,old_shares,new_shares,share_ratio,backward_price_factor,evidence_report_name,evidence_rcept_no,"
        "evidence_url,source,confidence,adjustment_status,note,created_at,updated_at")


def read(name):
    return list(csv.DictReader(open(SRC / name, encoding="utf-8-sig")))


def plan(conn) -> dict:
    """status: {id: 새 상태}, move: {id: 새 사건일}, confirm: {id: 계수}, insert: [...], left: 손대지 않은 후보"""
    rows = {r[0]: r for r in conn.execute(f"SELECT {COLS} FROM corporate_action_events").fetchall()}
    keys = {(r[1], str(r[2])[:10], r[3]) for r in rows.values()}
    at = defaultdict(list)
    for r in rows.values():
        at[(r[1], str(r[2])[:10])].append(r)
    out = {"status": {}, "move": {}, "confirm": {}, "insert": [], "left": []}
    c2 = defaultdict(list)
    for f in read("factors.csv"):
        i, kind = int(f["id"]), f["제안"][:2]
        cur = rows.get(i)
        if kind[0] not in "ABC":
            continue
        if not cur or cur[13] != "factor_confirmed" or str(cur[2])[:10] != f["event_date"] or abs(cur[7] - float(f["factor"])) > 1e-9:
            out["left"].append((f["code"], f["event_date"], "점검 뒤 바뀐 행"))
        elif kind == "C2":
            c2[(f["code"], f["실제일"])].append(f)
        else:
            out["status"][i] = {"A": "superseded", "B": "not_price_adjusting", "C": "superseded"}[kind[0]]
    for (code, day), group in c2.items():
        def gap(f):
            return abs(math.log(float(f["factor"]) / float(f["실제배율"])))
        ok = krx_check(conn, [(code, day, float(f["factor"])) for f in group])
        # 무상증자·유상증자는 배율 자체가 2% 안에서 맞아야 하고, 주식 병합·감자는 주식 수 비율이므로 KRX 확인만으로 충분하다.
        good = [f for f, k in zip(group, ok) if k and (gap(f) <= .02 or f["event_type"] in ("share_reduction_unclassified", "stock_merge_or_reduction"))]
        if not good:
            out["left"] += [(code, f["event_date"], f"{day} 기준가와 크기가 다름") for f in group]
            continue
        win = min(good, key=lambda f: (gap(f), f["event_date"]))
        for f in group:
            if f is win and (code, day, f["event_type"]) in keys:
                # 실제 날짜에 같은 유형의 행이 이미 있다 → 날짜를 옮기지 않고 그 행을 KRX와 맞는 계수로 확정한다.
                target = next(r for r in at[(code, day)] if r[3] == f["event_type"])
                if target[13] != "factor_confirmed" or krx_check(conn, [(code, day, target[7])]) != [True]:
                    out["confirm"][target[0]] = float(f["factor"])
                out["status"][int(f["id"])] = "superseded"
            elif f is win:
                out["move"][int(f["id"])] = day
            else:
                out["status"][int(f["id"])] = "superseded"
    moved = {(rows[i][1], d) for i, d in out["move"].items()} | {(rows[i][1], str(rows[i][2])[:10]) for i in out["confirm"]}
    for b in read("base_resets.csv"):
        if b["크기"] != "30%↑" or b["계수"] != "계수없음" or (b["code"], b["date"]) in moved:
            continue
        old, new, ratio = float(b["prev_shares"]), float(b["shares"]), float(b["ratio"])
        factor = old / new
        # 같은 날 KRX 주식 수 변화와 KRX 기준가 변화가 서로 맞을 때만 등록한다. 거래 재개일 시초가(주식 수 그대로)는 기업행위가 아니다.
        if abs(math.log(factor)) < .01 or not matches(ratio, factor, b["open_is_base"] == "True"):
            out["left"].append((b["code"], b["date"], f"기준가 {ratio:.3f}배, 주식 수 {factor:.3f}배 — 확인 근거 부족"))
            continue
        same = [r for r in at[(b["code"], b["date"])] if r[4] and r[5] and abs(math.log(r[4] / r[5] / factor)) < .01 and r[0] not in out["status"]]
        if any(r[13] == "factor_confirmed" for r in same):
            continue
        if same:
            out["confirm"][max(same, key=lambda r: r[12] or 0)[0]] = factor
            continue
        kind = "stock_merge_or_reduction" if factor > 1 else "stock_split"
        if (b["code"], b["date"], kind) in keys:
            out["left"].append((b["code"], b["date"], "같은 유형의 다른 행이 있음"))
        else:
            out["insert"].append((b["code"], b["date"], kind, old, new, new / old, factor))
    # 적용 뒤에 확정으로 남는 계수는 전부 KRX와 맞아야 한다.
    ev = ([(rows[i][1], d, rows[i][7]) for i, d in out["move"].items()] + [(rows[i][1], rows[i][2], f) for i, f in out["confirm"].items()]
          + [(r[0], r[1], r[6]) for r in out["insert"]])
    bad = [e for e, k in zip(ev, krx_check(conn, ev)) if k is not True]
    if bad:
        raise SystemExit(f"KRX와 맞지 않는 확정 후보가 있어 멈춘다: {bad}")
    return out


def apply(conn, p: dict) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    conn.execute(f"CREATE TABLE {BACKUP} AS SELECT * FROM corporate_action_events")  # 이미 있으면 실패해 두 번 적용되지 않는다
    note = f"note=note || ' | {TAG}', updated_at=?"
    n = Counter()
    for i, s in p["status"].items():
        n["status"] += conn.execute(f"UPDATE corporate_action_events SET adjustment_status=?, {note} WHERE id=? AND adjustment_status='factor_confirmed'", (s, now, i)).rowcount
    for i, d in p["move"].items():
        n["move"] += conn.execute(f"UPDATE corporate_action_events SET event_date=?, {note} WHERE id=? AND adjustment_status='factor_confirmed'", (d, now, i)).rowcount
    for i, f in p["confirm"].items():
        n["confirm"] += conn.execute(f"UPDATE corporate_action_events SET adjustment_status='factor_confirmed', backward_price_factor=?, {note} WHERE id=?", (f, now, i)).rowcount
    for r in p["insert"]:
        conn.execute(
            """INSERT INTO corporate_action_events(stock_code,event_date,event_type,old_shares,new_shares,share_ratio,backward_price_factor,
               source,confidence,adjustment_status,note,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (*r, TAG, .9, "factor_confirmed", f"KRX 주식 수와 기준가가 같은 날 함께 바뀜 | {TAG}", now, now))
    n["insert"] = conn.execute("SELECT COUNT(*) FROM corporate_action_events WHERE source=?", (TAG,)).fetchone()[0]
    want = {k: len(p[k]) for k in ("status", "move", "confirm", "insert")}
    if {k: n[k] for k in want} != want:
        conn.rollback()
        raise SystemExit(f"예상과 다른 행 수라 되돌렸다: {dict(n)} != {want}")
    conn.commit()
    print("적용", dict(n))


def rollback(conn) -> None:
    ins = conn.execute("DELETE FROM corporate_action_events WHERE source=?", (TAG,)).rowcount
    upd = conn.execute(f"""UPDATE corporate_action_events SET event_date=b.event_date, adjustment_status=b.adjustment_status,
        backward_price_factor=b.backward_price_factor, note=b.note, updated_at=b.updated_at
        FROM {BACKUP} b WHERE b.id=corporate_action_events.id AND corporate_action_events.note LIKE ?""", (f"%{TAG}%",)).rowcount
    conn.commit()
    print("되돌림", upd, "삭제", ins)


def main() -> None:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--apply", action="store_true")
    g.add_argument("--rollback", action="store_true")
    a = ap.parse_args()
    conn = connect_primary_db(timeout=60, readonly=not (a.apply or a.rollback))
    try:
        if a.rollback:
            return rollback(conn)
        p = plan(conn)
        print({k: len(v) for k, v in p.items()}, Counter(p["status"].values()))
        (SRC / "cleanup_plan.json").write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
        if a.apply:
            apply(conn, p)
    finally:
        conn.close()


if __name__ == "__main__":
    main()

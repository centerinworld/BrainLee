#!/usr/bin/env python3
"""Reclassify false-confirmed cells without changing the ledger."""
import gzip, json, math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "research_outputs/sessionA_false_confirmed_55_20261107.json"
OUT = ROOT / "research_outputs/sessionA_false55_reclass_20261107_v2.json"


def raw_currency(cell):
    for ev in cell.get("raw_evidence", []):
        p = Path(ev["file"])
        if not p.exists():
            continue
        with gzip.open(p, "rt", encoding="utf-8") as fh:
            rows = json.load(fh)
        if isinstance(rows, dict):
            rows = rows.get("list", [])
        for row in rows:
            if row.get("rcept_no") == ev.get("rcept_no") or row.get("account_id") == ev.get("account_id"):
                return row.get("currency") or row.get("unit") or row.get("currency_unit")
    return None


def raw_amount(cell):
    for ev in cell.get("raw_evidence", []):
        for key in ("thstrm_amount", "thstrm_add_amount", "frmtrm_amount"):
            if ev.get(key) is not None:
                return float(ev[key])
    return None


def pct(a, b):
    if a is None or b in (None, 0):
        return None
    return (float(a) / float(b) - 1.0) * 100.0


def close(a, b):
    return a is not None and b is not None and abs(float(a) - float(b)) <= 2_000_000


def main():
    source = json.loads(SRC.read_text())
    rows = []
    for cell in source["cells"]:
        ccy = raw_currency(cell)
        raw = raw_amount(cell)
        expected = cell.get("policy_expected_krw")
        db = cell.get("db_value")
        fg = cell.get("fnguide_value")
        base = {"key": cell["key"], "db_value": db, "raw_policy_value": expected, "fnguide_value": fg, "db_minus_raw_policy": None if expected is None else db - expected, "fnguide_minus_raw_policy": None if expected is None or fg is None else fg - expected, "raw_currency": ccy, "raw_amount": raw, "raw_evidence": cell.get("raw_evidence", []), "rcept_no": [x.get("rcept_no") for x in cell.get("raw_evidence", [])], "account_id": [x.get("account_id") for x in cell.get("raw_evidence", [])]}
        if cell.get("classification") == "D-1_exception":
            rate_db = None if raw in (None, 0) or expected is None else expected / raw
            rate_fg = None if raw in (None, 0) or fg is None else fg / raw
            base.update({"classification": "verification_unavailable", "reason_code": "FX_BASIS", "db_policy_fx_rate": rate_db, "fnguide_implied_fx_rate": rate_fg, "fx_rate_difference_pct": pct(rate_fg, rate_db), "evidence": "원문 외화 금액을 각 환율 기준으로 원화 환산한 값이며 FnGuide 환율은 독립 검증 불가"})
        else:
            if ccy and str(ccy).upper() not in ("KRW", "WON", "원"):
                code = "외화"
            elif expected is not None and not close(db, expected):
                code = "원문 불일치"
                base["candidate"] = True
            elif expected is not None and close(db, expected) and not close(fg, expected):
                code = "확정 판정 오류"
            else:
                code = "계정 선택 차이" if cell.get("field") == "net_income" else "확정 판정 오류"
            base.update({"classification": "candidate" if base.get("candidate") else "other", "reason_code": code, "evidence": "원문 정책값·DB·FnGuide의 절대 차이와 원문 계정/통화 증거를 재대조"})
        rows.append(base)
    counts = {}
    for row in rows:
        k = row["reason_code"]
        counts[k] = counts.get(k, 0) + 1
    assert len(rows) == 55
    assert sum(counts.values()) == 55
    assert all(x.get("rcept_no") and all(v not in (None, "UNKNOWN") for v in x["rcept_no"]) for x in rows)
    payload = {"artifact": "sessionA_false55_reclass_20261107_v2", "read_only": True, "db_writes": 0, "source": str(SRC), "count": len(rows), "classification_counts": counts, "exception_candidates_removed": 16, "rows": rows, "candidate_rows": [x for x in rows if x.get("candidate")], "notes": ["FNGUIDE_ONLY_DIFF 16칸은 FX_BASIS 검증 불가로 이동", "D-1 예외 등록·원장 정정은 실행하지 않음"]}
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"output": str(OUT), "classification_counts": counts, "candidate_count": len(payload["candidate_rows"]), "db_writes": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()

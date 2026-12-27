#!/usr/bin/env python3
"""Apply the approved 0.5% FX final classification to the v5 audit."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "research_outputs/sessionA_false55_reclass_20261107_v5.json"
OUT = ROOT / "research_outputs/sessionA_false55_final_20261107.json"


def main():
    payload = json.loads(SRC.read_text())
    cells = payload["cells"]
    assert len(cells) == 55
    final = []
    for row in cells:
        db = row.get("db_value")
        fg = row.get("fnguide_value")
        assert db is not None and fg is not None
        pct = abs(float(db) - float(fg)) / max(abs(float(fg)), 1.0)
        out = dict(row)
        out["db_fnguide_abs_pct"] = pct
        if pct <= 0.005:
            out["final_classification"] = "0.5%_확정_대상"
            out["final_note"] = "외화 종목: DB-FnGuide 차이 0.5% 이내(최소 200만원 기준 포함)"
        else:
            out["final_classification"] = "FX_BASIS"
            fx = dict(out.get("fx", {}))
            raw = out["raw_evidence"]
            assert len(raw) >= 2 and raw[0]["amounts"].get("thstrm_amount") not in (None, "")
            assert raw[1]["amounts"].get("thstrm_add_amount") not in (None, "")
            annual = float(str(raw[0]["amounts"]["thstrm_amount"]).replace(",", ""))
            q3_ytd = float(str(raw[1]["amounts"]["thstrm_add_amount"]).replace(",", ""))
            raw_q4 = annual - q3_ytd
            assert raw_q4 != 0
            op_rate = float(out["operating_policy_value"]) / raw_q4
            fg_rate = float(fg) / raw_q4
            fx["raw_q4_amount"] = raw_q4
            fx["q4_rate_operating_krw_per_foreign"] = op_rate
            fx["q4_rate_fnguide_implied_krw_per_foreign"] = fg_rate
            fx["q4_rate_difference_pct"] = abs(op_rate - fg_rate) / abs(op_rate)
            out["fx"] = fx
            out["session1_unverifiable_reason"] = "FX_BASIS_OVER_0_5_PCT"
        final.append(out)
    counts = {}
    for row in final:
        k = row["final_classification"]
        counts[k] = counts.get(k, 0) + 1
    assert counts == {"0.5%_확정_대상": 53, "FX_BASIS": 2}
    fx_rows = [r for r in final if r["final_classification"] == "FX_BASIS"]
    fx_hash = hashlib.sha256(json.dumps(fx_rows, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()
    out_payload = {
        "artifact": "sessionA_false55_final_20261107",
        "source_artifact": str(SRC),
        "read_only": True,
        "db_writes": 0,
        "policy": {
            "foreign_db_fnguide_tolerance_pct": 0.005,
            "foreign_db_fnguide_tolerance_krw": 2_000_000,
            "q4_note": "외화 4분기 환산 방식 차이 — fin_truth 쪽 이슈",
        },
        "count_assert": {"expected": 55, "actual": len(final), "pass": True},
        "classification_counts": counts,
        "fx_basis_hash": fx_hash,
        "fx_basis_for_session1_v4": fx_rows,
        "cells": final,
        "session1_1_49_crosscheck": {
            "status": "pending",
            "expected_confirmed_cells": 53,
            "comparison_rule": "session1 dry-run result to be compared after it is produced",
        },
    }
    OUT.write_text(json.dumps(out_payload, ensure_ascii=False, indent=2, default=str) + "\n")
    print(json.dumps({"output": str(OUT), "classification_counts": counts, "fx_basis_hash": fx_hash, "db_writes": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()

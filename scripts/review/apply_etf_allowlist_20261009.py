#!/usr/bin/env python3
"""ETF 22종목 allowlist — KIS 원주가 반영 (0.75 하한 해제).

대상: etf_distribution_changepoints_20261009.json에서 289480 제외한 22종목.
분배금 누적 조정으로 PG 수정주가가 KIS 원주가의 0.75 미만으로 내려간 행들을
KIS 원주가(ADJ=1)로 교체한다. 전역 0.75 하한은 건드리지 않음.

실행:
  dry-run : PYTHONPATH=runtime_pg_bootstrap:. venv/bin/python3 scripts/review/apply_etf_allowlist_20261009.py
  apply   : PYTHONPATH=runtime_pg_bootstrap:. venv/bin/python3 scripts/review/apply_etf_allowlist_20261009.py --apply
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402

CHANGEPOINTS = ROOT / "research_outputs" / "etf_distribution_changepoints_20261009.json"
AUDIT_DIR = ROOT / "research_outputs" / "price_raw_basis_audit_20261004"
KRAW = Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/kis_raw_daily")

EXCLUDED = {"289480"}  # TIGER 200커버드콜 — 분배 무관 단절, 별도 확인 필요


def load_allowlist() -> list[str]:
    with open(CHANGEPOINTS) as f:
        d = json.load(f)
    codes = [k for k in d if k not in EXCLUDED]
    assert len(codes) == 22, f"allowlist 22종목이어야 함, 실제: {len(codes)}"
    return codes


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()

    allowlist = load_allowlist()

    # ── mismatch_rows.csv에서 해당 ETF의 KIS만 행 읽기 ─────────────────────
    m = pd.read_csv(AUDIT_DIR / "mismatch_rows.csv", dtype={"code": str})
    candidates = m[(m["ref_src"] == "KIS만") & (m["code"].isin(allowlist))].copy()

    stats: dict[str, int] = {
        "input_allowlist_codes": len(allowlist),
        "candidate_rows": len(candidates),
    }

    # ── KIS raw 파일 로드 ────────────────────────────────────────────────────
    kis: dict[str, dict] = {}
    missing_raw = []
    for code in allowlist:
        p = KRAW / f"{code}.json"
        if p.exists():
            kis[code] = json.loads(p.read_text())
        else:
            missing_raw.append(code)
    if missing_raw:
        sys.exit(f"[FATAL] KIS raw 파일 없는 종목: {missing_raw}")

    # ── DB에서 현재 price_history 행 읽기 ───────────────────────────────────
    conn = connect_primary_db(timeout=1800, readonly=not a.apply)
    ph_in = ",".join(["?"] * len(allowlist))
    pg_rows = conn.execute(
        f"SELECT stock_code, date, open, high, low, close, volume "
        f"FROM price_history WHERE stock_code IN ({ph_in})",
        allowlist,
    ).fetchall()
    pg: dict[tuple, tuple] = {(r[0], r[1][:10]): r for r in pg_rows}

    # ── 판정 ─────────────────────────────────────────────────────────────────
    plan: list[tuple] = []
    held_details: list[dict] = []

    for row in candidates.itertuples(index=False):
        code, date = row.code, row.date
        k_day = (kis.get(code) or {}).get(date)
        pg_row = pg.get((code, date))

        if not pg_row:
            stats["held_pg_row_missing"] = stats.get("held_pg_row_missing", 0) + 1
            continue
        if not k_day or not k_day.get("close"):
            stats["held_kis_missing"] = stats.get("held_kis_missing", 0) + 1
            continue

        kc = float(k_day["close"])
        pc = float(pg_row[5])

        # 조건 1: KIS 원주가는 정수여야 함
        if kc != round(kc):
            stats["held_kis_not_integer"] = stats.get("held_kis_not_integer", 0) + 1
            held_details.append({"code": code, "date": date, "reason": "KIS 소수점", "kc": kc, "pc": pc})
            continue

        # 조건 2: PG가 KIS보다 낮아야 함(분배 조정 방향), 0보다 크고 1.0 미만
        if not (0 < pc / kc < 1.0):
            stats["held_ratio_direction"] = stats.get("held_ratio_direction", 0) + 1
            held_details.append({"code": code, "date": date, "reason": "비율 방향 오류", "ratio": round(pc / kc, 4)})
            continue

        # 조건 3: OHLC 정합
        no = float(k_day.get("open") or kc)
        nh = float(k_day.get("high") or kc)
        nl = float(k_day.get("low") or kc)
        nv = float(k_day.get("volume") or 0)
        if not (nl <= min(no, kc) and nh >= max(no, kc) and nl > 0):
            stats["held_ohlc_invalid"] = stats.get("held_ohlc_invalid", 0) + 1
            held_details.append({"code": code, "date": date, "reason": "OHLC 정합 실패", "kc": kc})
            continue

        plan.append((code, pg_row[1], pg_row[2], pg_row[3], pg_row[4], pg_row[5], pg_row[6],
                     no, nh, nl, kc, nv))
        stats["planned"] = stats.get("planned", 0) + 1

    stats["held_total"] = len(candidates) - stats.get("planned", 0)
    stats["noop"] = 0 if plan else len(candidates)

    result = {
        "at": datetime.now().isoformat(timespec="seconds"),
        "mode": "apply" if a.apply else "dry_run",
        "allowlist": allowlist,
        "stats": stats,
        "held_sample": held_details[:10],
        "plan_sample": [{"code": p[0], "date": p[1], "old_close": p[5], "new_close": p[10],
                         "ratio": round(float(p[5]) / float(p[10]), 4)} for p in plan[:10]],
    }

    if not a.apply or not plan:
        out_name = f"etf_allowlist_dry_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        out_path = AUDIT_DIR / out_name
        out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2))
        print(json.dumps({k: v for k, v in result.items() if k not in ("held_sample", "plan_sample", "allowlist")},
                         ensure_ascii=False))
        print(f"result={out_path}")
        return

    # ── apply ────────────────────────────────────────────────────────────────
    run_id = f"etf_allowlist_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    now = datetime.now().isoformat(timespec="seconds")
    reason = (
        "ETF 22종목 allowlist — 분배금 누적 조정으로 PG가 KIS 원주가의 0.75 미만이었던 행을 "
        "KIS 원주가(ADJ=1)로 교체. 전역 하한은 유지, allowlist만 해제. "
        "apply_etf_allowlist_20261009"
    )

    conn.executemany(
        "INSERT INTO price_history_fix_backup"
        "(run_id,stock_code,date,old_open,old_high,old_low,old_close,old_volume,"
        "new_open,new_high,new_low,new_close,new_volume,reason,fixed_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [(run_id, c, d, oo, oh, ol, oc, ov, no, nh, nl, nc, nv, reason, now)
         for c, d, oo, oh, ol, oc, ov, no, nh, nl, nc, nv in plan],
    )

    try:
        conn.execute("SELECT set_config('app.price_basis_checked','1', true)")
    except Exception:
        pass

    conn.executemany(
        "UPDATE price_history SET open=?, high=?, low=?, close=?, volume=? "
        "WHERE stock_code=? AND date=?",
        [(no, nh, nl, nc, nv, c, d) for c, d, oo, oh, ol, oc, ov, no, nh, nl, nc, nv in plan],
    )

    try:
        conn.execute("SELECT setval('data_fix_log_id_seq',(SELECT MAX(id) FROM data_fix_log))")
    except Exception:
        pass
    conn.execute(
        "INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,"
        "old_value_summary,new_value_summary,source,run_id) VALUES (?,?,?,?,?,?,?,?,?)",
        (now, "price_history", "ETF 22종목 allowlist KIS 원주가 반영", len(plan), reason,
         json.dumps(stats, ensure_ascii=False),
         json.dumps({"allowlist": allowlist, "applied": len(plan)}, ensure_ascii=False),
         "scripts/review/apply_etf_allowlist_20261009.py", run_id),
    )
    conn.commit()

    # ── readback ─────────────────────────────────────────────────────────────
    sample_checks = plan[:5]
    readback_ok, readback_fail = 0, 0
    for c, d, *_, nc, _ in sample_checks:
        row = conn.execute(
            "SELECT close FROM price_history WHERE stock_code=? AND date=?", (c, d)
        ).fetchone()
        if row and abs(float(row[0]) - nc) < 1:
            readback_ok += 1
        else:
            readback_fail += 1

    result["applied"] = len(plan)
    result["run_id"] = run_id
    result["readback_sample"] = {"ok": readback_ok, "fail": readback_fail}

    out_name = f"etf_allowlist_apply_{run_id}.json"
    out_path = AUDIT_DIR / out_name
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps({k: v for k, v in result.items() if k not in ("held_sample", "plan_sample", "allowlist")},
                     ensure_ascii=False))
    print(f"result={out_path}")
    print(f"적용 완료 {run_id} {len(plan):,}행")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Build comparable TTM PER columns for ``valuation_history``.

The legacy ``per``/``eps`` columns are untouched. Dry-run is the default. A
live apply requires an explicit approval reference, backs up every changed row,
guards against source/target drift, writes ``data_fix_log``, and reads every
changed value back after commit.

TTM rule: four consecutive fiscal quarters must exist on one statement basis;
prefer CFS, otherwise use OFS. Conflicting duplicate quarter values invalidate
that basis instead of being silently overwritten.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402

BACKUP_TABLE = "valuation_history_ttm_backup_20261020"


def _same(left, right, tolerance: float = 1e-9) -> bool:
    if left is None or right is None:
        return left is right
    return math.isclose(float(left), float(right), rel_tol=tolerance, abs_tol=0.01)


def _old_valuation_ttm_fields(row: tuple) -> tuple:
    """Return the optional TTM columns, padding old schemas with NULLs."""
    fields = tuple(row[5:9])
    return fields + (None,) * (4 - len(fields))


def build_plan(financial_rows: list[tuple], valuation_rows: list[tuple]) -> tuple[list[dict], dict]:
    values = defaultdict(lambda: {"CFS": {}, "OFS": {}})
    conflicts = defaultdict(lambda: {"CFS": set(), "OFS": set()})
    for code, year, quarter, report_type, net_income in financial_rows:
        basis = "CFS" if report_type == "CFS" else "OFS"
        key = int(year) * 4 + int(quarter)
        value = float(net_income)
        existing = values[code][basis].get(key)
        if existing is not None and not _same(existing, value):
            conflicts[code][basis].add(key)
        values[code][basis][key] = value

    plan = []
    stats = {
        "rows": len(valuation_rows), "per_ttm_filled": 0, "ttm_ni_nonpositive": 0,
        "no_single_basis_4q_window": 0, "ofs_basis_windows": 0,
        "conflicting_quarter_windows": 0, "changed_rows": 0, "noop_rows": 0,
        "material_ttm_change_rows": 0, "ttm_value_changed_rows": 0,
        "ttm_filled_rows": 0, "ttm_cleared_rows": 0, "per_only_changed_rows": 0,
        "basis_changed_rows": 0,
    }
    for row in valuation_rows:
        vid, code, year, quarter, market_cap = row[:5]
        old_ttm, old_per, old_basis, old_reason = _old_valuation_ttm_fields(row)
        key = int(year) * 4 + int(quarter)
        chosen = None
        conflict_window = False
        for basis in ("CFS", "OFS"):
            window = {key - i for i in range(4)}
            if window & conflicts[code][basis]:
                conflict_window = True
                continue
            quarters = values[code][basis]
            if all(q in quarters for q in window):
                chosen = (basis, sum(quarters[q] for q in window))
                break
        if chosen is None:
            new_ttm = new_per = new_basis = None
            new_reason = "no_single_basis_4q_window"
            stats["no_single_basis_4q_window"] += 1
            stats["conflicting_quarter_windows"] += int(conflict_window)
        else:
            new_basis, new_ttm = chosen
            new_per = float(market_cap) * 1e8 / new_ttm if new_ttm > 0 and market_cap else None
            stats["per_ttm_filled"] += int(new_per is not None)
            stats["ttm_ni_nonpositive"] += int(new_ttm <= 0)
            stats["ofs_basis_windows"] += int(new_basis == "OFS")
            new_reason = None

        changed = not (_same(old_ttm, new_ttm) and _same(old_per, new_per)
                       and old_basis == new_basis and old_reason == new_reason)
        if changed:
            stats["changed_rows"] += 1
            ttm_changed = not _same(old_ttm, new_ttm)
            per_changed = not _same(old_per, new_per)
            basis_changed = old_basis != new_basis
            stats["ttm_value_changed_rows"] += int(ttm_changed)
            stats["ttm_filled_rows"] += int(old_ttm is None and new_ttm is not None)
            stats["ttm_cleared_rows"] += int(old_ttm is not None and new_ttm is None)
            stats["per_only_changed_rows"] += int(not ttm_changed and per_changed and not basis_changed)
            stats["basis_changed_rows"] += int(basis_changed)
            if old_ttm not in (None, 0) and new_ttm is not None:
                stats["material_ttm_change_rows"] += int(abs(new_ttm - old_ttm) / abs(old_ttm) >= 0.02)
            plan.append({
                "id": int(vid), "stock_code": code, "year": int(year), "quarter": int(quarter),
                "old_ttm": old_ttm, "old_per": old_per, "old_basis": old_basis,
                "old_reason": old_reason, "new_ttm": new_ttm, "new_per": new_per,
                "new_basis": new_basis, "new_reason": new_reason,
            })
        else:
            stats["noop_rows"] += 1
    return plan, stats


def contract_failure_details(
    financial_rows: list[tuple], valuation_rows: list[tuple], min_year: int
) -> dict[int, dict]:
    """Reproduce the contract audit's current-basis TTM consistency check."""
    values = defaultdict(lambda: {"CFS": {}, "OFS": {}})
    conflicts = defaultdict(lambda: {"CFS": set(), "OFS": set()})
    for code, year, quarter, report_type, net_income in financial_rows:
        basis = "CFS" if report_type == "CFS" else "OFS"
        key = int(year) * 4 + int(quarter)
        value = float(net_income)
        existing = values[code][basis].get(key)
        if existing is not None and not _same(existing, value):
            conflicts[code][basis].add(key)
        values[code][basis][key] = value

    failed = {}
    for row in valuation_rows:
        vid, code, year, quarter = int(row[0]), row[1], int(row[2]), int(row[3])
        old_ttm, old_per, old_basis, _old_reason = _old_valuation_ttm_fields(row)
        if year < min_year or old_per is None:
            continue
        key = year * 4 + quarter
        window = {key - i for i in range(4)}
        quarters = values[code].get(old_basis or "", {})
        missing = (not old_basis or bool(window & conflicts[code].get(old_basis or "", set()))
                   or not all(q in quarters for q in window) or old_ttm is None)
        if missing:
            failed[vid] = {"contract_class": "missing_current_basis_window", "current_basis_sum": None,
                           "current_relative_diff": None}
            continue
        current_sum = sum(quarters[q] for q in window)
        absolute_diff = abs(current_sum - float(old_ttm))
        if absolute_diff > max(1.0, abs(float(old_ttm)) * 1e-9):
            relative_diff = absolute_diff / max(abs(float(old_ttm)), 1.0)
            failed[vid] = {
                "contract_class": "ttm_material_mismatch" if relative_diff >= 0.02 else "ttm_drift_lt_2pct",
                "current_basis_sum": current_sum, "current_relative_diff": relative_diff,
            }
    return failed


def contract_failure_ids(
    financial_rows: list[tuple], valuation_rows: list[tuple], min_year: int
) -> set[int]:
    return set(contract_failure_details(financial_rows, valuation_rows, min_year))


def latest_contract_failure_ids(
    valuation_rows: list[tuple], failure_ids: set[int], min_year: int
) -> set[int]:
    """Return the latest eligible valuation row per stock, limited to rows that fail."""
    latest = {}
    for row in valuation_rows:
        row_id, code, year, quarter = int(row[0]), str(row[1]), int(row[2]), int(row[3])
        if year < min_year or row[6] is None:
            continue
        key = (year, quarter, row_id)
        if code not in latest or key > latest[code][0]:
            latest[code] = (key, row_id)
    return {row_id for _key, row_id in latest.values() if row_id in failure_ids}


def read_ids_file(path: str) -> set[int]:
    """Read one valuation_history.id per line, ignoring blank/comment lines."""
    ids = set()
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        value = line.split("#", 1)[0].strip()
        if value:
            ids.add(int(value))
    return ids


def write_plan(path: Path, plan: list[dict], result: dict) -> tuple[Path, Path]:
    path.parent.mkdir(parents=True, exist_ok=True)
    # The safety/contract annotations are appended after the base plan is built.
    # Use the union of keys so a dry-run cannot fail merely because an annotated
    # row has extra diagnostic fields.
    fields = list(dict.fromkeys(key for item in plan for key in item)) if plan else ["id"]
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(plan)
    meta = path.with_suffix(".json")
    meta.write_text(json.dumps({**result, "plan_csv": str(path)}, ensure_ascii=False, indent=2, default=str),
                    encoding="utf-8")
    return path, meta


def _readback_matches(row: tuple, item: dict) -> bool:
    return (int(row[0]) == item["id"] and _same(row[1], item["new_ttm"])
            and _same(row[2], item["new_per"]) and row[3] == item["new_basis"]
            and row[4] == item["new_reason"])


def _quarter_keys(year: int, quarter: int) -> set[tuple[int, int]]:
    """Return the four fiscal quarters ending at ``year/quarter``."""
    end = int(year) * 4 + int(quarter)
    return {((key - 1) // 4, (key - 1) % 4 + 1) for key in range(end - 3, end + 1)}


FNGUIDE_ROUNDING_KRW = 5.0e7 + 1e5  # FnGuide 분기 순이익은 억 단위 반올림(±0.5억)


def fnguide_rounded_agreement_keys(financial_rows, snapshot_rows) -> set[tuple[str, int, int, str]]:
    """DB 분기 순이익이 FnGuide 스냅샷과 억 반올림 범위로 일치하는 칸(승인 2026-12-06, 2소스 확정과 별도 근거)."""
    latest = {}
    for code, year, quarter, report_type, value in snapshot_rows:
        latest[(str(code), int(year), int(quarter), "CFS" if report_type == "CFS" else "OFS")] = float(value)
    keys = set()
    for code, year, quarter, report_type, value in financial_rows:
        basis = "CFS" if report_type == "CFS" else "OFS"
        ref = latest.get((str(code), int(year), int(quarter), basis))
        if ref is not None and abs(float(value) - ref) <= FNGUIDE_ROUNDING_KRW:
            keys.add((str(code), int(year), int(quarter), basis))
    return keys


def filter_safe_ttm_plan(
    plan: list[dict],
    failure_ids: set[int],
    fx_codes: set[str],
    verified_keys: set[tuple[str, int, int, str]],
    annual_verified_values: dict[tuple[str, int, str], float] | None = None,
    include_high_risk: bool = False,
    return_excluded: bool = False,
) -> tuple[list[dict], dict] | tuple[list[dict], dict, list[dict]]:
    """Keep only evidence-backed, low-risk TTM repairs.

    TTM is derived from financial_data, but a derivation alone is not evidence
    that every input quarter is correct.  The default apply scope therefore
    excludes reporting-currency stocks, unverified four-quarter windows,
    deletions, sign flips, and changes of at least 50 percent.  The latter can
    be inspected separately with ``--include-high-risk`` and still requires the
    normal approval guard.
    """
    kept: list[dict] = []
    excluded: list[dict] = []
    stats = {
        "input_failure_rows": len(failure_ids),
        "excluded_fx_rows": 0,
        "excluded_unverified_window_rows": 0,
        "excluded_clear_rows": 0,
        "excluded_high_risk_rows": 0,
        "excluded_q4_annual_mismatch_rows": 0,
        "eligible_q4_by_annual_rows": 0,
        "eligible_rows": 0,
    }
    annual_verified_values = annual_verified_values or {}
    for item in plan:
        if item["id"] not in failure_ids:
            continue
        code = str(item["stock_code"])
        if code in fx_codes:
            stats["excluded_fx_rows"] += 1
            excluded.append({**item, "excluded_reason": "excluded_fx_rows"})
            continue
        if item["new_ttm"] is None:
            stats["excluded_clear_rows"] += 1
            excluded.append({**item, "excluded_reason": "excluded_clear_rows"})
            continue
        basis = str(item["new_basis"] or "")
        keys = {(code, y, q, basis) for y, q in _quarter_keys(item["year"], item["quarter"])}
        q4_annual_key = (code, int(item["year"]), basis)
        q4_annual_value = annual_verified_values.get(q4_annual_key)
        if int(item["quarter"]) == 4 and q4_annual_value is not None:
            if not _same(item["new_ttm"], q4_annual_value):
                stats["excluded_q4_annual_mismatch_rows"] += 1
                excluded.append({**item, "excluded_reason": "excluded_q4_annual_mismatch_rows"})
                continue
            stats["eligible_q4_by_annual_rows"] += 1
        elif not keys <= verified_keys:
            stats["excluded_unverified_window_rows"] += 1
            excluded.append({**item, "excluded_reason": "excluded_unverified_window_rows"})
            continue
        old = item["old_ttm"]
        sign_flip = old is not None and float(old) != 0 and float(item["new_ttm"]) * float(old) < 0
        material = old is not None and float(old) != 0 and abs(float(item["new_ttm"]) - float(old)) / abs(float(old)) >= 0.5
        if (sign_flip or material) and not include_high_risk:
            stats["excluded_high_risk_rows"] += 1
            excluded.append({**item, "excluded_reason": "excluded_high_risk_rows"})
            continue
        kept.append(item)
    stats["eligible_rows"] = len(kept)
    return (kept, stats, excluded) if return_excluded else (kept, stats)


def write_excluded_plan(path: Path, rows: list[dict]) -> Path:
    """Write every safety-filter exclusion with a machine-readable reason."""
    excluded_path = path.with_name(f"{path.stem}_excluded{path.suffix}")
    fields = list(dict.fromkeys(key for item in rows for key in item)) if rows else ["id", "excluded_reason"]
    with excluded_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    return excluded_path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--approval-ref", default="")
    parser.add_argument("--scope", choices=("contract-failures", "latest-contract-failures", "all"), default="contract-failures")
    parser.add_argument("--allow-full-rebuild", action="store_true",
                        help="second explicit guard required to apply --scope all")
    parser.add_argument("--include-high-risk", action="store_true",
                        help="include sign flips or >=50%% TTM changes; still requires --apply approval")
    parser.add_argument("--accept-fnguide-rounded", action="store_true",
                        help="also treat quarters whose DB net income matches the FnGuide snapshot within 억 rounding as verified")
    parser.add_argument("--changed-since", default="",
                        help="only scan stocks whose financial_data.updated_at is at/after this ISO timestamp")
    parser.add_argument("--plan-output", help="optional CSV path for the scoped dry-run/apply plan")
    parser.add_argument("--ids-file", help="optional file containing valuation_history.id values to scope")
    args = parser.parse_args()
    approval = args.approval_ref.strip()
    if args.apply and os.getenv("OWNER_APPLY_TOKEN") != "YES-" + datetime.today().strftime("%Y%m%d"):
        print("REFUSED: --apply reason=OWNER_APPLY_TOKEN must equal YES-$(date +%Y%m%d)")
        return 2
    if args.apply and not approval:
        print("REFUSED: --apply requires --approval-ref from explicit owner approval")
        return 2
    if args.apply and args.scope == "all" and not args.allow_full_rebuild:
        print("REFUSED: applying --scope all also requires --allow-full-rebuild")
        return 2

    conn = connect_primary_db(timeout=900, readonly=not args.apply)
    try:
        financial_rows = conn.execute(
            "SELECT stock_code,year,quarter,report_type,net_income FROM financial_data "
            "WHERE is_annual IS FALSE AND quarter BETWEEN 1 AND 4 AND net_income IS NOT NULL"
        ).fetchall()
        columns = {row[0] for row in conn.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema='public' AND table_name='valuation_history'"
        ).fetchall()}
        has_ttm = {"ttm_net_income", "per_ttm", "ttm_basis"} <= columns
        has_ttm_reason = "ttm_reason" in columns
        select_tail = (",ttm_net_income,per_ttm,ttm_basis"
                       + (",ttm_reason" if has_ttm_reason else "")) if has_ttm else ""
        changed_codes = None
        if args.changed_since.strip():
            changed_codes = [str(row[0]) for row in conn.execute(
                "SELECT DISTINCT stock_code FROM financial_data WHERE updated_at >= %s",
                (args.changed_since.strip(),),
            ).fetchall()]
        valuation_sql = "SELECT id,stock_code,year,quarter,market_cap_억" + select_tail + " FROM valuation_history"
        valuation_params = ()
        if changed_codes is not None:
            valuation_sql += " WHERE stock_code = ANY(%s)"
            valuation_params = (changed_codes or ["__no_changed_stock__"],)
        valuation_rows = conn.execute(valuation_sql, valuation_params).fetchall()
        full_plan, stats = build_plan(financial_rows, valuation_rows)
        last_year_row = conn.execute(
            "SELECT year FROM valuation_history WHERE per_ttm IS NOT NULL ORDER BY year DESC,quarter DESC LIMIT 1"
        ).fetchone()
        min_contract_year = int(last_year_row[0]) - 1 if last_year_row else 2025
        failure_detail = contract_failure_details(financial_rows, valuation_rows, min_contract_year)
        failure_ids = set(failure_detail)
        fx_codes = {str(row[0]) for row in conn.execute(
            "SELECT DISTINCT stock_code FROM stock_collection_config "
            "WHERE config_key='fs_quirk:reporting_currency'"
        ).fetchall()}
        verified_keys = {
            (str(row[0]), int(row[1]), int(row[2]), str(row[3]))
            for row in conn.execute(
                "SELECT stock_code, year, quarter, report_type "
                "FROM financial_field_verification "
                "WHERE field='net_income' AND status LIKE '확정%' "
                "AND db_value IS NOT NULL AND fnguide_value IS NOT NULL"
            ).fetchall()
        }
        if args.accept_fnguide_rounded:
            verified_keys |= fnguide_rounded_agreement_keys(financial_rows, conn.execute(
                "SELECT stock_code,year,quarter,report_type,net_income FROM financial_source_snapshot "
                "WHERE data_source='fnguide' AND is_annual IS NOT TRUE AND net_income IS NOT NULL ORDER BY fetched_at"
            ).fetchall())
        annual_verified_values = {
            (str(row[0]), int(row[1]), str(row[3])): float(row[4])
            for row in conn.execute(
                "SELECT stock_code, year, quarter, report_type, db_value "
                "FROM financial_field_verification "
                "WHERE field='net_income' AND quarter=0 AND status LIKE '확정%' "
                "AND db_value IS NOT NULL AND fnguide_value IS NOT NULL"
            ).fetchall()
        }
        scope_failure_ids = failure_ids if args.scope != "latest-contract-failures" else latest_contract_failure_ids(
            valuation_rows, failure_ids, min_contract_year
        )
        if args.ids_file:
            scope_failure_ids = read_ids_file(args.ids_file)
            known_ids = {int(row[0]) for row in valuation_rows}
            unknown_ids = scope_failure_ids - known_ids
            if unknown_ids:
                raise ValueError(f"ids-file contains unknown valuation_history ids: {sorted(unknown_ids)[:10]}")
        scoped_candidates = full_plan if args.scope == "all" else [item for item in full_plan if item["id"] in scope_failure_ids]
        plan, safety_stats, excluded_plan = filter_safe_ttm_plan(
            scoped_candidates, scope_failure_ids if args.scope != "all" else {item["id"] for item in scoped_candidates},
            fx_codes, verified_keys, annual_verified_values,
            include_high_risk=args.include_high_risk,
            return_excluded=True,
        )
        for item in plan:
            item.update(failure_detail.get(item["id"], {}))
        scoped_material = sum(
            item["old_ttm"] not in (None, 0) and item["new_ttm"] is not None
            and abs(item["new_ttm"] - item["old_ttm"]) / abs(item["old_ttm"]) >= 0.02
            for item in plan
        )
        result = {
            "mode": "apply" if args.apply else "dry_run", "scope": args.scope,
            **stats, "contract_min_year": min_contract_year,
            "contract_failure_rows": len(failure_ids),
            "latest_contract_failure_rows": len(scope_failure_ids) if args.scope == "latest-contract-failures" else None,
            "scoped_plan_rows": len(plan),
            "scoped_material_ttm_change_rows": scoped_material,
            "scoped_ttm_cleared_rows": sum(item["old_ttm"] is not None and item["new_ttm"] is None
                                            for item in plan),
            "scoped_basis_changed_rows": sum(item["old_basis"] != item["new_basis"] for item in plan),
            "contract_failure_classes": {
                name: sum(detail["contract_class"] == name for detail in failure_detail.values())
                for name in ("missing_current_basis_window", "ttm_drift_lt_2pct", "ttm_material_mismatch")
            },
            "contract_failures_without_plan": len(failure_ids - {item["id"] for item in full_plan}),
            "ttm_safety_filter": safety_stats,
            "fx_code_count": len(fx_codes),
            "verified_net_income_quarter_keys": len(verified_keys),
            "verified_net_income_annual_keys": len(annual_verified_values),
            "include_high_risk": args.include_high_risk,
            "changed_since": args.changed_since.strip() or None,
            "changed_stock_codes": len(changed_codes) if changed_codes is not None else None,
            "db_writes": 0,
        }
        if args.plan_output:
            output = Path(args.plan_output)
            if not output.is_absolute():
                output = ROOT / output
            csv_path, json_path = write_plan(output, plan, result)
            excluded_csv = write_excluded_plan(output, excluded_plan)
            result.update({"plan_csv": str(csv_path), "plan_json": str(json_path),
                           "excluded_csv": str(excluded_csv), "excluded_rows": len(excluded_plan)})
        if not args.apply:
            print(json.dumps(result, ensure_ascii=False, default=str))
            return 0
        if not plan:
            result.update({"pass": True, "note": "already current"})
            print(json.dumps(result, ensure_ascii=False, default=str))
            return 0

        run_id = f"valuation_ttm_rebuild_{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:8]}"
        now = datetime.now(timezone.utc)
        conn.execute(
            "ALTER TABLE valuation_history ADD COLUMN IF NOT EXISTS ttm_net_income DOUBLE PRECISION, "
            "ADD COLUMN IF NOT EXISTS per_ttm DOUBLE PRECISION, ADD COLUMN IF NOT EXISTS ttm_basis TEXT DEFAULT NULL, "
            "ADD COLUMN IF NOT EXISTS ttm_reason TEXT DEFAULT NULL"
        )
        conn.execute(
            f"CREATE TABLE IF NOT EXISTS {BACKUP_TABLE} ("
            "run_id text NOT NULL, row_id bigint NOT NULL, row_snapshot jsonb NOT NULL, "
                "new_ttm_net_income double precision, new_per_ttm double precision, new_ttm_basis text, ttm_reason text, "
            "backed_up_at timestamptz NOT NULL, approval_ref text NOT NULL, "
            "PRIMARY KEY(run_id,row_id))"
        )
        conn.execute(f"ALTER TABLE {BACKUP_TABLE} ADD COLUMN IF NOT EXISTS ttm_reason TEXT DEFAULT NULL")
        updated = 0
        for item in plan:
            conn.execute(
                f"INSERT INTO {BACKUP_TABLE}(run_id,row_id,row_snapshot,new_ttm_net_income,new_per_ttm,"
                "new_ttm_basis,ttm_reason,backed_up_at,approval_ref) "
                "SELECT ?,id,to_jsonb(valuation_history),?,?,?,?,?,? FROM valuation_history WHERE id=?",
                (run_id, item["new_ttm"], item["new_per"], item["new_basis"], item["new_reason"], now, approval, item["id"]),
            )
            if has_ttm_reason:
                cursor = conn.execute(
                    "UPDATE valuation_history SET ttm_net_income=?,per_ttm=?,ttm_basis=?,ttm_reason=? "
                    "WHERE id=? AND ttm_net_income IS NOT DISTINCT FROM ? "
                    "AND per_ttm IS NOT DISTINCT FROM ? AND ttm_basis IS NOT DISTINCT FROM ? "
                    "AND ttm_reason IS NOT DISTINCT FROM ?",
                    (item["new_ttm"], item["new_per"], item["new_basis"], item["new_reason"], item["id"],
                     item["old_ttm"], item["old_per"], item["old_basis"], item["old_reason"]),
                )
            else:
                cursor = conn.execute(
                    "UPDATE valuation_history SET ttm_net_income=?,per_ttm=?,ttm_basis=? "
                    "WHERE id=? AND ttm_net_income IS NOT DISTINCT FROM ? "
                    "AND per_ttm IS NOT DISTINCT FROM ? AND ttm_basis IS NOT DISTINCT FROM ?",
                    (item["new_ttm"], item["new_per"], item["new_basis"], item["id"],
                     item["old_ttm"], item["old_per"], item["old_basis"]),
                )
            if int(cursor.rowcount or 0) != 1:
                raise RuntimeError(f"guarded update drift at valuation_history.id={item['id']}")
            updated += 1
        conn.execute(
            "INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,"
            "new_value_summary,source,run_id) VALUES (?,?,?,?,?,?,?,?,?)",
            (now, "valuation_history", "rebuild TTM net income and PER on a single statement basis", updated,
             "four consecutive fiscal quarters; CFS preferred; OFS fallback; conflicting duplicates refused",
             json.dumps({"scope": args.scope, "changed_rows": updated,
                         "material_ttm_change_rows": scoped_material}),
             json.dumps({"per_ttm_filled": stats["per_ttm_filled"], "no_window": stats["no_single_basis_4q_window"]}),
             f"scripts/add_valuation_history_per_ttm_20260925.py; scope={args.scope}; approval={approval}", run_id),
        )
        conn.commit()

        ids = [item["id"] for item in plan]
        readback_columns = "id,ttm_net_income,per_ttm,ttm_basis" + (",ttm_reason" if has_ttm_reason else "")
        readback = conn.execute(
            f"SELECT {readback_columns} FROM valuation_history WHERE id=ANY(%s)", (ids,)
        ).fetchall()
        by_id = {int(row[0]): row for row in readback}
        mismatches = [item["id"] for item in plan
                      if item["id"] not in by_id or not _readback_matches(by_id[item["id"]], item)]
        result.update({"db_writes": updated, "run_id": run_id, "backup_table": BACKUP_TABLE,
                       "readback_rows": len(readback), "readback_mismatch_ids": mismatches[:50],
                       "pass": len(readback) == len(plan) and not mismatches})
        print(json.dumps(result, ensure_ascii=False, default=str))
        return 0 if result["pass"] else 1
    except Exception:
        if args.apply:
            conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())

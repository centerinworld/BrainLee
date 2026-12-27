#!/usr/bin/env python3
"""Read-only reconciliation of EPS/BPS/ROE candidates.

This report deliberately does not update financial_data.  It separates
calculation mismatches from missing external evidence before any repair.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from db_compat import connect_primary_db  # noqa: E402


def _columns(conn, table: str) -> set[str]:
    rows = conn.execute(
        """SELECT column_name FROM information_schema.columns
           WHERE table_schema='public' AND table_name=%s""",
        (table,),
    ).fetchall()
    return {str(r[0]) for r in rows}


def _num(value):
    return float(value) if value is not None else None


def _close(a, b, abs_tol: float, rel_tol: float = 0.0) -> bool | None:
    if a is None or b is None:
        return None
    scale = max(abs(a), abs(b), 1.0)
    return abs(a - b) <= max(abs_tol, scale * rel_tol)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--fnguide-limit", type=int, default=0, help="read-only FnGuide Snapshot sample size")
    parser.add_argument("--output-dir", default="research_outputs/valuation_reconciliation_20261018")
    args = parser.parse_args()

    out_dir = ROOT / args.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    conn = connect_primary_db(readonly=True, timeout=120)
    try:
        fd_cols = _columns(conn, "financial_data")
        required = {"stock_code", "year", "quarter", "is_annual", "eps", "bps", "roe", "net_income", "total_equity"}
        missing = sorted(required - fd_cols)
        if missing:
            raise RuntimeError(f"financial_data required columns missing: {missing}")

        has_parent_ni = "ni_parent" in fd_cols
        has_parent_eq = "equity_parent" in fd_cols or "total_equity_parent" in fd_cols
        parent_eq = "equity_parent" if "equity_parent" in fd_cols else "total_equity_parent"
        share_cols = _columns(conn, "stock_universe")
        has_shares = "shares_issued" in share_cols

        if not has_shares:
            raise RuntimeError("stock_universe.shares_issued is required for the read-only audit")

        limit_sql = f"LIMIT {int(args.limit)}" if args.limit > 0 else ""
        parent_ni_expr = "fd.ni_parent" if has_parent_ni else "NULL::numeric"
        parent_eq_expr = f"fd.{parent_eq}" if has_parent_eq else "NULL::numeric"
        sql = f"""
            WITH annual AS (
                SELECT fd.*,
                       ROW_NUMBER() OVER (
                         PARTITION BY fd.stock_code, fd.year, fd.report_type
                         ORDER BY fd.id DESC NULLS LAST
                       ) AS rn,
                       LAG({parent_eq_expr}) OVER (
                         PARTITION BY fd.stock_code, fd.report_type
                         ORDER BY fd.year
                       ) AS prev_parent_eq,
                       LAG(fd.total_equity) OVER (
                         PARTITION BY fd.stock_code, fd.report_type
                         ORDER BY fd.year
                       ) AS prev_total_eq
                FROM financial_data fd
                WHERE fd.is_annual = TRUE
                  AND fd.year IS NOT NULL
                  AND fd.stock_code ~ '^[0-9]{{6}}$'
            )
            SELECT a.stock_code, a.year, a.report_type, a.id,
                   a.eps, a.bps, a.roe, a.net_income, a.total_equity,
                   {parent_ni_expr.replace('fd.', 'a.')} AS ni_parent,
                   {parent_eq_expr.replace('fd.', 'a.')} AS parent_equity,
                   a.prev_parent_eq,
                   a.prev_total_eq,
                   sh_hist.shares_issued AS historical_shares,
                   su.shares_issued AS current_shares
            FROM annual a
            LEFT JOIN LATERAL (
                SELECT shares_issued
                FROM security_share_history ssh
                WHERE ssh.stock_code = a.stock_code
                  AND ssh.shares_issued > 0
                  AND ssh.effective_from <= (a.year::text || '-12-31')
                  AND (ssh.effective_to IS NULL OR ssh.effective_to >= (a.year::text || '-12-31'))
                ORDER BY ssh.effective_from DESC NULLS LAST
                LIMIT 1
            ) sh_hist ON TRUE
            LEFT JOIN LATERAL (
                SELECT shares_issued
                FROM stock_universe su0
                WHERE su0.stock_code = a.stock_code
                  AND su0.shares_issued > 0
                ORDER BY su0.base_date DESC NULLS LAST
                LIMIT 1
            ) su ON TRUE
            WHERE a.rn = 1
            ORDER BY a.stock_code, a.year, a.report_type
            {limit_sql}
        """
        rows = conn.execute(sql).fetchall()

        fnguide = {}
        if args.fnguide_limit > 0:
            from collectors.fnguide_financial_collector import fetch_fnguide_eps_bps
            codes = []
            for r in rows:
                if r[0] not in codes:
                    codes.append(r[0])
                if len(codes) >= args.fnguide_limit:
                    break
            for code in codes:
                fnguide[code] = fetch_fnguide_eps_bps(code)

        report_rows = []
        counts = {
            "rows": len(rows),
            "stored_eps_present": 0,
            "stored_bps_present": 0,
            "stored_roe_present": 0,
            "current_shares_available": 0,
            "eps_computable": 0,
            "bps_computable": 0,
            "roe_computable": 0,
            "roe_total_equity_proxy_computable": 0,
            "stored_vs_candidate_mismatch": 0,
            "stored_vs_roe_proxy_mismatch": 0,
            "external_metric_source_available": 0,
            "fnguide_sample_stocks": len(fnguide),
            "fnguide_sample_years": 0,
            "stored_vs_fnguide_mismatch": 0,
            "calc_vs_fnguide_mismatch": 0,
            "classification": {},
        }

        for row in rows:
            stock_code, year, report_type, fd_id, stored_eps, stored_bps, stored_roe, net_income, total_equity, ni_parent, parent_equity, prev_parent_eq, prev_total_eq, historical_shares, current_shares = row
            ni = _num(ni_parent if ni_parent is not None else net_income)
            eq = _num(parent_equity if parent_equity is not None else total_equity)
            sh = _num(historical_shares if historical_shares is not None else current_shares)
            calc_eps = ni / sh if ni is not None and sh and sh > 0 else None
            calc_bps = eq / sh if eq is not None and sh and sh > 0 else None
            avg_eq = None
            if parent_equity is not None and prev_parent_eq is not None:
                avg_eq = (_num(parent_equity) + _num(prev_parent_eq)) / 2
            calc_roe = ni * 100 / avg_eq if ni is not None and avg_eq else None
            total_avg_eq = None
            if total_equity is not None and prev_total_eq is not None:
                total_avg_eq = (_num(total_equity) + _num(prev_total_eq)) / 2
            calc_roe_total_proxy = _num(net_income) * 100 / total_avg_eq if net_income is not None and total_avg_eq else None

            for key, value in (("stored_eps_present", stored_eps), ("stored_bps_present", stored_bps), ("stored_roe_present", stored_roe)):
                counts[key] += int(value is not None)
            counts["current_shares_available"] += int(current_shares is not None)
            counts["eps_computable"] += int(calc_eps is not None)
            counts["bps_computable"] += int(calc_bps is not None)
            counts["roe_computable"] += int(calc_roe is not None)
            counts["roe_total_equity_proxy_computable"] += int(calc_roe_total_proxy is not None)

            mismatch = []
            if stored_eps is not None and calc_eps is not None and not _close(float(stored_eps), calc_eps, 1.0, 0.005):
                mismatch.append("eps")
            if stored_bps is not None and calc_bps is not None and not _close(float(stored_bps), calc_bps, 1.0, 0.005):
                mismatch.append("bps")
            if stored_roe is not None and calc_roe is not None and not _close(float(stored_roe), calc_roe, 0.05, 0.005):
                mismatch.append("roe")
            counts["stored_vs_candidate_mismatch"] += int(bool(mismatch))
            roe_proxy_mismatch = (
                stored_roe is not None and calc_roe_total_proxy is not None
                and not _close(float(stored_roe), calc_roe_total_proxy, 0.05, 0.005)
            )
            counts["stored_vs_roe_proxy_mismatch"] += int(roe_proxy_mismatch)
            fg = fnguide.get(stock_code, {}).get(int(year), {})
            # FnGuide Snapshot is consolidated (CFS). Never compare it to an
            # OFS row; that creates a false mismatch by construction.
            external_eligible = report_type == "CFS"
            if fg and external_eligible:
                counts["external_metric_source_available"] += len(fg)
                counts["fnguide_sample_years"] += 1
            stored_fg_mismatch = []
            calc_fg_mismatch = []
            if external_eligible and "eps" in fg:
                if stored_eps is not None and not _close(float(stored_eps), fg["eps"], 0.05, 0.005):
                    stored_fg_mismatch.append("eps")
                if calc_eps is not None and not _close(calc_eps, fg["eps"], 0.05, 0.005):
                    calc_fg_mismatch.append("eps")
            if external_eligible and "bps" in fg:
                if stored_bps is not None and not _close(float(stored_bps), fg["bps"], 0.05, 0.005):
                    stored_fg_mismatch.append("bps")
                if calc_bps is not None and not _close(calc_bps, fg["bps"], 0.05, 0.005):
                    calc_fg_mismatch.append("bps")
            if external_eligible and "roe" in fg and stored_roe is not None:
                if not _close(float(stored_roe), fg["roe"], 0.05, 0.005):
                    stored_fg_mismatch.append("roe")
            counts["stored_vs_fnguide_mismatch"] += int(bool(stored_fg_mismatch))
            counts["calc_vs_fnguide_mismatch"] += int(bool(calc_fg_mismatch))
            if mismatch:
                cls = "candidate_mismatch_needs_source_review"
            elif sh is None:
                cls = "missing_historical_shares"
            elif calc_roe is None:
                cls = "missing_prior_parent_equity_for_roe"
            else:
                cls = "candidate_reconciles_or_tolerance"
            counts["classification"][cls] = counts["classification"].get(cls, 0) + 1
            report_rows.append({
                "stock_code": stock_code,
                "year": year,
                "report_type": report_type,
                "financial_data_id": fd_id,
                "stored_eps": stored_eps,
                "stored_bps": stored_bps,
                "stored_roe": stored_roe,
                "net_income_used": ni,
                "equity_used": eq,
                "parent_ni_available": ni_parent is not None,
                "parent_equity_available": parent_equity is not None,
                "previous_parent_equity": prev_parent_eq,
                "previous_total_equity": prev_total_eq,
                "historical_shares_used": historical_shares,
                "current_shares_fallback": current_shares if historical_shares is None else None,
                "shares_basis": "historical_share_history" if historical_shares is not None else ("current_share_fallback" if current_shares is not None else "missing"),
                "calc_eps": calc_eps,
                "calc_bps": calc_bps,
                "calc_roe_avg_parent_equity": calc_roe,
                "calc_roe_avg_total_equity_proxy": calc_roe_total_proxy,
                "stored_vs_roe_proxy_mismatch": roe_proxy_mismatch,
                "fnguide_eps": fg.get("eps"),
                "fnguide_bps": fg.get("bps"),
                "fnguide_roe": fg.get("roe"),
                "stored_vs_fnguide_mismatch_fields": ",".join(stored_fg_mismatch),
                "calc_vs_fnguide_mismatch_fields": ",".join(calc_fg_mismatch),
                "mismatch_fields": ",".join(mismatch),
                "classification": cls,
            })

        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        csv_path = out_dir / f"valuation_reconciliation_{ts}.csv"
        json_path = out_dir / f"valuation_reconciliation_{ts}.json"
        if report_rows:
            with csv_path.open("w", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=list(report_rows[0]))
                writer.writeheader()
                writer.writerows(report_rows)
        else:
            csv_path.write_text("", encoding="utf-8")
        payload = {
            "read_only": True,
            "formula_contract": {
                "eps": "parent_net_income / historical_adjusted_shares (current shares are proxy only)",
                "bps": "parent_equity / historical_adjusted_shares (exact external definition still to be captured)",
                "roe": "parent_net_income / average(previous_parent_equity, parent_equity) * 100",
            },
            "external_source_status": "fnguide_snapshot_sample_only" if args.fnguide_limit > 0 else "not_available_in_local_metric_tables",
            "counts": counts,
            "output_csv": str(csv_path),
        }
        json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())

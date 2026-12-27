#!/usr/bin/env python3
"""Read-only duplicate-grain audit for the 2026-11-15 data-quality finding.

This script deliberately contains SELECT statements only.  It is intended to
be run by an operator with access to the live PostgreSQL primary; this agent
does not execute it.
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from db_compat import connect_primary_db


ROOT = Path("/Volumes/Realtek_NVME/stock_dashboard/runtime")
OUT = ROOT / "research_outputs/dup_grain_analysis_20261115.md"

# These are the columns used by audit_all_page_data_quality.py's
# `key_expr` for the financial tables (`stock_code || '|' || year || '|'
# || quarter || '|' || is_annual || '|' || report_type).  The non-key
# comparison uses the whole row after removing id and grain columns.
SPECS = {
    "financial_data": {
        "keys": ("stock_code", "year", "quarter", "is_annual", "report_type"),
        "sample": ("id", "stock_code", "year", "quarter", "is_annual", "report_type",
                   "data_source", "revenue", "operating_profit", "net_income", "total_assets",
                   "total_liabilities", "total_equity", "eps", "bps", "roe"),
        "policy": "ledger_reader.py and full_accuracy_audit.py group/report by stock, period and report_type; ledger selection gives CFS priority, while CFS/OFS are separate bases.",
        "refs": "scripts/ops/full_accuracy_audit.py:178-213; legacy_dart_recollect.py:450-531; tests/test_ledger_reader.py:16-31",
    },
    "cash_flow_data": {
        "keys": ("stock_code", "year", "quarter", "is_annual", "report_type"),
        "sample": ("id", "stock_code", "year", "quarter", "is_annual", "report_type",
                   "data_source", "operating_cf", "operating_cf_q", "investing_cf", "investing_cf_q",
                   "financing_cf", "financing_cf_q", "capex", "capex_q", "depreciation", "cash_end"),
        "policy": "cash-flow collection and ledger reads preserve CFS/OFS and annual/quarter distinctions; duplicate annual rows can arise from legacy quarter conventions and need row-value review.",
        "refs": "scripts/ops/full_accuracy_audit.py:211-230; legacy_dart_recollect.py:494-531",
    },
    "dart_employee_count": {
        "keys": ("stock_code", "year", "reprt_code"),
        "sample": ("stock_code", "year", "reprt_code", "acmtn_dscd", "total_emp", "male_emp", "female_emp",
                   "regular_emp", "contract_emp", "avg_tenure_years", "annual_salary_m"),
        "policy": "the collector's declared primary key includes acmtn_dscd; therefore multiple acmtn_dscd values for the audit grain are potentially valid connected/separate variants, but repeated rows within the same variant are suspicious.",
        "refs": "scripts/collect_dart_ch_extra.py:25-38, 107-151; routes/dart_excel.py:1143-1154",
    },
    "tenbagger_results": {
        "keys": ("run_time", "stock_code"),
        "sample": ("id", "run_time", "run_type", "stock_code", "stock_name", "total_score", "score_detail",
                   "current_price", "market_cap", "per", "pbr", "roe", "telegram_sent", "created_at"),
        "policy": "the table is a per-run, per-stock result store; repeated run_time+stock_code rows are not explained by CFS/OFS coexistence and should be checked for duplicate execution or versioned result semantics.",
        "refs": "tenbagger_engine.py:129-153; routes/tenbagger.py:1860-1909",
    },
}


def _jsonable(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value) if value.is_finite() else str(value)
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return str(value)
    return value


def _rows(conn, sql, params=()):
    cur = conn.execute(sql, params)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, (_jsonable(v) for v in row))) for row in cur.fetchall()]


def _query(table: str, spec: dict) -> str:
    keys = spec["keys"]
    sample_cols = spec["sample"]
    key_group = ", ".join(f'"{x}"' for x in keys)
    key_group_t = ", ".join(f't."{x}"' for x in keys)
    key_group_d = ", ".join(f'd."{x}"' for x in keys)
    key_match = " AND ".join(
        f't."{x}" IS NOT DISTINCT FROM dg."{x}"' for x in keys
    )
    detail_match = " AND ".join(
        f'd."{x}" IS NOT DISTINCT FROM gd."{x}"' for x in keys
    )
    remove = list(keys) + (["id"] if "id" not in keys else [])
    # JSONB's text[] subtraction operator needs SQL string literals here.
    # json.dumps() would emit double quotes, which PostgreSQL parses as
    # identifiers and therefore attempts to build an incompatible array.
    remove_sql = ", ".join("'" + x.replace("'", "''") + "'" for x in remove)
    sample_sql = ", ".join(f'd."{x}"' for x in sample_cols)
    dist = []
    if "report_type" in keys:
        dist.append("report_type")
    if "year" in keys:
        dist.append("year")
    if "quarter" in keys:
        dist.append("quarter")
    if "reprt_code" in keys:
        dist.append("reprt_code")
    if "quarter" in keys:
        dist.insert(0, "quarter_bucket")
    dist_cols = ", ".join(
        "CASE WHEN gd.\"quarter\" IS NULL THEN 'quarter IS NULL (annual)' "
        "ELSE 'quarter present' END AS quarter_bucket"
        if x == "quarter_bucket" else f'gd."{x}"'
        for x in dist
    ) or "NULL::text AS bucket"
    dist_select = ", ".join(f'"{x}"' for x in dist) or "bucket"
    dist_group = ", ".join(
        "CASE WHEN gd.\"quarter\" IS NULL THEN 'quarter IS NULL (annual)' "
        "ELSE 'quarter present' END"
        if x == "quarter_bucket" else f'gd."{x}"'
        for x in dist
    ) or "bucket"
    order_id = ", d.id NULLS LAST" if "id" in sample_cols else ""
    representative_order = "d.id NULLS LAST" if "id" in sample_cols else ", ".join(f'd."{x}"' for x in keys)
    return f"""
WITH duplicate_groups AS MATERIALIZED (
    SELECT {key_group_t}, COUNT(*) AS row_count
    FROM {table} t
    GROUP BY {key_group_t}
    HAVING COUNT(*) > 1
), duplicate_rows AS MATERIALIZED (
    SELECT t.*
    FROM {table} t
    WHERE EXISTS (
        SELECT 1
        FROM duplicate_groups dg
        WHERE {key_match}
    )
), group_detail AS MATERIALIZED (
    SELECT {key_group_t}, COUNT(*) AS row_count,
           COUNT(DISTINCT (to_jsonb(t) - ARRAY[{remove_sql}])) AS distinct_value_versions
    FROM duplicate_rows t
    GROUP BY {key_group_t}
), distribution AS (
    SELECT {dist_cols}, COUNT(*) AS duplicate_groups,
           SUM(gd.row_count) AS duplicate_rows,
           SUM(gd.row_count - 1) AS excess_duplicate_rows
    FROM group_detail gd
    GROUP BY {dist_group}
), representative_rows AS (
    SELECT d.*, gd.row_count AS duplicate_row_count,
           gd.distinct_value_versions AS duplicate_distinct_value_versions,
           ROW_NUMBER() OVER (
               PARTITION BY {key_group_d}
               ORDER BY {representative_order}
           ) AS group_row_number
    FROM duplicate_rows d
    JOIN group_detail gd ON {detail_match}
), samples AS (
    SELECT {sample_sql}, d.duplicate_row_count AS row_count,
           d.duplicate_distinct_value_versions AS distinct_value_versions,
           CASE WHEN d.duplicate_distinct_value_versions = 1 THEN 'fully_identical' ELSE 'values_differ' END AS value_class
    FROM representative_rows d
    WHERE d.group_row_number = 1
    ORDER BY d.duplicate_row_count DESC, {', '.join(f'd."{x}"' for x in keys)}{order_id}
    LIMIT 20
)
SELECT
    (SELECT COUNT(*) FROM group_detail) AS duplicate_groups,
    (SELECT COALESCE(SUM(row_count - 1), 0) FROM group_detail) AS excess_duplicate_rows,
    (SELECT COALESCE(SUM(row_count), 0) FROM group_detail) AS rows_in_duplicate_groups,
    (SELECT COUNT(*) FROM group_detail WHERE distinct_value_versions = 1) AS fully_identical_groups,
    (SELECT COUNT(*) FROM group_detail WHERE distinct_value_versions > 1) AS values_differ_groups,
    COALESCE((SELECT jsonb_agg(distribution ORDER BY {dist_select}) FROM distribution), '[]'::jsonb) AS distribution,
    COALESCE((SELECT jsonb_agg(samples) FROM samples), '[]'::jsonb) AS samples
"""


def _md_table(rows, columns):
    if not rows:
        return "(none)"
    out = ["| " + " | ".join(columns) + " |", "|" + "|".join("---" for _ in columns) + "|"]
    for row in rows:
        vals = [str(row.get(c, "")).replace("|", "\\|").replace("\n", " ") for c in columns]
        out.append("| " + " | ".join(vals) + " |")
    return "\n".join(out)


def main() -> None:
    conn = connect_primary_db(readonly=True, timeout=300)
    try:
        results = {}
        for table, spec in SPECS.items():
            row = _rows(conn, _query(table, spec))[0]
            for field in ("distribution", "samples"):
                value = row[field]
                if isinstance(value, str):
                    value = json.loads(value)
                row[field] = value or []
            results[table] = row
    finally:
        conn.close()

    lines = [
        "# Duplicate grain analysis (2026-11-15)",
        "",
        "Read-only PostgreSQL SELECT audit. The four target counts originate from `research_outputs/all_page_data_quality_20261115.md`; this report classifies the duplicate groups and does not mutate data.",
        "",
    ]
    for table, spec in SPECS.items():
        r = results[table]
        total = r["fully_identical_groups"] + r["values_differ_groups"]
        identical_pct = (r["fully_identical_groups"] / total * 100) if total else 0
        differing_pct = (r["values_differ_groups"] / total * 100) if total else 0
        lines += [
            f"## `{table}`",
            f"- Audit grain: `{', '.join(spec['keys'])}`",
            f"- Duplicate groups: **{r['duplicate_groups']}**; excess duplicate rows: **{r['excess_duplicate_rows']}**; rows in groups: **{r['rows_in_duplicate_groups']}**.",
            f"- Groups fully identical: **{r['fully_identical_groups']} ({identical_pct:.2f}%)**; groups with differing values: **{r['values_differ_groups']} ({differing_pct:.2f}%)**.",
            f"- Policy assessment: {spec['policy']}",
            f"- Code evidence: `{spec['refs']}`",
            "",
            "### Year / quarter / report-type distribution",
        ]
        distribution_columns = [
            *(["report_type"] if "report_type" in spec["keys"] else []),
            *(["reprt_code"] if "reprt_code" in spec["keys"] else []),
            *(["year"] if "year" in spec["keys"] else []),
            *(["quarter_bucket", "quarter"] if "quarter" in spec["keys"] else []),
            "duplicate_groups", "duplicate_rows", "excess_duplicate_rows",
        ]
        lines.append(_md_table(r["distribution"], distribution_columns))
        lines += ["", "### Top 20 duplicate-group samples", "", "```json", json.dumps(r["samples"], ensure_ascii=False, indent=2), "```", ""]
    lines += ["## Interpretation", "", "A fully identical group is usually an idempotency/replay duplicate; a values-differ group requires source/version and canonical-selection review. CFS/OFS coexistence is only a valid explanation when report_type is part of the grain and the rows are in separate groups. The query intentionally leaves all rows untouched.", ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()

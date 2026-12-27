#!/usr/bin/env python3
"""Audit the operational PostgreSQL cutover against the legacy SQLite source."""
from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config import IS_POSTGRES  # noqa: E402
from db_compat import _ORIGINAL_SQLITE_CONNECT  # noqa: E402
from scripts.migrate_operational_postgres import (  # noqa: E402
    POSTGRES_URL,
    SQLITE_DB,
    table_names,
)
from macro_data_quality import PLAUSIBLE_CLOSE_RANGES, RETIRED_MACRO_SYMBOLS  # noqa: E402

REPORT_PATH = ROOT / "research_outputs" / "postgres_cutover" / "verification_latest.json"
# Keep all recovery evidence anchored to the runtime root, not the process CWD.
# The scheduler invokes this script by absolute path from varying working dirs.
RECOVERY_MANIFEST_PATH = ROOT / "research_outputs" / "postgres_cutover" / "disaster_recovery_latest.json"
RESTORE_TEST_PATH = ROOT / "research_outputs" / "postgres_cutover" / "restore_test_latest.json"
BACKUP_PATH = Path(
    "/Volumes/Realtek_NVME/stock_dashboard/postgres_public_pre_cutover_20260810.dump"
)
CORE_TABLES = (
    "price_history",
    "financial_data",
    "cash_flow_data",
    "dart_disclosures",
    "dilution_events",
    "backtest_runs",
    "backtest_run_specs",
    "tenbagger_results",
    "quant_major_indicator_series",
)

# These tables are rebuilt from PostgreSQL source data and replace their entire
# contents. The legacy SQLite copy is only a pre-cutover snapshot, so a lower
# PostgreSQL row count can be the expected result of removing stale findings.
# Each value is the freshness timestamp; PostgreSQL must be at least as new as the
# frozen SQLite copy, so row-count parity is replaced by a freshness comparison.
POSTGRES_AUTHORITATIVE_SNAPSHOTS = {
    "price_jump_audit": "audited_at",
    # scripts/ops/sync_cafe_stock_indicator_mappings.py performs DELETE + INSERT from
    # the Naver Cafe pipeline on a scheduler, so PostgreSQL holds the only authoritative
    # copy (observed 2026-09-24: PG updated_at 2026-09-24 07:40 vs the frozen SQLite
    # snapshot 2026-08-10). Copying the legacy rows back would reintroduce 45-day-stale
    # mappings, so parity is asserted by freshness instead of row count.
    "cafe_stock_indicator_mappings": "updated_at",
}

# User-managed tables: PostgreSQL is the only source of truth and fewer rows than the
# frozen SQLite copy means the user deleted them on purpose. 2026-10-02: the drift heal
# re-inserted 49 portfolio rows the user had removed on 09-29 (sqlite=50 → postgres 10→59),
# doubling holdings such as 172670 (47,591 → 95,182 shares). Never heal these from SQLite.
POSTGRES_USER_MANAGED_TABLES = {"portfolio", "portfolio_tx", "watchlist", "buy_candidates"}

# These are SQLite-side recovery/audit artifacts, not operational datasets.
# They must not be promoted to PostgreSQL parity requirements. In particular,
# the 009440 rollback audit table is intentionally local to the recovery copy.
SQLITE_ONLY_AUDIT_PREFIXES = ("audit_",)


def is_cutover_source_table(table: str) -> bool:
    return not any(str(table).startswith(prefix) for prefix in SQLITE_ONLY_AUDIT_PREFIXES)


def sqlite_count(conn: sqlite3.Connection, table: str) -> int:
    quoted = '"' + table.replace('"', '""') + '"'
    return int(conn.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0])


def connect_frozen_sqlite() -> sqlite3.Connection:
    """Open the legacy snapshot without creating locks or journal files."""
    return _ORIGINAL_SQLITE_CONNECT(
        f"file:{SQLITE_DB}?immutable=1",
        uri=True,
        timeout=30,
    )


def main() -> None:
    failures: list[str] = []
    # 2026-08-25: 기본 timeout(5s)로 연결해 06:10 아침 배치 혼잡 시간대에 다른 잡의
    # writer lock과 부딪히면 "database is locked"로 스크립트 전체가 크래시(stdout이
    # 비어 scheduler.py 쪽엔 "report parse failed"로만 보임 — 실제 원인이 가려져
    # 있었음). 다른 잡들이 쓰는 표준 timeout=30으로 맞춤.
    # 2026-08-29: venv 전역 sitecustomize .pth가 설치된 이후 sqlite3.connect(stock.db)가
    # 프로세스 전역에서 PostgresCompatConnection으로 라우팅됨 — 이 스크립트는 "진짜
    # 냉동 SQLite 스냅샷" vs "Postgres"를 비교하는 게 목적이라 라우팅되면 자기자신과
    # 비교하는 꼴이 되어 델타가 전부 0으로 나오고 pg_stat_statements 확장 뷰가
    # sqlite_master 번역 경로에 섞여 "누락 테이블"로 오탐됨. 원본(패치 전) 함수로 명시 접속.
    sqlite_conn = connect_frozen_sqlite()
    pg_conn = psycopg.connect(POSTGRES_URL)
    try:
        active_tables = [table for table in table_names(sqlite_conn) if is_cutover_source_table(table)]
        pg_tables = {
            row[0]
            for row in pg_conn.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema='public' AND table_type='BASE TABLE'"
            )
        }
        missing = sorted(set(active_tables) - pg_tables)
        parity = []
        for table in active_tables:
            source_count = sqlite_count(sqlite_conn, table)
            if table not in pg_tables:
                parity.append(
                    {"table": table, "sqlite": source_count, "postgres": None, "delta": None}
                )
                continue
            target_count = int(
                pg_conn.execute(
                    sql.SQL("SELECT COUNT(*) FROM public.{}").format(sql.Identifier(table))
                ).fetchone()[0]
            )
            parity.append(
                {
                    "table": table,
                    "sqlite": source_count,
                    "postgres": target_count,
                    "delta": target_count - source_count,
                }
            )
        insider_key_coverage = None
        if "dart_insider_holdings" in active_tables and "dart_insider_holdings" in pg_tables:
            key_columns = "rcept_no, repror, sp_stock_lmp_cnt, sp_stock_lmp_irds_cnt"
            def normalize(row):
                values = []
                for index, value in enumerate(row):
                    if value is None:
                        values.append("∅")
                    elif index in (2, 3):
                        try:
                            values.append(format(Decimal(str(value).replace(",", "")), "f"))
                        except InvalidOperation:
                            values.append(str(value).replace(",", ""))
                    else:
                        values.append(str(value))
                return tuple(values)
            sqlite_keys = {normalize(row) for row in sqlite_conn.execute(
                f"SELECT {key_columns} FROM dart_insider_holdings"
            )}
            postgres_keys = {normalize(row) for row in pg_conn.execute(
                f"SELECT {key_columns} FROM public.dart_insider_holdings"
            )}
            insider_key_coverage = {"sqlite_keys": len(sqlite_keys), "postgres_keys": len(postgres_keys),
                                    "missing_keys": len(sqlite_keys - postgres_keys)}
            if insider_key_coverage["missing_keys"]:
                failures.append(f"dart_insider_holdings natural-key gaps: {insider_key_coverage['missing_keys']}")
        behind = [
            item
            for item in parity
            if item["delta"] is not None
            and item["delta"] < 0
            and item["table"] not in POSTGRES_AUTHORITATIVE_SNAPSHOTS
            and item["table"] not in POSTGRES_USER_MANAGED_TABLES
            and item["table"] != "dart_insider_holdings"
        ]
        snapshot_freshness = []
        for table, timestamp_column in POSTGRES_AUTHORITATIVE_SNAPSHOTS.items():
            if table not in active_tables or table not in pg_tables:
                continue
            quoted_table = '"' + table.replace('"', '""') + '"'
            quoted_column = '"' + timestamp_column.replace('"', '""') + '"'
            sqlite_latest = sqlite_conn.execute(
                f"SELECT MAX({quoted_column}) FROM {quoted_table}"
            ).fetchone()[0]
            pg_latest = pg_conn.execute(
                sql.SQL("SELECT MAX({}) FROM public.{}").format(
                    sql.Identifier(timestamp_column), sql.Identifier(table)
                )
            ).fetchone()[0]
            item = {
                "table": table,
                "timestamp_column": timestamp_column,
                "sqlite_latest": str(sqlite_latest) if sqlite_latest is not None else None,
                "postgres_latest": str(pg_latest) if pg_latest is not None else None,
                "ok": pg_latest is not None
                and (sqlite_latest is None or str(pg_latest) >= str(sqlite_latest)),
            }
            snapshot_freshness.append(item)
            if not item["ok"]:
                failures.append(
                    f"PostgreSQL authoritative snapshot stale: {table} "
                    f"({item['postgres_latest']} < {item['sqlite_latest']})"
                )
        if missing:
            failures.append(f"missing PostgreSQL tables: {', '.join(missing)}")
        if behind:
            failures.append(
                "PostgreSQL behind SQLite: "
                + ", ".join(f"{item['table']}({item['delta']})" for item in behind)
            )

        schemas = [
            row[0]
            for row in pg_conn.execute(
                "SELECT schema_name FROM information_schema.schemata "
                "WHERE schema_name NOT LIKE 'pg_%' AND schema_name <> 'information_schema' "
                "ORDER BY schema_name"
            )
        ]
        index_count = int(
            pg_conn.execute("SELECT COUNT(*) FROM pg_indexes WHERE schemaname='public'").fetchone()[0]
        )
        core_counts = {
            table: int(
                pg_conn.execute(
                    sql.SQL("SELECT COUNT(*) FROM public.{}").format(sql.Identifier(table))
                ).fetchone()[0]
            )
            for table in CORE_TABLES
        }
        price_probe = pg_conn.execute(
            "SELECT MIN(date), MAX(date), COUNT(DISTINCT stock_code) FROM price_history"
        ).fetchone()
        database_bytes = int(
            pg_conn.execute("SELECT pg_database_size(current_database())").fetchone()[0]
        )
        autotrade_enabled = os.getenv("STOCKEASY_LIVE_AUTOTRADE", "false").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
        if autotrade_enabled:
            failures.append("STOCKEASY_LIVE_AUTOTRADE must remain disabled")

        macro_quality: dict[str, int] = {}
        for symbol in sorted(RETIRED_MACRO_SYMBOLS):
            count = int(
                pg_conn.execute(
                    "SELECT COUNT(*) FROM price_history WHERE stock_code=%s", (symbol,)
                ).fetchone()[0]
            )
            macro_quality[symbol] = count
        for symbol, (minimum, maximum) in sorted(PLAUSIBLE_CLOSE_RANGES.items()):
            count = int(
                pg_conn.execute(
                    "SELECT COUNT(*) FROM price_history "
                    "WHERE stock_code=%s AND (close IS NULL OR close<%s OR close>%s)",
                    (symbol, minimum, maximum),
                ).fetchone()[0]
            )
            macro_quality[symbol] = count
        contaminated_macro_rows = sum(macro_quality.values())
        if contaminated_macro_rows:
            failures.append(f"macro price contamination detected: {contaminated_macro_rows} rows")

        recovery_evidence = {"manifest": None, "restore_test": None}
        try:
            manifest = json.loads(RECOVERY_MANIFEST_PATH.read_text())
            restore_test = json.loads(RESTORE_TEST_PATH.read_text())
            backup_file = Path(manifest["backup_path"])
            recovery_evidence = {"manifest": manifest, "restore_test": restore_test}
            if not backup_file.is_file():
                failures.append("latest disaster-recovery backup file is missing")
            elif backup_file.stat().st_size != manifest.get("backup_bytes"):
                failures.append("latest disaster-recovery backup size mismatch")
            if not restore_test.get("ok"):
                failures.append("latest PostgreSQL restore test did not pass")
            if restore_test.get("backup_path") != manifest.get("backup_path"):
                failures.append("restore test does not reference the latest backup")
            if restore_test.get("public_table_count") != manifest.get("public_table_count"):
                failures.append("restore-test public table count differs from backup manifest")
            if restore_test.get("core_counts") != manifest.get("core_counts"):
                failures.append("restore-test core counts differ from backup manifest")
            backup_age_days = (
                datetime.now() - datetime.fromisoformat(manifest["created_at"])
            ).total_seconds() / 86400
            restore_age_days = (
                datetime.now() - datetime.fromisoformat(restore_test["tested_at"])
            ).total_seconds() / 86400
            recovery_evidence["backup_age_days"] = round(backup_age_days, 3)
            recovery_evidence["restore_test_age_days"] = round(restore_age_days, 3)
            if backup_age_days > 8:
                failures.append(f"latest full backup is stale: {backup_age_days:.2f} days")
            if restore_age_days > 35:
                failures.append(f"latest restore test is stale: {restore_age_days:.2f} days")
        except Exception as exc:
            failures.append(f"recovery evidence unavailable: {exc}")

        report = {
            "checked_at": datetime.now().isoformat(timespec="seconds"),
            "ok": IS_POSTGRES and not failures,
            "is_postgres_primary": IS_POSTGRES,
            "public_table_count": len(pg_tables),
            "sqlite_active_table_count": len(active_tables),
            "missing_tables": missing,
            "postgres_behind": behind,
            "dart_insider_holdings_key_coverage": insider_key_coverage,
            "postgres_authoritative_snapshots": snapshot_freshness,
            "postgres_ahead": [item for item in parity if (item["delta"] or 0) > 0],
            "core_counts": core_counts,
            "price_history": {
                "min_date": price_probe[0],
                "max_date": price_probe[1],
                "stock_codes": price_probe[2],
            },
            "public_index_count": index_count,
            "schemas": schemas,
            "database_bytes": database_bytes,
            "autotrade_enabled": autotrade_enabled,
            "macro_price_quality": {
                "ok": contaminated_macro_rows == 0,
                "contaminated_rows": contaminated_macro_rows,
                "by_symbol": macro_quality,
            },
            "external_backup": {
                "path": str(BACKUP_PATH),
                "exists": BACKUP_PATH.exists(),
                "bytes": BACKUP_PATH.stat().st_size if BACKUP_PATH.exists() else 0,
            },
            "disaster_recovery": recovery_evidence,
            "known_constraint_exceptions": {
                "dart_employee_count": "nullable legacy composite primary key",
                "consensus_targets": "legacy duplicate natural key; non-unique lookup index",
                "dart_insider_holdings": "nullable natural key; bridge sync is intentionally blocked pending per-table reconciliation",
            },
            "failures": failures,
        }
        if not IS_POSTGRES:
            report["failures"].append("PostgreSQL is not configured as primary")
            report["ok"] = False
    finally:
        pg_conn.close()
        sqlite_conn.close()

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    raise SystemExit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()

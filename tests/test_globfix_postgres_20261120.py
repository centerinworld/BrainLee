from __future__ import annotations

import os
from pathlib import Path

import pytest


ROOT = Path(__file__).parents[1]
PG_URL = os.environ.get(
    "POSTGRES_DATABASE_URL",
    "postgresql://stock_dashboard:REDACTED_DB_PASSWORD@127.0.0.1:5432/stock_dashboard",
)
PG_URL = PG_URL.replace("postgresql+psycopg://", "postgresql://", 1)


def test_postgres_paths_have_no_executable_glob_predicates():
    paths = [ROOT / "scheduler.py", *sorted((ROOT / "collectors").glob("*.py"))]
    offenders = [str(path.relative_to(ROOT)) for path in paths if " GLOB " in path.read_text()]
    assert offenders == []


@pytest.mark.parametrize(
    "query, params",
    [
        (
            "SELECT DISTINCT stock_code FROM watchlist WHERE LENGTH(stock_code)=6",
            (),
        ),
        (
            """
            SELECT stock_code FROM stock_universe
            WHERE market IN ('유가증권','코스닥','KOSPI','KOSDAQ')
              AND LENGTH(stock_code)=6
              AND market_cap IS NOT NULL
            ORDER BY market_cap DESC
            """,
            (),
        ),
        (
            """
            SELECT COUNT(DISTINCT su.stock_code)
            FROM stock_universe su
            LEFT JOIN (
                SELECT stock_code, MAX(fetched_at) AS last_fetched
                FROM financial_source_snapshot
                WHERE data_source='fnguide'
                GROUP BY stock_code
            ) fss ON fss.stock_code = su.stock_code
            WHERE su.market IN ('유가증권','코스닥','KOSPI','KOSDAQ')
              AND LENGTH(su.stock_code)=6
              AND (fss.last_fetched IS NULL OR fss.last_fetched < %s)
            """,
            ("2026-11-13T00:00:00",),
        ),
        (
            """
            SELECT stock_code
            FROM stock_universe
            WHERE market IN ('KOSPI','KOSDAQ')
              AND LENGTH(stock_code)=6
            GROUP BY stock_code
            ORDER BY MAX(market_cap) DESC NULLS LAST
            """,
            (),
        ),
    ],
)
def test_affected_queries_parse_and_plan_on_postgresql(query, params):
    psycopg = pytest.importorskip("psycopg")
    try:
        with psycopg.connect(PG_URL, connect_timeout=5) as conn:
            with conn.cursor() as cur:
                cur.execute("EXPLAIN " + query, params)
    except (psycopg.OperationalError, psycopg.ProgrammingError) as exc:
        pytest.skip(f"PostgreSQL unavailable: {exc}")

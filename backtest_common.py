"""
backtest_common.py -- shared infrastructure for backtest_strategies/*.py

Split out of backtest.py on 2026-09-03 (token/risk reduction: backtest.py was
14,098 lines holding 35 independent strategies + shared helpers in one file).
This module owns: DB access (DB_PATH / the Postgres-routing sqlite3 shim),
module-level caches/constants, and every helper function used by 2+ strategies
(cost model, chart pattern detectors, PIT/disclosure-date helpers, the generic
portfolio simulator, metrics calculator, etc). Pure relocation -- no behavior
was changed; every function body below is byte-identical to the original.
"""

"""
backtest.py — AI 적극검토 전략 백테스트 엔진 v5

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 매수 조건 (AI 적극검토 콤보 로직과 완전 일치)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  [0] ★ 시장 추세 필터 (v5 강화):
      KOSPI 현재가 > KOSPI MA120  (MA60→MA120, 더 엄격한 하락장 차단)

  [A] 추세 스크리너 (Minervini — 전부 필수):
      현재가 > MA120 > MA200 (장기 정배열)
      MA20 > MA60 (단기 정배열 최소 조건)
      현재가 >= 52주 최고가 × 80%
      RSI(14) >= 60
      거래량 > 20일 평균 × 2.0배

  [B] 가치 OR 수급 (하나 이상 필수):
      ▸ 가치: Graham 할인 ≥ 25% OR (PBR < 0.7 AND 0 < PER < 10), AND 영업이익 > 0
      ▸ 수급: 기관 5일 순매수 > 0 AND 외국인 5일 순매수 > 0 (동반 매수)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 매도 조건 (매일 보유 종목 전체 체크, 우선순위 순)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  ★ 익절: 매수가 대비 +15% 이상 (v5: 20%→15%, 더 빠른 수익 확정)
  ① 하드 손절: 매수가 대비 -6% 이하
  ★ 추적 손절: 고점 대비 -10% 이하 (수익 보호)
  ② MA60 붕괴: 종가 < MA60
  ★ 최소 보유: 진입 후 5거래일 미만이면 MA 청산 스킵 (단기 변동성 방지)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 미래참조(Look-ahead) 방지 조치
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  • 재무 공시일 지연:
      분기보고서: 분기 종료 후 45일 (Q1→5/15, Q2→8/15, Q3→11/15)
      사업보고서(연간): 회계연도 종료 후 90일 (12월 결산→다음해 3/31)
  • 기술 지표: 과거 데이터만 사용 (윈도우 모두 현재 포함 이전)
  • 매수 집행: 시그널 발생 당일 종가 (실무 근사; 더 보수적으로는 익일 시가)
  • 워밍업: start_date 이전 300거래일치 가격 로드 → day1부터 MA200 계산 가능

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 생존자 편향 안내
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  price_history 에 있는 모든 6자리 종목 사용(상폐 종목 포함).
  단, 해당 종목의 가격 데이터가 DB에 없으면 편향 잔존 가능.
"""

import sqlite3 as _sqlite3
import json
import os
from btfix_runsets import is_allowed
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from price_integrity import assert_research_prices, research_price_issues
import uuid
import math
import re
import argparse
import logging
import bisect
import random
import contextvars
from bisect import bisect_right
from datetime import datetime, timedelta
from typing import Optional, Dict, List, Tuple

from config import IS_POSTGRES
from db_compat import connect_primary_db
from signal_data_gate import preferred_period_source

logger = logging.getLogger(__name__)

DB_PATH = "/Volumes/Realtek_NVME/stock_dashboard/runtime/stock.db"
WARMUP_DAYS = 300   # MA200 + 여유분


class _DatabaseRouter:
    """Route the primary stock DB to PostgreSQL while preserving side DBs."""

    Row = _sqlite3.Row
    Connection = _sqlite3.Connection

    @staticmethod
    def connect(database, *args, **kwargs):
        if _bt_read_only_mode() and _is_primary_database(database):
            # A sinked/run-set replay may still read the primary store, but
            # every primary connection must be read-only.  Route both the
            # PostgreSQL cutover and the legacy SQLite fallback through the
            # canonical factory so a direct strategy loader cannot reopen a
            # writable stock.db connection.
            return connect_primary_db(
                timeout=float(kwargs.get("timeout", 30)),
                readonly=True,
            )
        if IS_POSTGRES and _is_primary_database(database):
            # Preserve the historical PostgreSQL router for non-BT-FIX calls.
            return connect_primary_db(
                timeout=float(kwargs.get("timeout", 30)),
                readonly=False,
            )
        if _bt_read_only_mode():
            # Backtest strategies historically imported this router and then
            # opened side stores (notably v8's EMP_DB_PATH and the HS store).
            # Those stores are inputs, never sinks.  Convert every file-backed
            # SQLite open to mode=ro so a missed path cannot silently write.
            target, readonly_kwargs = _readonly_sqlite_target(database, kwargs)
            return _sqlite3.connect(target, *args, **readonly_kwargs)
        return _sqlite3.connect(database, *args, **kwargs)


sqlite3 = _DatabaseRouter()


# ══════════════════════════════════════════════════════════════
#  DB 초기화
# ══════════════════════════════════════════════════════════════


_BT_PG_TRIGGERS_INSTALLED = False


def _bt_file_sink_dir():
    """Return the isolated replay sink, if enabled."""
    import os
    value = os.environ.get("BT_FILE_SINK_DIR")
    return value or None


def _bt_read_only_mode() -> bool:
    """Return whether all backtest-owned connections must be read-only."""
    return bool(_bt_file_sink_dir()) or _bt_run_set_readonly()


def _is_primary_database(database) -> bool:
    try:
        return Path(os.fspath(database)).resolve() == Path(DB_PATH).resolve()
    except (TypeError, ValueError, OSError):
        return str(database) == DB_PATH


def _readonly_sqlite_target(database, kwargs: dict):
    """Return ``(target, kwargs)`` for an existing SQLite file in mode=ro."""
    if database == ":memory:":
        return database, kwargs
    uri = bool(kwargs.get("uri"))
    value = os.fspath(database)
    if uri and value.startswith("file:"):
        parts = urlsplit(value)
        query = dict(parse_qsl(parts.query, keep_blank_values=True))
        query["mode"] = "ro"
        target = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))
        return target, kwargs
    target = Path(value).expanduser().resolve().as_uri() + "?mode=ro"
    readonly_kwargs = dict(kwargs)
    readonly_kwargs["uri"] = True
    return target, readonly_kwargs


def _bt_run_set_readonly() -> bool:
    """Return true for every BT-FIX run-set, including runs without a sink."""
    from btfix_runsets import is_allowed
    return is_allowed(os.environ.get("BT_RUN_SET_ID"))


def _bt_sink_write(name: str, payload) -> None:
    from pathlib import Path
    target = Path(_bt_file_sink_dir())
    target.mkdir(parents=True, exist_ok=True)
    (target / name).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n"
    )


def _bt_sink_run_hash(run_id: str) -> str | None:
    from pathlib import Path
    sink = _bt_file_sink_dir()
    if not sink:
        return None
    try:
        return json.loads((Path(sink) / f"run_spec_{run_id}.json").read_text()).get("run_hash")
    except (OSError, ValueError, TypeError):
        return None


def _ensure_backtest_pg_triggers() -> None:
    """PostgreSQL에서 backtest_runs 무결성 가드를 1회 (재)생성한다.

    SQLite에서는 init_backtest_db()의 executescript()가 RAISE(ABORT) 트리거를
    생성하지만, PostgreSQL에서는 DDL 스킵으로 인해 누락된다. plpgsql 트리거 함수로
    동일 의미론을 재현한다. CREATE OR REPLACE TRIGGER(PostgreSQL 14+)로 멱등 처리하며,
    비치명적이므로 실패해도 import를 깨지 않는다.
    """
    global _BT_PG_TRIGGERS_INSTALLED
    if _BT_PG_TRIGGERS_INSTALLED:
        return
    from price_integrity import native_script
    conn = connect_primary_db(timeout=120)
    try:
        # 2026-10-08: 병렬 실행이 처음에 동시에 CREATE OR REPLACE를 하면 'tuple concurrently updated'가 난다
        # (비치명적이지만 W5 병렬 실행에서 로그가 쌓임) → 트랜잭션 잠금으로 한 번에 하나씩.
        native_script(conn, """
SELECT pg_advisory_xact_lock(7300120801);
CREATE OR REPLACE FUNCTION trg_backtest_update_done_fn() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.status = 'done'
     AND NOT EXISTS (SELECT 1 FROM backtest_run_specs s WHERE s.run_id = NEW.run_id) THEN
    RAISE EXCEPTION 'completed backtest requires immutable run spec';
  END IF;
  RETURN NEW;
END;
$$;
CREATE OR REPLACE TRIGGER trg_backtest_done_requires_spec
  BEFORE UPDATE OF status ON backtest_runs
  FOR EACH ROW EXECUTE FUNCTION trg_backtest_update_done_fn();

CREATE OR REPLACE FUNCTION trg_backtest_insert_done_fn() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.status = 'done' THEN
    RAISE EXCEPTION 'insert completed backtest as running, record spec, then publish';
  END IF;
  RETURN NEW;
END;
$$;
CREATE OR REPLACE TRIGGER trg_backtest_insert_done_requires_spec
  BEFORE INSERT ON backtest_runs
  FOR EACH ROW EXECUTE FUNCTION trg_backtest_insert_done_fn();
""")
        conn.commit()
        _BT_PG_TRIGGERS_INSTALLED = True
    except Exception:
        logger.exception("[backtest] PostgreSQL 무결성 트리거 생성 실패 (비치명적)")
    finally:
        conn.close()


def init_backtest_db():
    if _bt_file_sink_dir():
        return
    if IS_POSTGRES:
        _ensure_backtest_pg_triggers()
        return
    conn = connect_primary_db(timeout=120)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS backtest_runs (
            id          INTEGER PRIMARY KEY,
            run_id      TEXT UNIQUE,
            name        TEXT,
            start_date  TEXT,
            end_date    TEXT,
            per_stock   REAL DEFAULT 10000000,
            max_pos     INTEGER DEFAULT 10,
            status      TEXT DEFAULT 'running',
            total_return_pct  REAL,
            ann_return_pct    REAL,
            win_rate          REAL,
            total_trades      INTEGER,
            profit_trades     INTEGER,
            max_drawdown_pct  REAL,
            trades_json       TEXT,
            equity_json       TEXT,
            summary_text      TEXT,
            created_at  DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)
    # 런 방법론 메타데이터 (Codex P0-2, 2026-07-13): 같은 전략명 아래 서로 다른
    # 방법론(체결타이밍/시총기준/슬롯방식)의 결과가 섞이는 것을 방지.
    # 프론트/비교는 run_hash 단위로 결과를 특정해야 함.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS backtest_run_specs (
            run_id          TEXT PRIMARY KEY,
            strategy        TEXT,
            engine_version  TEXT,
            git_commit      TEXT,
            signal_timing   TEXT,   -- close_D / intraday
            execution_timing TEXT,  -- same_close / next_open
            market_cap_mode TEXT,   -- current / asof_approx / pit
            universe_version TEXT,
            allocation_rule TEXT,   -- fixed_slot / dynamic / compounding
            fee_model       TEXT,
            parameter_json  TEXT,
            run_hash        TEXT,
            supersedes_run_id TEXT,
            created_at      DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.executescript("""
        CREATE TRIGGER IF NOT EXISTS trg_backtest_done_requires_spec
        BEFORE UPDATE OF status ON backtest_runs
        WHEN NEW.status='done'
          AND NOT EXISTS (SELECT 1 FROM backtest_run_specs s WHERE s.run_id=NEW.run_id)
        BEGIN
          SELECT RAISE(ABORT, 'completed backtest requires immutable run spec');
        END;
        CREATE TRIGGER IF NOT EXISTS trg_backtest_insert_done_requires_spec
        BEFORE INSERT ON backtest_runs
        WHEN NEW.status='done'
        BEGIN
          SELECT RAISE(ABORT, 'insert completed backtest as running, record spec, then publish');
        END;
    """)
    conn.commit()
    conn.close()




_GIT_COMMIT_CACHE = None


def _data_revision_extras(conn) -> dict:
    """run_hash에 넣는 데이터 정정 이력 지문(Stock_Strategy P0-7).

    run_registry.source_snapshot()은 가격 합계·재무 행수/최종수정시각만 본다. 거기에 안 잡히는
    '공시일 표(fin_disclosure_dates)'·'정정 로그(data_fix_log)'·'시점 사실 표(financial_facts_pit)'의
    버전을 함께 남겨, 같은 코드라도 이 입력이 바뀐 run은 다른 해시가 되게 한다.
    조회 실패(테이블 없음 등)는 해당 항목만 None으로 둔다.
    """
    def one(sql):
        try:
            row = conn.execute(sql).fetchone()
            return [None if v is None else str(v) for v in row] if row else None
        except Exception:
            return None
    def table_content(table: str):
        """Return a deterministic row count plus content hash for a source table."""
        try:
            columns = [str(row[0]) for row in conn.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = current_schema() AND table_name = %s "
                "ORDER BY ordinal_position", (table,)
            ).fetchall()]
        except Exception:
            columns = []
        if not columns:
            try:
                columns = [str(row[1]) for row in conn.execute(
                    f"PRAGMA table_info({table})"
                ).fetchall()]
            except Exception:
                columns = []
        if not columns:
            return None
        import hashlib as _hashlib, json as _json
        quoted = ", ".join('"' + col.replace('"', '""') + '"' for col in columns)
        order = ", ".join('"' + col.replace('"', '""') + '"' for col in columns)
        digest = _hashlib.sha256()
        count = 0
        try:
            cursor = conn.execute(
                f'SELECT {quoted} FROM "{table.replace(chr(34), chr(34) * 2)}" '
                f'ORDER BY {order}'
            )
            while True:
                rows = cursor.fetchmany(10000)
                if not rows:
                    break
                for row in rows:
                    digest.update(_json.dumps(list(row), ensure_ascii=False,
                                              separators=(",", ":"), default=str).encode("utf-8"))
                    digest.update(b"\n")
                    count += 1
        except Exception:
            return None
        return [count, digest.hexdigest()]
    return {
        "fin_disclosure_dates": one("SELECT COUNT(*), MAX(avail_date) FROM fin_disclosure_dates"),
        # 2026-10-06: 백테스트 입력과 무관한 정정(macro_window_* 지수·환율 창 보정이 하루 수십 건,
        # contract_audit 등)까지 세면 같은 코드·같은 데이터도 매일 다른 해시가 돼 재현 확인이 깨진다
        # → 가격·재무·기업행위·종목 마스터를 바꾼 정정만 센다(docs/Stock_Strategy.md §9 2026-10-06).
        "data_fix_log": one(
            "SELECT COUNT(*), MAX(id) FROM data_fix_log WHERE COALESCE(run_id,'') NOT LIKE 'macro_window_%' AND ("
            "table_name LIKE '%price_history%' OR table_name LIKE '%financial_data%' OR table_name LIKE '%cash_flow_data%' "
            "OR table_name LIKE '%corporate_action%' OR table_name LIKE '%security_%' OR table_name LIKE '%stock_universe%')"),
        # A row count alone misses in-place corrections.  Hash every canonical
        # row in stable column order; ingest/run metadata is therefore included
        # only when it is actually part of the table content.
        "financial_facts_pit": table_content("financial_facts_pit"),
        # 조정 가격 로더 입력(Stock_Strategy §6-2 #5): 확정 계수 표와 단절 감사 표 — 매일 바뀐다
        "corporate_action_factors": one(
            "SELECT COUNT(*), MD5(STRING_AGG(stock_code || event_date || CAST(backward_price_factor AS TEXT), ',' "
            "ORDER BY stock_code, event_date, backward_price_factor)) FROM corporate_action_events "
            "WHERE adjustment_status='factor_confirmed' AND backward_price_factor IS NOT NULL"),
        # 단절 감사 표는 매일 전량 재구축되므로 시각이 아니라 (종목·사건일·분류) 내용 해시를 넣는다
        "price_jump_audit": one(
            "SELECT COUNT(*), MD5(STRING_AGG(stock_code || event_date || classification, ',' "
            "ORDER BY stock_code, event_date, classification)) FROM price_jump_audit"),
        # D11: 단위 오기 의심 행은 공개일 게이팅 재무 로더에서 입력 제외(DB 값 불변) — 제외 대상 기간 수를 지문에 남김
        "unit_error_excluded_periods": one(
            "SELECT COUNT(DISTINCT stock_code), SUM(LENGTH(config_value) - LENGTH(REPLACE(config_value, 'CFS', '')) "
            "+ LENGTH(config_value) - LENGTH(REPLACE(config_value, 'OFS', ''))) / 3 "
            "FROM stock_collection_config WHERE config_key='fs_quirk:dart_unit_error'"),
    }


def _record_run_spec(run_id: str, strategy: str, engine_version: str,
                     params: dict, signal_timing: str = "close_D",
                     execution_timing: str = "next_open",
                     market_cap_mode: str = "current",
                     allocation_rule: str = "fixed_slot",
                     universe_version: str = "stock_universe_current",
                     fee_model: str = "fee0.015%+tax0.18%+slip_tier") -> None:
    """백테스트 런의 방법론 메타데이터 기록 (Codex P0-2). 실패해도 런은 계속."""
    global _GIT_COMMIT_CACHE
    import os as _os
    _run_set_id = params.get("run_set_id")
    _file_sink_pre = _os.environ.get("BT_FILE_SINK_DIR")
    if is_allowed(_run_set_id):
        from btfix_p1_8 import enforce_engine_boundary
        enforce_engine_boundary(
            root=__import__("pathlib").Path(__file__).resolve().parent,
            run_set_id=_run_set_id,
            file_sink=_file_sink_pre,
            allow_dirty=_os.environ.get("BT_ALLOW_DIRTY_WORKTREE") == "1",
        )
    try:
        import hashlib as _hl, inspect as _inspect, json as _js, subprocess as _sp
        import os as _os
        from pathlib import Path as _Path
        _file_sink = _os.environ.get("BT_FILE_SINK_DIR")
        if _GIT_COMMIT_CACHE is None:
            try:
                _GIT_COMMIT_CACHE = _sp.check_output(
                    ["git", "rev-parse", "--short", "HEAD"],
                    cwd="/Volumes/Realtek_NVME/stock_dashboard/runtime", timeout=5,
                ).decode().strip()
            except Exception:
                _GIT_COMMIT_CACHE = "unknown"
        # File-sink verification is read-only: retain the snapshot evidence
        # without creating/updating a production run-spec row.
        c = connect_primary_db(readonly=bool(_file_sink), timeout=120)
        from run_registry import source_snapshot as _source_snapshot
        canonical_params = dict(params)
        canonical_params["_source_snapshot"] = _source_snapshot(
            c,
            start_date=str(params.get("start") or "")[:10] or None,
            end_date=str(params.get("end") or "")[:10] or None,
        )
        canonical_params["_data_revision_extras"] = _data_revision_extras(c)
        root = _Path(__file__).resolve().parent
        # backtest.py만 기록하면 공통 엔진이나 실제 전략 파일을 수정해도 같은 run hash가
        # 남는다. 호출 스택의 전략 모듈까지 포함해 비교 단위를 실제 실행 코드와 일치시킨다.
        fingerprint_paths = {
            root / name for name in (
                "backtest.py", "backtest_common.py", "portfolio_engine.py",
                "security_master.py", "run_registry.py",
            )
        }
        for frame in _inspect.stack()[1:]:
            path = _Path(frame.filename).resolve()
            if path.suffix == ".py" and (root / "backtest_strategies") in path.parents:
                fingerprint_paths.add(path)
        canonical_params["_code_fingerprint"] = {
            str(path.relative_to(root)): _hl.sha256(path.read_bytes()).hexdigest()[:16]
            for path in sorted(fingerprint_paths)
            if path.is_file() and root in path.parents
        }
        if is_allowed(_run_set_id):
            from btfix_p1_8 import build_run_manifest, write_manifest
            config_path = _os.environ.get("BT_RUN_SET_CONFIG_PATH")
            manifest = build_run_manifest(
                root=root, run_id=run_id, strategy=strategy, params=canonical_params,
                source_snapshot=canonical_params["_source_snapshot"],
                data_revision_extras=canonical_params["_data_revision_extras"],
                config_path=config_path,
                rule_files=json.loads(_os.environ.get("BT_RULE_FILES_JSON", "[]")) or None,
            )
            write_manifest(_file_sink, manifest, run_id)
        pj = _js.dumps(canonical_params, ensure_ascii=False, sort_keys=True, default=str)
        # The canonical parameters already contain a content hash for every
        # executable source file.  Do not include the repository commit ID in
        # the identity: a documentation-only commit must not make an otherwise
        # identical research run look irreproducible.  Keep git_commit in the
        # stored metadata for auditability, while run_hash represents the
        # actual execution inputs and code content.
        run_hash = _hl.sha1(
            f"{strategy}|{engine_version}|{signal_timing}|{execution_timing}|"
            f"{market_cap_mode}|{universe_version}|{allocation_rule}|{fee_model}|"
            f"{pj}".encode()
        ).hexdigest()[:12]
        if _file_sink:
            target = _Path(_file_sink)
            target.mkdir(parents=True, exist_ok=True)
            (target / f"run_spec_{run_id}.json").write_text(
                _js.dumps({
                    "run_id": run_id,
                    "strategy": strategy,
                    "engine_version": engine_version,
                    "git_commit": _GIT_COMMIT_CACHE,
                    "run_hash": run_hash,
                    "parameter_json": canonical_params,
                    "file_sink_only": True,
                }, ensure_ascii=False, indent=2, default=str) + "\n"
            )
            c.close()
            return
        c.execute("""
            INSERT INTO backtest_run_specs
            (run_id, strategy, engine_version, git_commit, signal_timing,
             execution_timing, market_cap_mode, universe_version,
             allocation_rule, fee_model, parameter_json, run_hash)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT (run_id) DO UPDATE SET
              strategy=excluded.strategy,
              engine_version=excluded.engine_version,
              git_commit=excluded.git_commit,
              signal_timing=excluded.signal_timing,
              execution_timing=excluded.execution_timing,
              market_cap_mode=excluded.market_cap_mode,
              universe_version=excluded.universe_version,
              allocation_rule=excluded.allocation_rule,
              fee_model=excluded.fee_model,
              parameter_json=excluded.parameter_json,
              run_hash=excluded.run_hash
        """, (run_id, strategy, engine_version, _GIT_COMMIT_CACHE, signal_timing,
              execution_timing, market_cap_mode, universe_version,
              allocation_rule, fee_model, pj, run_hash))
        c.commit(); c.close()
    except Exception as _e:
        if is_allowed(_run_set_id):
            raise RuntimeError(f"BT-FIX P1-8 manifest/run-spec failed for {run_id}: {_e}") from _e
        logger.warning(f"[run_spec] 기록 실패 {run_id}: {_e}")


def execution_date_after_signal(signal_date: str, trading_dates: list[str]) -> str | None:
    """EOD 신호를 다음 실제 거래일로 넘긴다.

    이 순수 함수는 체결 엔진과 canary가 공유하는 날짜 경계 계약이다. 입력 날짜가
    휴장일이어도 그 뒤 첫 거래일을 반환하며, 미래 데이터로 당일 종가에 체결하는
    우회는 허용하지 않는다.
    """
    for date in sorted(str(d)[:10] for d in trading_dates):
        if date > str(signal_date)[:10]:
            return date
    return None


def disclosure_trade_date(disclosed_at: str, trading_dates: list[str], close_time: str = "15:30") -> str | None:
    """공시 접수 시각을 실제 반영 가능 거래일로 변환한다.

    장 마감 후 공시는 다음 거래일부터, 장중 공시는 해당 날짜 이후의 체결로
    제한한다. 날짜만 있는 레거시 값은 시각을 알 수 없으므로 fail-closed로 다음
    거래일을 사용한다.
    """
    raw = str(disclosed_at).replace("T", " ").strip()
    day = raw[:10]
    tm = raw[11:16] if len(raw) >= 16 and raw[10:11] == " " else None
    dates = sorted(str(d)[:10] for d in trading_dates)
    if not dates:
        return None
    if tm is None or tm >= close_time:
        return execution_date_after_signal(day, dates)
    # 장중 공시는 그 시각 이후 체결을 허용하되, 날짜 단위 데이터에서는
    # 장중 시각을 표현할 수 없으므로 당일 종가 체결로 축약하지 않고 다음 날로 보수화한다.
    return execution_date_after_signal(day, dates)


def execution_price_for_day(sd: dict, index: int, execution_timing: str = "next_open") -> float | None:
    """실제 체결 루프가 사용할 가격을 선택한다."""
    if execution_timing == "next_open":
        opens = sd.get("opens", [])
        value = opens[index] if index < len(opens) else None
        return float(value) if value is not None and value > 0 else None
    if execution_timing == "same_close":
        prices = sd.get("prices", [])
        value = prices[index] if index < len(prices) else None
        return float(value) if value is not None and value > 0 else None
    raise ValueError(f"unsupported execution_timing={execution_timing!r}")




def _register_execution_artifacts(run_id: str, initial_cash: float, final_cash: float,
                                  asof_mktcap: bool = True, markets: tuple = ("KOSPI", "KOSDAQ")) -> None:
    """엄격체결(next_open)+현금원장 엔진 공용 아티팩트 등록.

    2026-07-14 발견/수정: sector/recovery/turnaround/v8/v12/golden_cross가
    strict_exec+현금원장으로 이관됐지만 이 등록 호출이 없어 derive_status()가
    영원히 'legacy'로 고정되는 버그가 있었음(execution_contract/cash_reconciliation
    아티팩트 부재 → execution=False). run_registry.register_artifact 3종을
    공용 헬퍼로 추출해 이관된 6개 엔진 전부에 연결.
    """
    try:
        from run_registry import register_artifact
        conn = connect_primary_db(readonly=bool(_bt_file_sink_dir()), timeout=120)
        spec_row = conn.execute(
            "SELECT run_hash FROM backtest_run_specs WHERE run_id=?", (run_id,)
        ).fetchone()
        run_hash = (spec_row[0] if spec_row and spec_row[0] else _bt_sink_run_hash(run_id))
        if not run_hash:
            conn.close()
            return
        register_artifact(run_hash, "execution_contract", True, {
            "signal_timing": "close_D", "execution_timing": "next_open",
            "integer_shares": True, "cash_never_negative": True,
        })
        cash_delta = final_cash - initial_cash  # 순손익은 최종현금-초기현금 자체(현금원장 엔진은 별도 재구성 불필요)
        register_artifact(run_hash, "cash_reconciliation", final_cash >= -1.0, {
            "initial_cash": initial_cash, "final_cash": final_cash, "delta": cash_delta,
        })
        market_ph = ",".join("?" * len(markets))
        # 2026-08-12: 기존엔 security_master_history/security_share_history 전체
        # 기간(2015~)을 대상으로 approx 비율을 계산해, 실제로는 2020-03 이후만
        # 사용하는 전략도 2015~2019년(전체 approx의 대부분) 때문에 영원히
        # point_in_time_coverage 게이트를 통과 못했음. 이 run이 실제로 커버하는
        # start_date~end_date 구간과 겹치는 레코드만 대상으로 좁혀서 재계산.
        run_row = conn.execute(
            "SELECT start_date, end_date FROM backtest_runs WHERE run_id=?", (run_id,)
        ).fetchone()
        r_start, r_end = (run_row[0], run_row[1]) if run_row else (None, None)
        if r_start and r_end:
            pit_counts = dict(conn.execute(f"""
                SELECT interval_quality,COUNT(*) FROM security_master_history
                WHERE market IN ({market_ph}) AND is_tradable=1 AND is_etf_etn=0
                  AND effective_from <= ?
                  AND (effective_to IS NULL OR effective_to >= ?)
                GROUP BY interval_quality
            """, markets + (r_end, r_start)).fetchall()) if asof_mktcap else {}
            share_counts = dict(conn.execute(f"""
                SELECT sh.quality,COUNT(*) FROM security_share_history sh
                WHERE EXISTS (
                  SELECT 1 FROM security_master_history sm
                  WHERE sm.stock_code=sh.stock_code AND sm.market IN ({market_ph})
                    AND sm.is_tradable=1 AND sm.is_etf_etn=0)
                  AND sh.effective_from <= ?
                  AND (sh.effective_to IS NULL OR sh.effective_to >= ?)
                GROUP BY sh.quality
            """, markets + (r_end, r_start)).fetchall()) if asof_mktcap else {}
        else:
            # start_date/end_date를 못 찾으면 안전하게 기존(전체기간) 방식으로 폴백
            pit_counts = dict(conn.execute(f"""
                SELECT interval_quality,COUNT(*) FROM security_master_history
                WHERE market IN ({market_ph}) AND is_tradable=1 AND is_etf_etn=0
                GROUP BY interval_quality
            """, markets).fetchall()) if asof_mktcap else {}
            share_counts = dict(conn.execute(f"""
                SELECT sh.quality,COUNT(*) FROM security_share_history sh
                WHERE EXISTS (
                  SELECT 1 FROM security_master_history sm
                  WHERE sm.stock_code=sh.stock_code AND sm.market IN ({market_ph})
                    AND sm.is_tradable=1 AND sm.is_etf_etn=0)
                GROUP BY sh.quality
            """, markets).fetchall()) if asof_mktcap else {}
        approx_count = sum(v for k, v in pit_counts.items() if "approx" in str(k))
        approx_share_count = sum(v for k, v in share_counts.items() if "approx" in str(k) or "fallback" in str(k))
        register_artifact(run_hash, "point_in_time_coverage", bool(
            asof_mktcap and approx_count == 0 and approx_share_count == 0
        ), {
            "master_counts": pit_counts, "approx_intervals": approx_count,
            "share_counts": share_counts, "approx_share_intervals": approx_share_count,
            "period_scoped": bool(r_start and r_end),
            "run_period": [r_start, r_end],
        })
        conn.close()
    except Exception as _e:
        logger.warning(f"[run_artifact] 기록 실패 {run_id}: {_e}")


def _register_universe_integrity_artifact(
    run_id: str,
    candidate_count: int,
    excluded_codes,
    audit_start: str,
    audit_end: str,
    threshold: float = 0.07,
    *,
    temporal_masking: bool = False,
    issue_event_count: int = 0,
    blocked_stock_days: int = 0,
) -> None:
    """Persist price-quality exclusions so a run cannot hide selection loss."""
    try:
        from run_registry import register_artifact

        conn = connect_primary_db(readonly=bool(_bt_file_sink_dir()), timeout=60)
        row = conn.execute(
            "SELECT run_hash FROM backtest_run_specs WHERE run_id=?", (run_id,)
        ).fetchone()
        conn.close()
        run_hash = (row[0] if row and row[0] else _bt_sink_run_hash(run_id))
        if not run_hash:
            return
        affected = sorted({str(code) for code in (excluded_codes or [])})
        excluded = [] if temporal_masking else affected
        denominator = max(int(candidate_count or 0), 1)
        ratio = len(excluded) / denominator
        register_artifact(run_hash, "universe_integrity", ratio <= threshold, {
            "candidate_count": int(candidate_count or 0),
            "excluded_count": len(excluded),
            "excluded_ratio": ratio,
            "threshold": threshold,
            "excluded_codes": excluded,
            "affected_codes": affected,
            "temporal_masking": temporal_masking,
            "issue_event_count": int(issue_event_count or 0),
            "blocked_stock_days": int(blocked_stock_days or 0),
            "audit_start": audit_start,
            "audit_end": audit_end,
            "policy": (
                "affected securities remain in the universe; new entries are blocked only while "
                "an unverified observation remains inside the 252-session signal window"
                if temporal_masking else
                "price-integrity exclusions are allowed only within the declared candidate-universe threshold"
            ),
        })
    except Exception as _e:
        logger.warning(f"[universe_artifact] 기록 실패 {run_id}: {_e}")


def _register_financial_provenance_artifact(
    run_id: str,
    records: list,
    trade_count: int,
    strategy: str = "v4",
) -> None:
    """Persist the exact financial row available to every executed entry."""
    try:
        import os as _os, json as _json
        sink = _os.environ.get("BT_FILE_SINK_DIR")
        if sink:
            from pathlib import Path as _Path
            target = _Path(sink)
            target.mkdir(parents=True, exist_ok=True)
            (target / f"financial_provenance_{run_id}.json").write_text(
                _json.dumps({
                    "run_id": run_id,
                    "strategy": strategy,
                    "executed_entries": int(trade_count or 0),
                    "provenance_records": records,
                    "file_sink_only": True,
                }, ensure_ascii=False, indent=2, default=str) + "\n"
            )
            return
        from run_registry import register_artifact
        conn = connect_primary_db(timeout=120)
        conn.execute("""CREATE TABLE IF NOT EXISTS backtest_signal_data_provenance (
            run_id TEXT NOT NULL, run_hash TEXT NOT NULL, strategy TEXT NOT NULL,
            stock_code TEXT NOT NULL, decision_date TEXT NOT NULL, entry_date TEXT NOT NULL,
            dataset TEXT NOT NULL, source_row_id TEXT NOT NULL,
            available_at TEXT, source_key TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            PRIMARY KEY(run_id,stock_code,decision_date,entry_date,dataset)
        )""")
        spec = conn.execute(
            "SELECT run_hash FROM backtest_run_specs WHERE run_id=?", (run_id,)
        ).fetchone()
        if not spec or not spec[0]:
            conn.close()
            return
        run_hash = str(spec[0])
        conn.execute("DELETE FROM backtest_signal_data_provenance WHERE run_id=?", (run_id,))
        now = datetime.now().isoformat(timespec="seconds")
        invalid = 0
        row_backed = 0
        for record in records:
            available_at = record.get("available_at")
            decision_date = record["decision_date"]
            if available_at and available_at > decision_date:
                invalid += 1
            if record.get("source_row_id") not in (None, "NONE"):
                row_backed += 1
            conn.execute("""INSERT INTO backtest_signal_data_provenance
                (run_id,run_hash,strategy,stock_code,decision_date,entry_date,dataset,
                 source_row_id,available_at,source_key,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)""", (
                run_id, run_hash, strategy, record["stock_code"], decision_date,
                record["entry_date"], "financial_data",
                str(record.get("source_row_id") or "NONE"), available_at,
                record.get("source_key", ""), now,
            ))
        conn.commit()
        conn.close()
        covered = len(records)
        passed = covered == int(trade_count or 0) and invalid == 0
        register_artifact(run_hash, "data_availability", passed, {
            "strategy": strategy, "executed_entries": int(trade_count or 0),
            "provenance_records": covered, "row_backed_records": row_backed,
            "no_financial_row_available": covered - row_backed,
            "available_after_decision": invalid,
            "policy": "every executed entry persists the financial row visible on its signal date; NONE proves no delayed row was available",
        })
    except Exception as _e:
        logger.warning(f"[financial_provenance] 기록 실패 {run_id}: {_e}")


# ══════════════════════════════════════════════════════════════
#  다중 입력 신호 증거 원장 (2026-09-28)
# ══════════════════════════════════════════════════════════════
# backtest_signal_data_provenance는 "거래당 재무 1행"만 담을 수 있어, 공시·수급·섹터
# 집계 등 여러 입력을 쓰는 전략은 사후 검증이 불가능했다(선택 전략 67구간 실패).
# 이 원장은 진입 거래 × 전략별 필수 데이터셋마다 실제로 신호에 쓰인 원본 행
# (행 ID/공시번호, 원본 값, available_at, 수집·수정 시각)을 저장한다. 집계 입력은
# 구성 원본 행 목록과 그 불변 snapshot hash를 함께 남긴다.
#
# 감사 규칙(evaluate_signal_evidence, 감사 스크립트와 공용):
#   모든 진입(종목, 진입일) × 필수 데이터셋에 증거가 1건 이상 있고,
#   행이 있는 증거는 전부 available_at(날짜) <= signal_date < entry_date.
# source_row_id='NONE'은 "그 시점에 볼 수 있는 행이 없었다"는 명시적 증거다.

SIGNAL_EVIDENCE_REQUIREMENTS: Dict[str, Tuple[str, ...]] = {
    "contract_momentum": ("dart_contracts",),
    "earnings_conviction": ("financial_data",),
    "earnings_supply_discovery": ("financial_data",),
    "moonshot_turnaround": ("financial_data",),
    "recovery": ("financial_data",),
    "regime_adaptive": ("financial_data",),
    "se_momentum": ("financial_data",),
    "turnaround": ("financial_data",),
    "golden_cross": ("sector_financial_data", "sector_investor_flow"),
    "sector_focus": ("sector_financial_data", "investor_flow", "price_momentum"),
    "high_profit_compound": ("dart_insider_holdings", "catalyst_disclosure"),
    "composite": ("financial_data", "event_adjustment"),
}

SIGNAL_EVIDENCE_TABLE_DDL = """CREATE TABLE IF NOT EXISTS backtest_signal_input_evidence (
    run_id TEXT NOT NULL, run_hash TEXT NOT NULL, strategy TEXT NOT NULL,
    stock_code TEXT NOT NULL, decision_date TEXT NOT NULL, entry_date TEXT NOT NULL,
    dataset TEXT NOT NULL, evidence_seq INTEGER NOT NULL,
    source_row_id TEXT NOT NULL, source_key TEXT NOT NULL DEFAULT '',
    source_value TEXT, available_at TEXT, availability_basis TEXT,
    source_collected_at TEXT, source_modified_at TEXT,
    snapshot_hash TEXT, snapshot_rows TEXT, params_hash TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY(run_id, stock_code, entry_date, dataset, evidence_seq)
)"""


def _evidence_text(value) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat(sep=" ", timespec="seconds")
    return str(value)


def _release_date_with_basis(year: int, quarter: int, is_annual: bool,
                             stock_code: str = None) -> Tuple[str, str]:
    """_release_date()와 같은 날짜 + 그 근거(actual_disclosure|statutory_estimate)."""
    if stock_code and _DISC_DATES:
        key = (stock_code, year, 4 if is_annual else quarter, 1 if is_annual else 0)
        if key in _DISC_DATES:
            return _DISC_DATES[key], "actual_disclosure"
        if not is_annual and quarter == 4 and (stock_code, year, 4, 1) in _DISC_DATES:
            return _DISC_DATES[(stock_code, year, 4, 1)], "actual_disclosure"
    return _release_date(year, quarter, is_annual, None), "statutory_estimate"


def evidence_item(dataset: str, source_row_id, available_at, *, value=None,
                  source_key: str = "", collected_at=None, modified_at=None,
                  basis: str = None) -> dict:
    """원본 행 하나의 증거. source_row_id=None → 'NONE'(볼 수 있는 행이 없었음)."""
    return {
        "dataset": dataset,
        "source_row_id": "NONE" if source_row_id in (None, "") else str(source_row_id),
        "available_at": _evidence_text(available_at),
        "source_value": value,
        "source_key": source_key or ("no_row_available" if source_row_id in (None, "") else ""),
        "source_collected_at": _evidence_text(collected_at),
        "source_modified_at": _evidence_text(modified_at),
        "availability_basis": basis,
    }


def financial_row_evidence(row_id, stock_code: str, year: int, quarter: int, *,
                           report_type: str = "", role: str = "", value=None,
                           is_annual: bool = False, collected_at=None, modified_at=None,
                           available_at: str = None, dataset: str = "financial_data") -> dict:
    """financial_data(또는 같은 연·분기 키를 쓰는 재무성 테이블) 행 하나의 증거.

    available_at을 넘기지 않으면 엔진과 같은 _release_date() 규칙으로 다시 계산하고,
    실측 공시일인지 법정기한 추정인지(availability_basis)를 함께 남긴다.
    """
    if available_at is None:
        available_at, basis = _release_date_with_basis(int(year), int(quarter), bool(is_annual), stock_code)
    else:
        _, basis = _release_date_with_basis(int(year), int(quarter), bool(is_annual), stock_code)
    tag = "A" if is_annual else f"Q{quarter}"
    return evidence_item(
        dataset, row_id, available_at, basis=basis, value=value,
        source_key=f"{year}{tag}:{report_type or ''}:{role or ''}",
        collected_at=collected_at, modified_at=modified_at,
    )


def evidence_aggregate(dataset: str, rows: list, *, source_key: str = "", value=None,
                       rows_summary=None) -> dict:
    """집계 입력 증거. rows = [{'row_id','available_at','value'?}, ...].

    구성 행 목록과 불변 snapshot hash(행 ID+값+available_at의 정렬 해시)를 남기고,
    available_at은 구성 행 중 가장 늦은 값(=집계가 볼 수 있게 된 시점)이다.
    구성 행이 하나도 없으면 NONE 증거가 된다.
    """
    import hashlib
    norm = sorted(
        (str(r.get("row_id")), _evidence_text(r.get("available_at")) or "",
         json.dumps(r.get("value"), sort_keys=True, default=str, ensure_ascii=False))
        for r in rows or []
    )
    if not norm:
        item = evidence_item(dataset, None, None, value=value,
                             source_key=source_key or "no_row_available")
        item["snapshot_hash"] = None
        item["snapshot_rows"] = []
        return item
    digest = hashlib.sha256(json.dumps(norm, ensure_ascii=False).encode("utf-8")).hexdigest()[:24]
    dated = [a for _, a, _ in norm if a]
    item = evidence_item(dataset, f"snapshot:{digest}", max(dated) if dated else None,
                         value=value, source_key=source_key or f"aggregate:{len(norm)}")
    item["snapshot_hash"] = digest
    # 수천 행짜리 수급 집계는 전체 행 대신 요약(rows_summary)만 저장하고, 해시는 전체 행으로
    # 계산한다 — 같은 DB 상태에서 같은 집계를 다시 뽑으면 해시가 일치해야 한다.
    item["snapshot_rows"] = rows_summary if rows_summary is not None else [
        {"row_id": rid, "available_at": avail or None, "value": json.loads(val)}
        for rid, avail, val in norm
    ]
    if not dated:
        item["available_at"] = None
    return item


def _normalize_entries(trades: list) -> List[Tuple[str, str]]:
    """엔진마다 다른 거래 키(stock_code/code, entry_date/buy_date)를 (종목, 진입일)로 통일."""
    entries = set()
    for t in trades or []:
        if not isinstance(t, dict):
            continue
        code = t.get("stock_code") or t.get("code") or t.get("sc")
        entry = t.get("entry_date") or t.get("buy_date")
        if not entry and isinstance(t.get("entry"), str):
            entry = t.get("entry")  # composite 원장: {"sc","entry"(날짜),"exit"}
        if not entry and str(t.get("action") or "").upper() == "BUY":
            entry = t.get("date")  # sector_focus 원장: {"date","code","action":"BUY"}
        if code and entry:
            entries.add((str(code), str(entry)[:10]))
    return sorted(entries)


def evaluate_signal_evidence(strategy: str, entries: list, evidence_rows: list,
                             required: Tuple[str, ...] = None) -> dict:
    """진입 × 필수 데이터셋 증거 완전성 + available_at <= signal_date 판정(감사 공용).

    evidence_rows: dict(stock_code, entry_date, decision_date, dataset, source_row_id,
    available_at, availability_basis) 목록.
    """
    required = tuple(required if required is not None else SIGNAL_EVIDENCE_REQUIREMENTS.get(strategy, ()))
    by_entry: Dict[Tuple[str, str], list] = {}
    for row in evidence_rows:
        by_entry.setdefault((str(row["stock_code"]), str(row["entry_date"])[:10]), []).append(row)
    missing, late, bad_order, undated = [], [], [], []
    estimated = 0
    for code, entry in entries:
        rows = by_entry.get((code, entry), [])
        have = {r["dataset"] for r in rows}
        for ds in required:
            if ds not in have:
                missing.append([code, entry, ds])
        for r in rows:
            decision = str(r["decision_date"])[:10]
            if not decision < entry:
                bad_order.append([code, entry, decision])
            if r["source_row_id"] == "NONE":
                continue
            avail = r.get("available_at")
            if not avail:
                undated.append([code, entry, r["dataset"], r["source_row_id"]])
            elif str(avail)[:10] > decision:
                late.append([code, entry, r["dataset"], r["source_row_id"], str(avail)[:10], decision])
            if r.get("availability_basis") == "statutory_estimate":
                estimated += 1
    orphan = sorted(set(by_entry) - set(entries))
    passed = bool(required) and not (missing or late or bad_order or undated)
    return {
        "strategy": strategy,
        "required_datasets": list(required),
        "executed_entries": len(entries),
        "evidence_rows": len(evidence_rows),
        "missing_evidence": len(missing),
        "available_after_signal": len(late),
        "decision_not_before_entry": len(bad_order),
        "row_without_available_at": len(undated),
        "statutory_estimate_rows": estimated,
        "orphan_evidence_entries": len(orphan),
        "samples": {
            "missing": missing[:10], "late": late[:10],
            "bad_order": bad_order[:10], "undated": undated[:10],
        },
        # 추정 공시일에 기댄 증거가 있으면 PIT는 approx로만 인정한다(정적감사 DISCLOSURE_DATE_FALLBACK).
        "pit_grade": ("point_in_time_verified" if passed and estimated == 0
                      else "point_in_time_approx" if passed else "unverified"),
        "passed": passed,
    }


class SignalEvidenceLedger:
    """신호 판단 시점의 입력 증거 묶음을 모았다가 실제 진입 거래에만 연결해 저장한다.

    엔진은 매수 대기열에 넣는 순간 note(code, signal_date, items)를 호출한다.
    persist()는 trades에서 (종목, 진입일)을 도출하고, 각 진입보다 앞선 가장 최근
    note를 그 진입의 신호로 연결한다(D 신호 → D+1 체결). 체결 로직을 건드리지 않으므로
    증거 기록이 수익률을 바꾸지 않는다.
    """

    def __init__(self, strategy: str, signal_params: dict = None):
        self.strategy = strategy
        self.signal_params = dict(signal_params or {})
        self._notes: Dict[str, List[Tuple[str, list]]] = {}

    def note(self, stock_code: str, signal_date: str, items: list) -> None:
        self._notes.setdefault(str(stock_code), []).append((str(signal_date)[:10], list(items)))

    def _signal_for(self, code: str, entry: str):
        best = None
        for decision, items in self._notes.get(code, ()):
            if decision < entry and (best is None or decision >= best[0]):
                best = (decision, items)
        return best

    def rows_for(self, trades: list) -> Tuple[list, list]:
        entries = _normalize_entries(trades)
        rows = []
        for code, entry in entries:
            found = self._signal_for(code, entry)
            if not found:
                continue
            decision, items = found
            seq_by_ds: Dict[str, int] = {}
            for item in items:
                ds = item["dataset"]
                seq_by_ds[ds] = seq_by_ds.get(ds, 0) + 1
                rows.append({**item, "stock_code": code, "entry_date": entry,
                             "decision_date": decision, "evidence_seq": seq_by_ds[ds]})
        return entries, rows

    def persist(self, run_id: str, trades: list) -> Optional[dict]:
        import hashlib
        try:
            from run_registry import register_artifact
            entries, rows = self.rows_for(trades)
            verdict = evaluate_signal_evidence(self.strategy, entries, rows)
            if _bt_file_sink_dir():
                verdict["signal_params"] = self.signal_params
                verdict["file_sink_only"] = True
                _bt_sink_write(f"signal_evidence_{run_id}.json", verdict)
                return verdict
            conn = connect_primary_db(timeout=120)
            conn.execute(SIGNAL_EVIDENCE_TABLE_DDL)
            spec = conn.execute(
                "SELECT run_hash, parameter_json FROM backtest_run_specs WHERE run_id=?", (run_id,)
            ).fetchone()
            if not spec or not spec[0]:
                conn.close()
                return verdict
            run_hash = str(spec[0])
            params_hash = hashlib.sha256(str(spec[1] or "").encode("utf-8")).hexdigest()[:16]
            conn.execute("DELETE FROM backtest_signal_input_evidence WHERE run_id=?", (run_id,))
            now = datetime.now().isoformat(timespec="seconds")
            for r in rows:
                conn.execute("""INSERT INTO backtest_signal_input_evidence
                    (run_id,run_hash,strategy,stock_code,decision_date,entry_date,dataset,evidence_seq,
                     source_row_id,source_key,source_value,available_at,availability_basis,
                     source_collected_at,source_modified_at,snapshot_hash,snapshot_rows,params_hash,created_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
                    run_id, run_hash, self.strategy, r["stock_code"], r["decision_date"],
                    r["entry_date"], r["dataset"], r["evidence_seq"], r["source_row_id"],
                    r.get("source_key") or "",
                    json.dumps(r.get("source_value"), ensure_ascii=False, default=str),
                    r.get("available_at"), r.get("availability_basis"),
                    r.get("source_collected_at"), r.get("source_modified_at"),
                    r.get("snapshot_hash"),
                    json.dumps(r.get("snapshot_rows"), ensure_ascii=False, default=str)
                    if r.get("snapshot_rows") is not None else None,
                    params_hash, now,
                ))
            conn.commit()
            conn.close()
            verdict["signal_params"] = self.signal_params
            verdict["params_hash"] = params_hash
            verdict["policy"] = ("every executed entry x required dataset has persisted source rows "
                                 "and every available_at <= signal_date < entry_date")
            register_artifact(run_hash, "data_availability", verdict["passed"], verdict)
            return verdict
        except Exception as _e:
            logger.warning(f"[signal_evidence] 기록 실패 {run_id}: {_e}")
            return None


# ══════════════════════════════════════════════════════════════
#  거래비용 표준 모델 (V1~V10 + 텐버거 공통 적용)
# ══════════════════════════════════════════════════════════════


FEE_PER_LEG = 0.00015   # 수수료 편도 0.015% (HTS 기준)
# 한국예탁결제원/국세청 증권거래세 법정세율의 연도별 유가증권시장·코스닥
# 합산 유효세율. 시장별 농어촌특별세 차이는 다음 비용모델 단계에서 분리한다.
SELL_TAX_BY_YEAR = {2020: 0.00250, 2021: 0.00230, 2022: 0.00230,
                    2023: 0.00200, 2024: 0.00180, 2025: 0.00150,
                    2026: 0.00150}
SELL_TAX = SELL_TAX_BY_YEAR[2026]
# 슬리피지: 시총(억원) 기준 차등 (호가 스프레드 + 시장충격)
_SLIP_TIERS = [
    (10_000, 0.001),   # 1조+  → 0.1%
    ( 1_000, 0.002),   # 1000억~1조 → 0.2%
    (   100, 0.004),   # 100~1000억 → 0.4%
    (     0, 0.008),   # <100억 → 0.8%
]


PARTICIPATION_SLIPPAGE_K = 0.0005  # 참여율 100%p당 5bp; 시장충격의 보수적 최소항


def _tx_cost(mkt_cap_억: float, trade_date: str | None = None,
             participation_ratio: float = 0.0) -> tuple:
    """(매수비용율, 매도비용율) 반환.

    기본 슬리피지는 시총 구간별로 두고, 주문금액/당일 거래대금 비율에
    비례하는 시장충격 최소항을 추가한다. 이 비율은 realism_off에서 0으로
    전달되어 비용 모델 전체가 비활성화된다.
    """
    slip = next(r for thr, r in _SLIP_TIERS if mkt_cap_억 >= thr)
    slip += max(float(participation_ratio or 0.0), 0.0) * PARTICIPATION_SLIPPAGE_K
    year = int(str(trade_date)[:4]) if trade_date else 2026
    tax = SELL_TAX_BY_YEAR.get(year, SELL_TAX)
    return FEE_PER_LEG + slip, FEE_PER_LEG + tax + slip


PRICE_LIMIT_UP = 0.295
PRICE_LIMIT_DOWN = -0.295
MAX_PARTICIPATION = 0.10


def execution_constraints(sd: dict, index: int, side: str, previous_close: float | None = None) -> dict:
    """가격제한·정지·정리매매·참여율 계약을 계산한다(무쓰기)."""
    def _at(*keys, default=None):
        for key in keys:
            values = sd.get(key)
            if values is not None and index < len(values):
                return values[index]
        return default
    volume = float(_at("volumes", "v", default=0) or 0)
    op = _at("opens", "o")
    high = _at("highs", "h")
    low = _at("lows", "lo")
    close = _at("prices", "c")
    if sd.get("buy_allowed") is False or sd.get("status") == "LIQUIDATION_TRADING":
        return {"allowed": False, "reason": "LIQUIDATION_TRADING"}
    if volume <= 0 and all(v in (None, 0, 0.0) for v in (op, high, low)):
        return {"allowed": False, "reason": "HALT_OR_NO_TRADE"}
    if previous_close and op and op > 0:
        change = op / previous_close - 1.0
        if side == "buy" and change >= PRICE_LIMIT_UP - 1e-9:
            return {"allowed": False, "reason": "LIMIT_UP_BUY"}
        if side == "sell" and change <= PRICE_LIMIT_DOWN + 1e-9:
            return {"allowed": False, "reason": "LIMIT_DOWN_SELL"}
    notional = max(float(op or close or 0), 0.0) * volume * MAX_PARTICIPATION
    return {"allowed": True, "max_notional": notional, "reason": None}


def common_execute_order(sd: dict, index: int, side: str,
                         previous_close: float | None = None,
                         realism_off: bool = False, *, price_limit: bool = True,
                         halt: bool = True, participation: bool = True,
                         costs: bool = True, execution_stats: dict | None = None,
                         execution_contract: bool = False, requested_qty: int | None = None,
                         trade_date: str | None = None, mkt_cap_억: float = 500,
                         raw_bar: dict | None = None,
                         price_scale: float = 1.0) -> dict:
    """공통 pending 주문 executor. realism_off는 기준선 재현 전용이다."""
    # All BT-FIX wrappers share this boundary, including legacy strategies that
    # do not expose execution_contract in their Python signature.
    try:
        from btfix_engine_boundary import current as _btfix_current
        if _btfix_current():
            execution_contract = True
            price_limit = True
            halt = True
            participation = True
            costs = True
    except ImportError:
        pass
    stats = execution_stats
    if stats is not None:
        stats.setdefault("blocked", {"LIMIT_UP_BUY": 0, "LIMIT_DOWN_SELL": 0,
                                      "HALT_OR_NO_TRADE": 0, "LIQUIDATION_TRADING": 0,
                                      "PARTICIPATION": 0})
        stats.setdefault("deferred", 0)
    if realism_off:
        prices = sd.get("c", sd.get("prices", []))
        opens = sd.get("o", sd.get("opens", []))
        price = opens[index] if index < len(opens) else None
        return {"filled": price is not None and price > 0, "price": price,
                "max_notional": None, "reason": None}
    if execution_contract:
        from btfix_p1_5 import DEFAULT_CONTRACT, fill_order
        values = raw_bar or {
            "open": (sd.get("o", sd.get("opens", []))[index]
                     if index < len(sd.get("o", sd.get("opens", []))) else None),
            "close": (sd.get("c", sd.get("prices", []))[index]
                      if index < len(sd.get("c", sd.get("prices", []))) else None),
            "volume": (sd.get("v", sd.get("volumes", []))[index]
                       if index < len(sd.get("v", sd.get("volumes", []))) else 0),
            "status": sd.get("status"),
        }
        result = fill_order(values, day=trade_date or "2026-01-01", side=side,
                            previous_close=previous_close, requested_qty=requested_qty,
                            mkt_cap_억=mkt_cap_억, contract=DEFAULT_CONTRACT)
        result["raw_price"] = result.get("price")
        result["price"] = (result["price"] * price_scale
                            if result.get("price") is not None else None)
        result["max_notional"] = (result.get("max_quantity", 0) * result.get("raw_price", 0)
                                  if result.get("raw_price") else None)
        if not result.get("filled") and stats is not None:
            reason = result.get("reason") or "PARTICIPATION"
            stats["blocked"][reason] = stats["blocked"].get(reason, 0) + 1
            stats["deferred"] += 1
        return result
    constraints = execution_constraints(sd, index, side, previous_close) if (price_limit or halt or participation) else {
        "allowed": True, "max_notional": None, "reason": None}
    if constraints["allowed"] and not price_limit:
        constraints = {**constraints, "reason": None}
    if halt and not constraints["allowed"] and constraints["reason"] in ("HALT_OR_NO_TRADE", "LIQUIDATION_TRADING"):
        if stats is not None:
            stats["blocked"][constraints["reason"]] = stats["blocked"].get(constraints["reason"], 0) + 1
            stats["deferred"] += 1
        return {"filled": False, "price": None, **constraints}
    if price_limit and not constraints["allowed"] and constraints["reason"] in ("LIMIT_UP_BUY", "LIMIT_DOWN_SELL"):
        if stats is not None:
            stats["blocked"][constraints["reason"]] = stats["blocked"].get(constraints["reason"], 0) + 1
            stats["deferred"] += 1
        return {"filled": False, "price": None, **constraints}
    if not price_limit and constraints["reason"] in ("LIMIT_UP_BUY", "LIMIT_DOWN_SELL"):
        constraints["allowed"] = True
    if not halt and constraints["reason"] in ("HALT_OR_NO_TRADE", "LIQUIDATION_TRADING"):
        constraints["allowed"] = True
    if not participation:
        constraints["max_notional"] = None
    if not constraints["allowed"]:
        if stats is not None:
            stats["blocked"]["PARTICIPATION"] += 1
            stats["deferred"] += 1
        return {"filled": False, "price": None, **constraints}
    opens = sd.get("o", sd.get("opens", []))
    price = opens[index] if index < len(opens) else None
    if price is None or price <= 0:
        return {"filled": False, "price": None,
                "max_notional": constraints.get("max_notional"), "reason": "OPEN_MISSING"}
    return {"filled": True, "price": float(price),
            "max_notional": constraints.get("max_notional"), "reason": None}


def universe_allows_day(code: str | None = None, trade_date: str | None = None,
                        *, listed_date: str | None = None,
                        security_interval: tuple[str, str | None] | None = None) -> bool:
    """PIT 유니버스의 최소 공통 게이트."""
    if trade_date is None:
        return False
    day = str(trade_date)[:10]
    if listed_date and day < str(listed_date)[:10]:
        return False
    if security_interval:
        start, end = security_interval
        if start and day < str(start)[:10]:
            return False
        if end and day >= str(end)[:10]:
            return False
    return True



def _load_pit_shares_history(conn, stock_codes: list) -> dict:
    """2026-08-25: stock_price_daily.shares(발행주식수, 2020-01~현재 3,111종목 커버)를
    종목별 (일자, 주식수) 시계열로 로드한다. 이 값 × 해당일 종가로 "그 시점 실제
    시가총액"을 계산할 수 있어, stock_universe.market_cap(오늘 시점 고정값)을 과거
    구간 필터에 쓰던 룩어헤드 편향(asof_approx/current 등급의 근본 원인)을 해소할
    수 있다. 아직 실제 전략에 배선되지 않은 재사용 헬퍼 — _pit_market_cap()과 함께
    개별 전략에 붙일 때는 반드시 재검증 후 격리 적용할 것(turnaround/regime_adaptive
    조정계수 작업과 동일한 방식 — 한 곳에 배선하고 다른 전략 영향 없음을 확인).
    반환: {stock_code: [(date_str, shares), ...] 날짜 오름차순}
    """
    if not stock_codes:
        return {}
    out: dict = {}
    placeholders = ",".join("?" for _ in stock_codes)
    rows = conn.execute(
        f"""SELECT stock_code, bas_dt, shares FROM stock_price_daily
            WHERE stock_code IN ({placeholders}) AND shares IS NOT NULL AND shares > 0
            ORDER BY stock_code, bas_dt""",
        list(stock_codes),
    ).fetchall()
    for code, bas_dt, shares in rows:
        d = str(bas_dt)
        iso = f"{d[:4]}-{d[4:6]}-{d[6:8]}" if len(d) == 8 else d
        out.setdefault(code, []).append((iso, float(shares)))
    return out




def _pit_market_cap_억(shares_history: dict, stock_code: str, date_str: str, close_price: float) -> float | None:
    """date_str 시점 기준 가장 최근 발행주식수 × 그날 종가로 실제 시가총액(억원)을 계산.
    해당 종목의 발행주식수 이력이 아예 없으면 None(호출측에서 fallback 처리)."""
    events = shares_history.get(stock_code)
    if not events or close_price <= 0:
        return None
    shares = None
    for edate, sh in events:
        if edate <= date_str:
            shares = sh
        else:
            break
    if shares is None:
        return None
    return round(shares * close_price / 1e8, 2)  # 원 -> 억원




def _load_corp_action_factors(conn, stock_codes: list, data_asof_ts: str = None) -> dict:
    """2026-08-23: corporate_action_events에서 확정(factor_confirmed)된 조정계수를
    종목별로 미리 로드. 특정 전략(turnaround/regime_adaptive/composite)의 보유기간이
    유상증자·감자 등 확인된 기업행위를 가로지를 때, 원시 종가 비율 대신 이 계수로
    진입가를 보정해 진짜 수익률을 계산하기 위함. 다른 전략은 이 함수를 호출하지
    않으므로 기존 결과에 영향 없음.

    2026-09-04: adjustment_status는 매일 00:10 "기업행위조정계수후속확정" 잡이
    review_required→factor_confirmed로 계속 승격시키는 살아있는 값이라, data_asof_ts
    없이 호출하면 같은 과거 구간을 재실행해도 실행 시점마다 다른 확정 집합을 읽어
    거래건수·손익이 흔들린다(회귀검증 재현성 붕괴의 실제 원인). data_asof_ts를
    'YYYY-MM-DD HH:MM:SS' 형식으로 주면 그 시각까지 확정된 계수만 사용해 재실행해도
    항상 동일한 결과를 보장한다. None(기본값)이면 기존과 동일하게 항상 최신 확정
    상태를 사용 — 라이브 대시보드 동작은 변경 없음.

    반환: {stock_code: [(event_date_str, backward_price_factor), ...] (날짜 오름차순)}
    """
    if not stock_codes:
        return {}
    out: dict = {}
    placeholders = ",".join("?" for _ in stock_codes)
    asof_clause = " AND updated_at <= ?" if data_asof_ts else ""
    params = list(stock_codes) + ([data_asof_ts] if data_asof_ts else [])
    # 2026-09-24: 권리락이 없는 유상증자(제3자배정·일반공모)는 가격 조정 대상이 아니다 — corporate_action_no_price_effect
    # 등재 이벤트는 제외(이벤트 ±1일 가격단절 9.4% ≈ 무작위 7.4%로 실증, 계수 평균 0.839라 진입가 보정 왜곡이 컸음).
    if not _bt_file_sink_dir():
        conn.execute("CREATE TABLE IF NOT EXISTS corporate_action_no_price_effect (event_id BIGINT PRIMARY KEY, stock_code TEXT, "
                     "event_date TEXT, method TEXT, reason TEXT, evidence_rcept_no TEXT, classified_at TEXT)")
    rows = conn.execute(
        f"""SELECT stock_code, event_date, backward_price_factor, source, confidence, id
            FROM corporate_action_events
            WHERE stock_code IN ({placeholders})
              AND adjustment_status='factor_confirmed'
              AND backward_price_factor IS NOT NULL
              AND NOT EXISTS (SELECT 1 FROM corporate_action_no_price_effect x WHERE x.event_id=corporate_action_events.id)
              {asof_clause}""",
        params,
    ).fetchall()
    # 2026-09-24: 같은 사건의 계수가 이중·다중 적용되고 있었다 — stock_price_daily_adjusted_v와 같은 규칙:
    # (1) 유상증자 정정공시마다 동일 계수가 날짜만 달리 확정된 경우(62종목 277쌍, 예 001140 0.7905×7회
    #     → 누적 0.19): 60일 안에 같은 계수가 뒤에 또 있으면 앞 건 제외(가장 늦은 건 유지).
    # (2) 같은 날 같은 방향(희석<1/병합>1) 사건이 여러 파이프라인에서 각각 확정된 경우(40건, 예 002630
    #     2020-09-04 0.914 두 번): DART 출처 우선 → confidence 높은 순으로 1건.
    from datetime import date as _date
    evs = []
    for code, edate, factor, source, conf, rid in rows:
        f = float(factor)
        if f > 0:
            evs.append((code, str(edate)[:10], f, source, conf, rid or 0))
    # 2026-12-27: KRX 기준가 배율과 맞지 않는 계수(원자료 공백 잔존·소각·제3자배정·신주상장일)는 적용하지 않는다.
    from price_factor_check import verified
    evs = verified(conn, evs)
    by_code: dict = {}
    for ev in evs:
        by_code.setdefault(ev[0], []).append(ev)
    kept = []
    for code, lst in by_code.items():
        for e in lst:
            d_e = _date.fromisoformat(e[1])
            superseded = any(
                l is not e and abs(l[2] - e[2]) <= 1e-6 * e[2]
                and (l[1] > e[1] or (l[1] == e[1] and l[5] > e[5]))
                and (_date.fromisoformat(l[1]) - d_e).days <= 60
                for l in lst
            )
            if not superseded:
                kept.append(e)
    best: dict = {}
    for code, edate, f, source, conf, rid in kept:
        key = (code, edate, f > 1)
        rank = (0 if str(source or "").startswith("DART") else 1, -float(conf or 0), rid or 0)
        if key not in best or rank < best[key][0]:
            best[key] = (rank, f)
    for (code, edate, _), (_, f) in best.items():
        out.setdefault(code, []).append((edate, f))
    for code in out:
        out[code].sort(key=lambda x: x[0])
    return out




def _load_jump_aligned_corp_factors(conn, stock_codes: list) -> dict:
    """가격 단절이 실제로 관측된 날(price_jump_audit confirmed_corporate_action)과 같은 날짜의
    확정 계수만 로드한다 — {code: [(event_date, factor), ...]} (2026-09-28).

    _load_corp_action_factors()는 확정 계수를 모두 읽어, 가격이 이미 수정주가로 이어진 구간의
    계수까지 적용할 위험이 있다. 보유 포지션 재기준(_rebase_positions_for_corp_actions)은
    감사 스크립트가 "확정 기업행위로 설명된다"고 인정하는 것과 같은 기준만 쓴다
    (scripts/rerun_selected_after_price_repair._price_integrity와 동일한 날짜 일치 규칙).
    """
    if not stock_codes:
        return {}
    out: dict = {}
    codes = sorted(set(stock_codes))
    for start in range(0, len(codes), 500):
        chunk = codes[start:start + 500]
        ph = ",".join("?" * len(chunk))
        rows = conn.execute(
            f"""SELECT a.stock_code, a.event_date, a.price_ratio, e.backward_price_factor
                FROM price_jump_audit a
                JOIN corporate_action_events e
                  ON e.stock_code=a.stock_code AND e.event_date=a.event_date
                 AND e.adjustment_status='factor_confirmed' AND e.backward_price_factor IS NOT NULL
                WHERE a.classification='confirmed_corporate_action' AND a.stock_code IN ({ph})""",
            chunk,
        ).fetchall()
        best: dict = {}
        for code, edate, ratio, factor in rows:
            f = float(factor)
            if f <= 0:
                continue
            key = (str(code), str(edate)[:10])
            dist = abs(f - float(ratio)) if ratio else 0.0
            if key not in best or dist < best[key][0]:
                best[key] = (dist, f)
        for (code, edate), (_, f) in best.items():
            out.setdefault(code, []).append((edate, f))
    for code in out:
        out[code].sort()
    return out


# Stock_Strategy W1(REVIEW_PLAN §1-4, D12 ② 사용자 승인): 계수를 알 수 없는 가격 단절의 분류.
# `quarantined_basis`는 '구조 안전 점검' 표시일 뿐 단절이 아니다(§6-2 #1: 4,311건 중 4,303건 ±15% 이내) — 제외.
# 그 밖의 단절(분류 무관)은 아래 가격제한폭 규칙이 잡는다(§6-2 #2·#3).
UNRESOLVED_BREAK_CLASSES = (
    "corporate_action_pending_confirmation", "unresolved_active_common",
    "corporate_action_or_delisting_nearby", "corporate_action_share_count_evidence",
)
INDICATOR_MAX_WINDOW = 252   # 신호 지표(52주 고점 등)의 최대 창(거래일)


# W2(Stock_Strategy): 공용 일반 엔진이 조정 가격 로더를 쓰는지. 기본 False(기존 결과 불변) — 비교 실행 스크립트가 켠다.
# 분포 측정 스크립트용: 스레드별로 선택 순서를 강제('code'|'score'|'random:N'). 평소 None.
SELECTION_ORDER_OVERRIDE: "contextvars.ContextVar" = contextvars.ContextVar('selection_order_override', default=None)
ADJUSTED_PRICES_DEFAULT = False


def _resolve_selection_order(selection_order: str = None, default: str = "score") -> str:
    order = selection_order or SELECTION_ORDER_OVERRIDE.get() or default
    if order == "code" or order == "score" or str(order).startswith("random:"):
        return str(order)
    raise ValueError(f"unsupported selection_order: {order}")


def _sort_selection_candidates(candidates: list, selection_order: str, day: str) -> list:
    """
    Sort buy candidates for D17/W5 selection-order tests.
    Candidate tuples must start with (stock_code, primary_score, secondary_score, ...).
    """
    if selection_order == "score":
        return sorted(candidates, key=lambda x: (-float(x[1]), -float(x[2]), str(x[0])))
    if selection_order.startswith("random:"):
        ordered = sorted(candidates, key=lambda x: str(x[0]))
        random.Random(f"{selection_order}:{day}").shuffle(ordered)
        return ordered
    return sorted(candidates, key=lambda x: str(x[0]))


PRICE_LIMIT_CHANGE_DATE = "2015-06-15"   # 이전 ±15%, 이후 ±30%
HALT_GAP_CALENDAR_DAYS = 7                # 직전 행과 이만큼 이상 떨어지면 거래정지 후 재개로 본다(재개일 기준가 재평가 = 실제 손익)


def _price_limit(day: str) -> float:
    return 0.15 if day < PRICE_LIMIT_CHANGE_DATE else 0.30


IDENTITY_GAP_CALENDAR_DAYS = 60           # 이만큼 이상 공백이면 같은 종목코드를 다른 회사가 다시 쓴 것일 수 있어 무조건 단절(§7-2 A)


QUALITY_DAY_CLASSES = ("quarantined_basis", "coverage_gap", "coverage_gap_reviewed", "non_equity_symbol")   # 그날 하루만 진입 금지
PRICE_RELATED_EVENT_TYPES = (
    "bonus_issue", "stock_split", "reverse_split", "stock_merge_or_reduction", "capital_reduction",
    "reduction_or_cancellation", "company_split", "merger", "share_exchange", "stock_split_and_merger",
)
SHARE_CHANGE_TOLERANCE = 0.05   # 상장주식 수가 이만큼 넘게 바뀌면 기업행위성(가격 단절의 원인)으로 본다


# §26-2 ③: 신호일 기준 과거 행 수(오늘 포함) 최소값 — 전략이 쓰는 가장 긴 지표 창. 목록에 없으면 60.
MIN_HISTORY_ROWS_DEFAULT = 60
MIN_HISTORY_ROWS = {
    '_is_buy_v1': 120,               # MA120(없으면 필터 생략되므로 짧은 이력이 느슨해짐)·52주 위치
    '_is_buy_value': 60,             # MA60
    '_is_buy_v2': 60,                # MA60
    '_is_buy_v5': 120,               # MA120
    '_is_buy_v10': 61,               # MA60 + 직전 종가
    '_is_buy_v11': 252,              # 52주 고점·저점(252행)
    '_is_buy_hidden_rev': 253,       # 52주 고저(i-252..i)·MA120
    '_is_buy_minervini': 252,        # MA200(+20일 전 MA200은 220행)·52주
    '_is_buy_peg_standalone': 60,    # MA60
}
DELISTING_CONFIRM_DAYS = 10    # §26-2 ②: 마지막 가격일과 마스터 종료일 차이가 이 일수 이내여야 '폐지 청산'
LIQUIDATION_WINDOW_ROWS = 8   # 상장폐지 직전 정리매매(보통 7거래일 + 재개일) — 가격제한폭이 없어 큰 변동이 실제 손익이다

def _limit_breaks(dates: list, adj_close: list, status_changes: tuple = (), volumes: list = None,
                  shares_at=None, stats: dict = None, exempt_from: str = None) -> list:
    """조정 후 직전 거래일 대비 변동이 그날 가격제한폭(+반올림 여유 0.5%)을 넘는 날 — 시장 움직임으로 불가능한 단절.

    (가) 기업행위성 = 단절로 본다: 정지 없이 한도 초과 / 정지(직전 거래량 0 또는 7일 이상 공백) 뒤라도 상장주식 수가 바뀜 /
        공백 ≥365일(같은 코드를 다른 회사가 쓴 경우) / 공백 7~59일에 가격 관련 기업행위·상장 구분 변경.
    (나) 실제 가격 변동 = 단절 아님(재개일 가격으로 실제 손익, REVIEW_PLAN §8-1 #2): 정지 뒤(직전 거래량 0 또는 7일 이상 공백)
        한도를 넘었지만 상장주식 수가 안 바뀜.
    `shares_at(date)->float|None`(그 날의 상장주식 수), `volumes`(raw 거래량)가 없으면 정지 판단은 공백 일수만 쓴다.
    """
    from datetime import date as _d
    out = []
    for k in range(1, len(dates)):
        if adj_close[k - 1] <= 0:
            continue
        try:
            gap = (_d.fromisoformat(dates[k]) - _d.fromisoformat(dates[k - 1])).days
        except ValueError:
            gap = 0
        halted = gap >= HALT_GAP_CALENDAR_DAYS or (volumes is not None and (volumes[k - 1] or 0) <= 0)
        changed = None
        if shares_at is not None:
            s0, s1 = shares_at(dates[k - 1]), shares_at(dates[k])
            changed = None if not s0 or not s1 else abs(s1 / s0 - 1) > SHARE_CHANGE_TOLERANCE
        if gap >= IDENTITY_GAP_CALENDAR_DAYS:
            if gap >= 365 or changed is not False:
                out.append(dates[k])
            continue
        r = adj_close[k] / adj_close[k - 1]
        lim = _price_limit(dates[k])
        if 1 - lim - 0.005 <= r <= 1 + lim + 0.005:
            continue
        if exempt_from and dates[k] >= exempt_from:
            continue          # 정리매매 구간: 가격제한폭 없음 → 한도 초과는 단절이 아니라 실제 손익
        if halted:
            if changed is True or any(dates[k - 1] < d <= dates[k] for d in status_changes):
                out.append(dates[k])
            elif changed is None and shares_at is not None:
                out.append(dates[k])        # 주식 수를 알 수 없으면 가짜 손익을 피하려고 단절 처리
                if stats is not None:       # 실제 폭락이 숨겨질 수 있는 건 — 데이터(security_share_history) 보강 대상
                    stats["share_unknown_breaks"] = stats.get("share_unknown_breaks", 0) + 1
            continue                        # 정지 뒤 주식 수 불변 → 실제 손익
        out.append(dates[k])
    return out


PROVISIONAL_DATE_CUT_RATIO = 0.5   # 그날 가격 행 중 잠정 비율이 이 이상이면 날짜째 제외(REVIEW_PLAN §25-2 ①)


def _provisional_dates(conn):
    """잠정 표시 날짜별 (표시 행 수, 그날 price_history 행 수). PG가 아니거나 표가 없으면 None(호출자 트랜잭션을 건드리지 않음)."""
    if not hasattr(conn, "_connection"):
        return None   # SQLite(테스트·레거시) 연결 — 잠정 표시 표 없음
    # 표가 없어도 오류가 나지 않게(오류 → 호출자 트랜잭션 중단·롤백 위험) 존재 확인 먼저
    if not conn.execute("SELECT to_regclass('price_provisional_rows')").fetchone()[0]:
        return None
    return {str(d)[:10]: (int(n), int(t or 0)) for d, n, t in conn.execute(
        "SELECT m.date, COUNT(*), (SELECT COUNT(*) FROM price_history p WHERE p.date=m.date) "
        "FROM price_provisional_rows m GROUP BY m.date").fetchall()}


def _with_conn(conn, fn, default):
    own = conn is None
    try:
        if own:
            conn = connect_primary_db(timeout=30, readonly=True)
        return fn(conn)
    except Exception:
        return default
    finally:
        if own and conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def confirmed_end_date(end, conn=None):
    """연구 경로는 KRX 확정 가격만 — 잠정 표시가 '그날 대부분'인 가장 이른 날짜 전날로 end를 자른다(2026-10-07, REVIEW_PLAN §23-2 ②·§25-2 ①).

    당일 가격은 장중 매분(`crud.bulk_insert_price_history`)·18시 KIS 저장분 모두 잠정이고, KRX 공식 종가가 들어오면
    `scripts/ops/check_price_vs_krx_daily.py`가 교체한다(`price_provisional_rows`, FINANCIAL §5 실패 27).
    날짜 컷은 그날 가격 행의 `PROVISIONAL_DATE_CUT_RATIO`(50%) 이상이 잠정인 날만 — KRX 일별에 끝내 없는 행(ETN·일부 ETF·정지 종목)이
    몇 줄 남아도 모든 백테스트가 그 날짜 앞에서 멈추지 않게 한다. 남은 개별 행은 `provisional_rows`로 그 행만 뺀다.
    표가 없거나 조회 실패면 end 그대로(실패해도 백테스트는 계속).
    """
    if not end:
        return end
    raw = str(end)
    iso = f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}" if len(raw) == 8 and raw.isdigit() else raw[:10]
    if conn is not None and not hasattr(conn, "_connection"):
        return end
    dates = _with_conn(conn, _provisional_dates, None)
    if not dates:
        return end
    cut_dates = sorted(d for d, (n, t) in dates.items() if t and n / t >= PROVISIONAL_DATE_CUT_RATIO)
    first = cut_dates[0] if cut_dates else None
    if not first or iso < first:
        return end
    cut = (datetime.strptime(first, "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")
    logger.warning("[확정가격] end %s → %s (잠정 가격 %s 이후 제외 — KRX 공식값 수신 전)", iso, cut, first)
    return cut.replace("-", "") if len(raw) == 8 and raw.isdigit() else cut


_REQ_END_COL_OK = False


def record_requested_end(run_id, requested_end, actual_end=None):
    """run 기록에 요청 end를 남긴다 — `backtest_runs.end_date`는 실제(잠정 컷 뒤) end, `requested_end_date`는 요청값(REVIEW_PLAN §25-2 ②).

    라우트 → 래퍼 → 엔진 순서로 end가 전달되며 앞에서 이미 잘린 값이 뒤로 넘어간다. 그래서 '요청 ≠ 실제'를 본 호출자(원래 요청을
    아는 쪽)만 덮어쓰고, 요청 = 실제인 호출자는 비어 있을 때만 채운다 — 스레드 실행 순서와 상관없이 원래 요청이 남는다.
    실패해도 백테스트는 계속."""
    global _REQ_END_COL_OK
    if not run_id or not requested_end or not IS_POSTGRES:
        return
    if _bt_file_sink_dir():
        _bt_sink_write(f"requested_end_{run_id}.json", {
            "run_id": run_id, "requested_end": str(requested_end),
            "actual_end": str(actual_end) if actual_end is not None else None,
            "file_sink_only": True,
        })
        return
    try:
        conn = connect_primary_db(timeout=30)
        try:
            if not _REQ_END_COL_OK:
                if not conn.execute("SELECT 1 FROM information_schema.columns WHERE table_name='backtest_runs' "
                                    "AND column_name='requested_end_date'").fetchone():
                    conn.execute("ALTER TABLE backtest_runs ADD COLUMN IF NOT EXISTS requested_end_date TEXT")
                _REQ_END_COL_OK = True
            overwrite = actual_end is not None and str(actual_end) != str(requested_end)
            sql = ("UPDATE backtest_runs SET requested_end_date=? WHERE run_id=?" if overwrite else
                   "UPDATE backtest_runs SET requested_end_date=COALESCE(requested_end_date, ?) WHERE run_id=?")
            conn.execute(sql, (str(requested_end), run_id))
            conn.commit()
        finally:
            conn.close()
    except Exception:
        logger.exception("[확정가격] requested_end_date 기록 실패 run=%s (비치명적)", run_id)


def with_confirmed_end(fn):
    """전략 실행 함수 공용 진입점 — end_date를 `confirmed_end_date`로 자르고 요청 end를 run 기록에 남긴다(REVIEW_PLAN §25-2 ④).

    전략 30개가 자체 `price_history` 조회를 써서 로더 쪽 보호가 닿지 않는다. `backtest.py`가 재내보내는 `run_backtest*` 전부에
    씌우므로 `import backtest` 경유(라우트·rerun 스크립트 `getattr(bt, ...)`)는 모두 확정 가격만 쓴다.
    `backtest_strategies.*`를 직접 import하는 스크립트는 보호 밖 — 새 재실행 스크립트는 `backtest` 경유 필수(테스트로 강제)."""
    import functools

    @functools.wraps(fn)
    def _wrapped(start_date, end_date, *args, **kwargs):
        actual = confirmed_end_date(end_date)
        rid = kwargs.get("run_id")
        if rid:
            record_requested_end(rid, end_date, actual)
        out = fn(start_date, actual, *args, **kwargs)
        if not rid and isinstance(out, str):
            record_requested_end(out, end_date, actual)
        return out
    _wrapped.__confirmed_end__ = True
    return _wrapped


def provisional_rows(conn, start, end) -> set:
    """날짜 컷에 걸리지 않은 잠정 행 {(종목, 'YYYY-MM-DD')} — 로더가 그 행만 결측 처리한다(REVIEW_PLAN §25-2 ①(b)).

    2거래일 넘게 남는 행은 `check_price_vs_krx_daily.py`의 '오래 남은 표시' 알림이 잡는다(§19-2)."""
    if conn is not None and not hasattr(conn, "_connection"):
        return set()
    s_iso = str(start)[:10] if "-" in str(start) else f"{str(start)[:4]}-{str(start)[4:6]}-{str(start)[6:8]}"
    e_iso = str(end)[:10] if "-" in str(end) else f"{str(end)[:4]}-{str(end)[4:6]}-{str(end)[6:8]}"

    def _q(c):
        if not c.execute("SELECT to_regclass('price_provisional_rows')").fetchone()[0]:
            return set()
        return {(str(a), str(b)[:10]) for a, b in c.execute(
            "SELECT stock_code, date FROM price_provisional_rows WHERE date>=? AND date<=?", (s_iso, e_iso)).fetchall()}
    out = _with_conn(conn, _q, set())
    if out:
        logger.warning("[확정가격] %s~%s 잠정 개별 행 %d건 제외(KRX 공식값 없음)", s_iso, e_iso, len(out))
    return out


def load_adjusted_prices(conn, stock_codes: list, start: str, end: str,
                         excluded_classes: tuple = UNRESOLVED_BREAK_CLASSES,
                         window: int = INDICATOR_MAX_WINDOW,
                         pit_universe_intervals: Dict[str, list] | None = None) -> dict:
    """원주가를 확정 기업행위 계수로 후진 조정한 일봉 + 계수 미확정 단절 구간 — 신호와 손익이 같은 시계열을 쓰게 한다.

    반환 {code: {dates, open, high, low, close, volume, raw_close, adj_factor, breaks, excluded_ranges}}
      - 조정: 사건일 **이전** 가격 × 계수(가격 단절이 실제 관측된 확정 계수만 — `_load_jump_aligned_corp_factors`,
        이중 조정 방지), 거래량 ÷ 계수. `raw_close`는 체결 기록용 원주가.
      - 계수를 모르는 단절(`excluded_classes` 분류 또는 `corporate_action_events`의 company_split)은 조정하지 않고
        `breaks`(사건일)와 `excluded_ranges`([사건일, 사건 후 `window` 거래일])로 돌려준다 — 그 구간은 신호 계산·신규 진입 제외,
        단절을 가로질러 보유 중이던 포지션은 사건 전 마지막 거래일 종가로 청산 처리해야 한다(근거 없는 계수를 만들지 않는다, 원칙 0).
    """
    end = confirmed_end_date(end, conn)
    prov = provisional_rows(conn, start, end)   # 날짜 컷에 안 걸린 잠정 개별 행 — 그 행만 결측(§25-2 ①)
    codes = sorted(set(stock_codes))
    out: dict = {}
    if not codes:
        return out
    factors = _load_jump_aligned_corp_factors(conn, codes)
    breaks: dict = {}
    status: dict = {}
    disclosed: dict = {}   # (code, event_date) → 최초 공시(접수) 일자
    split_filings: dict = {}   # code → [(사건일, 접수일)] — 분할·합병 보고서
    closed_codes: dict = {}    # 마스터에 열린 구간이 없는(상장폐지) 종목 → 마지막 종료일
    share_iv: dict = {}    # code → [(from, to, shares)]
    for i in range(0, len(codes), 500):
        chunk = codes[i:i + 500]
        ph = ",".join("?" * len(chunk))
        cls_ph = ",".join("?" * len(excluded_classes))
        for code, ed in conn.execute(
            f"SELECT stock_code, event_date FROM price_jump_audit WHERE stock_code IN ({ph}) "
            f"AND classification IN ({cls_ph})", tuple(chunk) + tuple(excluded_classes)).fetchall():
            breaks.setdefault(str(code), set()).add(str(ed)[:10])
        for code, ed in conn.execute(
            f"SELECT stock_code, event_date FROM corporate_action_events WHERE stock_code IN ({ph}) "
            f"AND event_type='company_split'", tuple(chunk)).fetchall():
            breaks.setdefault(str(code), set()).add(str(ed)[:10])
        _et = ",".join("?" * len(PRICE_RELATED_EVENT_TYPES))
        for code, d1, rc, rn in conn.execute(
            f"SELECT stock_code, event_date, evidence_rcept_no, evidence_report_name FROM corporate_action_events WHERE stock_code IN ({ph}) "
            f"AND event_type IN ({_et})", tuple(chunk) + tuple(PRICE_RELATED_EVENT_TYPES)).fetchall():
            status.setdefault(str(code), set()).add(str(d1)[:10])
            if rc and rn and "주요사항보고서" in str(rn) and ("분할" in str(rn) or "합병" in str(rn)) \
                    and len(str(rc)) >= 8 and str(rc)[:8].isdigit():
                # 회사분할·분할합병·합병 '결정 공시(주요사항보고서)'와 그 기재정정만 다른 사건일의 단절 공시로 빌릴 수 있다
                # (REVIEW_PLAN §20-1 ①) — 같은 건이 다른 사건일·유형으로 기록되기도 하기 때문. 접수일·보고서명을 모아 둔다.
                split_filings.setdefault(str(code), []).append((str(rc)[:4] + "-" + str(rc)[4:6] + "-" + str(rc)[6:8], str(rn)))
            if rc and len(str(rc)) >= 8 and str(rc)[:8].isdigit():
                rc8 = str(rc)[:4] + "-" + str(rc)[4:6] + "-" + str(rc)[6:8]
                cur_d = disclosed.setdefault((str(code), str(d1)[:10]), rc8)
                if rc8 < cur_d:
                    disclosed[(str(code), str(d1)[:10])] = rc8
        try:
            for code, d1, d2, sh in conn.execute(
                f"SELECT stock_code, effective_from, effective_to, shares_issued FROM security_share_history "
                f"WHERE stock_code IN ({ph}) ORDER BY stock_code, effective_from", tuple(chunk)).fetchall():
                share_iv.setdefault(str(code), []).append((str(d1)[:10], str(d2)[:10] if d2 else None, float(sh or 0)))
        except Exception:
            pass
        try:
            for code, mx_, open_ in conn.execute(
                f"SELECT stock_code, MAX(COALESCE(effective_to,'9999-12-31')), BOOL_OR(effective_to IS NULL) "
                f"FROM security_master_history WHERE stock_code IN ({ph}) GROUP BY stock_code", tuple(chunk)).fetchall():
                if not open_:
                    closed_codes[str(code)] = str(mx_)[:10]
        except Exception:
            pass   # 합성 테스트(sqlite)·BOOL_OR 미지원 환경
        try:
            for code, d1, d2 in conn.execute(
                f"SELECT stock_code, effective_from, effective_to FROM security_master_history WHERE stock_code IN ({ph})",
                tuple(chunk)).fetchall():
                for dd in (d1, d2):
                    if dd:
                        status.setdefault(str(code), set()).add(str(dd)[:10])
        except Exception:
            pass   # 테이블이 없으면(합성 테스트 등) 기업행위 이력만 쓴다
        rows = conn.execute(
            f"SELECT stock_code, date, open, high, low, close, volume FROM price_history "
            f"WHERE stock_code IN ({ph}) AND date>=? AND date<=? AND close>0 ORDER BY stock_code, date",
            tuple(chunk) + (start, end)).fetchall()
        for code, d, o_, h_, l_, c_, v_ in rows:
            if pit_universe_intervals is not None:
                from btfix_p0_2 import pit_universe_eligible as _pit_universe_eligible
                if not _pit_universe_eligible(pit_universe_intervals.get(str(code), ()), d):
                    continue
            if prov and (str(code), str(d)[:10]) in prov:
                continue
            e = out.setdefault(str(code), {"dates": [], "open": [], "high": [], "low": [], "close": [],
                                           "volume": [], "raw_volume": [], "raw_close": [], "raw_open": [], "adj_factor": []})
            e["dates"].append(str(d)[:10]); e["raw_close"].append(float(c_))
            c_f = float(c_); e["raw_open"].append(float(o_ or c_f)); e["open"].append(float(o_ or c_f)); e["high"].append(float(h_ or c_f))
            e["low"].append(float(l_ or c_f)); e["close"].append(c_f)
            e["volume"].append(float(v_ or 0)); e["raw_volume"].append(float(v_ or 0))
            e["adj_factor"].append(1.0)
    for code, e in out.items():
        ds = e["dates"]
        for edate, f in factors.get(code, []):
            for k, d in enumerate(ds):
                if d >= edate:
                    break
                e["adj_factor"][k] *= f
                for key in ("open", "high", "low", "close"):
                    e[key][k] *= f
                # Adjusted volume is useful for adjusted indicators, but it is
                # never a KRX execution input.  Keep the raw exchange volume
                # immutable for participation/ADV decisions.
                e["volume"][k] /= f
        # 계수로 설명되지 않는 제한폭 초과 단절(분류 무관) — 조정 후 시계열에서 직접 찾는다
        _iv = share_iv.get(code, [])
        _lb_stats: dict = {}

        def _shares_at(day, _iv=_iv):
            for f_, t_, sh_ in reversed(_iv):
                if f_ <= day and (t_ is None or day < t_):
                    return sh_ or None
            return None
        _ex = None
        if code in closed_codes and len(ds) > LIQUIDATION_WINDOW_ROWS:
            _ex = ds[-LIQUIDATION_WINDOW_ROWS]
        e["liquidation_window_from"] = _ex
        e["master_closed_to"] = closed_codes.get(code)   # 마스터상 폐지 확정이면 마지막 종료일(§26-2 ②)
        found = set(_limit_breaks(ds, e["close"], tuple(sorted(status.get(code, ()))), exempt_from=_ex,
                                  volumes=e["volume"], shares_at=_shares_at if _iv else None, stats=_lb_stats))
        e["share_unknown_breaks"] = _lb_stats.get("share_unknown_breaks", 0)
        e["unexplained_limit_breaks"] = sorted(found)
        e["break_disclosed"] = {b_: disclosed.get((code, b_)) for b_ in sorted(set(breaks.get(code, ())) | found)}
        from datetime import date as _dd, timedelta as _td
        e["borrowed_disclosures"] = []
        _all_breaks = sorted(e["break_disclosed"])
        for b_ in _all_breaks:
            lo = (_dd.fromisoformat(b_) - _td(days=365)).isoformat()
            # ③ 창 기준은 공시 접수일(사건일 아님), ② 공시와 이 단절 사이에 다른 단절이 이미 있었으면 그 공시는 앞 사건 것이라 빌리지 않는다
            cands = [(f_, n_) for f_, n_ in split_filings.get(code, ())
                     if lo <= f_ <= b_ and not any(f_ < b2 < b_ for b2 in _all_breaks)]
            if cands:
                f_, n_ = min(cands)
                cur = e["break_disclosed"][b_]
                if cur is None or f_ < cur:
                    e["break_disclosed"][b_] = f_
                    e["borrowed_disclosures"].append((b_, f_, n_))   # ④ 빌린 공시 목록(결과에 남김)
        e["breaks"] = sorted(set(breaks.get(code, ())) | found)
        ranges = []
        for b in e["breaks"]:
            if not ds or b < ds[0]:
                continue   # 조회 구간 이전 사건은 이 구간 신호에 영향 없음
            first = next((k for k, d in enumerate(ds) if d >= b), None)
            if first is None:
                continue
            last = min(first + window, len(ds) - 1)
            ranges.append((ds[first], ds[last]))
        e["excluded_ranges"] = ranges
    return out


def last_day_before_break(entry: dict, hold_from: str, day: str):
    """(hold_from, day] 안에 단절이 있으면 첫 단절 직전 마지막 거래일, 없으면 None — 보유 포지션을 그 날 종가로 청산 처리한다(D12 ②)."""
    ds = entry["dates"]
    for b in entry.get("breaks", ()):
        if hold_from < b <= day:
            prev = [d for d in ds if d < b]
            return prev[-1] if prev else None
    return None


def last_tradable_day_before_break(entry: dict, disclosure_date, break_date: str):
    """단절(`break_date`) 이전의 '거래량 > 0인 마지막 날'. 단절 직전이 거래정지 구간이면 정지 전 마지막 거래 가능일을 돌려준다
    (정지 중에는 팔 수 없다 — REVIEW_PLAN §18-2). 공시가 없거나 그 날보다 늦으면(사전에 알 수 없었음) None."""
    ds, vol = entry["dates"], (entry.get("volume") if entry.get("volume") is not None else entry["volumes"])
    k = bisect.bisect_left(ds, break_date) - 1
    while k >= 0 and not (vol[k] and vol[k] > 0):
        k -= 1
    if k < 0:
        return None
    day = ds[k]
    if not disclosure_date or disclosure_date > day:
        return None
    return day


def last_tradable_index_before(entry: dict, i: int):
    """인덱스 i 이전(미포함)에서 거래량 > 0인 마지막 인덱스(없으면 None)."""
    vol = entry.get("volume") if entry.get("volume") is not None else entry["volumes"]
    k = i - 1
    while k >= 0 and not (vol[k] and vol[k] > 0):
        k -= 1
    return k if k >= 0 else None


def is_excluded_day(entry: dict, day: str) -> bool:
    """`load_adjusted_prices` 항목에서 day가 계수 미확정 단절의 제외 구간인지."""
    return any(a <= day <= b for a, b in entry.get("excluded_ranges", ()))


def _rebase_positions_for_corp_actions(factors: dict, positions: dict, prev_day, day: str,
                                       price_keys: tuple, qty_key: str = None) -> None:
    """(prev_day, day]에 확정 기업행위가 있는 보유 포지션을 새 주식 기준으로 옮긴다.

    가격 항목(진입가·고점 등)은 계수를 곱하고 수량은 계수로 나눠 원가(가격×수량)를 유지한다.
    무상증자 1:1 권리락 날 가격이 반토막 나도 손절·추적손절이 가짜로 발동하지 않고,
    청산 손익은 경제적으로 올바른 값이 된다. positions는 {code: dict}.
    """
    if not factors:
        return
    for code, pos in positions.items():
        events = factors.get(code)
        if not events:
            continue
        entry = str(pos.get("entry_date") or pos.get("buy_date") or "")[:10]
        f = 1.0
        for edate, factor in events:
            # 진입 체결일(또는 그 이전) 사건은 이미 체결가에 반영돼 있다 — 진입 이후 사건만 재기준.
            if (prev_day is None or prev_day < edate) and edate <= day and (not entry or entry < edate):
                f *= factor
        if f == 1.0:
            continue
        for key in price_keys:
            if pos.get(key) is not None:
                pos[key] = pos[key] * f
        if qty_key and pos.get(qty_key):
            pos[qty_key] = pos[qty_key] / f
        pos["corp_action_rebased"] = round(pos.get("corp_action_rebased", 1.0) * f, 6)


def _corp_action_adjusted_entry(factors: dict, code: str, entry_date: str,
                                 exit_date: str, entry_price: float) -> float:
    """entry_date와 exit_date(둘 다 'YYYY-MM-DD') 사이(진입일 초과, 청산일 이하)에
    확정된 기업행위가 있으면, 그 누적 조정계수를 진입가에 곱해 청산일 기준가와
    비교 가능하게 만든다. 이벤트가 없으면 원래 entry_price 그대로 반환."""
    events = factors.get(code)
    if not events:
        return entry_price
    factor = 1.0
    for edate, f in events:
        if entry_date < edate <= exit_date:
            factor *= f
    return entry_price * factor




def _net_profit(entry_p: float, exit_p: float, qty: int,
                mkt_cap_억: float) -> tuple:
    """거래비용 차감 후 순이익(원), 순수익률(소수) 반환."""
    buy_r, sell_r = _tx_cost(mkt_cap_억)
    gross = (exit_p - entry_p) * qty
    cost  = entry_p * qty * buy_r + exit_p * qty * sell_r
    net   = gross - cost
    base  = entry_p * qty
    return round(net), round((net / base) * 100, 2) if base else 0.0


def common_net_profit(entry_p: float, exit_p: float, qty: int,
                      mkt_cap_억: float, trade_date: str | None = None,
                      costs: bool = True, execution_stats: dict | None = None,
                      participation_ratio: float = 0.0,
                      slippage_multiplier: float = 1.0,
                      entry_participation_ratio: float | None = None,
                      exit_participation_ratio: float | None = None) -> tuple:
    if costs:
        entry_ratio = (participation_ratio if entry_participation_ratio is None
                       else entry_participation_ratio)
        exit_ratio = (participation_ratio if exit_participation_ratio is None
                      else exit_participation_ratio)
        buy_r, _ = _tx_cost(mkt_cap_억, trade_date,
                            entry_ratio * slippage_multiplier)
        _, sell_r = _tx_cost(mkt_cap_억, trade_date,
                             exit_ratio * slippage_multiplier)
        gross = (exit_p - entry_p) * qty
        buy_cost = entry_p * qty * buy_r
        sell_cost = exit_p * qty * sell_r
        net = gross - buy_cost - sell_cost
        if execution_stats is not None:
            execution_stats["costs"] = execution_stats.get("costs", 0.0) + buy_cost + sell_cost
            fee_cost = (entry_p * qty + exit_p * qty) * FEE_PER_LEG
            execution_stats["fees"] = execution_stats.get("fees", 0.0) + fee_cost
            tax_rate = SELL_TAX_BY_YEAR.get(int(str(trade_date)[:4]), SELL_TAX) if trade_date else SELL_TAX
            tax_cost = exit_p * qty * tax_rate
            execution_stats["tax"] = execution_stats.get("tax", 0.0) + tax_cost
            execution_stats["slippage"] = execution_stats.get("slippage", 0.0) + buy_cost + sell_cost - fee_cost - tax_cost
    else:
        net = (exit_p - entry_p) * qty
    base = entry_p * qty
    return round(net), round((net / base) * 100, 2) if base else 0.0


def max_drawdown_from_curve(curve) -> float:
    values = [float(x["equity"] if isinstance(x, dict) else x[1]) for x in curve if x is not None]
    peak = None
    worst = 0.0
    for value in values:
        peak = value if peak is None else max(peak, value)
        if peak:
            worst = min(worst, (value / peak - 1.0) * 100.0)
    return round(worst, 2)


# ══════════════════════════════════════════════════════════════
#  재무 공시일 — 실제 DART 공시일 우선, 없으면 법정기한 fallback
# ══════════════════════════════════════════════════════════════

# (stock_code, year, quarter, is_annual) → avail_date (다음 영업일)


_DISC_DATES: dict = {}


def _load_disc_dates(conn) -> None:
    """fin_disclosure_dates 테이블을 메모리에 로드. 백테스트 시작 시 1회 호출."""
    global _DISC_DATES
    try:
        rows = conn.execute(
            "SELECT stock_code, year, quarter, is_annual, avail_date FROM fin_disclosure_dates"
        ).fetchall()
        _DISC_DATES = {(r[0], r[1], r[2], r[3]): r[4] for r in rows}
    except Exception:
        _DISC_DATES = {}  # 테이블 없으면 formula fallback만 사용




def _release_date(year: int, quarter: int, is_annual: bool, stock_code: str = None) -> str:
    """
    재무 데이터 시장 공개일.
    우선순위: ① DART 실제 공시일 다음 영업일 (fin_disclosure_dates)
              ② 법정기한 공식 (분기+45일, 연간 익년 3월31일)
    """
    if stock_code and _DISC_DATES:
        ia = 1 if is_annual else 0
        q_key = 4 if is_annual else quarter
        key = (stock_code, year, q_key, ia)
        if key in _DISC_DATES:
            return _DISC_DATES[key]
        # 4분기 단독 값 = 연간 − (1~3분기)라 사업보고서 공시 뒤에야 알 수 있다(Stock_Strategy S16).
        if not is_annual and quarter == 4:
            annual = _DISC_DATES.get((stock_code, year, 4, 1))
            if annual:
                return annual
    # formula fallback
    if is_annual or quarter == 4:
        return f"{year + 1}-03-31"
    release_map = {
        1: f"{year}-05-15",
        2: f"{year}-08-15",
        3: f"{year}-11-15",
    }
    return release_map.get(quarter, f"{year}-12-31")




def _get_financial_as_of(fin_rows: list, target_date: str,
                         stock_code: str = None) -> Optional[tuple]:
    """
    target_date 기준으로 이미 공시된 가장 최신 재무 데이터 반환.
    fin_rows: (year, quarter, rev, op, eps, bps, equity, net_inc, roe, is_annual[, avail_date])
    row[10] = avail_date가 있으면 사용, 없으면 _release_date() 공식 fallback.
    """
    target_day = str(target_date).replace("T", " ").strip()[:10]

    def _parts(row):
        if row is None or row[0] is None or row[1] is None:
            return None
        is_pit = len(row) > 16
        is_ann = row[9] if len(row) > 9 else row[-1]
        release = row[10] if len(row) > 10 and row[10] else _release_date(
            row[0], row[1], bool(is_ann), stock_code
        )
        release = str(release).replace("T", " ").strip()[:10]
        receipt = str(row[11]).replace("T", " ").strip()[:10] if is_pit and row[11] else ""
        valid_until = str(row[15]).replace("T", " ").strip()[:10] if is_pit and row[15] else ""
        visible = (release <= target_day
                   and (not is_pit or not receipt or receipt <= target_day)
                   and (not is_pit or not valid_until or valid_until > target_day))
        return row[0], row[1], is_pit, release, receipt, visible

    parsed = [(row, _parts(row)) for row in fin_rows if row is not None]
    visible = [(row, parts) for row, parts in parsed if parts and parts[5]]
    # Choose CFS/OFS independently for each fiscal period at the signal date.
    # A CFS filing for a newer period must not displace an OFS-only period that
    # was the only basis visible when an earlier signal was evaluated.
    def _basis_of(row):
        """CFS/OFS label from the selected row; legacy NULL means CFS."""
        raw = row[12] if len(row) > 12 else None
        text = str(raw).upper() if raw is not None else ""
        return text if text in ("CFS", "OFS") else "CFS"

    pit_basis_by_period = {}
    for row, parts in visible:
        if parts[2]:
            pit_basis_by_period.setdefault((row[0], row[1]), set()).add(_basis_of(row))
    best = None
    best_key = (-1, -1, "", "", "", "")
    for row, parts in visible:
        y, q, is_pit, release, receipt, _ = parts
        if is_pit:
            bases = pit_basis_by_period.get((y, q), set())
            pit_basis = "CFS" if "CFS" in bases else ("OFS" if "OFS" in bases else None)
            if pit_basis and _basis_of(row) != pit_basis:
                continue
        if is_pit:
            revision = str(row[16]) if row[16] is not None else ""
            key = (y, q, release, receipt, revision, "")
        else:
            # Preserve the legacy selector's period-only ordering, with a CFS
            # tie-break so both bases present at one period never flip-flop.
            # Older non-PIT row shapes stop at avail_date; read the basis from
            # whichever trailing column actually carries it.
            basis = ""
            for idx in (12, 11):
                if len(row) > idx and str(row[idx]).upper() in ("CFS", "OFS"):
                    basis = str(row[idx]).upper()
                    break
            # ``key > best_key`` keeps the maximum, so CFS needs the HIGHEST
            # rank to win a same-period tie; unknown basis must never win.
            # Unknown/legacy shapes are CFS-like (the legacy raw path was CFS-only).
            basis_rank = "1" if basis == "OFS" else "2"
            key = (y, q, "", "", "", basis_rank)
        if key > best_key:
            best_key = key
            best = row
    return best


# ══════════════════════════════════════════════════════════════
#  Piotroski F-Score (2026-09-01 신규) — 미국 학계 펀더멘털 퀄리티 스코어
#  (Joseph Piotroski, 2000, "Value Investing: The Use of Historical Financial
#  Statement Information to Separate Winners from Losers"). 이 DB에서 계산 가능한
#  7개 컴포넌트로 재현: ROA>0 / ROA개선 / OCF>0 / OCF>NI(발생액 품질, Sloan 1996과
#  동일 원리) / 부채비율감소 / 매출총이익률개선(근사) / 자산회전율개선.
#  Walk-forward 라벨검증(2026-09-01, scratchpad research_pioneer_factors.py) 통과:
#  검증기(2023+) F>=6 평균 14.95% vs F<=2 평균 10.92%, 학습기도 동일 방향(15.09%
#  vs 5.58%) — 두 기간 모두 상위스코어가 하위스코어를 상회, 재현성 확인.
# ══════════════════════════════════════════════════════════════


def _ma(arr: list, n: int) -> Optional[float]:
    """단순 이동평균. arr[-n:]을 사용하므로 항상 과거 데이터만 참조."""
    if len(arr) < n:
        return None
    return sum(arr[-n:]) / n


# ════════════════════════════════════════════════════════════════════
# 차트 컨플루언스 공통 모듈 (2026-07-18, 사용자 지시: 전 전략 공통 적용)
#
# 배경: V-EXTREME 1차 버전이 "거래량 급증"만으로 진입해 패닉투매 절정에서
# 매수하는 사례가 다수 발견됨(-82.8% 참패). 일봉추세+주봉구조+캔들패턴
# 3요소 컨플루언스로 교체 후 -82.8%→+20.6%/승률 20.8%→43.1%로 개선 실증.
# 이에 따라 특정 전략 전용이 아닌 공통 모듈로 승격 — 모든 엔진이
# chart_confluence 파라미터로 동일 로직을 사용한다.
#
# 바닥 판단(매수 게이트): ①일봉 MA5>MA10 ②주봉 higher-low ③상승 캔들패턴
# 고점 판단(매도 트리거): ①일봉 MA5<MA10 ②주봉 lower-high ③하락 캔들패턴
# → 각각 2개 이상 합의(confluence)일 때만 발동. 모든 계산은 당일까지의
#   과거 데이터만 사용(주봉은 "마감된 주"만 집계 — 진행중 주 제외로 룩어헤드 방지).
# ════════════════════════════════════════════════════════════════════



def _chart_prep(dates: list, lows: list, closes: list) -> dict:
    """일봉 시계열 → 주봉/월봉 집계 일괄 준비 (2026-07-18 확장: 월봉 추가).
    반환 dict 키:
      wk_low/wk_close/i2wk — 마감된 주봉 저가/종가 리스트 + 일자인덱스→마감주 개수
      mo_low/mo_close/i2mo — 마감된 월봉 저가/종가 리스트 + 일자인덱스→마감월 개수
    진행중 주/월은 제외(마감된 것만) — 룩어헤드 방지."""
    wk_low: list = []; wk_close: list = []; i2wk: list = []
    mo_low: list = []; mo_close: list = []; i2mo: list = []
    wk_key = None; wlo = None; wcl = None
    mo_key = None; mlo = None; mcl = None
    for wi, d in enumerate(dates):
        wkey = datetime.strptime(d, '%Y-%m-%d').isocalendar()[:2]
        mkey = d[:7]
        if wk_key is None:
            wk_key = wkey; wlo = lows[wi]; wcl = closes[wi]
        elif wkey == wk_key:
            wlo = min(wlo, lows[wi]); wcl = closes[wi]
        else:
            wk_low.append(wlo); wk_close.append(wcl)
            wk_key = wkey; wlo = lows[wi]; wcl = closes[wi]
        if mo_key is None:
            mo_key = mkey; mlo = lows[wi]; mcl = closes[wi]
        elif mkey == mo_key:
            mlo = min(mlo, lows[wi]); mcl = closes[wi]
        else:
            mo_low.append(mlo); mo_close.append(mcl)
            mo_key = mkey; mlo = lows[wi]; mcl = closes[wi]
        i2wk.append(len(wk_low))
        i2mo.append(len(mo_low))
    return {"wk_low": wk_low, "wk_close": wk_close, "i2wk": i2wk,
            "mo_low": mo_low, "mo_close": mo_close, "i2mo": i2mo}


# 구버전 호환 (3-tuple) — 기존 호출부가 남아있을 경우를 위한 어댑터


def _chart_weekly_prep(dates: list, lows: list, closes: list) -> tuple:
    ch = _chart_prep(dates, lows, closes)
    return ch["wk_low"], ch["wk_close"], ch["i2wk"]




def _chart_rsi14(closes: list, i: int) -> Optional[float]:
    """단순평균 RSI14 (Wilder 지수평활 아님 — 백테스트 일관성 우선, 과거데이터만 사용)."""
    if i < 14:
        return None
    gains = losses = 0.0
    for j in range(i - 13, i + 1):
        ch = closes[j] - closes[j - 1]
        if ch >= 0:
            gains += ch
        else:
            losses -= ch
    if losses == 0:
        return 100.0
    rs = gains / losses
    return 100.0 - 100.0 / (1.0 + rs)




def _chart_bullish_candle(opens: list, highs: list, lows: list, closes: list, i: int) -> bool:
    """해머 또는 상승장악형 — 최근 1~3일 내 하나라도 있으면 True."""
    for j in range(max(0, i - 2), i + 1):
        if j < 1:
            continue
        o, h, lo, c = opens[j], highs[j], lows[j], closes[j]
        if o <= 0:
            continue
        body = abs(c - o)
        rng = h - lo
        if rng <= 0:
            continue
        lower_wick = min(o, c) - lo
        upper_wick = h - max(o, c)
        is_hammer = body > 0 and lower_wick >= body * 2.0 and upper_wick <= body * 0.5
        is_engulf = (closes[j-1] < opens[j-1] and c > o and
                     o <= closes[j-1] and c >= opens[j-1] and opens[j-1] > 0)
        if is_hammer or is_engulf:
            return True
    return False




def _chart_bearish_candle(opens: list, highs: list, lows: list, closes: list, i: int) -> bool:
    """유성형 또는 하락장악형 — 최근 1~3일 내 하나라도 있으면 True."""
    for j in range(max(0, i - 2), i + 1):
        if j < 1:
            continue
        o, h, lo, c = opens[j], highs[j], lows[j], closes[j]
        if o <= 0:
            continue
        body = abs(c - o)
        rng = h - lo
        if rng <= 0:
            continue
        lower_wick = min(o, c) - lo
        upper_wick = h - max(o, c)
        is_star = body > 0 and upper_wick >= body * 2.0 and lower_wick <= body * 0.5
        is_engulf = (closes[j-1] > opens[j-1] and c < o and
                     o >= closes[j-1] and c <= opens[j-1] and opens[j-1] > 0)
        if is_star or is_engulf:
            return True
    return False


# ── 컨플루언스 구성/임계값 (2026-07-18 튜닝 확정) ──
# 실측(연속운용 2020-03~2026-03, v2/recovery/extreme 3전략 × 임계 2/3/4 전수):
#   6요소(월봉+RSI+구조돌파 포함) 버전은 모든 조합에서 3요소 대비 열등
#   (v2: 170.3→154.6/133.2/84.2, extreme: 20.6→14.9/-20.5/-14.8, recovery도 동일 방향).
#   월봉·RSI는 시차가 커서 일 단위 진입 타이밍에는 노이즈로 작용함이 실증됨.
# → 기본 구성은 검증된 핵심 3요소(daily/weekly/candle) + 임계 2로 확정.
#   monthly/rsi/structure 컴포넌트는 코드에 보존(_CHART_COMPONENTS에 추가하면 활성화)
#   — 단 재활성화 전 반드시 signal_experiment_ledger의 기각 기록 확인할 것.


_CHART_COMPONENTS = ('daily', 'weekly', 'candle')
_CHART_BOTTOM_MIN = 2
_CHART_TOP_MIN = 2


def _chart_bottom_confluence(closes: list, opens: list, highs: list, lows: list,
                             chart: dict, i: int) -> int:
    """찐바닥 컨플루언스 점수(0~6) — 2026-07-18 사용자 지시로 6요소 확장.
    ①일봉추세 MA5>MA10  ②주봉 higher-low  ③상승 캔들패턴(해머/장악형)
    ④월봉 반등(마감월 저가 상승 or 종가 반등)  ⑤RSI14 과매도(<35) 터치 후 상승 전환
    ⑥하락구조 이탈(종가가 직전 20일 종가 최고 돌파)"""
    chart = chart or {}
    comps = _CHART_COMPONENTS
    score = 0
    # ① 일봉 추세
    if 'daily' in comps and i >= 10:
        ma5 = sum(closes[i-4:i+1]) / 5
        ma10 = sum(closes[i-9:i+1]) / 10
        if ma5 > ma10:
            score += 1
    # ② 주봉 higher-low
    if 'weekly' in comps:
        wk_low = chart.get("wk_low", []); i2wk = chart.get("i2wk", [])
        n_wk = i2wk[i] if i < len(i2wk) else 0
        if n_wk >= 5:
            last_low = wk_low[n_wk-1]
            prev_lows = wk_low[max(0, n_wk-5):n_wk-1]
            if prev_lows and last_low > min(prev_lows):
                score += 1
    # ③ 캔들 반전패턴
    if 'candle' in comps and _chart_bullish_candle(opens, highs, lows, closes, i):
        score += 1
    # ④ 월봉 반등 (기본 비활성 — 실측 열등, 위 주석 참조)
    if 'monthly' in comps:
        mo_low = chart.get("mo_low", []); mo_close = chart.get("mo_close", []); i2mo = chart.get("i2mo", [])
        n_mo = i2mo[i] if i < len(i2mo) else 0
        if n_mo >= 4:
            m_higher_low = mo_low[n_mo-1] > min(mo_low[max(0, n_mo-4):n_mo-1])
            m_close_up = mo_close[n_mo-1] > mo_close[n_mo-2]
            if m_higher_low or m_close_up:
                score += 1
    # ⑤ RSI 과매도 반전 (기본 비활성)
    if 'rsi' in comps and i >= 30:
        r_now = _chart_rsi14(closes, i)
        r_prev = _chart_rsi14(closes, i - 3)
        if r_now is not None and r_prev is not None and r_now > r_prev:
            r_min = min(x for x in (_chart_rsi14(closes, j) for j in range(i - 14, i + 1))
                        if x is not None)
            if r_min < 35:
                score += 1
    # ⑥ 하락구조 이탈 (기본 비활성)
    if 'structure' in comps and i >= 21 and closes[i] > max(closes[i-20:i]):
        score += 1
    return score




def _chart_top_confluence(closes: list, opens: list, highs: list, lows: list,
                          chart: dict, i: int) -> int:
    """찐고점 컨플루언스 점수(0~6) — 바닥 판단의 대칭.
    ①일봉추세 MA5<MA10  ②주봉 lower-high  ③하락 캔들패턴(유성/장악형)
    ④월봉 꺾임(마감월 종가 하락)  ⑤RSI14 과열(>65) 터치 후 하락 전환
    ⑥지지 이탈(종가가 직전 20일 종가 최저 하향돌파)"""
    chart = chart or {}
    comps = _CHART_COMPONENTS
    score = 0
    if 'daily' in comps and i >= 10:
        ma5 = sum(closes[i-4:i+1]) / 5
        ma10 = sum(closes[i-9:i+1]) / 10
        if ma5 < ma10:
            score += 1
    if 'weekly' in comps:
        wk_close = chart.get("wk_close", []); i2wk = chart.get("i2wk", [])
        n_wk = i2wk[i] if i < len(i2wk) else 0
        if n_wk >= 5:
            last_close = wk_close[n_wk-1]
            prev_closes = wk_close[max(0, n_wk-5):n_wk-1]
            if prev_closes and last_close < max(prev_closes):
                score += 1
    if 'candle' in comps and _chart_bearish_candle(opens, highs, lows, closes, i):
        score += 1
    if 'monthly' in comps:
        mo_close = chart.get("mo_close", []); i2mo = chart.get("i2mo", [])
        n_mo = i2mo[i] if i < len(i2mo) else 0
        if n_mo >= 4 and mo_close[n_mo-1] < mo_close[n_mo-2]:
            score += 1
    if 'rsi' in comps and i >= 30:
        r_now = _chart_rsi14(closes, i)
        r_prev = _chart_rsi14(closes, i - 3)
        if r_now is not None and r_prev is not None and r_now < r_prev:
            r_max = max(x for x in (_chart_rsi14(closes, j) for j in range(i - 14, i + 1))
                        if x is not None)
            if r_max > 65:
                score += 1
    if 'structure' in comps and i >= 21 and closes[i] < min(closes[i-20:i]):
        score += 1
    return score





def _graham_price(eps: float, bps: float) -> Optional[float]:
    """Graham 내재가치: √(22.5 × EPS × BPS)."""
    if eps and bps and eps > 0 and bps > 0:
        return math.sqrt(22.5 * eps * bps)
    return None




def _rsi(prices: list, n: int = 14) -> Optional[float]:
    """
    RSI(n) 계산. prices는 최신이 마지막(ASC).
    signal_engine.py 의 _calc_price_indicators 와 동일 로직.
    """
    if len(prices) < n + 1:
        return None
    deltas = [prices[i] - prices[i - 1] for i in range(len(prices) - n, len(prices))]
    gains  = [d if d > 0 else 0.0 for d in deltas]
    losses = [-d if d < 0 else 0.0 for d in deltas]
    avg_g  = sum(gains)  / n
    avg_l  = sum(losses) / n
    if avg_l == 0:
        return 100.0
    rs = avg_g / avg_l
    return round(100 - 100 / (1 + rs), 1)




def _52w_pct(prices: list, i: int) -> float:
    """
    52주 가격 범위 내 현재 위치 (0%=52주 저점, 100%=52주 고점).
    실증 결과: ≥65% 구간이 winRate 1.54x (최강 알파).
    """
    window = prices[max(0, i - 252): i + 1]
    lo = min(window)
    hi = max(window)
    if hi <= lo:
        return 50.0
    return (prices[i] - lo) / (hi - lo) * 100.0




def _score_entry(i: int, prices: list, volumes: list,
                 sc: str = None, day: str = None,
                 hs_data: dict = None) -> float:
    """
    매수 후보 점수화 함수 (높을수록 우선 매수).
    ① 거래량 비율 (0.35): 오늘 거래량 / 20일 평균 (최대 3배 클리핑)
    ② RSI 점수 (0.35): RSI 55 근방이 최적 (0~1 정규화)
    ③ 진입 품질 (0.20): MA20 대비 괴리 (MA20과 가까울수록 우량 진입)
    ④ HS 수출 보너스 (0.10): 2개월 전 수출 YoY > 10% 시 보너스
    """
    curr = prices[i] if prices[i] and prices[i] > 0 else 0
    if curr <= 0:
        return 0.0

    # ① 거래량 비율
    vol_window = [v for v in volumes[max(0, i-19):i] if v and v > 0]
    avg_vol20 = sum(vol_window) / len(vol_window) if vol_window else 0
    vol_ratio = (volumes[i] / avg_vol20) if avg_vol20 > 0 else 1.0
    vol_score = min(vol_ratio, 3.0) / 3.0  # 0~1

    # ② RSI 점수 (60~80 최고 — 실증: RSI>70=1.25x lift, 과매수가 유리)
    rsi_val = _rsi(prices[max(0, i-30):i+1], 14)
    if rsi_val is None:
        rsi_score = 0.5
    elif 60 <= rsi_val <= 80:
        rsi_score = 1.0                          # 실증 최고 구간
    elif rsi_val > 80:
        rsi_score = max(0.3, 1.0 - (rsi_val - 80) / 40.0)  # 극과매수 소폭 감점
    else:
        rsi_score = max(0.0, rsi_val / 60.0)    # 60 미만은 선형 감점

    # ③ 진입 품질: MA20 대비 괴리율 (MA20 위 5% 이내가 최선)
    ma20 = _ma(prices[max(0, i-19):i+1], 20)
    if ma20 and ma20 > 0:
        gap = (curr - ma20) / ma20  # 0~0.05 = 좋음, >0.1 = 과열
        entry_quality = max(0.0, 1.0 - gap / 0.10)
    else:
        entry_quality = 0.5

    # ④ HS 수출 보너스 (선택적)
    hs_bonus = 0.0
    if hs_data and sc and day and sc in hs_data:
        # 2개월 전 데이터 참조 (무역통계 발표 지연 보정)
        y, m = int(day[:4]), int(day[5:7])
        m -= 2
        if m <= 0:
            m += 12; y -= 1
        ref_ym = f"{y}-{m:02d}"
        yoy = _get_export_yoy(hs_data[sc], ref_ym)
        if yoy is not None:
            if yoy >= 20:
                hs_bonus = 0.10   # 수출 20%+ 고성장
            elif yoy >= 10:
                hs_bonus = 0.05   # 수출 10%+ 성장
            elif yoy >= 0:
                hs_bonus = 0.02   # 수출 안정

    base = vol_score * 0.35 + rsi_score * 0.35 + entry_quality * 0.20
    return base + hs_bonus


# ══════════════════════════════════════════════════════════════
#  매수 시그널 — AI 적극검토 콤보 로직 완전 재현
# ══════════════════════════════════════════════════════════════


def _is_buy_signal(
    i: int,            # 현재 인덱스 (전체 배열 기준, 워밍업 포함)
    sim_start_i: int,  # 시뮬레이션 시작 인덱스 (워밍업 이후)
    dates: list,
    prices: list,
    volumes: list,
    frn_net: list,
    inst_net: list,
    fin_rows: list,
) -> bool:
    """
    AI 적극검토 콤보 로직 재현 (signal_engine.py 와 동일 기준):

    [A] 추세 스크리너 — 전부 필수 (Minervini)
      ① 장기 정배열: curr > MA120 > MA200
      ② 단기 정배열: MA20 > MA60 이상
      ③ 52주 고점 -20% 이내
      ④ RSI(14) ≥ 60  (TREND_RSI_MIN=60)
      ⑤ 거래량 > 20일평균 × 2.0배  (TREND_VOL_RATIO_MIN=2.0)

    [B] 가치 OR 수급 — 하나 이상 충족 (콤보 추가 스크리너)
      ▸ 가치: Graham 할인 ≥ 25% OR (PBR < 0.7 AND 0 < PER < 10), AND 영업이익 > 0
      ▸ 수급: 기관 5일 순매수 > 0 AND 외국인 5일 순매수 > 0 (동반 매수)
    """
    if i < sim_start_i:
        return False

    curr = prices[i]
    d    = dates[i]

    # ══ [A] 추세 스크리너 (Minervini — 전부 필수) ══════════════
    p_slice = prices[max(0, i - 199): i + 1]
    if len(p_slice) < 120:
        return False

    ma20  = sum(p_slice[-20:]) / 20  if len(p_slice) >= 20  else None
    ma60  = sum(p_slice[-60:]) / 60  if len(p_slice) >= 60  else None
    ma120 = sum(p_slice[-120:]) / 120 if len(p_slice) >= 120 else None
    ma200 = sum(p_slice) / len(p_slice) if len(p_slice) >= 200 else None

    if ma120 is None or ma200 is None or ma20 is None or ma60 is None:
        return False

    # ① 장기 정배열
    if not (curr > ma120 and curr > ma200 and ma120 > ma200):
        return False

    # ② 단기 정배열 (MA20 > MA60 최소 조건)
    if not (ma20 > ma60):
        return False

    # ③ 52주 고점 -20% 이내
    high52 = max(prices[max(0, i - 251): i + 1])
    if curr < high52 * 0.80:
        return False

    # ④ RSI(14) ≥ 60
    rsi_val = _rsi(prices[max(0, i - 28): i + 1])
    if rsi_val is None or rsi_val < 60:
        return False

    # ⑤ 거래량 > 20일 평균 × 2.0배
    vol_window = [v for v in volumes[max(0, i - 20): i] if v and v > 0]
    if not vol_window or not volumes[i] or volumes[i] <= 0:
        return False
    avg20v = sum(vol_window) / len(vol_window)
    # RSI강도에 따라 볼륨 기준 차등 (실증: RSI>70=1.25x, 하락장 반등필터)
    vol_threshold = 1.5 if (rsi_val and rsi_val >= 70) else 2.0
    if volumes[i] <= avg20v * vol_threshold:
        return False

    # ══ [B] 가치 OR 수급 OR RS강도 (하나 이상 필수) ════════════
    # ※ 수급 데이터가 부족한 구간(57일치 제한)을 RS 상대강도로 보완
    # signal_engine 콤보 = 추세 + (가치 OR 재무). 재무 대용으로 RS 사용.

    # 가치 스크리너 (Graham 공시일 지연 적용)
    value_ok = False
    fin = _get_financial_as_of(fin_rows, d)
    if fin is not None:
        _y, _q, _rev, op, eps, bps, _eq, _ni, _roe, _ann, *_ = fin
        if op and op > 0 and bps and bps > 0 and eps and eps > 0:
            pbr  = curr / bps
            per  = curr / eps
            gp   = _graham_price(eps, bps)
            disc = (gp - curr) / gp * 100 if gp and gp > 0 else 0
            # 심층 저평가: Graham 25% 이상 OR (PBR<0.7 AND PER<10)
            value_ok = (disc >= 25) or (pbr < 0.7 and 0 < per < 10)

    # 수급 스크리너: 기관 AND 외국인 5일 동반 순매수 (실시간 데이터)
    frn5  = sum(frn_net[max(0, i - 4): i + 1])
    inst5 = sum(inst_net[max(0, i - 4): i + 1])
    supply_ok = (frn5 > 0 and inst5 > 0)

    # RS 상대강도: 종목 3개월 수익률이 KOSPI보다 +5%p 이상 아웃퍼폼
    # (재무 스크리너 대용 — signal_engine RS 계산과 동일 기준)
    rs_ok = False
    if len(prices) >= 63 and i >= 62:
        stock_3m = (prices[i] - prices[i - 62]) / prices[i - 62] * 100 if prices[i - 62] > 0 else 0
        # kospi_ret는 호출 함수에서 주입되지 않으므로 price_history 없이 근사:
        # 동일 인덱스 기준으로는 계산 불가 → 단순 절대 수익률 기준으로 대체
        # 3개월 수익률 > +5% (상대강도 최소 기준)
        rs_ok = stock_3m > 5.0

    return value_ok or supply_ok or rs_ok


# ══════════════════════════════════════════════════════════════
#  매도 조건 — 날짜별 단일 계산
# ══════════════════════════════════════════════════════════════


def _check_sell(
    i: int,
    prices: list,
    pos: dict,
    stop_loss: float = -0.08,
    take_profit: float = 0.25,
    trail_stop: float = -0.10,
    big_gate: float = None,   # 2026-08-10: None이면 기존 동작(항상 take_profit/trail_stop) 완전 동일.
                               # 값 지정 시(예: 0.5) 진입가 대비 수익률이 이 임계 이상이면 익절을
                               # 사실상 해제(9999)하고 trail_big(넓은 추적손절)만 적용 — V-GC의
                               # 검증된 "메가수익 확장구간" 패턴(+50%↑ trail -35%로 완화) 재사용.
                               # 텐버거 실증(capture_rate_analysis_20260810): 익절 있는 v4/v2/sector는
                               # 텐버거 거래 평균실현 3.6~17.5%인데 익절없는 전략은 16.7~75.0% — 대부분
                               # 거래(회전형 v4의 핵심 특성)는 그대로 두고 극소수 대박 조짐 포지션만
                               # 추가로 태우기 위한 조건부 완화.
    trail_big: float = -0.35,
) -> Optional[str]:
    """
    매도 사유 문자열 반환, 없으면 None.
    take_profit / trail_stop: 시장 국면에 따라 동적 조정
      - 극강세(KOSPI>MA60×1.15): TP=9999(없음), trail=-0.20  ← winner 충분히 보유
      - 강세(>×1.05):             TP=0.75,   trail=-0.15
      - 보통(>×1.0):              TP=0.35,   trail=-0.12
      - 약세(<×1.0):              TP=0.20,   trail=-0.10
    """
    curr = prices[i]

    # 고점 업데이트
    if curr > pos.get('peak_price', pos['entry_price']):
        pos['peak_price'] = curr

    pct      = (curr - pos['entry_price']) / pos['entry_price']
    peak     = pos.get('peak_price', pos['entry_price'])
    hold_days = pos.get('hold_days', 0)
    pos['hold_days'] = hold_days + 1   # 매 호출 시 보유일 증가

    # 2026-08-10: 대박 확장구간 게이트 — pct가 big_gate 이상이면 익절 해제, trail만 넓게
    eff_take_profit = take_profit
    eff_trail_stop  = trail_stop
    if big_gate is not None and pct >= big_gate:
        eff_take_profit = 9999.0
        eff_trail_stop  = trail_big

    # ★ 익절 (극강세장이면 사실상 없음)
    if pct >= eff_take_profit:
        return f"익절(+{pct*100:.0f}%)"

    # ① 하드 손절 (-8%, 즉시, 최소보유 무관)
    if pct <= stop_loss:
        return f"손절({stop_loss * 100:.0f}%)"

    # ★ 추적 손절: trail_stop은 국면별 완화 (극강세 -20%, 강세 -15%, 보통 -12%, 약세 -10%)
    if hold_days >= 5:
        trail_pct = (curr - peak) / peak if peak > 0 else 0
        if trail_pct <= eff_trail_stop and pct > 0.03:
            return f"추적손절(고점{eff_trail_stop*100:.0f}%)"

    # ② MA60 붕괴 (최소 보유 5일 이후만 적용)
    if hold_days >= 5:
        ma60 = _ma(prices[max(0, i - 59): i + 1], 60)
        if ma60 is not None and curr < ma60:
            return "MA60 붕괴"

    return None


# ══════════════════════════════════════════════════════════════
#  포트폴리오 시뮬레이션 — 날짜별 전체 스캔
# ══════════════════════════════════════════════════════════════


def _run_portfolio(
    sim_dates: list,               # 시뮬레이션 기간 거래일 (ASC)
    stock_data: Dict[str, dict],   # code → {dates, prices, volumes, frn, inst, fins, sim_start_i}
    per_stock: float,
    max_positions: int,
    stop_loss: float = -0.08,
    market_bullish: Optional[Dict[str, bool]] = None,  # ★ 시장 추세 필터 (날짜→bool)
    take_profit_map: Optional[Dict[str, float]] = None,  # ★ 국면별 익절 (날짜→float)
    trail_stop_map: Optional[Dict[str, float]] = None,   # ★ 국면별 추적손절 (날짜→float)
    asof_mktcap: bool = False,      # 2026-07-27: as-of 시총 게이트 (룩어헤드 제거)
    shares_asof_fn=None,            # code, day -> shares_issued (as-of)
    mktcap_min: float = 1000.0,     # 억원
    big_gate: float = None,         # 2026-08-10: 대박 확장구간 게이트 (None=기존 동작 완전 동일)
    trail_big: float = -0.35,
    corp_action_factors: dict = None,  # 2026-09-11 신규 — 아래 참조
    delisting_recovery: dict = None,  # 2026-09-22 신규(opt-in) — _load_delisting_outcomes() 참조
    entry_blocked_dates: dict = None,
    financial_provenance: list = None,
    realism_off: bool = False,
    price_limit: bool = True,
    halt: bool = True,
    participation: bool = True,
    costs: bool = True,
    slippage_multiplier: float = 1.0,
    legacy_mode: bool = False,
) -> Tuple[list, list]:
    """
    매일(sim_dates 하루씩) 전 종목을 스캔:
      1) 기존 보유 종목 → 매도 조건 체크 (손절/MA60/MA20)
      2) 빈 슬롯이 있으면 → 매수 조건 충족 종목 편입
      3) 포지션 가득 찬 경우 → 품질 기반 로테이션 (15% 우세 시 교체)

    corp_action_factors: 2026-09-11 신규(opt-in, 기본 None=기존 동작 그대로). 이 엔진을
    쓰는 v4/v5(base.py)는 turnaround/regime_adaptive/composite/value와 달리 기업행위
    (액면분할 등) 조정계수를 진입가에 전혀 반영하지 않고 있었다 — v4 연속운용(2020-03~
    현재) 399.9%가 strategy_governance상 'legacy'(point_in_time_exact/corporate_action_
    integrity 게이트 미통과) 등급인 이유. `_load_corp_action_factors()`로 미리 로드해
    넘기면 두 청산 지점(정상 매도/기간종료 강제청산) 모두에서 `_corp_action_adjusted_entry()`
    로 진입가를 보정한 뒤 손익을 계산한다. trades 기록의 entry_price 필드 자체는 원본
    그대로 남긴다(turnaround.py와 동일 관례 — 표시용 vs 계산용 분리).

    Returns: (trades, equity_curve)
    """
    positions: Dict[str, dict] = {}    # code → position dict
    trades:    List[dict]       = []
    equity_curve: List[dict]    = []
    execution_stats = {"blocked": {}, "deferred": 0, "costs": 0.0,
                       "fees": 0.0, "tax": 0.0, "slippage": 0.0}
    # P0: next-bar execution (Codex timing fix)
    _pb: Dict[str, dict] = {}   # pending buys  {sc → meta}
    _ps: Dict[str, dict] = {}   # pending sells {sc → meta}

    total_capital = per_stock * max_positions
    cash = total_capital

    # HS 수출 데이터 로드 (점수 보너스용)
    try:
        _hs_data = _load_trade_signals()
    except Exception:
        _hs_data = {}

    # 날짜→인덱스 빠른 조회
    date_idx: Dict[str, Dict[str, int]] = {
        sc: {dt: idx for idx, dt in enumerate(d['dates'])}
        for sc, d in stock_data.items()
    }

    def _mark_to_market(day: str) -> float:
        val = cash
        for sc, pos in positions.items():
            idx_map = date_idx.get(sc, {})
            if day in idx_map:
                i = idx_map[day]
                val += stock_data[sc]['prices'][i] * pos['qty']
            else:
                val += pos.get('cost', pos['entry_price'] * pos['qty'])
        return val

    def _slot_limit(day: str) -> int:
        # 복리형 계좌: 1억원/10슬롯에서 출발하되 평가자산이 늘면 11, 12... 슬롯 허용.
        return max(1, int(_mark_to_market(day) // per_stock))

    for day in sim_dates:

        # ── Phase A: 전일 매도 신호 → 오늘 시가/종가 집행 (D+1 execution) ────
        to_remove_ps = []
        for sc in list(_ps.keys()):
            if sc not in positions:
                to_remove_ps.append(sc)
                continue
            pos     = positions[sc]
            sd      = stock_data[sc]
            idx_map = date_idx.get(sc, {})
            if day not in idx_map:
                continue   # 오늘 데이터 없음 → 다음 거래일로 이연
            i = idx_map[day]
            opens_arr = sd.get('opens', [])
            op = opens_arr[i] if i < len(opens_arr) else 0.0
            order = common_execute_order(
                {"o": opens_arr, "c": sd.get("prices", []), "v": sd.get("volumes", []),
                 "h": sd.get("highs", []), "lo": sd.get("lows", [])}, i, "sell",
                sd['prices'][i - 1] if i > 0 else None, realism_off,
                price_limit=price_limit, halt=halt, participation=participation,
                costs=costs, execution_stats=execution_stats)
            if legacy_mode:
                order = {"filled": True, "price": op if op > 0 else sd['prices'][i]}
            if not order["filled"]:
                execution_stats["deferred"] += 1
                continue
            exec_price = order["price"]
            _entry_for_calc = (
                _corp_action_adjusted_entry(corp_action_factors, sc, pos['entry_date'], day, pos['entry_price'])
                if corp_action_factors else pos['entry_price']
            )
            net_amt, net_pct = (_net_profit(
                _entry_for_calc, exec_price, pos['qty'],
                pos.get('mkt_cap_억', sd.get('mkt_cap_억', 500))
            ) if legacy_mode else common_net_profit(
                _entry_for_calc, exec_price, pos['qty'],
                pos.get('mkt_cap_억', sd.get('mkt_cap_억', 500)), day,
                costs and not realism_off, execution_stats,
                slippage_multiplier=slippage_multiplier,
            ))
            trades.append({
                'stock_code':  sc,
                'entry_date':  pos['entry_date'],
                'exit_date':   day,
                'entry_price': pos['entry_price'],
                'exit_price':  exec_price,
                'qty':         pos['qty'],
                'profit_pct':  net_pct,
                'profit_amt':  net_amt,
                'exit_reason': _ps[sc].get('reason', '매도'),
                'trade_notional': exec_price * pos['qty'],
                'market_cap_억': pos.get('mkt_cap_억', sd.get('mkt_cap_억', 500)),
                'daily_trade_value': (sd.get('volumes', [0])[i] or 0) * exec_price,
                'execution_costs': dict(execution_stats),
            })
            cash += pos.get('cost', pos['entry_price'] * pos['qty']) + net_amt
            del positions[sc]
            to_remove_ps.append(sc)
        for sc in to_remove_ps:
            _ps.pop(sc, None)

        # ── Phase B: 전일 매수 신호 → 오늘 시가/종가 집행 (D+1 execution) ────
        # 동일 점수는 종목코드로 고정한다. DB의 무정렬 반환 순서가 체결 순서를 바꾸면
        # 슬롯이 제한된 포트폴리오의 결과 자체가 달라진다.
        sorted_buys = sorted(_pb.items(), key=lambda x: (-x[1].get('score', 0), x[0]))
        for sc, meta in sorted_buys:
            if sc in positions or len(positions) >= _slot_limit(day):
                continue
            sd      = stock_data[sc]
            idx_map = date_idx.get(sc, {})
            if day not in idx_map:
                continue
            i  = idx_map[day]
            opens_arr = sd.get('opens', [])
            op = opens_arr[i] if i < len(opens_arr) else 0.0
            order = common_execute_order(
                {"o": opens_arr, "c": sd.get("prices", []), "v": sd.get("volumes", []),
                 "h": sd.get("highs", []), "lo": sd.get("lows", [])}, i, "buy",
                sd['prices'][i - 1] if i > 0 else None, realism_off,
                price_limit=price_limit, halt=halt, participation=participation,
                costs=costs, execution_stats=execution_stats)
            if legacy_mode:
                order = {"filled": True, "price": op if op > 0 else sd['prices'][i]}
            if not order["filled"]:
                execution_stats["deferred"] += 1
                continue
            exec_price = order["price"]
            budget = min(per_stock, cash)
            if budget < exec_price:
                continue
            qty = int(budget / exec_price)
            cost = qty * exec_price
            if qty <= 0 or cost > cash:
                continue
            cash -= cost
            positions[sc] = {
                'entry_date':  day,
                'entry_price': exec_price,
                'qty':         qty,
                'cost':        cost,
                'peak_price':  exec_price,
                'hold_days':   0,
                'mkt_cap_억':  sd.get('mkt_cap_억', 500),
            }
            if financial_provenance is not None:
                provenance = dict(meta.get('financial_provenance') or {})
                provenance.update({'stock_code': sc, 'entry_date': day})
                financial_provenance.append(provenance)
        _pb.clear()

        # ── hold_days 증가 ─────────────────────────────────────────────────
        for pos in positions.values():
            pos['hold_days'] = pos.get('hold_days', 0) + 1

        # ── Phase D: 매도 신호 탐지 → _ps 큐 (D+1 집행) ─────────────────
        # 하락장에도 항상 실행 — 손절/추적손절은 시장방향과 무관하게 적용
        tp_today    = take_profit_map.get(day, 0.25)  if take_profit_map  else 0.25
        trail_today = trail_stop_map.get(day, -0.10)  if trail_stop_map   else -0.10
        for sc, pos in list(positions.items()):
            if sc in _ps:
                continue  # 이미 매도 큐에 있음
            idx_map = date_idx.get(sc, {})
            if day not in idx_map:
                continue
            i  = idx_map[day]
            sd = stock_data[sc]
            reason = _check_sell(i, sd['prices'], pos, stop_loss,
                                  take_profit=tp_today, trail_stop=trail_today,
                                  big_gate=big_gate, trail_big=trail_big)
            if reason is None:
                continue
            _ps[sc] = {'reason': reason}

        # ── Phase C: 시장 추세 필터 ────────────────────────────────────────
        # 하락장: 신규 매수만 차단. 손절은 Phase D에서 이미 처리됨.
        if market_bullish is not None and not market_bullish.get(day, True):
            equity_curve.append({'date': day, 'equity': round(_mark_to_market(day))})
            continue

        # ── Phase E: 매수 신호 탐지 → _pb 큐 (D+1 집행) ─────────────────
        # 현재 빈 슬롯 + 내일 매도 예정 슬롯 = 채울 수 있는 슬롯
        current_limit = _slot_limit(day)
        free_slots = current_limit - len(positions) + len(_ps)
        candidates = []
        if free_slots > 0:
            for sc, sd in stock_data.items():
                if sc in positions or sc in _ps:
                    continue
                idx_map = date_idx.get(sc, {})
                if day not in idx_map:
                    continue
                if day in (entry_blocked_dates or {}).get(sc, ()):
                    continue
                i = idx_map[day]
                if asof_mktcap and shares_asof_fn is not None:
                    sh = shares_asof_fn(sc, day)
                    if sh <= 0 or sh * sd['prices'][i] / 1e8 < mktcap_min:
                        continue
                if not _is_buy_signal(
                    i, sd['sim_start_i'],
                    sd['dates'], sd['prices'], sd['volumes'],
                    sd['frn'],   sd['inst'],   sd['fins'],
                ):
                    continue
                score = _score_entry(i, sd['prices'], sd['volumes'],
                                     sc=sc, day=day, hs_data=_hs_data)
                fin = _get_financial_as_of(sd['fins'], day, sc)
                if fin is None:
                    provenance = {
                        'decision_date': day, 'source_row_id': 'NONE',
                        'available_at': None, 'source_key': 'no_financial_row_available',
                    }
                else:
                    provenance = {
                        'decision_date': day,
                        'source_row_id': fin[11] if len(fin) > 11 else 'LEGACY_ROW_WITHOUT_ID',
                        'available_at': fin[10] if len(fin) > 10 else _release_date(fin[0], fin[1], bool(fin[9]), sc),
                        'source_key': f"{fin[0]}Q{fin[1]}:{fin[12] if len(fin) > 12 else ''}",
                    }
                candidates.append((score, sc, sd, i, provenance))
            candidates.sort(key=lambda x: (-x[0], x[1]))
            for score, sc, sd, i, provenance in candidates[:free_slots]:
                _pb[sc] = {'score': score, 'financial_provenance': provenance}

        # ── Phase F: 로테이션 탐지 → _ps/_pb 큐에 추가 ──────────────────
        # 포지션 가득 & 더 좋은 후보 있을 때, 최하위 보유 종목과 교체 신호
        if len(positions) >= current_limit and candidates:
            held_scores = {}
            for held_sc, pos in list(positions.items()):
                if pos.get('hold_days', 0) < 5 or held_sc in _ps:
                    continue
                hidx = date_idx.get(held_sc, {}).get(day, -1)
                if hidx < 0:
                    continue
                held_scores[held_sc] = _score_entry(
                    hidx, stock_data[held_sc]['prices'],
                    stock_data[held_sc]['volumes'],
                    sc=held_sc, day=day, hs_data=_hs_data,
                )
            if held_scores:
                worst_sc    = min(held_scores, key=held_scores.get)
                worst_score = held_scores[worst_sc]
                for score, sc, sd, i, provenance in candidates:
                    if sc in positions or sc in _pb:
                        continue
                    if score >= worst_score * 1.35:  # 1.15→1.35: 수익중 winner 보호
                        _ps[worst_sc] = {
                            'reason': f'로테이션교체(점수{worst_score:.2f}→{score:.2f})',
                        }
                        _pb[sc] = {'score': score, 'financial_provenance': provenance}
                        break

        # ── Phase G: 에쿼티 커브 ──────────────────────────────────────────
        equity_curve.append({'date': day, 'equity': round(_mark_to_market(day))})

    # ── 기간 종료: 미청산 포지션 강제 청산 ─────────────────
    last_day = sim_dates[-1] if sim_dates else None
    for sc, pos in list(positions.items()):
        idx_map = date_idx.get(sc, {})
        sd = stock_data[sc]
        curr, final_reason = _final_liquidation_quote(
            last_day, idx_map, sd['prices'],
            delisting_recovery=(delisting_recovery or {}).get(sc),
        )
        _entry_for_calc = (
            _corp_action_adjusted_entry(corp_action_factors, sc, pos['entry_date'],
                                         last_day or pos['entry_date'], pos['entry_price'])
            if corp_action_factors else pos['entry_price']
        )
        net_amt, net_pct = (_net_profit(
            _entry_for_calc, curr, pos['qty'],
            pos.get('mkt_cap_억', sd.get('mkt_cap_억', 500))
        ) if legacy_mode else common_net_profit(
            _entry_for_calc, curr, pos['qty'],
            pos.get('mkt_cap_억', sd.get('mkt_cap_억', 500)), last_day,
            costs and not realism_off, execution_stats,
            slippage_multiplier=slippage_multiplier,
        ))
        trades.append({
            'stock_code':  sc,
            'entry_date':  pos['entry_date'],
            'exit_date':   last_day or pos['entry_date'],
            'entry_price': pos['entry_price'],
            'exit_price':  curr,
            'qty':         pos['qty'],
            'profit_pct':  net_pct,
            'profit_amt':  net_amt,
            'exit_reason': final_reason,
            'trade_notional': curr * pos['qty'],
            'market_cap_억': pos.get('mkt_cap_억', sd.get('mkt_cap_억', 500)),
            'execution_costs': dict(execution_stats),
        })
        cash += pos.get('cost', pos['entry_price'] * pos['qty']) + net_amt
        del positions[sc]

    # The last daily mark used acquisition cost when a quote was absent. Once
    # final liquidation applies zero recovery, make the terminal equity point
    # agree with the trade ledger and return metrics.
    if last_day:
        terminal = {'date': last_day, 'equity': round(cash)}
        if equity_curve and equity_curve[-1].get('date') == last_day:
            equity_curve[-1] = terminal
        else:
            equity_curve.append(terminal)

    return trades, equity_curve


def _load_delisting_outcomes(conn, stock_codes: list) -> dict:
    """2026-09-22: price_history가 끝나는 지점에서 강제청산하는 종목 중 일부는 부도가
    아니라 포괄적 주식교환ㆍ흡수합병으로 실제 다른 종목 주식(또는 현금)을 받은 것으로
    DART 원문 확인됨(v_trend/v4의 survivorship_integrity 조사 중 000060=메리츠화재→
    138040=메리츠금융지주 1.2657378배 교환 확인, 282690/004200도 합병 확인됐으나 승계
    종목의 정확한 가치는 아직 미확정이라 이 테이블엔 미등재).

    status='confirmed'인 행만 반환 - 근거 없이 추정한 값은 절대 여기 들어가지 않는다
    (이 테이블에 없는 종목은 기존 그대로 zero_recovery 정책 유지, 더 나빠지지 않음).

    반환: {stock_code: (recovery_price, reason)} - recovery_price는 종가1주당 기준.
    """
    if not stock_codes:
        return {}
    placeholders = ",".join("?" for _ in stock_codes)
    rows = conn.execute(
        f"""SELECT stock_code, outcome_type, successor_stock_code, exchange_ratio,
                   successor_reference_date, cash_per_share
            FROM delisting_outcomes
            WHERE stock_code IN ({placeholders}) AND status='confirmed'""",
        stock_codes,
    ).fetchall()
    out: dict = {}
    for code, outcome_type, succ_code, ratio, succ_date, cash in rows:
        if outcome_type == 'cash_buyout' and cash is not None:
            out[code] = (float(cash), '기간종료(합병ㆍ교환 실제가치 반영-현금)')
            continue
        if outcome_type == 'share_exchange' and succ_code and ratio and succ_date:
            succ_row = conn.execute(
                "SELECT close FROM price_history WHERE stock_code=? AND date=?",
                (succ_code, succ_date),
            ).fetchone()
            if succ_row and succ_row[0]:
                out[code] = (float(succ_row[0]) * float(ratio),
                             '기간종료(합병ㆍ교환 실제가치 반영-주식)')
    return out


def _final_liquidation_quote(
    last_day: str | None, idx_map: dict[str, int], prices: list[float],
    delisting_recovery: tuple[float, str] | None = None,
) -> tuple[float, str]:
    """Resolve a period-end quote without carrying a stale observation forward.

    delisting_recovery: _load_delisting_outcomes()가 이 종목에 대해 미리 찾아둔
    (실제_회수가치, 사유) - price_history에 더 이상 시세가 없어도 이게 있으면 우선
    사용한다(부도로 가정한 0.0 대신 실제 확인된 교환/현금가치). 기본 None이면 기존
    동작과 완전히 동일(하위호환)."""
    if last_day and last_day in idx_map:
        return prices[idx_map[last_day]], '기간종료'
    if delisting_recovery is not None:
        return delisting_recovery
    return 0.0, '기간종료(시세부재 전액손실)'


def _final_liquidation_quote_for_code(
    conn, stock_code: str, last_day: str | None, idx_map: dict, prices: list,
) -> tuple[float, str]:
    """Use a confirmed successor/cash outcome when a final quote is absent."""
    quote = _final_liquidation_quote(last_day, idx_map, prices)
    if quote[0] > 0:
        return quote
    recovery = _load_delisting_outcomes(conn, [stock_code]).get(stock_code)
    return _final_liquidation_quote(
        last_day, idx_map, prices, delisting_recovery=recovery,
    )


# ══════════════════════════════════════════════════════════════
#  성과 지표 계산
# ══════════════════════════════════════════════════════════════


def _calc_metrics(trades: list, equity_curve: list,
                  start_date: str, end_date: str,
                  total_capital: float) -> dict:
    if not trades:
        return {
            'total_return_pct': 0, 'ann_return_pct': 0, 'cagr': 0,
            'win_rate': 0, 'total_trades': 0, 'profit_trades': 0,
            'max_drawdown_pct': 0, 'sharpe': 0, 'pl_ratio': 0,
            'total_profit_amt': 0,
            'summary': '해당 기간 동안 신호가 발생한 종목이 없습니다.'
        }

    # A trade row that carries no realised/marked P&L (legacy rows, or a
    # mark-to-market path that predates its profit fields) must not abort the
    # metric block: treat it as zero rather than raising KeyError.
    profit_t = [t for t in trades if float(t.get('profit_amt') or 0.0) > 0]
    loss_t   = [t for t in trades if float(t.get('profit_amt') or 0.0) <= 0]

    total_profit = sum(float(t.get('profit_amt') or 0.0) for t in trades)
    win_rate     = round(len(profit_t) / len(trades) * 100, 1) if trades else 0

    # 손익비 (평균 수익 / 평균 손실)
    avg_win  = sum(float(t.get('profit_amt') or 0.0) for t in profit_t) / len(profit_t) if profit_t else 0
    avg_loss = abs(sum(float(t.get('profit_amt') or 0.0) for t in loss_t)) / len(loss_t) if loss_t else 1
    pl_ratio = round(avg_win / avg_loss, 2) if avg_loss > 0 else 0

    days  = max((datetime.strptime(end_date, '%Y-%m-%d') -
                 datetime.strptime(start_date, '%Y-%m-%d')).days, 1)
    years = days / 365.25

    total_ret_pct = round(total_profit / total_capital * 100, 2) if total_capital else 0
    end_val       = total_capital + total_profit
    if total_capital > 0 and years > 0 and end_val > 0:
        cagr = round(((end_val / total_capital) ** (1 / years) - 1) * 100, 2)
    elif total_capital > 0 and end_val <= 0:
        cagr = -100.0   # 전액 손실
    else:
        cagr = 0
    ann_ret_pct   = round(total_ret_pct / years, 2)

    # MDD (에쿼티 커브 기준)
    peak   = total_capital
    max_dd = 0.0
    for e in equity_curve:
        eq = e['equity']
        if eq > peak:
            peak = eq
        if peak > 0:
            dd = (eq - peak) / peak * 100
            max_dd = min(max_dd, dd)

    # 샤프지수 (일별 수익률, 무위험 3%)
    sharpe = 0.0
    if len(equity_curve) > 5:
        eq_vals = [e['equity'] for e in equity_curve]
        daily_r = [(eq_vals[i] - eq_vals[i - 1]) / eq_vals[i - 1]
                   for i in range(1, len(eq_vals)) if eq_vals[i - 1] > 0]
        if len(daily_r) > 5:
            rf      = 0.03 / 252
            mean_r  = sum(daily_r) / len(daily_r)
            std_r   = (sum((r - mean_r) ** 2 for r in daily_r) / len(daily_r)) ** 0.5
            sharpe  = round((mean_r - rf) / std_r * (252 ** 0.5), 2) if std_r > 0 else 0

    return {
        'total_return_pct':  total_ret_pct,
        'ann_return_pct':    ann_ret_pct,
        'cagr':              cagr,
        'win_rate':          win_rate,
        'total_trades':      len(trades),
        'profit_trades':     len(profit_t),
        'max_drawdown_pct':  round(max_dd, 2),
        'sharpe':            sharpe,
        'pl_ratio':          pl_ratio,
        'total_profit_amt':  int(total_profit),
    }


def _max_drawdown_pct(equity_values: list[float]) -> float:
    """Return peak-to-trough drawdown for engines that maintain their own cash ledger."""
    peak = 0.0
    max_drawdown = 0.0
    for value in equity_values:
        if value <= 0:
            continue
        peak = max(peak, value)
        if peak:
            max_drawdown = min(max_drawdown, (value / peak - 1.0) * 100)
    return round(max_drawdown, 2)


def _settlement_pending_total(pending) -> float:
    """Return the sum of sale proceeds still waiting for T+2 settlement.

    A sale is an executed economic event; the settlement lag only delays the
    cash movement.  Equity and period-end cash must therefore include these
    receivables, otherwise the last two sessions' sale proceeds vanish from
    ``final_cash`` and ``cash_reconciliation`` fails without any trade missing.
    """
    return float(sum(float(amount) for _due, amount in pending))


def _marked_position_result(curr: float, qty: float, commitment: float) -> tuple[float, float, float]:
    """Mark an unfilled period-end position at the last close.

    ``commitment`` is the cash actually reserved at entry (including the buy
    fee).  The marked value is ``curr * qty``; the P&L and percentage are net
    of that commitment.  Releasing the marked value (rather than commitment +
    P&L) keeps the entry fee deducted and preserves
    ``final_cash == initial_cash + sum(profit_amt)``.
    """
    mark_value = float(curr) * float(qty)
    profit_amt = mark_value - float(commitment)
    profit_pct = (profit_amt / float(commitment) * 100.0) if float(commitment) else 0.0
    return mark_value, profit_amt, profit_pct


# ══════════════════════════════════════════════════════════════
#  메인 백테스트
# ══════════════════════════════════════════════════════════════


def _save_result(run_id: str, result: dict):
    # The stored/returned result keeps the historical 252-point tail; the FULL daily curve goes only to backtest_equity_curve.
    full_curve = result.pop('_equity_full', None)
    if _bt_file_sink_dir():
        _bt_sink_write(f"result_{run_id}.json", {
            "run_id": run_id, "result": result,
            "equity_curve_full": full_curve, "file_sink_only": True,
        })
        import os as _os
        if is_allowed(_os.environ.get("BT_RUN_SET_ID")):
            from btfix_p1_8 import capture_result_payload
            _bt_sink_write(f"result_canonical_{run_id}.json", capture_result_payload({"result": result}))
        return
    conn = connect_primary_db(timeout=120)
    conn.execute("""
        UPDATE backtest_runs SET
            status='done',
            total_return_pct=?, ann_return_pct=?, win_rate=?,
            total_trades=?, profit_trades=?, max_drawdown_pct=?,
            trades_json=?, summary_text=?
        WHERE run_id=?
    """, (
        result.get('total_return_pct', 0), result.get('ann_return_pct', 0),
        result.get('win_rate', 0),         result.get('total_trades', 0),
        result.get('profit_trades', 0),    result.get('max_drawdown_pct', 0),
        json.dumps(result, ensure_ascii=False),
        result.get('summary', ''),
        run_id,
    ))
    conn.commit()
    # 2026-09-25 (HANDOFF §10 P1-7): keep the daily equity curve (engine curve if the engine produced one, else a trade-log +
    # price mark-to-market reconstruction). Never let curve storage break saving the result itself.
    try:
        import backtest_equity
        meta = conn.execute("SELECT start_date,end_date,per_stock,max_pos FROM backtest_runs WHERE run_id=?", (run_id,)).fetchone()
        if meta:
            backtest_equity.save_run_curve(conn, run_id, {**result, 'equity_curve': full_curve} if full_curve else result,
                                           meta[0], meta[1], meta[2] or 1e7, meta[3] or 10)
            conn.commit()
    except Exception as exc:  # noqa: BLE001
        try:
            conn.rollback()
        except Exception:  # noqa: BLE001
            pass
        logging.getLogger(__name__).warning("equity curve not stored for %s: %s", run_id, exc)
    conn.close()


# ══════════════════════════════════════════════════════════════
#  V1 매수 시그널 — 미너비니 트렌드 (추세 추종)
# ══════════════════════════════════════════════════════════════


def _is_buy_v1(
    i: int, sim_start_i: int,
    dates: list, prices: list, volumes: list,
    frn_net: list, inst_net: list, _unused_delayed_data: list,
) -> bool:
    """
    V1 트렌드 (미너비니 — 실증 보강):
    마지막 인자는 공용 콜백 시그니처를 맞추기 위한 자리만 차지하는 미사용 값이다
    (원래 이름이 재무 인자와 같아서 audit_selected_strategy_data_availability.py의
    텍스트스캔에 매칭돼 순수 가격/거래량 전략인데도 "지연데이터 사용"으로 오탐
    처리됐다 - 2026-09-22 확인 후 개명, minervini_trend_template.py와 동일 사례).
      [A] 현재가 > MA20 > MA60 (정배열 핵심 2줄)
      [B] 현재가 > MA120 (중기 추세 확인)
      [C] RSI 42~88 → 실증: RSI>70=1.25x (오히려 좋음) → 상한 72→88로 완화
      [D] 거래량 5일 평균 > 20일 평균 × 1.2 (거래량 방향성 확인)
      [E] 52주 범위 65%+ 위치 → 실증 1.54x 최강 알파
    """
    if i < sim_start_i or i < 60:
        return False
    curr = prices[i]
    if curr <= 0:
        return False

    # [E] 52주 범위 65%+ (실증 최강 필터, 먼저 체크)
    if i >= 120 and _52w_pct(prices, i) < 65:
        return False

    ma20  = _ma(prices[max(0, i-19):i+1], 20)
    ma60  = _ma(prices[max(0, i-59):i+1], 60)
    ma120 = _ma(prices[max(0, i-119):i+1], 120) if i >= 120 else None

    # [A] 정배열 MA20 > MA60
    if not (ma20 and ma60):
        return False
    if not (curr > ma20 > ma60):
        return False
    # [B] 중기 추세
    if ma120 and curr < ma120:
        return False
    # [C] RSI — 상한 72→88 (RSI>70 경험적 양호)
    rsi = _rsi(prices[max(0, i-30):i+1], 14)
    if rsi is None or not (42 <= rsi <= 88):
        return False
    # [D] 거래량 방향성: 5일 > 20일 × 1.2
    v20 = _ma(volumes[max(0, i-19):i+1], 20)
    v5  = _ma(volumes[max(0, i-4):i+1], 5)
    if v20 and v5 and v20 > 0 and v5 < v20 * 1.2:
        return False
    return True




def _is_buy_v10(
    i: int, sim_start_i: int,
    dates: list, prices: list, volumes: list,
    frn_net: list, inst_net: list, fin_rows: list,
) -> bool:
    """
    V6 이익폭발 — 실증 보강:
    실증 문제: 매출YoY=0.94x (신호없음), RSI<80 상한이 RSI>70 종목(1.25x) 필터링
    수정: RSI 상한 완화 + 매출 YoY 기준 완화 (52W 필터 제거 — 고성장 알파 차단)
      [A] 영업이익 YoY > 50%
      [B] 매출 YoY > 10% (20%→10%, 실증에서 매출증가 단독 신호 약함)
      [C] 영업이익률 > 5%
      [D] 2분기 연속 영업이익 성장
      [F] RSI 40~88 (상한 80→88, RSI>70=1.25x 경험적 양호)
    52W 필터 제거 이유: 이익폭발 종목은 펀더멘털 드라이브로 52W 어떤 구간에서도
    발생 가능. 필터가 오히려 고성장 알파를 차단 (V6 avg5: +37.5%→+16.0% 확인).
    """
    if i < sim_start_i:
        return False
    d    = dates[i]
    curr = prices[i]

    p_slice = prices[max(0, i - 60): i + 1]
    if len(p_slice) < 60:
        return False
    ma60 = sum(p_slice[-60:]) / 60
    if curr < ma60 * 0.95:
        return False

    # [F] RSI — 상한 80→88
    rsi_val = _rsi(prices[max(0, i - 28): i + 1])
    if rsi_val is None or rsi_val < 40 or rsi_val > 88:
        return False

    # 재무 조건: 공시 지연 적용, 최소 3개 분기 필요
    fin = _get_financial_as_of(fin_rows, d)
    if fin is None:
        return False
    y0, q0, rev0, op0, eps0, bps0, eq0, ni0, roe0, ann0, *_ = fin

    if ann0:   # 연간 데이터는 스킵 (분기 데이터만 사용)
        return False
    if op0 is None or rev0 is None or op0 <= 0 or rev0 <= 0:
        return False

    # 영업이익률 [C]
    op_margin = op0 / rev0 * 100 if rev0 > 0 else 0
    if op_margin < 5.0:
        return False

    # 1년 전 동일 분기 (YoY 비교)
    ya_candidates = [r for r in fin_rows
                     if r[1] == q0 and r[0] == y0 - 1 and not r[9]
                     and (r[10] if len(r) > 10 and r[10] else _release_date(r[0], r[1], bool(r[9]))) <= d]
    if not ya_candidates:
        return False
    ya = ya_candidates[0]
    op_ya, rev_ya = ya[3], ya[2]   # [3]=operating_profit, [2]=revenue
    if op_ya is None or rev_ya is None or op_ya <= 0 or rev_ya <= 0:
        return False

    # [A] 영업이익 YoY
    op_yoy = (op0 - op_ya) / abs(op_ya) * 100
    if op_yoy < 50:
        return False

    # [B] 매출 YoY (완화: 20→10, 매출증가 단독신호 약함)
    rev_yoy = (rev0 - rev_ya) / rev_ya * 100
    if rev_yoy < 10:
        return False

    # [D] 2분기 연속 성장: 직전 분기 데이터 확인
    prev_q = q0 - 1 if q0 > 1 else 4
    prev_y = y0 if q0 > 1 else y0 - 1
    prev_candidates = [r for r in fin_rows
                       if r[1] == prev_q and r[0] == prev_y and not r[9]
                       and (r[10] if len(r) > 10 and r[10] else _release_date(r[0], r[1], bool(r[9]))) <= d]
    if prev_candidates:
        op1 = prev_candidates[0][3]   # [3]=operating_profit
        if op1 is not None and op1 > 0 and op0 < op1 * 0.8:
            # 직전 분기보다 영업이익이 20% 이상 감소하면 탈락
            return False

    return True


# ══════════════════════════════════════════════════════════════
#  경험적 신호 — 52주 강세 돌파 (52W Breakout Momentum)
#
#  실증 분석 결론 (2020~2025, 982,889 샘플):
#    52주 고점 근처(70%+): win_rate 17.5% (base 11.3%, 리프트 1.54x) ← 최강
#    MA위+5일상승+52W고점 조합: 1.64x 리프트
#    RSI<40 (과매도):            0.87x — 오히려 불리
#    매출 증가:                    0.94x — 신호 없음
#
#  결론: "강한 것은 더 강해진다" — 과매도/역발상 아닌 모멘텀이 실증적 알파
# ══════════════════════════════════════════════════════════════


def _is_buy_v11(
    i: int, sim_start_i: int,
    dates: list, prices: list, volumes: list,
    frn_net: list, inst_net: list, fin_rows: list,
) -> bool:
    """
    V7 이익가속 YoY (2026-06-26 재설계 — 계절성 제거):
    ★ 적합장세: 하락장(α+11.5%), AI랠리(α+15.7%). 광역 상승장/회복장은 부진.
    분기 공시 지연 한계(45일) → 이익 개선이 주가에 선반영된 후 매수되는 구조적 제약.
    YoY(전년 동기 대비)로 계절성을 제거하고 스마트머니 동반 확인.

      [A] 최근 분기 영업이익 YoY > 30% (계절성 무관, 전년 동기 대비 이익 가속)
      [B] 직전 분기도 흑자 + YoY 양수 성장 (연속 이익 개선 확인)
      [C] 52주 범위 상위 50~88% (가격 방향성 확인, 극단 과매수 제외)
      [D] MA20 > MA60 (단기-중기 추세 정배열)
      [E] 기관 OR 외국인 5일 합산 순매수 (AND→OR, 스마트머니 유입)
    """
    if i < sim_start_i or i < 120:
        return False
    d    = dates[i]
    curr = prices[i]

    # [C] + [D]: 가격 모멘텀 필터
    p_slice = prices[max(0, i - 252): i + 1]
    if len(p_slice) < 60:
        return False
    ma20 = sum(p_slice[-20:]) / 20
    ma60 = sum(p_slice[-60:]) / 60

    # [D] 단기-중기 추세 정배열
    if not (curr > ma20 and ma20 > ma60):
        return False

    # [C] 52주 범위 상위 50~88% (너무 낮으면 아직 안 움직임, 너무 높으면 이미 소진)
    p252 = p_slice[-252:] if len(p_slice) >= 252 else p_slice
    p52w_high = max(p252)
    p52w_low  = min(p252)
    if p52w_high > p52w_low:
        range_pct = (curr - p52w_low) / (p52w_high - p52w_low)
        if range_pct < 0.50 or range_pct > 0.88:
            return False

    # [E] 기관 OR 외국인 5일 합산 양수
    if i >= 5:
        inst5 = sum(inst_net[max(0, i - 4): i + 1])
        frn5  = sum(frn_net[max(0, i - 4): i + 1])
        if inst5 <= 0 and frn5 <= 0:
            return False

    # 재무: 분기 데이터 (공시 지연 적용)
    available = [r for r in fin_rows
                 if not r[9] and r[1] in (1, 2, 3, 4)
                 and (r[10] if len(r) > 10 and r[10] else _release_date(r[0], r[1], bool(r[9]))) <= d]
    available.sort(key=lambda r: (r[0], r[1]), reverse=True)

    if len(available) < 1:
        return False

    # YoY 조회용 dict (연도+분기 키)
    by_quarter: dict = {}
    for r in available:
        key = (r[0], r[1])
        if key not in by_quarter:
            by_quarter[key] = r

    f0 = available[0]
    year0, q0 = f0[0], f0[1]
    op0 = f0[3]
    if op0 is None or op0 <= 0:
        return False

    # [A] 최근 분기 YoY > 30% (전년 동기 대비, 계절성 제거)
    f0_yoy = by_quarter.get((year0 - 1, q0))
    if f0_yoy is None or f0_yoy[3] is None or f0_yoy[3] <= 0:
        return False
    if (op0 - f0_yoy[3]) / f0_yoy[3] < 0.30:
        return False

    # [B] 직전 분기도 흑자 + YoY 양수 (연속 이익 개선)
    if len(available) >= 2:
        f1 = available[1]
        year1, q1 = f1[0], f1[1]
        op1 = f1[3]
        if op1 is None or op1 <= 0:
            return False  # 직전 분기 적자 제외
        f1_yoy = by_quarter.get((year1 - 1, q1))
        if f1_yoy is not None and f1_yoy[3] is not None and f1_yoy[3] > 0:
            if op1 <= f1_yoy[3]:  # 직전 분기 YoY 감소면 제외
                return False

    return True


def _composite_financial_inputs(fin_rows: list, d: str) -> list:
    """_score_stock()이 d 시점에 읽는 재무 행(흑자전환 f0·f1·전년동기, 가치보너스 최신행)."""
    def _avail(r):
        return r[10] if len(r) > 10 and r[10] else _release_date(r[0], r[1], bool(r[9]))
    available = [r for r in fin_rows if not r[9] and r[1] in (1, 2, 3, 4) and _avail(r) <= d]
    available.sort(key=lambda r: (r[0], r[1]), reverse=True)
    out = []
    if available:
        out.append(("ta_f0", available[0]))
        if len(available) >= 2:
            out.append(("ta_f1", available[1]))
        y0, q0 = available[0][0], available[0][1]
        ya = [r for r in fin_rows if r[1] == q0 and r[0] == y0 - 1 and not r[9] and _avail(r) <= d]
        if ya:
            out.append(("ta_year_ago", ya[0]))
    latest = _get_financial_as_of(fin_rows, d)
    if latest is not None:
        out.append(("value_latest", latest))
    return out


def _event_date_basis(stock_code: str, ev_date: str) -> str:
    """이벤트 날짜가 fin_disclosure_dates 실측 공시일인지(없으면 법정기한 추정) 판별."""
    for (code, _y, _q, _ia), avail in _DISC_DATES.items():
        if code == stock_code and avail == ev_date:
            return "actual_disclosure"
    return "statutory_estimate"


def _v11_financial_inputs(fin_rows: list, d: str) -> list:
    """_is_buy_v11()이 d 시점에 읽는 재무 행을 같은 규칙으로 재현(증거 원장용).

    반환: [(role, row), ...] — 최신 분기 f0, 전년동기 f0_yoy, 직전 분기 f1, 그 전년동기 f1_yoy.
    """
    available = [r for r in fin_rows
                 if not r[9] and r[1] in (1, 2, 3, 4)
                 and (r[10] if len(r) > 10 and r[10] else _release_date(r[0], r[1], bool(r[9]))) <= d]
    available.sort(key=lambda r: (r[0], r[1]), reverse=True)
    if not available:
        return []
    by_quarter: dict = {}
    for r in available:
        by_quarter.setdefault((r[0], r[1]), r)
    out = [("f0", available[0])]
    f0_yoy = by_quarter.get((available[0][0] - 1, available[0][1]))
    if f0_yoy is not None:
        out.append(("f0_yoy", f0_yoy))
    if len(available) >= 2:
        f1 = available[1]
        out.append(("f1", f1))
        f1_yoy = by_quarter.get((f1[0] - 1, f1[1]))
        if f1_yoy is not None:
            out.append(("f1_yoy", f1_yoy))
    return out


# ══════════════════════════════════════════════════════════════
#  V12 매수 시그널 — 섹터 대세 상승 (효성중공업·LS Electric 유형)
# ══════════════════════════════════════════════════════════════


def _sell_signal_vbr_newhigh_fail(i: int, sd: dict, pos: dict) -> Optional[str]:
    """V8 52W돌파 — 신고가 갱신 실패: 진입 근거(52주 신고가 돌파)가 최근 40거래일간
    재확인되지 않으면(신고가 갱신 실패) 추세 소진으로 보고 청산.
    2026-07-17 실증: 6기간 검증 결과 기각(ledger 참조), 기본 미적용."""
    held = pos.get('hold_days', 0)
    if held < 40:
        return None
    prices = sd['prices']
    if i < 40:
        return None
    recent40_high = max(prices[i-39:i+1])
    if prices[i] < recent40_high * 0.999:  # 최근 40일 내 신고가 갱신 없음
        # 40일 윈도 전체에서 신고가가 '오늘' 갱신됐는지 체크(위 조건이 항상 참이 아니게)
        window_max_idx = prices.index(recent40_high, i-39, i+1)
        if window_max_idx < i - 5:  # 신고가가 5일 이상 전 → 최근 갱신 없음
            return "신고가갱신실패(V8)"
    return None




def _run_generic_backtest_with_sc(version: str, signal_fn,
                                   start_date: str, end_date: str,
                                   per_stock: float, max_positions: int,
                                   run_name: str, run_id: str,
                                   stop_loss: float, take_profit: float,
                                   mktcap_min: int = 1000,
                                   selection_order: str = None,
                                   data_asof_ts: str = None) -> str:    # 기본값 1000억 (억원 단위)
    """
    _run_generic_backtest와 동일하나 signal_fn에 _sc(stock_code) 키워드 인자를 전달.
    V10+HS, V11+HS처럼 시그널 함수가 종목 코드 접근이 필요한 경우 사용.
    """
    _requested_end = end_date
    end_date = confirmed_end_date(end_date)  # 잠정(KRX 확정 전) 가격 제외 — REVIEW_PLAN §23-2 ②
    init_backtest_db()
    run_id = run_id or str(uuid.uuid4())[:8]
    conn = connect_primary_db(readonly=bool(_bt_file_sink_dir()), timeout=120)
    if not _bt_file_sink_dir():
        conn.execute("""
            INSERT INTO backtest_runs (run_id,name,start_date,end_date,per_stock,max_pos,status)
            VALUES (?,?,?,?,?,?,'running')
            ON CONFLICT (run_id) DO UPDATE SET status='running'
        """, (run_id, run_name, start_date, end_date, per_stock, max_positions))
        conn.commit()
    record_requested_end(run_id, _requested_end, end_date)   # 요청·실제 end 둘 다 남김(§25-2 ②)
    _sel_order = _resolve_selection_order(selection_order, default="score")

    try:
        warmup_start = (datetime.strptime(start_date, '%Y-%m-%d')
                        - timedelta(days=450)).strftime('%Y-%m-%d')
        sim_dates = [r[0] for r in conn.execute("""
            SELECT DISTINCT date FROM price_history
            WHERE stock_code='^KS11' AND date>=? AND date<=? AND close>0
            ORDER BY date ASC
        """, (start_date, end_date)).fetchall()]

        fin_all: Dict[str, list] = {}
        fin_asof_clause = " AND f.updated_at <= ?" if data_asof_ts else ""
        fin_query = f"""
            SELECT f.stock_code, f.year, f.quarter,
                   f.revenue, f.operating_profit, f.eps, f.bps,
                   f.total_equity, f.net_income, f.roe,
                   CASE WHEN f.is_annual=1 THEN 1 ELSE 0 END,
                   COALESCE(d.avail_date,
                     CASE WHEN f.is_annual=1 THEN printf('%d-03-31', f.year+1)
                          WHEN f.quarter=1 THEN printf('%d-05-15', f.year)
                          WHEN f.quarter=2 THEN printf('%d-08-15', f.year)
                          WHEN f.quarter=3 THEN printf('%d-11-15', f.year)
                          ELSE COALESCE((SELECT a.avail_date FROM fin_disclosure_dates a WHERE a.stock_code=f.stock_code AND a.year=f.year AND a.quarter=4 AND a.is_annual=1), printf('%d-03-31', f.year+1)) END) as avail_date,
                   f.id, f.report_type
            FROM {preferred_period_source('financial_data', 'f')} f
            LEFT JOIN fin_disclosure_dates d ON
                d.stock_code = f.stock_code AND d.year = f.year
                AND d.quarter = CASE WHEN f.is_annual=1 THEN 4 ELSE f.quarter END
                AND d.is_annual = CASE WHEN f.is_annual=1 THEN 1 ELSE 0 END
            WHERE NOT EXISTS (SELECT 1 FROM stock_collection_config q WHERE q.stock_code=f.stock_code AND q.config_key='fs_quirk:dart_unit_error' AND q.config_value LIKE '%' || (CASE WHEN f.is_annual=1 THEN CAST(f.year AS TEXT) || 'Y' ELSE CAST(f.year AS TEXT) || 'Q' || CAST(f.quarter AS TEXT) END) || f.report_type || '%') AND ((f.is_annual=0 AND f.quarter BETWEEN 1 AND 4) OR (f.is_annual=1)){fin_asof_clause}
            ORDER BY f.stock_code, f.year, f.quarter, f.updated_at DESC, f.id DESC
        """
        for r in conn.execute(fin_query, ([data_asof_ts] if data_asof_ts else [])).fetchall():
            fin_all.setdefault(r[0], []).append(r[1:])

        stock_codes = [r[0] for r in conn.execute("""
            SELECT ph.stock_code, COUNT(*) AS cnt
            FROM price_history ph
            INNER JOIN (
                SELECT stock_code FROM stock_universe
                WHERE market_cap >= ?
                  AND LENGTH(stock_code)=6 AND stock_code GLOB '[0-9][0-9][0-9][0-9][0-9][0-9]'
                  AND (kind_stkcert_nm IS NULL OR kind_stkcert_nm NOT LIKE '%우선주%')
            ) su ON ph.stock_code = su.stock_code
            WHERE ph.date>=? AND ph.date<=? AND ph.close>0
            GROUP BY ph.stock_code HAVING COUNT(*) >= 200
        """, (mktcap_min, warmup_start, end_date)).fetchall()]
        # 2026-09-20 정책 변경: 문제 있는 종목만 제외하고 계속한다(v4류 넓은
        # 유니버스 전략이 시장 전역 사소한 미확정 건 하나로 통째로 막히던 문제
        # 해소 - price_integrity.assert_research_prices 문서화 참고).
        universe_candidate_count = len(stock_codes)
        excluded = assert_research_prices(conn, stock_codes, warmup_start, end_date, exclude=True)
        if excluded:
            stock_codes = [sc for sc in stock_codes if sc not in excluded]
        delisting_recovery = _load_delisting_outcomes(conn, stock_codes)
        mktcap_map = {}
        if stock_codes:
            ph = ",".join("?" * len(stock_codes))
            mktcap_map = {
                sc: (float(mc) if mc is not None else mktcap_min)
                for sc, mc in conn.execute(
                    f"SELECT stock_code, market_cap FROM stock_universe WHERE stock_code IN ({ph})",
                    stock_codes,
                ).fetchall()
            }

        stock_data: Dict[str, dict] = {}
        prov = provisional_rows(conn, warmup_start, end_date)   # 잠정 개별 행 제외(§25-2 ①)
        for sc in stock_codes:
            rows = conn.execute("""
                SELECT date, close, COALESCE(volume,0),
                       COALESCE(frn_net_buy,0), COALESCE(inst_net_buy,0)
                FROM price_history
                WHERE stock_code=? AND date>=? AND date<=? AND close>0
                ORDER BY date ASC
            """, (sc, warmup_start, end_date)).fetchall()
            if prov:
                rows = [r for r in rows if (sc, str(r[0])[:10]) not in prov]
            if len(rows) < 200:
                continue
            dates   = [r[0] for r in rows]
            prices  = [float(r[1]) for r in rows]
            volumes = [float(r[2]) for r in rows]
            frn     = [float(r[3]) for r in rows]
            inst    = [float(r[4]) for r in rows]
            sim_start_i = next((i for i, d in enumerate(dates) if d >= start_date), len(dates))
            stock_data[sc] = {
                'dates': dates, 'prices': prices, 'volumes': volumes,
                'frn': frn, 'inst': inst, 'fins': fin_all.get(sc, []),
                'sim_start_i': sim_start_i,
                'mkt_cap_억': mktcap_map.get(sc, mktcap_min),
            }

        kospi_prices = {r[0]: r[1] for r in conn.execute("""
            SELECT date, close FROM price_history
            WHERE stock_code='^KS11' AND close>0 AND date>=? AND date<=?
        """, (warmup_start, end_date)).fetchall()}

        # O(1) 날짜 → 인덱스 사전 (핵심 성능 최적화)
        date_idx = {sc: {dt: idx for idx, dt in enumerate(d['dates'])}
                    for sc, d in stock_data.items()}

        # KOSPI MA120 사전계산
        kp_vals = [kospi_prices.get(d, 0) for d in sim_dates]
        kp_valids: list = []
        kma120_map: dict = {}
        for ki, sim_date in enumerate(sim_dates):
            kp = kp_vals[ki]
            if kp > 0:
                kp_valids.append(kp)
            kma120_map[sim_date] = (sum(kp_valids[-120:]) / len(kp_valids[-120:])
                                    if len(kp_valids) >= 120 else 0)

        trades = []
        equity_curve = []
        portfolio: Dict[str, dict] = {}
        cash = per_stock * max_positions

        for sim_date in sim_dates:
            kp = kospi_prices.get(sim_date, 0)
            kp_ma120 = kma120_map.get(sim_date, 0)
            market_bullish = kp > kp_ma120 if kp_ma120 > 0 else True

            # 매도 체크
            for sc in list(portfolio.keys()):
                sd = stock_data.get(sc)
                if sd is None:
                    continue
                i = date_idx.get(sc, {}).get(sim_date, -1)
                if i < 0:
                    continue
                curr = sd['prices'][i]
                pos = portfolio[sc]
                entry = pos['entry_price']
                pct = (curr - entry) / entry
                peak = max(pos.get('peak', entry), curr)
                pos['peak'] = peak
                days_held = pos.get('days_held', 0) + 1
                pos['days_held'] = days_held

                reason = None
                if pct >= take_profit:
                    reason = f'익절 {pct*100:.1f}%'
                elif pct <= stop_loss:
                    reason = f'손절 {pct*100:.1f}%'
                elif (peak - entry) / entry > 0.05 and (curr - peak) / peak < -0.10:
                    reason = f'추적손절 {(curr-peak)/peak*100:.1f}%'
                elif days_held > 5:
                    prices_slice = sd['prices'][max(0, i - 60):i + 1]
                    ma60 = sum(prices_slice[-60:]) / len(prices_slice[-60:]) if len(prices_slice) >= 60 else 0
                    if ma60 > 0 and curr < ma60:
                        reason = 'MA60붕괴'

                if reason:
                    profit_amt, return_pct = _net_profit(
                        entry, curr, pos['qty'],
                        pos.get('mkt_cap_억', sd.get('mkt_cap_억', 500))
                    )
                    cash += entry * pos['qty'] + profit_amt
                    trades.append({
                        'stock_code': sc, 'stock_name': pos.get('stock_name', sc),
                        'entry_date': pos['entry_date'],
                        'exit_date': sim_date, 'entry_price': entry, 'exit_price': curr,
                        'qty': pos['qty'], 'profit_amt': profit_amt,
                        'return_pct': return_pct, 'reason': reason,
                    })
                    del portfolio[sc]

            # 매수 체크
            if market_bullish and len(portfolio) < max_positions:
                sigs = []
                for sc, sd in stock_data.items():
                    if sc in portfolio:
                        continue
                    i = date_idx.get(sc, {}).get(sim_date, -1)
                    if i < 0 or i < sd['sim_start_i']:
                        continue
                    buy = signal_fn(
                        i, sd['sim_start_i'],
                        sd['dates'], sd['prices'], sd['volumes'],
                        sd['frn'], sd['inst'], sd['fins'],
                        _sc=sc,
                    )
                    if buy:
                        momentum_3m = (
                            sd['prices'][i] / sd['prices'][i - 63] - 1.0
                            if i >= 63 and sd['prices'][i - 63] > 0 else float("-inf")
                        )
                        sigs.append((sc, momentum_3m, 0.0))
                for sc, _score, _secondary in _sort_selection_candidates(sigs, _sel_order, sim_date):
                    if len(portfolio) >= max_positions:
                        break
                    sd = stock_data[sc]
                    i = date_idx.get(sc, {}).get(sim_date, -1)
                    curr = sd['prices'][i]
                    qty = max(1, int(per_stock / curr))
                    if cash >= curr * qty:
                        cash -= curr * qty
                        portfolio[sc] = {
                            'entry_date': sim_date, 'entry_price': curr,
                            'qty': qty, 'peak': curr, 'days_held': 0,
                            'mkt_cap_억': sd.get('mkt_cap_억', mktcap_min),
                        }

            total_val = cash + sum(
                pos['qty'] * (stock_data[sc]['prices'][date_idx[sc].get(sim_date, -1)]
                              if date_idx[sc].get(sim_date, -1) >= 0
                              else pos['entry_price'])
                for sc, pos in portfolio.items() if sc in stock_data
            )
            equity_curve.append({'date': sim_date, 'equity': total_val})

        # 강제 청산
        last_day = sim_dates[-1] if sim_dates else end_date
        for sc, pos in portfolio.items():
            sd = stock_data.get(sc)
            if sd:
                idx_map = {day: idx for idx, day in enumerate(sd['dates'])}
                last_p, final_reason = _final_liquidation_quote(
                    last_day, idx_map, sd['prices'],
                    delisting_recovery=delisting_recovery.get(sc),
                )
                profit_amt, return_pct = _net_profit(
                    pos['entry_price'], last_p, pos['qty'], pos.get('mkt_cap_억', 500)
                )
                trades.append({
                    'stock_code': sc, 'stock_name': pos.get('stock_name', sc),
                    'entry_date': pos['entry_date'],
                    'exit_date': last_day,
                    'entry_price': pos['entry_price'], 'exit_price': last_p,
                    'qty': pos['qty'],
                    'profit_amt': profit_amt,
                    'return_pct': return_pct,
                    'reason': final_reason,
                })

        metrics = _calc_metrics(trades, equity_curve, start_date, end_date,
                                per_stock * max_positions)

        # 종목별 손익 요약
        from collections import defaultdict
        per_name: Dict[str, float] = defaultdict(float)
        for t in trades:
            per_name[t.get('stock_name', t['stock_code'])] += t['profit_amt']
        top_winners = sorted(per_name.items(), key=lambda x: -x[1])[:5]
        top_losers  = sorted(per_name.items(), key=lambda x:  x[1])[:5]

        summary_text = (
            f"기간: {start_date} ~ {end_date}\n"
            f"전략: {version} | CAGR: {metrics.get('cagr', 0):.1f}% | "
            f"MDD: {metrics.get('max_drawdown_pct', 0):.1f}% | "
            f"승률: {metrics.get('win_rate', 0):.1f}% | "
            f"거래: {metrics.get('total_trades', 0)}건"
        )

        result = {
            **metrics,
            'equity_curve': equity_curve[-252:],
            '_equity_full': equity_curve,   # full daily curve for backtest_equity_curve storage only; popped in _save_result (2026-09-26)
            'trades':       sorted(trades, key=lambda x: x.get('exit_date', ''), reverse=True),
            'top_winners':  [{'name': k, 'profit': int(v)} for k, v in top_winners],
            'top_losers':   [{'name': k, 'profit': int(v)} for k, v in top_losers],
            'summary':      summary_text,
        }
        conn.close()
        _save_result(run_id, result)
    except Exception as e:
        try:
            if _bt_file_sink_dir():
                _bt_sink_write(f"error_{run_id}.json", {"run_id": run_id, "error": str(e), "file_sink_only": True})
            else:
                conn.execute("UPDATE backtest_runs SET status='error',summary_text=? WHERE run_id=?",
                             (str(e), run_id))
                conn.commit()
        except Exception:
            pass
        finally:
            conn.close()
        logger.error(f"[백테스트/{version}] 오류: {e}", exc_info=True)
    return run_id




def _sell_signal_v1(i: int, sd: dict, pos: dict) -> Optional[str]:
    """V1 MA추세추종 — 데스크로스: 매수 조건(MA정배열) 자체가 역전될 때 청산
    기존 방식(손실권 -7% 한정)은 손절 역할과 중복/경쟁 → 비효율.
    새 접근: MA20이 MA60 아래로 실제 교차(데스크로스) = 정배열의 직접적 붕괴.
    이익/손실 무관하게 발동. 15일 이상 보유 후에만 (초기 휩소 방지).
    """
    prices = sd['prices']
    held   = pos.get('hold_days', 0)
    if held < 15 or i < 3:
        return None
    # 현재 MA
    ma20_c = _ma(prices[max(0, i-19):i+1], 20)
    ma60_c = _ma(prices[max(0, i-59):i+1], 60)
    # 2일 전 MA (데스크로스 교차 감지)
    ma20_p = _ma(prices[max(0, i-21):i-1], 20)
    ma60_p = _ma(prices[max(0, i-61):i-1], 60)
    if not all([ma20_c, ma60_c, ma20_p, ma60_p]):
        return None
    # 이전: MA20 >= MA60 → 현재: MA20 < MA60 × 0.999 (데스크로스 확정)
    if ma20_p >= ma60_p * 0.999 and ma20_c < ma60_c * 0.999:
        return "데스크로스(V1)"
    return None




def _sell_signal_v2_momentum(i: int, sd: dict, pos: dict) -> Optional[str]:
    """V2 가치매수 — 순수 시그널 기반 청산 (2026-07-17 실증):
    768개 트레이드 고점분석 — 중앙값 고점도달 175거래일(임의 max_hold와 무관),
    고점 이후 10일 평균 반납폭 +27.5%p. 반납이 큰 그룹에서 공통 관측된 두 신호:
    모멘텀반전(20일 수익률 음전환, 반납 33.3%p vs 미발생 23.2%p)
    + 거래량급감(고점 대비 반토막, 반납 31.1%p vs 미발생 23.7%p).
    두 신호 동시 발생 시 즉시 청산 — '몇일 보유'가 아니라 '시장이 꺾인 증거'로 매도.
    """
    held = pos.get('hold_days', 0)
    if held < 20:
        return None
    prices = sd['prices']
    if i < 25 or i - 20 < 0:
        return None
    mom_now = (prices[i] - prices[i - 20]) / prices[i - 20] if prices[i - 20] > 0 else 0
    if mom_now >= 0:
        return None  # 모멘텀 아직 양전 — 매도 안함
    vols = sd['volumes']
    if i < 5:
        return None
    v_peak5 = max(vols[max(0, i - 20):i + 1]) if i >= 1 else 0
    v_now = vols[i]
    if v_peak5 <= 0 or v_now >= v_peak5 * 0.5:
        return None  # 거래량 급감 아직 미확인
    return "모멘텀반전+거래량급감(V2)"




def _run_generic_backtest(version: str, signal_fn,
                           start_date: str, end_date: str,
                           per_stock: float, max_positions: int,
                           run_name: str, run_id: str,
                           stop_loss: float, take_profit: float,
                           trail_stop: float = -0.10,
                           mktcap_min: int = 1000,     # 기본값 1000억 (억원 단위)
                           max_new_per_month: int = 10,
                           use_market_filter: bool = True,
                           strategy_key: str = None,
                           sell_signal_fn = None,
                           entry_bonus_fn = None,          # (code, day)→float: 보너스 큰 종목 우선 진입 (0이면 기존 순서 유지)
                           asof_mktcap: bool = True,       # 2026-07-13 기본화: as-of 시총(당일 주가×상장주식수) — 현재시총 룩어헤드 제거
                           avoid_overheat: float = None,   # 진입일 40일 수익률 +N(1.0=+100%) 초과 급등주 제외 (V-GC 채택 필터)
                           chart_confluence: bool = False,  # 2026-07-18: 일봉+주봉+캔들 컨플루언스(2/3 합의) 진입게이트+고점청산 (공통 모듈)
                           data_asof_ts: str = None,
                           fast_crash_gate: bool = False,   # 2026-09-04 실험(opt-in): 아래 참조
                           fast_crash_drop: float = -0.07,
                           fast_crash_days: int = 3,
                           vol_scale_gate: bool = False,     # 2026-09-04 실험(opt-in): 아래 참조
                           vol_scale_lookback: int = 5,
                           vol_scale_threshold: float = 0.025,
                           vol_scale_factor: float = 0.5,
                           vol_scale_smooth: bool = False,
                           value_trap_gate: bool = False,    # 2026-09-06 신규(opt-in): 아래 참조
                           value_trap_min_tvol_억: float = 3.0,
                           value_trap_max_concentration: float = 50.0,
                           value_trap_extreme_concentration: float = 75.0,
                           adjusted_prices: bool = None,     # W2: None이면 ADJUSTED_PRICES_DEFAULT
                           adjusted_window: int = INDICATOR_MAX_WINDOW,
                           selection_order: str = None,
                           legacy_mode: bool = False,
                           pit_financials: bool = False,
                           run_set_id: str = None,
                           run_set_member: dict = None,
                           pit_universe: bool = False,
                           execution_contract: bool = None,
                           survivorship_contract: bool = None) -> str:     # §26-2 ①: None이면 조정가격 모드 'score', 아니면 'code'(옛 동작)
    """V10/V11 공통 백테스트 실행기 (V4 run_backtest 구조 재활용).
    use_market_filter=False: V11 흑자전환처럼 하락장에서도 매수해야 하는 전략에 사용.
    strategy_key: DB에 저장할 전략 키 (v10, v11, v_trend 등). None이면 'combo' 기본값.

    fast_crash_gate: 2026-09-04 신규(opt-in, 기본 False — 기존 결과 불변). 시장필터가
    KOSPI MA60/MA120 기반이라 2024-08-05류 급락(2거래일 -12%)이나 2026-07 폭락
    (한 달 -20%대) 초반엔 이평선이 아직 안 무너져 신규매수를 못 막는 문제를 보완 —
    최근 fast_crash_days거래일 KOSPI 수익률이 fast_crash_drop 이하로 급락하면
    MA필터와 별개로 신규매수만 즉시 차단한다(보유종목 손절 판정·D+1 시가체결 로직은
    변경 없음 — gap risk 자체를 없애진 못하고, 이미 물린 포지션을 구하지도 못함.
    "추가로 물리는 것"만 막는 보수적 조치). walk-forward 6구간 비교 검증 결과
    (2026-09-04) 상승장 기회비용이 하락장 방어보다 커 기본값 유지, value/
    turnaround/regime_adaptive/composite에는 배선하지 않음(value는 하락장에도
    매수하는 게 전략 정체성이라 애초에 부적합).

    vol_scale_gate: 2026-09-04 신규(opt-in, 기본 False). fast_crash_gate가 "신규매수
    완전 차단"이라 반등을 통째로 놓치는 문제(walk-forward에서 확인)의 대안 —
    진입 자체는 막지 않고, 최근 vol_scale_lookback거래일 KOSPI 일변동 표준편차가
    vol_scale_threshold(기본 2.5%, 평시 KOSPI 일변동은 대략 1% 내외) 이상이면 그날
    신규 진입 티켓 크기만 vol_scale_factor(기본 0.5)배로 축소한다. turnaround
    2024-08-05·2026-07 폭락 사례 둘 다 손절이 -10~-13% 문턱을 크게 넘어(-20~-30%)
    체결됐는데(D close 신호→D+1 시가 체결 갭 리스크), 이건 진입 자체를 막을 수는
    없지만 갭이 나더라도 포지션당 손실 절대금액을 줄여 반등 참여는 유지한다.
    v2/composite walk-forward(2026-09-04)에서는 거래빈도가 높아(구간당 74~193건)
    이분법 컷이 상승장 출렁임에도 자주 걸려 순손해였음 — threshold(2.5/3.5/4.5/6%)
    를 올려도 폭락 방어만 옅어지고 상승장 손해는 회복되지 않아 채택 안 함(turnaround
    는 거래빈도가 낮아 순개선, 기본값 채택).

    vol_scale_smooth: 2026-09-04 신규(opt-in, vol_scale_gate=True일 때만 의미).
    이분법(문턱 넘으면 factor, 아니면 1.0) 대신 vol_scale_threshold를 초과한
    정도에 반비례해 연속적으로 축소한다(factor = max(vol_scale_factor,
    threshold/실제변동성)) — 문턱을 살짝 넘는 보통 출렁임은 살짝만 줄이고, 진짜
    폭락(변동성이 문턱의 몇 배)만 vol_scale_factor 바닥까지 강하게 축소해
    상승장 기회비용을 줄이면서 폭락 방어는 유지하려는 시도.

    value_trap_gate: 2026-09-06 신규(opt-in, 기본 False). 흑자+저PBR(<1.2) 24,218건
    walk-forward 연구 결과, "60일 평균거래대금 < value_trap_min_tvol_억(기본 3억)
    AND 대주주+특수관계인 지분 > value_trap_max_concentration(기본 50%)" 조합(n=38)은
    6개월 forward return 평균 +0.5%/정체·하락(≤5%) 68.4%로, 나머지 전체(평균
    +22.3%/정체·하락 50.4%) 대비 확연히 나빴다(미원화학 실사례가 이 패턴).
    지분 value_trap_extreme_concentration(기본 75%) 이상은 조합 조건과 무관하게
    단독으로도 나쁨(평균 -1.2%/중앙값 -14.6%/정체·하락 73.3%). 후보 종목이 이
    조건에 해당하면 신규 매수 후보에서 제외한다(보유 포지션 청산 로직은 불변).
    data_asof_ts: 2026-09-04 신규. financial_data는 DART재검증 백그라운드 잡
    (scripts/data_integrity_followup.py, 매일 00:05)이 계속 값을 UPDATE하므로,
    이 값 없이 같은 과거 구간을 재실행하면 실행 시점마다 다른 재무값을 읽어
    value/v2처럼 문턱값 근처 신호가 흔들릴 수 있다(회귀검증 재현성 붕괴 원인).
    'YYYY-MM-DD HH:MM:SS' 형식으로 주면 그 시각까지 반영된 재무값만 사용해
    재실행해도 항상 동일한 결과를 보장한다. None이면 실행 시작 시각으로 자동 고정하고
    그 값을 run spec에 저장한다.
    """
    def _generic_profit(entry_p, exit_p, qty, mkt_cap, trade_date=None,
                        participation_ratio=0.0,
                        entry_participation_ratio=None,
                        exit_participation_ratio=None):
        """legacy_mode는 이관 전 자체 비용 규칙을 보존한다."""
        if legacy_mode:
            return _net_profit(entry_p, exit_p, qty, mkt_cap)
        return common_net_profit(entry_p, exit_p, qty, mkt_cap, trade_date, True,
                                 participation_ratio=participation_ratio,
                                 entry_participation_ratio=entry_participation_ratio,
                                 exit_participation_ratio=exit_participation_ratio)

    try:
        from btfix_engine_boundary import merge_engine_kwargs as _merge_btfix
        _engine_flags = _merge_btfix({
            "pit_financials": pit_financials,
            "adjusted_prices": adjusted_prices,
            "asof_mktcap": asof_mktcap,
            "pit_universe": pit_universe,
            "execution_contract": execution_contract,
            "survivorship_contract": survivorship_contract,
            "run_set_id": run_set_id,
            "run_set_member": run_set_member,
        })
        pit_financials = _engine_flags["pit_financials"]
        adjusted_prices = _engine_flags["adjusted_prices"]
        asof_mktcap = _engine_flags["asof_mktcap"]
        pit_universe = _engine_flags["pit_universe"]
        execution_contract = _engine_flags["execution_contract"]
        survivorship_contract = _engine_flags["survivorship_contract"]
        run_set_id = _engine_flags["run_set_id"]
        run_set_member = _engine_flags["run_set_member"]
    except ImportError:
        pass
    _requested_end = end_date
    end_date = confirmed_end_date(end_date)  # 잠정(KRX 확정 전) 가격 제외 — REVIEW_PLAN §23-2 ②
    from btfix_p0_2 import enforce as _enforce_p0_2
    _use_adjusted, asof_mktcap, pit_universe = _enforce_p0_2(
        run_set_id, adjusted_prices, asof_mktcap, pit_universe,
        pit_financials=pit_financials,
    )
    from btfix_p1_5 import DEFAULT_CONTRACT as _p15_contract, enforce as _enforce_p1_5
    _use_execution_contract = _enforce_p1_5(run_set_id, execution_contract)
    from btfix_p1_6 import CONTRACT_VERSION as _p16_contract_version
    from btfix_p1_6 import (
        enforce as _enforce_p1_6,
        load_events as _load_p1_6_events,
        load_restriction_events as _load_p1_6_restrictions,
    )
    _use_survivorship_contract = _enforce_p1_6(run_set_id, survivorship_contract)
    init_backtest_db()
    if adjusted_prices is None and not _use_adjusted:
        _use_adjusted = ADJUSTED_PRICES_DEFAULT
    _min_rows = MIN_HISTORY_ROWS.get(getattr(signal_fn, '__name__', ''), MIN_HISTORY_ROWS_DEFAULT)
    _sel_order = selection_order or SELECTION_ORDER_OVERRIDE.get() or ('score' if _use_adjusted else 'code')
    # 백테스트는 라이브 화면과 달리 실행 시작 시점의 데이터로 고정해야 한다.
    # 이 값을 사양에도 남겨 동일 run hash가 살아있는 데이터 갱신을 다시 읽지 않게 한다.
    effective_data_asof_ts = data_asof_ts or datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    _strat_key = strategy_key or version.lower().replace('+', '_').replace(' ', '_')
    run_id = run_id or str(uuid.uuid4())[:8]
    conn = connect_primary_db(readonly=bool(_bt_file_sink_dir()), timeout=120)
    if not _bt_file_sink_dir():
        conn.execute("""
            INSERT INTO backtest_runs (run_id,name,start_date,end_date,per_stock,max_pos,status,strategy)
            VALUES (?,?,?,?,?,?,'running',?)
            ON CONFLICT (run_id) DO UPDATE SET status='running', strategy=EXCLUDED.strategy
        """, (run_id, run_name, start_date, end_date, per_stock, max_positions, _strat_key))
        conn.commit()
    record_requested_end(run_id, _requested_end, end_date)   # 요청·실제 end 둘 다 남김(§25-2 ②)

    # Older SQLite snapshots do not have financial_data.updated_at. Keep the
    # reproducibility filter where supported without breaking those databases.
    try:
        conn.execute("SELECT updated_at FROM financial_data LIMIT 0")
        _financial_updated_at_supported = True
    except Exception:
        _financial_updated_at_supported = False
        effective_data_asof_ts = None

    _record_run_spec(
        run_id,
        _strat_key,
        ("generic_cashledger_v3_btfix_p1_5" if _use_execution_contract
         else "generic_cashledger_v2_20260714"),
        {
            "version": version,
            "signal_fn": getattr(signal_fn, "__name__", str(signal_fn)),
            "start": start_date,
            "end": end_date,
            "per_stock": per_stock,
            "max_positions_initial": max_positions,
            "stop_loss": stop_loss,
            "take_profit": take_profit,
            "trail_stop": trail_stop,
            "mktcap_min": mktcap_min,
            "max_new_per_month": max_new_per_month,
            "use_market_filter": use_market_filter,
            "asof_mktcap": asof_mktcap,
            "avoid_overheat": avoid_overheat,
            "chart_confluence": chart_confluence,
            "sell_signal_fn": getattr(sell_signal_fn, "__name__", None),
            "entry_bonus_fn": getattr(entry_bonus_fn, "__name__", None),
            "selection_order": _sel_order,
            "min_history_rows": _min_rows if _use_adjusted else None,
            "data_asof_ts": effective_data_asof_ts,
            "fast_crash_gate": fast_crash_gate,
            "fast_crash_drop": fast_crash_drop if fast_crash_gate else None,
            "fast_crash_days": fast_crash_days if fast_crash_gate else None,
            "vol_scale_gate": vol_scale_gate,
            "vol_scale_lookback": vol_scale_lookback if vol_scale_gate else None,
            "vol_scale_threshold": vol_scale_threshold if vol_scale_gate else None,
            "vol_scale_factor": vol_scale_factor if vol_scale_gate else None,
            "vol_scale_smooth": vol_scale_smooth if vol_scale_gate else None,
            "value_trap_gate": value_trap_gate,
            "value_trap_min_tvol_억": value_trap_min_tvol_억 if value_trap_gate else None,
            "value_trap_max_concentration": value_trap_max_concentration if value_trap_gate else None,
            "value_trap_extreme_concentration": value_trap_extreme_concentration if value_trap_gate else None,
            "adjusted_prices": bool(_use_adjusted) if _use_adjusted else None,
            "adjusted_window": adjusted_window if _use_adjusted else None,
            "pit_financials": bool(pit_financials),
            "pit_universe": bool(pit_universe),
            "execution_contract": (_p15_contract.payload() if _use_execution_contract else None),
            "execution_contract_fingerprint": (_p15_contract.fingerprint() if _use_execution_contract else None),
            "survivorship_contract": (_p16_contract_version if _use_survivorship_contract else None),
            **({"run_set_id": run_set_id, "run_set_member": run_set_member}
               if run_set_id else {}),
            **({key: run_set_member.get(key) for key in (
                "hypothesis_id", "parameter_hash", "exit_policy_hash",
                "universe_hash", "benchmark_hash", "seed_group", "family_key",
                "family_id") if run_set_member and run_set_member.get(key) is not None}
               if run_set_id else {}),
        },
        signal_timing="close_D",
        execution_timing="next_open",
        market_cap_mode=("asof_approx" if asof_mktcap else "current"),
        allocation_rule="dynamic_slot_count_fixed_ticket",
        universe_version=("security_master_history_v3_pit_delisted" if (asof_mktcap and _use_adjusted) else "security_master_history_v1_mixed_approx") if asof_mktcap else "stock_universe_current",
    )

    try:
        warmup_start = (datetime.strptime(start_date, '%Y-%m-%d')
                        - timedelta(days=450)).strftime('%Y-%m-%d')
        sim_dates = [r[0] for r in conn.execute("""
            SELECT DISTINCT date FROM price_history
            WHERE stock_code='^KS11' AND date>=? AND date<=? AND close>0
            ORDER BY date ASC
        """, (start_date, end_date)).fetchall()]
        if not sim_dates:
            # KOSPI 데이터 없으면 전체 종목에서 날짜 추출
            sim_dates = [r[0] for r in conn.execute("""
                SELECT DISTINCT date FROM price_history
                WHERE date>=? AND date<=? AND close>0
                ORDER BY date ASC
            """, (start_date, end_date)).fetchall()]

        # 재무 데이터 로드. New BT-FIX run sets opt in to the fail-closed PIT
        # adapter; legacy runs retain their historical input contract.
        # data_asof_ts 지정 시 그 시각 이후 UPDATE된 행은 제외(재현성 고정용, 2026-09-04).
        fin_all: Dict[str, list] = {}
        _financial_asof_clause = (
            "AND f.updated_at <= ?" if _financial_updated_at_supported else ""
        )
        _financial_asof_params = (
            (effective_data_asof_ts,) if _financial_updated_at_supported else ()
        )
        if not pit_financials:
            for r in conn.execute(f"""
            SELECT f.stock_code, f.year, f.quarter,
                   f.revenue, f.operating_profit, f.eps, f.bps,
                   f.total_equity, f.net_income, f.roe,
                   CASE WHEN f.is_annual=1 THEN 1 ELSE 0 END,
                   COALESCE(d.avail_date,
                     CASE WHEN f.is_annual=1 THEN printf('%d-03-31', f.year+1)
                          WHEN f.quarter=1 THEN printf('%d-05-15', f.year)
                          WHEN f.quarter=2 THEN printf('%d-08-15', f.year)
                          WHEN f.quarter=3 THEN printf('%d-11-15', f.year)
                          ELSE COALESCE((SELECT a.avail_date FROM fin_disclosure_dates a WHERE a.stock_code=f.stock_code AND a.year=f.year AND a.quarter=4 AND a.is_annual=1), printf('%d-03-31', f.year+1)) END) as avail_date
                   , f.report_type
            FROM {preferred_period_source('financial_data', 'f')} f
            LEFT JOIN fin_disclosure_dates d ON
                d.stock_code = f.stock_code AND d.year = f.year
                AND d.quarter = CASE WHEN f.is_annual=1 THEN 4 ELSE f.quarter END
                AND d.is_annual = CASE WHEN f.is_annual=1 THEN 1 ELSE 0 END
            WHERE NOT EXISTS (SELECT 1 FROM stock_collection_config q WHERE q.stock_code=f.stock_code AND q.config_key='fs_quirk:dart_unit_error' AND q.config_value LIKE '%' || (CASE WHEN f.is_annual=1 THEN CAST(f.year AS TEXT) || 'Y' ELSE CAST(f.year AS TEXT) || 'Q' || CAST(f.quarter AS TEXT) END) || f.report_type || '%') AND ((f.is_annual=0 AND f.quarter BETWEEN 1 AND 4)
               OR (f.is_annual=1))
              AND (f.report_type IN ('CFS','OFS','') OR f.report_type IS NULL)
              {_financial_asof_clause}
            ORDER BY f.stock_code, f.year, f.quarter
            """, _financial_asof_params).fetchall():
                sc = r[0]
                fin_all.setdefault(sc, []).append(r[1:])

        # as-of 모드는 현재 유니버스를 읽지 않고 신호일에 유효한 security master를 사용한다.
        if pit_universe:
            # N1(Stock_Strategy §24-4): 종목 목록 = **시뮬레이션 기간 중 하루라도** 마스터상 상장(거래 가능)이던 종목 전부 — 상장폐지 종목 포함.
            # 이력 길이(≥200행) 조건을 기간 전체 행 수로 걸면 시작 직후 폐지된 종목이 '미래에 행이 적다'는 이유로 빠진다(미래 참조).
            # 이력 조건은 신호일마다 과거 행 수(i ≥ 60)로 판정한다(아래 후보 단계).
            stock_codes = [r[0] for r in conn.execute("""
                SELECT DISTINCT ph.stock_code
                FROM price_history ph
                JOIN security_master_history sm ON sm.stock_code=ph.stock_code
                  AND substr(ph.date,1,10)>=sm.effective_from
                  AND (sm.effective_to IS NULL OR substr(ph.date,1,10)<sm.effective_to)
                  AND sm.is_tradable=1 AND sm.is_etf_etn=0
                  AND sm.market IN ('KOSPI','KOSDAQ')
                  AND (sm.security_type IS NULL OR sm.security_type != 'preferred')
                  AND COALESCE(sm.interval_quality,'') NOT LIKE '%approx%'
                  AND COALESCE(sm.interval_quality,'') NOT LIKE '%fallback%'
                  AND COALESCE(sm.interval_quality,'') NOT LIKE '%current%'
                  AND COALESCE(sm.interval_quality,'') NOT LIKE '%ineligible%'
                WHERE ph.date>=? AND ph.date<=? AND ph.close>0
                ORDER BY ph.stock_code
            """, (start_date, end_date)).fetchall()]
        elif asof_mktcap:
            stock_codes = [r[0] for r in conn.execute("""
                SELECT ph.stock_code, COUNT(*) AS cnt
                FROM price_history ph
                JOIN security_master_history sm ON sm.stock_code=ph.stock_code
                  AND substr(ph.date,1,10)>=sm.effective_from
                  AND (sm.effective_to IS NULL OR substr(ph.date,1,10)<sm.effective_to)
                  AND sm.is_tradable=1 AND sm.is_etf_etn=0
                  AND sm.market IN ('KOSPI','KOSDAQ')
                  AND (sm.security_type IS NULL OR sm.security_type != 'preferred')
                WHERE ph.date>=? AND ph.date<=? AND ph.close>0
                GROUP BY ph.stock_code HAVING COUNT(*) >= 200
                ORDER BY ph.stock_code
            """, (warmup_start, end_date)).fetchall()]
        else:
            stock_codes = [r[0] for r in conn.execute("""
                SELECT ph.stock_code, COUNT(*) AS cnt
                FROM price_history ph
                JOIN stock_universe su ON ph.stock_code=su.stock_code
                WHERE su.market_cap>=? AND LENGTH(su.stock_code)=6
                  AND (su.kind_stkcert_nm IS NULL OR su.kind_stkcert_nm NOT LIKE '%우선주%')
                  AND ph.date>=? AND ph.date<=? AND ph.close>0
                GROUP BY ph.stock_code HAVING COUNT(*) >= 200
                ORDER BY ph.stock_code
            """, (mktcap_min, warmup_start, end_date)).fetchall()]
        pit_universe_intervals: Dict[str, list] = {}
        if pit_universe and stock_codes:
            _ph = ",".join("?" * len(stock_codes))
            for _row in conn.execute(
                f"""SELECT stock_code,effective_from,effective_to,is_tradable,is_etf_etn,
                              market,security_type,interval_quality
                       FROM security_master_history
                       WHERE stock_code IN ({_ph})
                       ORDER BY stock_code,effective_from""",
                stock_codes,
            ).fetchall():
                pit_universe_intervals.setdefault(_row[0], []).append(tuple(_row[1:]))
        if pit_financials:
            from pit_financial_loader import financial_rows as _pit_financial_rows
            # Rows are filtered by each signal date later in _get_financial_as_of;
            # loading through end_date keeps the adapter single-query and
            # preserves all historical revisions in the in-memory input.
            pit_asof = min(end_date, effective_data_asof_ts[:10])
            fin_all = _pit_financial_rows(conn, stock_codes, asof=pit_asof)
            _ofs_pref = {
                r[0] for r in conn.execute(
                    "SELECT stock_code FROM stock_collection_config "
                    "WHERE config_key='preferred_report_type' "
                    "AND UPPER(config_value)='OFS'"
                ).fetchall()
            }
            for _code in list(fin_all):
                if _code in _ofs_pref:
                    fin_all[_code] = [
                        r for r in fin_all[_code]
                        if len(r) > 12 and str(r[12]).upper() == "OFS"
                    ]
        # 2026-09-20 정책 변경: 문제 있는 종목만 제외하고 계속한다(price_integrity.
        # assert_research_prices 문서화 참고).
        universe_candidate_count = len(stock_codes)
        price_issues: list = []
        issue_dates: Dict[str, list] = {}
        if _use_adjusted:
            # 종목을 통째로 빼면 "2022년에 무상증자할 종목을 2021년에 미리 알고 제외"하는 미래 정보 선택 편향이 된다
            # (REVIEW_PLAN §10-1, v4가 9/23에 고친 것과 같은 문제). 종목은 유지하고 문제 관측치가 252거래일 지표 창에서
            # 빠질 때까지만 진입을 막는다. 확정 계수가 있는 기업행위는 조정 로더가 처리한다.
            excluded = set()
            price_issues = research_price_issues(conn, stock_codes, warmup_start, end_date,
                                                 allow_confirmed_corporate_actions=True)
            # 1년 차단은 로더가 찾은 실제 단절(breaks)에만 건다. 감사 표의 나머지 사건은: 품질 표시(그날 가격을 신뢰하기
            # 어려움)면 그날 하루만 진입 금지, 제한폭 이내 급등락 등 실제 시장 움직임은 막지 않는다(REVIEW_PLAN §11-2).
            for _ic, _id, _icls in price_issues:
                if _icls in QUALITY_DAY_CLASSES:
                    issue_dates.setdefault(str(_ic), []).append(str(_id)[:10])
        else:
            excluded = assert_research_prices(conn, stock_codes, warmup_start, end_date, exclude=True)
            if excluded:
                stock_codes = [sc for sc in stock_codes if sc not in excluded]
        # 2026-09-22: conn이 이 함수 뒷부분(강제청산 루프보다 먼저)에서 close()되므로
        # 미리 로드해 둔다 - _load_delisting_outcomes() 문서 참고.
        delisting_recovery = _load_delisting_outcomes(conn, stock_codes)
        survivorship_events = (
            _load_p1_6_events(
                conn, stock_codes, start_date, end_date,
                as_of_date=(effective_data_asof_ts or end_date)[:10],
            )
            if _use_survivorship_contract else {}
        )
        survivorship_restrictions = (
            _load_p1_6_restrictions(
                conn, stock_codes, start_date, end_date,
                as_of_date=(effective_data_asof_ts or end_date)[:10],
            )
            if _use_survivorship_contract else []
        )
        survivorship_identities = (
            __import__('btfix_p1_6').link_successor_identity(survivorship_events)
            if _use_survivorship_contract else {}
        )
        share_intervals: Dict[str, list] = {}
        # Rebase execution costs require PIT market cap on both entry and exit
        # fills, even when the separate universe filter is disabled.
        _needs_pit_execution_cap = bool(asof_mktcap or is_allowed(run_set_id))
        if _needs_pit_execution_cap:
            for code, effective_from, effective_to, shares, quality in conn.execute(
                """SELECT stock_code,effective_from,effective_to,shares_issued,quality
                   FROM security_share_history
                   WHERE COALESCE(quality,'') NOT LIKE '%approx%'
                     AND COALESCE(quality,'') NOT LIKE '%fallback%'
                     AND COALESCE(quality,'') NOT LIKE '%current%'
                     AND COALESCE(quality,'') NOT LIKE '%ineligible%'
                   ORDER BY stock_code,effective_from"""
            ):
                share_intervals.setdefault(code, []).append(
                    (effective_from, effective_to, float(shares or 0), quality)
                )

        def _shares_asof(code: str, day: str) -> float:
            for effective_from, effective_to, shares, _quality in reversed(share_intervals.get(code, [])):
                if effective_from <= day and (effective_to is None or day < effective_to):
                    return shares
            return 0.0
        mktcap_map = {}
        if stock_codes:
            ph = ",".join("?" * len(stock_codes))
            mktcap_map = {
                sc: (float(mc) if mc is not None else mktcap_min)
                for sc, mc in conn.execute(
                    f"SELECT stock_code, market_cap FROM stock_universe WHERE stock_code IN ({ph})",
                    stock_codes,
                ).fetchall()
            }

        # 종목별 데이터 로드 (assert_research_prices는 이미 위에서 exclude=True로 처리됨)
        stock_data: Dict[str, dict] = {}
        prov = provisional_rows(conn, warmup_start, end_date)   # 잠정 개별 행 제외(§25-2 ①)
        for sc in stock_codes:
            try:
                rows = conn.execute("""
                    SELECT date, close, COALESCE(volume,0),
                           COALESCE(frn_net_buy,0), COALESCE(inst_net_buy,0),
                           COALESCE(open,0),
                           COALESCE(high,close), COALESCE(low,close)
                    FROM price_history
                    WHERE stock_code=? AND date>=? AND date<=? AND close>0
                    ORDER BY date ASC
                """, (sc, warmup_start, end_date)).fetchall()
                if pit_universe:
                    from btfix_p0_2 import filter_price_rows_pit as _filter_price_rows_pit
                    rows = _filter_price_rows_pit(rows, pit_universe_intervals.get(sc, ()))
                if prov:
                    rows = [r for r in rows if (sc, str(r[0])[:10]) not in prov]
                if len(rows) < (61 if _use_adjusted else 200):
                    continue
                dates   = [r[0] for r in rows]
                prices  = [float(r[1]) for r in rows]
                volumes = [float(r[2]) for r in rows]
                frn     = [float(r[3]) for r in rows]
                inst    = [float(r[4]) for r in rows]
                opens   = [float(r[5]) for r in rows]
                highs   = [float(r[6]) for r in rows]
                lows    = [float(r[7]) for r in rows]
                sim_start_i = next((i for i, d in enumerate(dates) if d >= start_date), len(dates))
                stock_data[sc] = {
                    'dates': dates, 'prices': prices, 'volumes': volumes,
                    'frn': frn, 'inst': inst, 'fins': fin_all.get(sc, []),
                    'sim_start_i': sim_start_i, 'opens': opens,
                    'highs': highs, 'lows': lows,
                    'mkt_cap_억': mktcap_map.get(sc, mktcap_min),
                }
                if chart_confluence:
                    stock_data[sc]['chart'] = _chart_prep(dates, lows, prices)
                if _use_adjusted:
                    _lt = max((k for k, v in enumerate(volumes) if v > 0), default=None)
                    stock_data[sc]['last_tradable_i'] = _lt
                    stock_data[sc]['ends_before_period_end'] = bool(sim_dates and dates[-1] < sim_dates[-1])
            except Exception:
                continue

        # ── W2: 조정 가격 로더 적용(Stock_Strategy, D12 ②) ─────────────────────
        # 신호·손익은 조정 시계열, 체결 기록은 원주가(raw_*). 계수 미확정 단절 뒤 구간은 신규 진입 금지,
        # 보유 중 단절이 오면 그 전 거래일 종가로 청산한다.
        adj_stats = {'enabled': bool(_use_adjusted), 'candidate_skips_excluded': 0, 'break_liquidations': 0,
                     'stocks_with_breaks': 0, 'stocks_adjusted': 0, 'misaligned_skipped': 0,
                     'break_day_liquidations': 0, 'zero_volume_deferred_sells': 0, 'zero_volume_skipped_buys': 0,
                     'share_unknown_breaks': 0, 'candidate_skips_quality_day': 0, 'price_issue_events': len(price_issues),
                     'delisted_exits': 0, 'unevaluable_delistings': 0, 'delisted_entries': 0, 'delisted_stocks_in_universe': 0, 'pit_mktcap_missing': 0,
                     'quality_day_blocks': sum(len(v) for v in issue_dates.values()), 'break_excluded_stock_days': 0,
                     'candidate_skips_pit_universe': 0}
        if _use_adjusted:
            adj_stats['delisted_stocks_in_universe'] = sum(1 for _s in stock_data.values() if _s.get('ends_before_period_end'))
        if _use_adjusted and issue_dates:
            for sc, sd in stock_data.items():
                if sc in issue_dates:
                    sd['entry_blocked'] = set(issue_dates[sc])   # 품질 표시가 붙은 그날만
        if _use_adjusted and stock_data:
            _ap = load_adjusted_prices(
                conn, list(stock_data.keys()), warmup_start, end_date,
                window=adjusted_window,
                pit_universe_intervals=pit_universe_intervals if pit_universe else None,
            )
            for sc, sd in stock_data.items():
                e = _ap.get(sc)
                if not e or e['dates'] != sd['dates']:
                    adj_stats['misaligned_skipped'] += 1
                    sd['raw_prices'] = sd['prices']; sd['raw_opens'] = sd['opens']
                    sd['raw_volume'] = list(sd['volumes']); sd['adj_factor'] = [1.0] * len(sd['dates'])
                    sd['breaks'] = []; sd['excluded_ranges'] = []
                    continue
                sd['raw_prices'] = list(sd['prices']); sd['raw_opens'] = list(sd['opens'])
                sd['raw_volume'] = list(e.get('raw_volume', sd['volumes']))
                f = e['adj_factor']
                sd['prices'] = e['close']; sd['highs'] = e['high']; sd['lows'] = e['low']; sd['volumes'] = e['volume']
                sd['opens'] = [0.0 if ro == 0 else eo for ro, eo in zip(sd['raw_opens'], e['open'])]
                sd['adj_factor'] = f
                sd['breaks'] = e['breaks']; sd['excluded_ranges'] = e['excluded_ranges']; sd['break_disclosed'] = e.get('break_disclosed', {})
                adj_stats['share_unknown_breaks'] += e.get('share_unknown_breaks', 0)
                # §26-2 ②: 폐지 청산은 '마스터상 폐지 확정 + 마지막 가격일이 마스터 종료일 10일 이내'일 때만. 자료만 끊긴 종목은 평가 불가로 별도 집계.
                if sd.get('ends_before_period_end'):
                    _mc = e.get('master_closed_to')
                    try:
                        from datetime import date as _d0
                        _gap = abs((_d0.fromisoformat(_mc[:10]) - _d0.fromisoformat(sd['dates'][-1][:10])).days) if _mc else None
                    except Exception:
                        _gap = None
                    sd['delisting_confirmed'] = bool(_gap is not None and _gap <= DELISTING_CONFIRM_DAYS)
                adj_stats['break_excluded_stock_days'] += sum(1 for _d in sd['dates'] for _a, _b in e['excluded_ranges'] if _a <= _d <= _b and _d >= start_date)
                # 주당 재무(EPS·BPS)는 그 시점 주식 수 기준이라 조정 가격과 같은 단위로 맞춘다 —
                # 공시일(avail) 시점의 조정 계수를 곱한다(PER·PBR = 조정가 ÷ 조정 주당값 = 경제적 값). 안 맞추면 가치 신호가 깨진다.
                if sd.get('fins') and any(x != 1.0 for x in f):
                    import bisect as _bs
                    _fins = []
                    for _r in sd['fins']:
                        _r = list(_r)
                        _av = str(_r[10])[:10] if len(_r) > 10 and _r[10] else None
                        if _av:
                            _k = _bs.bisect_left(sd['dates'], _av)
                            _ff = f[_k] if _k < len(f) else 1.0
                            if _ff != 1.0:
                                for _c in (4, 5):
                                    if _r[_c] is not None:
                                        _r[_c] = _r[_c] * _ff
                        _fins.append(tuple(_r))
                    sd['fins'] = _fins
                adj_stats['stocks_adjusted'] += 1 if any(x != 1.0 for x in f) else 0
                adj_stats['stocks_with_breaks'] += 1 if e['breaks'] else 0
                if chart_confluence:
                    sd['chart'] = _chart_prep(sd['dates'], sd['lows'], sd['prices'])

        if _use_survivorship_contract:
            from btfix_p1_6 import UnknownTerminalState as _UnknownTerminalState
            # A delisting effective date can fall on the first day the tape has
            # no bar (KRX keeps one reference day after the last trade).  Those
            # events sit *outside* the period-end cutoff, so ``load_events``
            # cannot see them and a name whose prices stop a couple of days
            # before period end used to raise "unknown terminal state" even
            # though the KRX/FDR evidence exists.  Accept such an event only
            # when its date is within P1-6's confirm window of that stock's
            # last observed bar; anything further is a real tape gap.
            _late_candidates = {
                sc: sd['dates'][-1] for sc, sd in stock_data.items()
                if sd.get('ends_before_period_end') and sc not in survivorship_events
            }
            if _late_candidates:
                from btfix_p1_6 import load_late_terminal_events as _late_events
                _late = _late_events(conn, _late_candidates,
                                     grace_days=DELISTING_CONFIRM_DAYS)
                if _late:
                    survivorship_events.update(_late)
                    survivorship_identities = (
                        __import__('btfix_p1_6').link_successor_identity(survivorship_events)
                    )
                    adj_stats['delisted_events_from_master_end'] = len(_late)
            unknown = [
                sc for sc, sd in stock_data.items()
                if ((sc in survivorship_events and not survivorship_events[sc].event_date)
                    or (sd.get('ends_before_period_end') and sc not in survivorship_events))
            ]
            unknown_restrictions = sorted({
                e.stock_code for e in survivorship_restrictions if not e.event_date
            })
            unknown.extend(code for code in unknown_restrictions if code not in unknown)
            if unknown:
                raise _UnknownTerminalState(
                    "BT-FIX P1-6 unknown terminal state/date: " + ",".join(sorted(unknown))
                )

        # ── 밸류트랩 가드레일 사전계산 (2026-09-06, value_trap_gate=True일 때만) ──
        # 저유동성+대주주 지분집중 조합 종목을 신규매수 후보에서 제외 (docstring 참조).
        value_trap_map: Dict[str, bool] = {}
        if value_trap_gate and stock_data:
            _codes = list(stock_data.keys())
            _ph = ",".join("?" * len(_codes))
            _insider_rows = conn.execute(
                f"""SELECT stock_code, repror, sp_stock_lmp_cnt, rcept_dt
                    FROM dart_insider_holdings
                    WHERE stock_code IN ({_ph}) AND sp_stock_lmp_cnt IS NOT NULL
                      AND rcept_dt <= ?
                    ORDER BY stock_code, rcept_dt ASC""",
                _codes + [start_date],
            ).fetchall()
            _latest_by_code: Dict[str, dict] = {}
            for sc, reporter, cnt, _dt in _insider_rows:
                _latest_by_code.setdefault(sc, {})[reporter] = float(cnt)
            for sc, sd in stock_data.items():
                sh = _shares_asof(sc, start_date)
                concentration = None
                if sh and sh > 0 and sc in _latest_by_code:
                    concentration = sum(_latest_by_code[sc].values()) / sh * 100
                si = sd['sim_start_i']
                lo = max(0, si - 60)
                win_vols = sd['volumes'][lo:si]
                win_prices = sd['prices'][lo:si]
                avg_tvol_억 = (sum(v * p for v, p in zip(win_vols, win_prices)) / len(win_vols) / 1e8
                               if win_vols else None)
                is_trap = False
                if concentration is not None:
                    if concentration >= value_trap_extreme_concentration:
                        is_trap = True
                    elif (avg_tvol_억 is not None and avg_tvol_억 < value_trap_min_tvol_억
                          and concentration > value_trap_max_concentration):
                        is_trap = True
                value_trap_map[sc] = is_trap

        # KOSPI 시장 필터
        market_bullish: Dict[str, bool] = {}
        vol_scale: Dict[str, float] = {}
        try:
            kospi_rows = conn.execute("""
                SELECT date, close FROM price_history
                WHERE stock_code='^KS11' AND date>=? AND date<=? AND close>0
                ORDER BY date ASC
            """, (warmup_start, end_date)).fetchall()
            k_dates  = [r[0] for r in kospi_rows]
            k_prices = [float(r[1]) for r in kospi_rows]
            for ki, kd in enumerate(k_dates):
                if kd < start_date:
                    continue
                kma60  = _ma(k_prices[max(0, ki - 59):  ki + 1], 60)
                kma120 = _ma(k_prices[max(0, ki - 119): ki + 1], 120)
                # 이중 조건: MA60 OR MA120 둘 중 하나라도 위여야 매수 허용
                # 둘 다 하회하면 확인된 하락장 → 매수 차단
                above_ma60  = (kma60  is None) or (k_prices[ki] > kma60)
                above_ma120 = (kma120 is None) or (k_prices[ki] > kma120)
                bullish = above_ma60 or above_ma120
                if fast_crash_gate and bullish and ki >= fast_crash_days:
                    k_ret = (k_prices[ki] - k_prices[ki - fast_crash_days]) / k_prices[ki - fast_crash_days]
                    if k_ret <= fast_crash_drop:
                        bullish = False
                market_bullish[kd] = bullish
                if vol_scale_gate and ki >= vol_scale_lookback:
                    rets = [
                        (k_prices[j] - k_prices[j - 1]) / k_prices[j - 1]
                        for j in range(ki - vol_scale_lookback + 1, ki + 1)
                        if k_prices[j - 1] > 0
                    ]
                    if rets:
                        _mean = sum(rets) / len(rets)
                        _var  = sum((r - _mean) ** 2 for r in rets) / len(rets)
                        _sd = _var ** 0.5
                        if _sd < vol_scale_threshold:
                            vol_scale[kd] = 1.0
                        elif vol_scale_smooth:
                            vol_scale[kd] = max(vol_scale_factor, vol_scale_threshold / _sd)
                        else:
                            vol_scale[kd] = vol_scale_factor
        except Exception:
            pass

        conn.close()

        # 전략별 데이터 기반 매도 함수 (익절/손절/trail 파라미터 반영)
        def _check_sell_generic(i, prices, pos, sd=None):
            curr = prices[i]
            if curr > pos.get('peak_price', pos['entry_price']):
                pos['peak_price'] = curr
            pct       = (curr - pos['entry_price']) / pos['entry_price']
            peak      = pos.get('peak_price', pos['entry_price'])
            hold_days = pos.get('hold_days', 0)
            pos['hold_days'] = hold_days + 1
            # 익절
            if pct >= take_profit:
                return f"익절(+{pct*100:.0f}%)"
            # 손절
            if pct <= stop_loss:
                return f"손절({stop_loss*100:.0f}%)"
            # ★ 전략별 데이터 기반 매도 (진입조건 역전) — 시간기반 180일 대체
            if sell_signal_fn and sd:
                extra_reason = sell_signal_fn(i, sd, pos)
                if extra_reason:
                    return extra_reason
            # ★ 고점 컨플루언스 청산 (2026-07-18 공통 모듈): 이익권(+10%)에서
            # 일봉 MA5<MA10 + 주봉 lower-high + 하락캔들 중 2개 이상 합의 시 선제 정리
            if chart_confluence and sd and pct >= 0.10:
                if _chart_top_confluence(
                    sd['prices'], sd['opens'], sd['highs'], sd['lows'], sd.get('chart'), i) >= _CHART_TOP_MIN:
                    return f"고점차트청산(+{pct*100:.0f}%)"
            if hold_days >= 5:
                trail = (curr - peak) / peak if peak > 0 else 0
                # 추적손절: trail_stop 파라미터로 조정 가능 (기본 -10%)
                if trail <= trail_stop and pct > 0.03:
                    return f"추적손절(고점-{abs(trail)*100:.0f}%)"
                ma60 = _ma(prices[max(0, i - 59): i + 1], 60)
                if ma60 is not None and curr < ma60:
                    return "MA60 붕괴"
            # 초기 부진 조기 청산 (-10% 이상 손실 지속 + MA20 하향 = 진입 오류)
            # 기준 -10%: 일시적 조정(-5%)은 실적 우량주에서 회복 가능
            if hold_days >= 20:
                ma20 = _ma(prices[max(0, i - 19): i + 1], 20)
                if pct <= -0.10 and ma20 and curr < ma20:
                    return f"초기부진({pct*100:.0f}%)"
            # 안전망: 횡보 장기 보유 방지 (240일 이상 + 손익 -5%~+15% 구간)
            # sell_signal_fn이 있는 전략은 위에서 처리됨 — 여기는 V10/V11 등 fallback
            if hold_days >= 240 and -0.05 < pct < 0.15:
                ma20 = _ma(prices[max(0, i - 19): i + 1], 20)
                if ma20 and curr < ma20:  # 단기 추세 하락 확인
                    return f"장기횡보({pct*100:+.0f}%)"
            return None

        # 포트폴리오 시뮬레이션 (signal_fn 주입)
        total_capital = per_stock * max_positions
        cash = total_capital
        date_idx = {sc: {dt: idx for idx, dt in enumerate(d['dates'])}
                    for sc, d in stock_data.items()}
        positions: Dict[str, dict] = {}
        trades:    list = []
        equity_curve: list = []
        settlement_pending: list[tuple[int, float]] = []
        sim_day_index = {d: n for n, d in enumerate(sim_dates)}
        financial_provenance: list = []
        monthly_buys: Dict[str, int] = {}  # 'YYYY-MM' → 월별 신규 매수 건수
        _pb_g: Dict[str, dict] = {}   # pending buys  (D+1 집행)
        _ps_g: Dict[str, dict] = {}   # pending sells (D+1 집행)

        def _financial_provenance_for(sc: str, sd: dict, decision_date: str) -> dict:
            fin = _get_financial_as_of(sd.get('fins') or [], decision_date, sc)
            if fin is None:
                return {
                    'decision_date': decision_date, 'source_row_id': 'NONE',
                    'available_at': None, 'source_key': 'no_financial_row_available',
                }
            return {
                'decision_date': decision_date,
                'source_row_id': (fin[16] if len(fin) > 16 else
                                  (fin[11] if len(fin) > 11 else 'LEGACY_ROW_WITHOUT_ID')),
                'available_at': fin[10] if len(fin) > 10 else None,
                'source_key': f"{fin[0]}Q{fin[1]}:{fin[12] if len(fin) > 12 else ''}:"
                              f"{fin[16] if len(fin) > 16 else ''}",
            }

        def _marked_equity(day: str) -> float:
            value = cash + _settlement_pending_total(settlement_pending)
            for sc, pos in positions.items():
                i = date_idx.get(sc, {}).get(day)
                price = stock_data[sc]['prices'][i] if i is not None else pos['entry_price']
                value += price * pos['qty']
            return value

        def _release_settled(day: str) -> None:
            """Release sale proceeds only after the declared trading-day lag."""
            nonlocal cash
            current = sim_day_index.get(day, 0)
            ready = [amount for due, amount in settlement_pending if due <= current]
            if ready:
                cash += sum(ready)
                settlement_pending[:] = [(due, amount) for due, amount in settlement_pending
                                         if due > current]

        def _credit_sale(day: str, amount: float) -> None:
            nonlocal cash
            if not _use_execution_contract:
                cash += amount
                return
            from btfix_p1_5 import DEFAULT_CONTRACT
            due = sim_day_index.get(day, 0) + DEFAULT_CONTRACT.settlement_days
            settlement_pending.append((due, float(amount)))

        def _dynamic_limit(day: str) -> int:
            # 1억원/1천만원 단위로 시작하고, 평가자산 1.1억원부터 11번째 슬롯을 허용한다.
            return max(1, int(_marked_equity(day) // per_stock))

        def _pit_mc(sc, day_, raw_px):
            """신호일 PIT 시총(억원) = 상장주식 수(security_share_history) × 원주가. 주식 수를 모르면 가장 보수적(최소 시총 = 최대 슬리피지)."""
            sh = _shares_asof(sc, day_) if _needs_pit_execution_cap else 0
            if sh and sh > 0:
                return sh * raw_px / 1e8
            adj_stats['pit_mktcap_missing'] += 1
            return 1.0

        def _strict_bar(sd, i):
            """Build raw KRX inputs; adjusted prices never reach tick/limit logic."""
            factors = sd.get('adj_factor') or []
            factor = float(factors[i] or 1.0) if i < len(factors) else 1.0
            def at(names, default=0.0):
                for name in names:
                    values = sd.get(name)
                    if values is not None and i < len(values):
                        return values[i]
                return default
            vwap = at(('vwap', 'VWAP'), None)
            raw_volumes = sd.get('raw_volume') or sd.get('raw_volumes')
            raw_volume = (raw_volumes[i] if raw_volumes is not None and i < len(raw_volumes)
                          else at(('volumes', 'v')))
            return {
                'open': float(at(('opens', 'o')) or 0.0) / factor,
                'close': float(at(('prices', 'c')) or 0.0) / factor,
                'vwap': float(vwap) / factor if vwap else None,
                'volume': float(raw_volume or 0.0),
                'status': sd.get('status'),
            }, factor

        def _strict_previous_close(sd, i):
            if i <= 0:
                return None
            factors = sd.get('adj_factor') or []
            factor = float(factors[i - 1] or 1.0) if i - 1 < len(factors) else 1.0
            return float(sd['prices'][i - 1]) / factor

        def _close_at(sc, pos, sd, i, price, reason, day_, *, force_terminal=False,
                      terminal_price_basis=None):
            """Liquidate through the execution contract, except terminal exits.

            A dated delisting is an explicit terminal event: it fills at the
            computed terminal price on the event/last-traded bar, bypassing the
            ordinary next-open order path.  This is the survivorship contract's
            documented execution exception, not a general execution shortcut.
            """
            nonlocal cash
            qty = pos['qty']
            exit_participation = 0.0
            if _use_execution_contract and not force_terminal:
                raw_bar, factor = _strict_bar(sd, i)
                raw_qty = int(pos.get('qty_raw', round(pos['qty'] * factor)))
                _exit_mc = _pit_mc(sc, day_, raw_bar['open'])
                order = common_execute_order(
                    sd, i, 'sell', _strict_previous_close(sd, i),
                    False, price_limit=True, halt=True, participation=True,
                    execution_contract=True, requested_qty=raw_qty,
                    trade_date=day_, mkt_cap_억=_exit_mc,
                    raw_bar=raw_bar, price_scale=factor)
                if not order.get('filled'):
                    return False
                price = order['price']
                qty = order['quantity'] / factor
                exit_participation = order.get('participation_ratio', 0.0)
            net_amt, net_pct = _generic_profit(
                pos['entry_price'], price, qty,
                (_exit_mc if _use_execution_contract else pos.get('mkt_cap_억', sd.get('mkt_cap_억', 500))), day_,
                exit_participation,
                entry_participation_ratio=pos.get('entry_participation_ratio', 0.0),
                exit_participation_ratio=exit_participation)
            _f = sd['adj_factor'][i]
            trades.append({'stock_code': sc, 'entry_date': pos['entry_date'], 'exit_date': day_,
                           'entry_price': pos['entry_price'], 'exit_price': price, 'qty': qty,
                           'profit_pct': net_pct, 'profit_amt': net_amt, 'exit_reason': reason,
                           'exit_price_raw': round(price / _f, 4) if _f else price,
                           'entry_price_raw': pos.get('entry_price_raw'), 'qty_raw': pos.get('qty_raw')})
            if _use_survivorship_contract:
                trades[-1]['stable_identity'] = pos.get(
                    'stable_identity', survivorship_identities.get(sc, sc))
                if terminal_price_basis:
                    trades[-1]['terminal_price_basis'] = terminal_price_basis
            _credit_sale(day_, pos.get('cost', pos['entry_price'] * pos['qty']) + net_amt)
            del positions[sc]
            _ps_g.pop(sc, None)
            return True

        for day in sim_dates:
            _release_settled(day)

            # ── 단절 당일: 공시 근거 없이 보유 중이던 종목은 직전 거래일 종가로 청산 처리(가짜 손익 방지, D12 ②) ──
            if _use_adjusted:
                for sc, pos in list(positions.items()):
                    sd = stock_data[sc]
                    i = date_idx.get(sc, {}).get(day)
                    if i is not None and i > 0 and day in sd.get('breaks', ()):
                        _k = last_tradable_index_before(sd, i)
                        _k = i - 1 if _k is None else _k
                        if not _close_at(sc, pos, sd, i, sd['prices'][_k], '단절 당일 청산(공시 근거 없음·평가 불가)', day):
                            continue
                        trades[-1]['evaluation'] = 'unevaluable_break'     # 별도 집계: 손익은 정지 직전 거래 가능일 종가 기준
                        trades[-1]['basis_date'] = sd['dates'][_k]
                        adj_stats['break_day_liquidations'] += 1

            # ── Phase A: 전일 매도 신호 → 오늘 시가/종가 집행 ────────
            to_remove = []
            for sc in list(_ps_g.keys()):
                if sc not in positions:
                    to_remove.append(sc)
                    continue
                pos = positions[sc]
                sd  = stock_data[sc]
                im  = date_idx.get(sc, {})
                if day not in im:
                    continue
                i   = im[day]
                if legacy_mode:
                    constraint = execution_constraints(sd, i, "sell", sd['prices'][i - 1] if i > 0 else None)
                    if not constraint["allowed"]:
                        continue
                    curr = execution_price_for_day(sd, i, "next_open")
                else:
                    _raw_bar, _factor = _strict_bar(sd, i) if _use_execution_contract else (None, 1.0)
                    _exit_mc = (_pit_mc(sc, day, _raw_bar['open'])
                                if _use_execution_contract else pos.get('mkt_cap_억', sd.get('mkt_cap_억', 500)))
                    order = common_execute_order(sd, i, "sell", (_strict_previous_close(sd, i)
                                                                 if _use_execution_contract
                                                                 else (sd['prices'][i - 1] if i > 0 else None)),
                                                 False, price_limit=True, halt=True, participation=True,
                                                 execution_contract=_use_execution_contract,
                                                 requested_qty=(int(pos.get('qty_raw', round(pos.get('qty', 0) * _factor)))
                                                                if _use_execution_contract else int(pos.get('qty', 0))),
                                                 trade_date=day,
                                                 mkt_cap_억=_exit_mc,
                                                 raw_bar=_raw_bar,
                                                 price_scale=_factor)
                    if not order["filled"]:
                        continue
                    constraint, curr = order, order["price"]
                if _use_adjusted and (sd['volumes'][i] or 0) <= 0:
                    adj_stats['zero_volume_deferred_sells'] += 1   # 거래 불가능한 날 — 매도 주문은 다음 거래일로 이월
                    continue
                if curr is None:
                    continue
                _sell_qty = (min(float(pos.get('qty', 0)), float(constraint.get('quantity', pos.get('qty', 0))) / (_factor if _use_execution_contract and _use_adjusted else 1.0))
                             if _use_execution_contract else float(pos.get('qty', 0)))
                if _sell_qty <= 0:
                    continue
                net_amt, net_pct = _generic_profit(
                    pos['entry_price'], curr, _sell_qty,
                    (_exit_mc if _use_execution_contract else pos.get('mkt_cap_억', sd.get('mkt_cap_억', 500))), day,
                    constraint.get('participation_ratio', 0.0),
                    entry_participation_ratio=pos.get('entry_participation_ratio', 0.0),
                    exit_participation_ratio=constraint.get('participation_ratio', 0.0)
                )
                _t = {
                    'stock_code':  sc,
                    'entry_date':  pos['entry_date'],
                    'exit_date':   day,
                    'entry_price': pos['entry_price'],
                    'exit_price':  curr,
                    'qty':         _sell_qty,
                    'profit_pct':  net_pct,
                    'profit_amt':  net_amt,
                    'exit_reason': _ps_g[sc].get('reason', '매도'),
                }
                if _use_survivorship_contract:
                    _t['stable_identity'] = pos.get(
                        'stable_identity', survivorship_identities.get(sc, sc))
                if _use_adjusted:
                    _f = sd['adj_factor'][i]
                    _t.update({'exit_price_raw': round(curr / _f, 4) if _f else curr, 'entry_price_raw': pos.get('entry_price_raw'),
                               'qty_raw': pos.get('qty_raw')})
                trades.append(_t)
                _cost_part = pos.get('cost', pos['entry_price'] * pos['qty']) * (_sell_qty / pos['qty'])
                _credit_sale(day, _cost_part + net_amt)
                if _sell_qty >= pos['qty']:
                    del positions[sc]
                    to_remove.append(sc)
                else:
                    pos['qty'] -= _sell_qty
                    pos['cost'] -= _cost_part
                    if _use_execution_contract and _use_adjusted:
                        pos['qty_raw'] = max(0, int(pos.get('qty_raw', 0)) - int(constraint.get('quantity', 0)))
                    # Keep the pending sell so an unfilled remainder is retried.
            for sc in to_remove:
                _ps_g.pop(sc, None)

            # ── Phase B: 전일 매수 신호 → 오늘 시가/종가 집행 ────────
            # §26-2 ①: 'code'(옛 동작)만 종목코드 순으로 다시 정렬한다. score·random은 Phase E가 정한 순서(삽입 순서)대로 자리를 채운다.
            sorted_buys = sorted(_pb_g.items(), key=lambda x: x[0]) if _sel_order == 'code' else list(_pb_g.items())
            for sc, meta in sorted_buys:
                if sc in positions or len(positions) >= _dynamic_limit(day):
                    continue
                sd  = stock_data[sc]
                im  = date_idx.get(sc, {})
                if day not in im:
                    continue
                month_key = day[:7]
                if monthly_buys.get(month_key, 0) >= max_new_per_month:
                    continue
                i  = im[day]
                if _use_adjusted and is_excluded_day(sd, day):
                    # 계수 미확정 단절 제외 구간(단절 당일 포함)에는 체결도 하지 않는다 — 신호일이 단절 전날이어도(D12 ②, 2026-10-08)
                    adj_stats['excluded_fill_cancels'] = adj_stats.get('excluded_fill_cancels', 0) + 1
                    continue
                if _use_adjusted and (sd['volumes'][i] or 0) <= 0:
                    adj_stats['zero_volume_skipped_buys'] += 1
                    continue
                if legacy_mode:
                    constraint = execution_constraints(sd, i, "buy", sd['prices'][i - 1] if i > 0 else None)
                    if not constraint["allowed"]:
                        continue
                    curr = execution_price_for_day(sd, i, "next_open")
                else:
                    _raw_bar, _factor = _strict_bar(sd, i) if _use_execution_contract else (None, 1.0)
                    _raw_open_for_mc = (
                        _raw_bar['open'] if _use_adjusted and _use_execution_contract
                        else (sd.get('opens', sd.get('o', []))[i] if i < len(sd.get('opens', sd.get('o', []))) else 0.0)
                    )
                    _buy_mc = (_pit_mc(sc, day, _raw_open_for_mc)
                               if _use_execution_contract else sd.get('mkt_cap_억', mktcap_min))
                    order = common_execute_order(sd, i, "buy", (_strict_previous_close(sd, i)
                                                                if _use_execution_contract and _use_adjusted
                                                                else (sd['prices'][i - 1] if i > 0 else None)),
                                                 False, price_limit=True, halt=True, participation=True,
                                                 execution_contract=_use_execution_contract,
                                                 trade_date=day, mkt_cap_억=_buy_mc,
                                                 raw_bar=_raw_bar, price_scale=_factor)
                    if not order["filled"]:
                        continue
                    constraint, curr = order, order["price"]
                if curr is None:
                    continue
                _eff_per_stock = per_stock * vol_scale.get(day, 1.0) if vol_scale_gate else per_stock
                budget = min(_eff_per_stock, cash, constraint.get("max_notional", _eff_per_stock))
                _p15_max_qty = constraint.get("max_quantity") if _use_execution_contract else None
                _commitment = None
                if _use_adjusted:
                    # 실제로 살 수 있는 원주가 기준 정수 주식 → 조정 단위로 환산(원가 = 원주가×주식수 유지)
                    _f = sd['adj_factor'][i] or 1.0
                    _raw_px = curr / _f
                    if _use_execution_contract:
                        from btfix_p1_5 import reserved_buy_quantity as _p15_reserved_buy_quantity
                        qty_raw = _p15_reserved_buy_quantity(
                            budget, _raw_px, _buy_mc, day, _p15_max_qty)
                    else:
                        qty_raw = int(budget // _raw_px)
                    if qty_raw < 1:
                        continue
                    qty = qty_raw / _f   # 사건 뒤 늘어난 주식 수(조정 단위) = 원주가 주식수 ÷ 계수
                    cost = qty_raw * _raw_px
                    _fill_volume = (float(_raw_bar.get('volume', 0.0))
                                    if _use_execution_contract else float(sd['volumes'][i] or 0.0))
                    _fill_ratio = qty_raw / _fill_volume if _fill_volume > 0 else 0.0
                    constraint['quantity'] = qty_raw
                    constraint['participation_ratio'] = _fill_ratio
                    from btfix_p1_5 import reserved_buy_amount as _p15_reserved_buy_amount
                    _commitment = _p15_reserved_buy_amount(qty_raw, _raw_px, _buy_mc, day, _fill_ratio)
                    if not _use_execution_contract:
                        _commitment = cost
                else:
                    _commitment = cost = 0.0
                    if _use_execution_contract:
                        from btfix_p1_5 import reserved_buy_quantity as _p15_reserved_buy_quantity
                        qty = _p15_reserved_buy_quantity(
                            budget, curr, _buy_mc, day, _p15_max_qty)
                    else:
                        qty = int(budget // curr)
                    if qty < 1:
                        continue
                    cost = qty * curr
                    if _use_execution_contract:
                        _fill_volume = float(sd['volumes'][i] or 0.0)
                        _fill_ratio = qty / _fill_volume if _fill_volume > 0 else 0.0
                        constraint['quantity'] = qty
                        constraint['participation_ratio'] = _fill_ratio
                        from btfix_p1_5 import reserved_buy_amount as _p15_reserved_buy_amount
                        _commitment = _p15_reserved_buy_amount(qty, curr, _buy_mc, day, _fill_ratio)
                    else:
                        _commitment = cost
                cash -= _commitment
                positions[sc] = {'entry_date': day, 'entry_price': curr,
                                 'qty': qty, 'cost': _commitment,
                                 'peak_price': curr, 'hold_days': 0,
                                 'mkt_cap_억': _buy_mc,
                                 **({'stable_identity': survivorship_identities.get(sc, sc)}
                                    if _use_survivorship_contract else {})}
                if _use_execution_contract:
                    positions[sc]['entry_participation_ratio'] = constraint.get('participation_ratio', 0.0)
                if _use_adjusted:
                    positions[sc].update({'entry_price_raw': round(_raw_px, 4), 'qty_raw': qty_raw})
                    if sd.get('ends_before_period_end'):
                        adj_stats['delisted_entries'] += 1
                provenance = dict(meta.get('financial_provenance') or {})
                provenance.update({'stock_code': sc, 'entry_date': day})
                financial_provenance.append(provenance)
                monthly_buys[month_key] = monthly_buys.get(month_key, 0) + 1
            _pb_g.clear()

            # ── Phase D: 매도 신호 탐지 → _ps_g 큐 ──────────────────
            # 하락장에도 항상 실행 — 손절/추적손절은 시장방향과 무관하게 적용
            for sc, pos in list(positions.items()):
                im = date_idx.get(sc, {})
                sd = stock_data[sc]
                # 상장폐지·거래종료(N1 ②): 이 종목 자료가 기간 끝 전에 끝나고 오늘이 마지막 거래 가능일(거래량>0)이면 그 종가로 청산.
                # 확정된 합병·현금 회수가 있으면(`delisting_outcomes`) 그 값을 우선. 정리매매 구간이 자료에 있으면 그 마지막 날까지 보유한 것으로 본다.
                _p16_event = survivorship_events.get(sc) if _use_survivorship_contract else None
                if (_use_survivorship_contract and _p16_event is not None
                        and __import__('btfix_p1_6').event_is_due(_p16_event, day)):
                    from btfix_p1_6 import terminal_index as _p16_terminal_index
                    _terminal_i = _p16_terminal_index(_p16_event, sd['dates'], sd['volumes'])
                    if day in im and im[day] < _terminal_i:
                        continue
                    from btfix_p1_6 import terminal_exit as _p16_terminal_exit
                    _last_price = sd['prices'][_terminal_i] if (sd['volumes'][_terminal_i] or 0) > 0 else None
                    _reference_price = sd['prices'][_terminal_i]
                    _terminal_px, _terminal_method = _p16_terminal_exit(
                        _p16_event,
                        last_traded_price=_last_price,
                        declared_haircut=_p16_event.declared_haircut,
                        reference_price=_reference_price,
                    )
                    if _use_adjusted:
                        _terminal_px *= sd['adj_factor'][_terminal_i]
                    if not _close_at(sc, pos, sd, _terminal_i, _terminal_px,
                                     '상장폐지 청산(delisted):' + _terminal_method, sd['dates'][_terminal_i],
                                     force_terminal=True,
                                     terminal_price_basis=('last_traded_close' if _last_price is not None
                                                           else 'last_known_close_declared_cause_haircut')):
                        raise _UnknownTerminalState(f"BT-FIX P1-6 terminal exit was not executable: {sc}")
                    trades[-1].update({
                        'delisted': True,
                        'terminal_event_date': _p16_event.event_date,
                        'terminal_source': _p16_event.source,
                        'terminal_source_record': _p16_event.source_record,
                        'terminal_method': _terminal_method,
                        'stable_identity': survivorship_identities.get(sc, sc),
                    })
                    adj_stats['delisted_exits'] += 1
                    continue
                if day not in im:
                    continue
                i  = im[day]
                if (_use_adjusted and sd.get('ends_before_period_end')
                        and sd.get('last_tradable_i') == i):
                    if _use_survivorship_contract:
                        from btfix_p1_6 import terminal_exit as _p16_terminal_exit
                        _event = survivorship_events.get(sc)
                        if _event is None or not _event.event_date:
                            raise _UnknownTerminalState(
                                f"BT-FIX P1-6 unknown terminal state/date: {sc}"
                            )
                        _last_price = sd['prices'][i] if (sd['volumes'][i] or 0) > 0 else None
                        _reference_price = sd['prices'][i]
                        _terminal_px, _terminal_method = _p16_terminal_exit(
                            _event,
                            last_traded_price=_last_price,
                            declared_haircut=_event.declared_haircut,
                            reference_price=_reference_price,
                        )
                        _terminal_px *= sd['adj_factor'][i]
                        if not _close_at(sc, pos, sd, i, _terminal_px,
                                         '상장폐지 청산(delisted):' + _terminal_method, day,
                                         force_terminal=True,
                                         terminal_price_basis=('last_traded_close' if _last_price is not None
                                                               else 'last_known_close_declared_cause_haircut')):
                            continue
                        trades[-1].update({
                            'delisted': True,
                            'terminal_event_date': _event.event_date,
                            'terminal_source': _event.source,
                            'terminal_source_record': _event.source_record,
                            'terminal_method': _terminal_method,
                            'stable_identity': survivorship_identities.get(sc, sc),
                        })
                        adj_stats['delisted_exits'] += 1
                        continue
                    _rec = delisting_recovery.get(sc)
                    _px = (_rec[0] * sd['adj_factor'][i]) if _rec else sd['prices'][i]
                    if not _close_at(sc, pos, sd, i, _px, '상장폐지 청산(delisted)' + (f":{_rec[1]}" if _rec else ''), day):
                        continue
                    trades[-1]['delisted'] = True
                    if sd.get('delisting_confirmed'):
                        adj_stats['delisted_exits'] += 1
                    else:
                        trades[-1]['evaluation'] = 'unevaluable_delisting'
                        adj_stats['unevaluable_delistings'] += 1
                    continue
                # 단절이 다가오고 그 사건이 공시돼 있으며 오늘이 단절 전 '거래 가능한 마지막 날'이면 오늘 종가로 사전 청산(D12 ②, §18-2).
                # 공시 근거가 없으면 사전 청산하지 않는다 — 내일 일을 오늘 아는 미래 참조(REVIEW_PLAN §8-1 #3).
                if _use_adjusted and sd.get('breaks'):
                    _bi = bisect.bisect_right(sd['breaks'], day)
                    if _bi < len(sd['breaks']):
                        _nb = sd['breaks'][_bi]
                        if last_tradable_day_before_break(sd, (sd.get('break_disclosed') or {}).get(_nb), _nb) == day:
                            if not _close_at(sc, pos, sd, i, sd['prices'][i], '단절 전 청산(D12, 공시 후)', day):
                                continue
                            adj_stats['break_liquidations'] += 1
                            continue
                if sc in _ps_g:
                    continue
                reason = _check_sell_generic(i, sd['prices'], pos, sd=sd)
                if reason is None:
                    continue
                _ps_g[sc] = {'reason': reason}

            # ── 시장 필터 (use_market_filter=False인 전략은 하락장에서도 매수) ───
            # 손절은 Phase D에서 이미 처리됨 — 신규 매수만 차단
            if use_market_filter and market_bullish and not market_bullish.get(day, True):
                equity_curve.append({'date': day, 'equity': round(_marked_equity(day))})
                continue

            # ── Phase E: 매수 신호 탐지 → _pb_g 큐 ──────────────────
            month_key = day[:7]
            free_slots = _dynamic_limit(day) - len(positions) + len(_ps_g)
            if free_slots > 0 and monthly_buys.get(month_key, 0) < max_new_per_month:
                cap = max_new_per_month - monthly_buys.get(month_key, 0)
                # §26-2 ①: 후보를 모두 모은 뒤 정렬해서 채운다(종목코드 순 선착순 제거).
                # 점수 = (entry_bonus_fn 값, 3개월 수익률) 내림차순, 동점은 종목코드. 시장 수익률은 같은 날 모든 종목에 같으므로 순서에 영향 없음.
                # selection_order: 'code'(종목코드 순, 비교용·옛 동작) | 'score' | 'random:N'(재현 가능한 무작위, 분포 측정용)
                sigs = []
                for sc, sd in stock_data.items():
                    if sc in positions or sc in _ps_g or sc in _pb_g:
                        continue
                    im = date_idx.get(sc, {})
                    if day not in im:
                        continue
                    i = im[day]
                    if pit_universe:
                        from btfix_p0_2 import pit_universe_eligible as _pit_universe_eligible
                        if not _pit_universe_eligible(pit_universe_intervals.get(sc, ()), day):
                            adj_stats['candidate_skips_pit_universe'] += 1
                            continue
                    if asof_mktcap:
                        sh = _shares_asof(sc, day)
                        if sh <= 0 or sh * sd.get('raw_prices', sd['prices'])[i] / 1e8 < mktcap_min:
                            continue
                    if avoid_overheat is not None and i >= 40:
                        _c40 = sd['prices'][i - 40]
                        if _c40 > 0 and (sd['prices'][i] / _c40 - 1) > avoid_overheat:
                            continue
                    if value_trap_gate and value_trap_map.get(sc, False):
                        continue
                    if _use_adjusted and i + 1 < _min_rows:
                        continue          # 이력 길이 조건은 신호일마다 과거 행 수로(N1 ①)
                    if not signal_fn(i, sd['sim_start_i'], sd['dates'], sd['prices'],
                                     sd['volumes'], sd['frn'], sd['inst'], sd['fins']):
                        continue
                    if _use_adjusted and is_excluded_day(sd, day):
                        adj_stats['candidate_skips_excluded'] += 1
                        continue
                    if _use_adjusted and day in sd.get('entry_blocked', ()):
                        adj_stats['candidate_skips_quality_day'] += 1
                        continue
                    # 바닥 컨플루언스 게이트 (2026-07-18 공통 모듈)
                    if chart_confluence and _chart_bottom_confluence(
                        sd['prices'], sd['opens'], sd['highs'], sd['lows'], sd.get('chart'), i) < _CHART_BOTTOM_MIN:
                        continue
                    sigs.append((sc, float(entry_bonus_fn(sc, day) or 0.0) if entry_bonus_fn is not None else 0.0,
                                 (sd['prices'][i] / sd['prices'][i - 63] - 1.0) if i >= 63 and sd['prices'][i - 63] > 0 else float('-inf')))
                if _sel_order == 'score':
                    sigs.sort(key=lambda x: (-x[1], -x[2], x[0]))
                elif _sel_order.startswith('random:'):
                    sigs.sort(key=lambda x: x[0])
                    random.Random(f'{_sel_order}:{day}').shuffle(sigs)
                else:
                    sigs.sort(key=lambda x: (-x[1], x[0]))   # code: 보너스 순, 무보너스는 종목코드 순
                for sc, _b, _s in sigs[:cap]:
                    _pb_g[sc] = {
                        'financial_provenance': _financial_provenance_for(sc, stock_data[sc], day)
                    }

            # ── 에쿼티 ────────────────────────────────────────────────
            equity_curve.append({'date': day, 'equity': round(_marked_equity(day))})

        # 강제 청산
        last_day = sim_dates[-1] if sim_dates else None
        for sc, pos in list(positions.items()):
            sd = stock_data[sc]
            im = date_idx.get(sc, {})
            _p16_event = survivorship_events.get(sc) if _use_survivorship_contract else None
            if (_p16_event is not None and _p16_event.event_date
                    and last_day and _p16_event.event_date <= last_day):
                from btfix_p1_6 import UnknownTerminalState as _UnknownTerminalState
                from btfix_p1_6 import terminal_exit as _p16_terminal_exit
                _event = _p16_event
                if not _event.event_date:
                    raise _UnknownTerminalState(
                        f"BT-FIX P1-6 unknown terminal state/date: {sc}"
                    )
                _last_i = sd.get('last_tradable_i')
                if _last_i is None:
                    raise _UnknownTerminalState(
                        f"BT-FIX P1-6 no executable terminal price: {sc}"
                    )
                _last_price = sd['prices'][_last_i] if (sd['volumes'][_last_i] or 0) > 0 else None
                _reference_price = sd['prices'][_last_i]
                _terminal_px, _terminal_method = _p16_terminal_exit(
                    _event,
                    last_traded_price=_last_price,
                    declared_haircut=_event.declared_haircut,
                    reference_price=_reference_price,
                )
                _terminal_px *= sd['adj_factor'][_last_i] if _use_adjusted else 1.0
                _terminal_day = sd['dates'][_last_i]
                if not _close_at(sc, pos, sd, _last_i, _terminal_px,
                                 '상장폐지 청산(delisted):' + _terminal_method, _terminal_day,
                                 force_terminal=True,
                                 terminal_price_basis=('last_traded_close' if _last_price is not None
                                                       else 'last_known_close_declared_cause_haircut')):
                    raise _UnknownTerminalState(
                        f"BT-FIX P1-6 terminal exit was not executable: {sc}"
                    )
                trades[-1].update({
                    'delisted': True,
                    'terminal_event_date': _event.event_date,
                    'terminal_source': _event.source,
                    'terminal_source_record': _event.source_record,
                    'terminal_method': _terminal_method,
                    'stable_identity': survivorship_identities.get(sc, sc),
                })
                adj_stats['delisted_exits'] += 1
                continue
            curr, final_reason = _final_liquidation_quote(
                last_day, im, sd['prices'],
                delisting_recovery=delisting_recovery.get(sc),
            )
            if _use_execution_contract and last_day and last_day in im:
                i = im[last_day]
                raw_bar, factor = _strict_bar(sd, i)
                raw_qty = int(pos.get('qty_raw', round(pos['qty'] * factor)))
                _exit_mc = _pit_mc(sc, last_day, raw_bar['open'])
                order = common_execute_order(
                    sd, i, 'sell', _strict_previous_close(sd, i),
                    False, price_limit=True, halt=True, participation=True,
                    execution_contract=True, requested_qty=raw_qty,
                    trade_date=last_day, mkt_cap_억=_exit_mc,
                    raw_bar=raw_bar, price_scale=factor)
                if order.get('filled'):
                    curr = order['price']; qty = order['quantity'] / factor
                    exit_ratio = order.get('participation_ratio', 0.0)
                    net_amt, net_pct = _generic_profit(
                        pos['entry_price'], curr, qty, _exit_mc, last_day,
                        exit_ratio, entry_participation_ratio=pos.get('entry_participation_ratio', 0.0),
                        exit_participation_ratio=exit_ratio)
                    trades.append({'stock_code': sc, 'entry_date': pos['entry_date'],
                                   'exit_date': last_day, 'entry_price': pos['entry_price'],
                                   'exit_price': curr, 'qty': qty, 'profit_pct': net_pct,
                                   'profit_amt': net_amt, 'exit_reason': '기간종료(실행가능 청산)',
                                   'execution_status': 'executed', 'executable_fill': True,
                                   'entry_price_raw': pos.get('entry_price_raw'),
                                   'qty_raw': pos.get('qty_raw')})
                    _credit_sale(last_day, pos.get('cost', pos['entry_price'] * pos['qty']) + net_amt)
                else:
                    # The period-end bar exists but the order did not fill, so
                    # the position is marked rather than sold.  The trade ledger
                    # still needs profit fields: without them ``_calc_metrics``
                    # raised KeyError('profit_amt') and the whole cell was lost.
                    # The mark is a pure price revaluation (no exit costs are
                    # charged because nothing was executed) and the entry
                    # commitment is released back to cash, so
                    # ``cash_reconciliation`` stays exact.
                    _mark_value, _mark_amt, _mark_pct = _marked_position_result(
                        curr, pos['qty'], float(pos.get('cost', pos['entry_price'] * pos['qty'])))
                    trades.append({'stock_code': sc, 'entry_date': pos['entry_date'],
                                   'exit_date': last_day, 'entry_price': pos['entry_price'],
                                   'exit_price': curr, 'qty': pos['qty'],
                                   'profit_pct': round(_mark_pct, 4),
                                   'profit_amt': round(_mark_amt, 4),
                                   'exit_reason': final_reason, 'execution_status': 'mark_to_market',
                                   'executable_fill': False, 'evaluation': 'unfilled_period_end',
                                   'entry_price_raw': pos.get('entry_price_raw'),
                                   'qty_raw': pos.get('qty_raw')})
                    # Release the marked market value (not cost + profit):
                    # the entry commitment included the buy fee, which is a
                    # real cost and must stay deducted.  The trade's
                    # profit_amt is therefore net of that fee, so
                    # final_cash == initial + sum(profit_amt) still holds.
                    cash += _mark_value
                del positions[sc]
            else:
                net_amt, net_pct = _generic_profit(
                    pos['entry_price'], curr, pos['qty'], pos.get('mkt_cap_억', 500), last_day
                )
                _t = {
                    'stock_code': sc, 'entry_date': pos['entry_date'],
                    'exit_date': last_day or pos['entry_date'],
                    'entry_price': pos['entry_price'], 'exit_price': curr,
                    'qty': pos['qty'], 'profit_pct': net_pct, 'profit_amt': net_amt,
                    'exit_reason': final_reason, 'execution_status': 'mark_to_market',
                    'executable_fill': False,
                }
                if _use_survivorship_contract:
                    _t['stable_identity'] = pos.get(
                        'stable_identity', survivorship_identities.get(sc, sc))
                trades.append(_t)
                cash += pos.get('cost', pos['entry_price'] * pos['qty']) + net_amt
                del positions[sc]

        # T+2 settlement receivables from the final sessions are real cash
        # owed to the account.  Without this flush the last sale proceeds stay
        # in ``settlement_pending`` forever, so ``final_cash`` is short by the
        # unsettled amount and ``cash_reconciliation`` fails even though every
        # trade is accounted for.  Flushing at period end (and marking pending
        # amounts in ``_marked_equity``) keeps
        # ``final_cash == initial_cash + sum(profit_amt)`` exact.
        if settlement_pending:
            cash += _settlement_pending_total(settlement_pending)
            settlement_pending.clear()

        # 종목명 + 성과
        conn2 = connect_primary_db(readonly=bool(_bt_file_sink_dir()), timeout=120)
        name_map = {}
        codes = list({t['stock_code'] for t in trades})
        for idx in range(0, len(codes), 100):
            batch = codes[idx:idx+100]
            ph = ','.join('?'*len(batch))
            for sc, sn in conn2.execute(f"""
                SELECT stock_code, COALESCE(stock_name, stock_code)
                FROM stock_universe WHERE stock_code IN ({ph})
            """, batch).fetchall():
                name_map[sc] = sn
        conn2.close()
        for t in trades:
            t['stock_name'] = name_map.get(t['stock_code'], t['stock_code'])

        metrics = _calc_metrics(trades, equity_curve, start_date, end_date, total_capital)
        from collections import defaultdict
        monthly = {}
        for t in sorted(trades, key=lambda x: x['exit_date']):
            mo = t['exit_date'][:7]
            monthly[mo] = monthly.get(mo, 0) + t['profit_amt']
        per_name = defaultdict(float)
        for t in trades:
            per_name[t.get('stock_name', t['stock_code'])] += t['profit_amt']
        exit_reasons = defaultdict(int)
        for t in trades:
            exit_reasons[t['exit_reason']] += 1
        bear_days  = sum(1 for v in market_bullish.values() if not v) if use_market_filter else 0
        total_days = len(market_bullish) if use_market_filter else 0
        filter_pct = round(bear_days / total_days * 100, 1) if total_days else 0
        mkt_label = f"하락장 차단: {bear_days}/{total_days}일({filter_pct}%)" if use_market_filter else "시장필터 없음 (흑자전환 전략 — 하락장에서도 매수)"

        summary_text = (
            f"기간: {start_date} ~ {end_date}  |  종목수: {len(stock_data)}\n"
            f"★ {version}: 엄격 다음날시가·정수주식·실제현금·동적복리 / {'KOSPI MA120 필터' if use_market_filter else '시장필터 없음'} / 익절{take_profit*100:.0f}% / 손절{stop_loss*100:.0f}% / 추적손절-12%\n"
            f"{mkt_label}\n"
            f"총 거래: {metrics['total_trades']}건  승률: {metrics['win_rate']}%  "
            f"CAGR: {metrics['cagr']}%  MDD: {metrics['max_drawdown_pct']}%  샤프: {metrics['sharpe']}\n"
            f"매도사유: " + " / ".join(f"{k} {v}건" for k, v in sorted(exit_reasons.items()))
            + (f"\n조정가격(W2): {json.dumps(adj_stats, ensure_ascii=False)}" + ("\n⚠ 가격 정렬 불일치 종목은 조정 없이 계산됨" if adj_stats['misaligned_skipped'] else "") if _use_adjusted else "")
        )
        result = {
            **metrics,
            'monthly':      [{'month': k, 'profit': v} for k, v in sorted(monthly.items())],
            'equity_curve': equity_curve[-252:],
            '_equity_full': equity_curve,   # full daily curve for backtest_equity_curve storage only; popped in _save_result (2026-09-26)
            'top_winners':  [{'name': k, 'profit': int(v)} for k, v in sorted(per_name.items(), key=lambda x: -x[1])[:5]],
            'top_losers':   [{'name': k, 'profit': int(v)} for k, v in sorted(per_name.items(), key=lambda x:  x[1])[:5]],
            'exit_reasons': dict(exit_reasons),
            'execution_contract': (_p15_contract.payload() if _use_execution_contract else None),
            'execution_contract_fingerprint': (_p15_contract.fingerprint() if _use_execution_contract else None),
            'survivorship_report': (
                __import__('btfix_p1_6').survivorship_report(
                    trades, survivorship_events, total_capital, survivorship_identities,
                    survivorship_restrictions,
                ) if _use_survivorship_contract else None
            ),
            'trades':       sorted(trades, key=lambda x: x['exit_date'], reverse=True),
            'summary':      summary_text,
        }
        _save_result(run_id, result)
        try:
            from run_registry import register_artifact
            spec_conn = connect_primary_db(readonly=bool(_bt_file_sink_dir()), timeout=30)
            spec_row = spec_conn.execute(
                "SELECT run_hash FROM backtest_run_specs WHERE run_id=?", (run_id,)
            ).fetchone()
            spec_conn.close()
            run_hash = (spec_row[0] if spec_row and spec_row[0] else _bt_sink_run_hash(run_id))
            if run_hash:
                register_artifact(run_hash, "execution_contract", True, {
                    "signal_timing": "close_D", "execution_timing": "next_open",
                    "integer_shares": True, "stale_price_exit": "zero_recovery_if_no_period_end_price",
                })
                if _use_adjusted:
                    register_artifact(run_hash, "adjusted_price_loader", True, adj_stats)
                expected_cash = total_capital + sum(float(t.get('profit_amt') or 0) for t in trades)
                cash_delta = cash - expected_cash
                register_artifact(run_hash, "cash_reconciliation", abs(cash_delta) < 1.0, {
                    "initial_cash": total_capital, "final_cash": cash,
                    "ledger_expected_cash": expected_cash, "delta": cash_delta,
                })
                pit_conn = connect_primary_db(readonly=bool(_bt_file_sink_dir()), timeout=30)
                pit_counts = dict(pit_conn.execute("""
                    SELECT interval_quality,COUNT(*) FROM security_master_history
                    WHERE market IN ('KOSPI','KOSDAQ') AND is_tradable=1 AND is_etf_etn=0
                    GROUP BY interval_quality
                """).fetchall()) if asof_mktcap else {}
                share_counts = dict(pit_conn.execute("""
                    SELECT sh.quality,COUNT(*) FROM security_share_history sh
                    WHERE EXISTS (
                      SELECT 1 FROM security_master_history sm
                      WHERE sm.stock_code=sh.stock_code AND sm.market IN ('KOSPI','KOSDAQ')
                        AND sm.is_tradable=1 AND sm.is_etf_etn=0)
                    GROUP BY sh.quality
                """).fetchall()) if asof_mktcap else {}
                shares_missing = pit_conn.execute("""
                    SELECT COUNT(*) FROM security_master_history sm
                    WHERE sm.is_tradable=1 AND sm.is_etf_etn=0
                      AND sm.market IN ('KOSPI','KOSDAQ') AND NOT EXISTS (
                      SELECT 1 FROM security_share_history sh WHERE sh.stock_code=sm.stock_code)
                """).fetchone()[0] if asof_mktcap else 0
                pit_conn.close()
                approx_count = sum(v for k, v in pit_counts.items() if "approx" in str(k))
                approx_share_count = sum(v for k, v in share_counts.items() if "approx" in str(k) or "fallback" in str(k))
                register_artifact(run_hash, "point_in_time_coverage", bool(
                    asof_mktcap and approx_count == 0 and approx_share_count == 0 and shares_missing == 0
                ), {
                    "master_counts": pit_counts, "approx_intervals": approx_count,
                    "share_counts": share_counts, "approx_share_intervals": approx_share_count,
                    "eligible_master_rows_without_shares": shares_missing,
                    "share_resolver": "security_share_history",
                    "note": "근사 상장구간·주식수 또는 주식수 미확정 종목이 하나라도 있으면 verified 승격 금지",
                })
                if _use_adjusted:
                    _register_universe_integrity_artifact(
                        run_id, universe_candidate_count, set(issue_dates), warmup_start, end_date,
                        temporal_masking=True, issue_event_count=len(price_issues),
                        blocked_stock_days=adj_stats['quality_day_blocks'] + adj_stats['break_excluded_stock_days'],
                    )
                else:
                    _register_universe_integrity_artifact(
                        run_id, universe_candidate_count, excluded, warmup_start, end_date
                    )
                _register_financial_provenance_artifact(
                    run_id, financial_provenance, len(trades), strategy=_strat_key
                )
        except Exception as artifact_error:
            logger.warning(f"[run_artifact] 기록 실패 {run_id}: {artifact_error}")
        return run_id

    except Exception as e:
        import traceback
        err = f"{e}\n{traceback.format_exc()}"
        try:
            if _bt_file_sink_dir():
                _bt_sink_write(f"error_{run_id}.json", {"run_id": run_id, "error": err, "file_sink_only": True})
            else:
                c = connect_primary_db(timeout=120)
                c.execute("UPDATE backtest_runs SET status='error',summary_text=? WHERE run_id=?", (err, run_id))
                c.commit(); c.close()
        except Exception:
            pass
        raise


# ══════════════════════════════════════════════════════════════
#  V8 — 수출 선행지표 멀티팩터 (HS 무역통계 + 고용 데이터 활용)
# ══════════════════════════════════════════════════════════════



HS_DB_PATH  = "/Volumes/Realtek_NVME/stock_dashboard/runtime/hs_trade_lab/data/hs_trade_lab.db"
EMP_DB_PATH = "/Volumes/Realtek_NVME/stock_dashboard/runtime/employment_monitor/employment.db"


def _load_company_revenue_map(stock_codes: list) -> Dict[str, float]:
    """
    주어진 종목들의 최근 연간 매출액(원)을 조회. CFS/OFS 중복 제거 필요
    (2026-09-07 발견: financial_data에 동일 연도 CFS/OFS 두 행이 report_type
    tiebreak 없이 섞여 있어, ORDER BY 없이 그냥 IN절로 조회하면 같은 종목의
    연결/별도 매출이 둘 다 잡혀 SUM 시 이중계상된다 — se_momentum.py에서 발견된
    것과 동일한 부류의 버그. 종목당 "가장 최근 연도, CFS 우선" 1건만 채택한다).
    반환: {stock_code: revenue}
    """
    if not stock_codes:
        return {}
    try:
        conn = connect_primary_db(timeout=30)
        ph = ",".join("?" * len(stock_codes))
        rows = conn.execute(f"""
            SELECT stock_code, year, revenue
            FROM {preferred_period_source('financial_data', 'f')} f
            WHERE f.stock_code IN ({ph}) AND f.is_annual=1
              AND f.revenue IS NOT NULL AND f.revenue > 0
            ORDER BY f.stock_code, f.year DESC
        """, stock_codes).fetchall()
        conn.close()
        result: Dict[str, float] = {}
        for sc, _yr, rev in rows:
            if sc not in result:          # 종목당 최신연도·CFS우선 1건만 채택
                result[sc] = float(rev)
        return result
    except Exception:
        return {}


def _load_company_quarterly_revenue_yoy(stock_codes: list) -> Dict[str, Dict[str, float]]:
    """
    분기 매출 YoY 시계열(CFS 우선 dedup). 반환: {stock_code: {'YYYY-MM': yoy_pct}}
    'YYYY-MM'은 분기말 월(03/06/09/12) — HS 수출YoY 시계열과 동일 축으로 상관계수
    계산할 때 맞춰 쓰기 위함(_load_trade_signals의 상관계수 가중치 참조).
    """
    if not stock_codes:
        return {}
    try:
        conn = connect_primary_db(timeout=30)
        ph = ",".join("?" * len(stock_codes))
        rows = conn.execute(f"""
            SELECT stock_code, year, quarter, revenue
            FROM {preferred_period_source('financial_data', 'f')} f
            WHERE f.stock_code IN ({ph}) AND f.is_annual=0 AND f.quarter IS NOT NULL
              AND f.revenue IS NOT NULL AND f.revenue > 0
            ORDER BY f.stock_code, f.year, f.quarter
        """, stock_codes).fetchall()
        conn.close()
        q_rev: Dict[str, Dict[tuple, float]] = {}
        for sc, yr, q, rev in rows:
            m = q_rev.setdefault(sc, {})
            key = (int(yr), int(q))
            if key not in m:            # 분기당 CFS우선 1건만 채택
                m[key] = float(rev)
        q_month = {1: "03", 2: "06", 3: "09", 4: "12"}
        result: Dict[str, Dict[str, float]] = {}
        for sc, m in q_rev.items():
            yoy: Dict[str, float] = {}
            for (y, q), rev in m.items():
                prev = m.get((y - 1, q))
                if prev and prev > 0:
                    yoy[f"{y}-{q_month[q]}"] = (rev - prev) / prev
            if yoy:
                result[sc] = yoy
        return result
    except Exception:
        return {}


def _series_correlation(xs: list, ys: list) -> Optional[float]:
    """단순 피어슨 상관계수. 표본이 너무 적거나(4개 미만) 분산이 0이면 None."""
    n = len(xs)
    if n < 4:
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    vx = sum((x - mx) ** 2 for x in xs)
    vy = sum((y - my) ** 2 for y in ys)
    if vx <= 0 or vy <= 0:
        return None
    return cov / ((vx ** 0.5) * (vy ** 0.5))


def _load_trade_signals() -> Dict[str, Dict[str, float]]:
    """
    HS 무역통계 DB에서 종목별 월별 수출액 로드.
    반환: {stock_code: {ym: export_value}} (예: {'000660': {'2022-03': 900000000, ...}})
    ym 형식: 'YYYY-MM'

    2026-09-07 버그 수정(1차): hs_code_company_map은 HS코드 313개 중 193개(62%)가 여러
    기업에 동시 매핑돼 있다(예: 필러 관련 HS '300190'→메디톡스/휴젤/바이오플러스/휴메딕스/
    파마리서치 5개사, 웨이퍼장비 HS '848620'→33개사). 예전 쿼리는 매핑된 각 기업에게 해당
    HS코드 수출액 "전액"을 그대로 부여했다 — 유니드처럼 1사 독점 HS코드는 문제없지만,
    다중매핑 HS코드는 매핑된 기업 수만큼(최대 33배) 중복 계상되고 있었다.

    2026-09-07 버그 수정(2차, 사용자 피드백): 1차 수정에서 쓴 "매핑 기업 수로 균등분할"도
    위험하다는 지적 — 33개사에 매핑된 HS코드에서 각 기업이 실제로 1/33씩 수출하는 게
    아니라 특정 기업이 압도적 비중을 차지할 수 있다. market_share_pct 컬럼은 여전히 전
    행 미입력 상태라 실제 점유율 데이터는 없으므로, 차선책으로 "그룹 내 기업 매출액 비례"로
    가중치를 근사한다(기업 전체 매출 대비 비중 — 해당 HS코드 품목만의 매출 비중은 아니므로
    여전히 근사치이지만, 균등분할보다는 기업 규모 차이를 반영하는 훨씬 나은 proxy).

    2026-09-08 버그 수정(3차, 사용자 재지적 — "매출비례도 좋지만 상관계수 등도 고려",
    "균둥분할 같은 것이 다른 곳에도 더 있을것"): 두 가지를 발견해 수정.
    (a) 조인 불일치로 인한 무응답 버그: hs_code_company_map은 hs_code를 4/6/10자리가
    뒤섞인 채로 저장하는데(예: 필러그룹은 6자리 '300190', 반도체 소재는 10자리
    '2849201000' 등), trade_series_cache는 관세청 원본과 동일하게 10자리 세번코드로만
    존재한다. 예전 코드는 정확히 문자열이 같아야 조인되는 구조라, ①4/6자리로 축약
    저장된 항목(69건)은 10자리 캐시와 절대 일치할 수 없고 ②10자리로 저장된 항목 중
    일부(35건)도 뒷자리(세번코드) 표기가 실제 관세데이터와 미세하게 달라(예: map
    '2849201000' vs 실제 '2849200000') 조인이 실패했다. 검증 결과 매핑 313개 HS코드 중
    113개(36%)가 이 문제로 trade_series_cache와 단 한 번도 매칭되지 않았고, 그 결과
    S-Oil/SK이노베이션/DB하이텍/LX세미콘/티씨케이 등 398개사 중 97개사(24%)가 애초에
    무역 신호를 영구히 못 받고 있었다(에러 없이 조용히 0건 — 균등분할 버그와 달리
    "틀린 값"이 아니라 "존재하는데 안 보이는" 유형이라 더 찾기 어려웠음). 실제 확인해보니
    문제 hs_code 113개 전부 앞 6자리(HS 6단위, 국제 공통표준)는 원본 관세데이터에
    존재 — 즉 뒷자리 표기 오차/축약 문제일 뿐 데이터 자체가 없는 게 아니었다. 그래서
    (i) `hs_trade_lab/scripts/backfill_trade_series_cache.py --all-hs`로 원본 관세데이터
    전체(10자리 125만행, 기존엔 hs_code_company_map에 정확히 존재하는 코드만 담아서
    22,123건뿐이었음 — 그나마도 mapping_status='confirmed'인 행이 실제로는 단 하나도
    없어 이 필터가 무의미했고 대신 'provisional' 103건까지 암묵적으로 빠져 있었음)를
    캐시에 반영하고, (ii) 조인을 "hs_code 문자열 완전일치" 대신 "6자리 접두사 일치(map
    항목이 4자리면 4자리 접두사)"로 바꿔 축약/세번코드 오차를 흡수하도록 했다.
    (b) 상관계수 필터(2026-09-08, 사용자 재지적으로 설계 수정 — 최초엔 상관계수를
    매출비례 가중치에 곱하는 "완만한 confidence"로 넣었으나, 사용자가 "수출이 늘어도
    실제 매출로 이어지는 기업도 있고 아닌 기업도 있으니, 상관계수가 충분히 높은 기업만
    적용하고 관련 없는 기업엔 아예 적용하지 말라"고 정정): 매출비례만으로는 "매출은
    크지만 실제로 이 수출품목과 무관한 사업이 대부분인 회사"를 걸러내지 못한다(예:
    필러그룹 6개사 중 매출은 파마리서치가 더 커도[536B>425B] 분기매출YoY와 해당
    HS그룹 수출YoY의 상관계수는 휴젤 0.47 vs 파마리서치 -0.07/메디톡스 -0.08로 실제
    연동성이 전혀 다르다 — 2026-09-08 실측). `_is_relevant()`가 그룹별 수출YoY와 각
    기업의 분기매출YoY(`_load_company_quarterly_revenue_yoy`) 상관계수를 구해
    `_MIN_CORR`(0.2) 이하인 기업은 이 HS그룹 신호에서 완전히 제외하고, 살아남은
    기업들끼리만 매출비례로 재분배한다(가중치를 깎는 게 아니라 통째로 뺌). 표본 부족
    (공통 분기 8개 미만, `_MIN_CORR_SAMPLES`)이면 "관련 없다는 증거도 없다"고 보아
    포함(상장 짧은 회사를 데이터 부족만으로 배제하지 않기 위함). 그룹 전원이 상관계수
    미달이면 그 그룹은 아무에게도 신호를 주지 않는다.

    매출 데이터가 없는(생존한) 기업은 그룹 내 확인된 기업들의 평균으로 대체(imputation)
    하여 그룹 가중치 합이 항상 1이 되도록 하고, 생존 기업 전원의 매출 데이터가 없으면
    균등분할로 최종 폴백한다. market_share_pct가 나중에 채워지면 그 값이 항상 최우선
    (현재는 전 행 미입력이라 이 분기는 도달 안 함, 상관계수 필터도 미적용).
    """
    try:
        conn = sqlite3.connect(HS_DB_PATH, timeout=10)
        raw_map_rows = conn.execute(
            "SELECT hs_code, stock_code FROM hs_code_company_map"
        ).fetchall()
        share: Dict[str, float] = {
            f"{hs}|{sc}": pct for hs, sc, pct in conn.execute(
                "SELECT hs_code, stock_code, market_share_pct FROM hs_code_company_map "
                "WHERE market_share_pct IS NOT NULL"
            ).fetchall()
        }

        def _prefix(hs: str) -> str:
            return hs[:6] if len(hs) >= 6 else hs[:4]

        # 그룹 키 = HS 6자리(map 항목이 4자리면 4자리) 접두사. 같은 회사가 동일 품목을
        # 4/6/10자리로 중복 등록해도 접두사가 같으면 한 그룹으로 합쳐 중복계상 방지.
        prefix_companies: Dict[str, set] = {}
        for hs, sc in raw_map_rows:
            prefix_companies.setdefault(_prefix(hs), set()).add(sc)
        prefix_set6 = {p for p in prefix_companies if len(p) == 6}
        prefix_set4 = {p for p in prefix_companies if len(p) == 4}

        cache_rows = conn.execute(
            "SELECT hs_code, period_ym, export_value FROM trade_series_cache WHERE export_value > 0"
        ).fetchall()
        conn.close()

        # 캐시(10자리)를 그룹 접두사로 재집계 — 6자리 우선, 없으면 4자리
        prefix_export: Dict[str, Dict[str, float]] = {}
        for hs10, ym, val in cache_rows:
            p6, p4 = hs10[:6], hs10[:4]
            p = p6 if p6 in prefix_set6 else (p4 if p4 in prefix_set4 else None)
            if p is None:
                continue
            bucket = prefix_export.setdefault(p, {})
            bucket[ym] = bucket.get(ym, 0.0) + float(val)

        all_codes = sorted({sc for codes in prefix_companies.values() for sc in codes})
        revenue_map = _load_company_revenue_map(all_codes)
        rev_yoy_map = _load_company_quarterly_revenue_yoy(all_codes)

        def _quarterly_export_yoy_series(export_by_ym: Dict[str, float]) -> Dict[str, float]:
            """
            2026-09-08 수정(사용자 지적 — "HS 월별실적과 DART 분기실적이 고려된 정보여야
            해"): 상관계수 검증 전용 함수(실제 v8 매매신호 `_get_export_yoy`는 수출데이터의
            선행성을 살리기 위해 월별 그대로 유지 — 이 함수와 무관, 건드리지 않음). DART
            분기매출은 3개월 누적치인데, 기존엔 분기말 달(3/6/9/12월) "그 한 달"의 월별
            매출은 3개월 누적치인데, 기존엔 분기말 달(3/6/9/12월) "그 한 달"의 월별
            수출YoY만 뽑아 분기 매출YoY와 비교하고 있었다(예: Q1 매출은 1~3월 합산인데
            비교 대상은 3월 한 달 수출YoY뿐 — 주기 불일치). 상관계수 계산 전용으로 HS
            수출액을 분기(1~3월=Q1 등)로 합산한 뒤 YoY를 구해 DART와 같은 주기로
            맞춘다. 3개월이 전부 있는 완전한 분기만 인정(일부 월 누락 시 그 분기는
            제외 — 불완전 분기를 완전 분기와 비교하면 왜곡됨).
            """
            q_sum: Dict[str, float] = {}
            q_months: Dict[str, set] = {}
            for ym, val in export_by_ym.items():
                y, m = int(ym[:4]), int(ym[5:7])
                q_end = ((m - 1) // 3 + 1) * 3
                key = f"{y}-{q_end:02d}"
                q_sum[key] = q_sum.get(key, 0.0) + val
                q_months.setdefault(key, set()).add(m)
            complete = {k: v for k, v in q_sum.items() if len(q_months[k]) == 3}
            out = {}
            for ym in complete:
                y, m = int(ym[:4]), int(ym[5:7])
                prev_ym = f"{y - 1}-{m:02d}"
                prev = complete.get(prev_ym)
                if prev and prev > 0:
                    out[ym] = (complete[ym] - prev) / prev
            return out

        _MIN_CORR_SAMPLES = 8      # 상관계수 신뢰를 위한 최소 공통 분기 수
        _EXCLUDE_CORR = -0.3       # 이보다 뚜렷하게 낮아야("반대로 움직인다"는 근거) 제외

        def _is_relevant(sc: str, exp_yoy_q: Dict[str, float]) -> bool:
            """
            2026-09-08 1차 설계: "상관계수 0.2 초과해야 포함"(대칭적 진입장벽) — 그런데
            2026-09-08 전수조사(722개 그룹-기업 쌍) 결과 대기업일수록 전사매출에 다른
            사업이 섞여 좁은 HS카테고리 하나와의 상관계수가 구조적으로 희석되는 현상이
            광범위하게 확인됨: 삼성전자/현대차/LG화학/POSCO홀딩스/삼성바이오로직스/
            SK이노베이션/현대제철/대한항공 등 해당 그룹의 명백한 실제 1위 사업자 80곳
            이상이 0.2 문턱을 못 넘어 부당 제외되고, 대신 매출 규모가 훨씬 작은(때로는
            수백억원대) 회사가 짧은 표본(28~40분기)의 통계적 잡음만으로 문턱을 넘어
            생존하는 역전 현상이 다수 관측됨(상관계수 전체 분포: mean=0.107,
            median=0.085 — 애초에 대부분 회사가 약한 상관관계를 보이는 게 정상이라
            0.2를 진입장벽으로 쓰면 절반 가까이를 이유 없이 걸러내는 셈). 이는 매출규모가
            반드시 우선 고려돼야 한다는 사용자 지적(점 7)과 정면으로 배치되는 결과.

            2026-09-08 재설계: 상관계수를 "들어오려면 증명해야 하는 진입장벽"이 아니라
            "이미 매핑된 근거(사람이 검토했거나 자동수집된 매칭)를 뒤집을 만큼 뚜렷하게
            반대로 움직인다는 반증이 있을 때만 배제하는 비대칭 필터"로 전환. 즉 기본은
            포함(매출 비례 가중치가 규모를 자연스럽게 반영하도록 맡김), 상관계수가
            -0.3보다 뚜렷하게 낮을 때만(실제로 수출 증가기에 매출이 줄어드는 등 반대
            방향 근거가 있을 때만) 제외. 이 기준으로 재검증한 결과 위 대기업 오제외
            사례가 80여건→5건으로 감소(남은 5건은 대상홀딩스/서흥/삼성SDI/현대제철/
            LS ELECTRIC로 corr -0.33~-0.48의 뚜렷한 역상관 — 실제로 해당 좁은 HS카테고리
            수출과 그 회사 전사매출이 반대로 움직인다는 근거가 있는, 정당한 제외로 판단).
            표본 부족(공통 분기 8개 미만)은 여전히 "반증 없음"으로 보아 포함(중립).
            """
            rv = rev_yoy_map.get(sc)
            if not rv or not exp_yoy_q:
                return True
            common = sorted(set(rv.keys()) & set(exp_yoy_q.keys()))
            if len(common) < _MIN_CORR_SAMPLES:
                return True
            corr = _series_correlation([exp_yoy_q[y] for y in common], [rv[y] for y in common])
            if corr is None:
                return True
            return corr > _EXCLUDE_CORR

        # 그룹별 가중치 사전 계산: market_share_pct는 "그 값이 있는 회사"별로 개별
        # 우선 적용(2026-09-08 재설계 — 예전엔 그룹 전원이 share값을 가져야만 적용하는
        # all-or-nothing이라 실제로 거의 발동하지 않았음: DDR메모리 HS '854232'는
        # 삼성전자/SK하이닉스만 실제 점유율 데이터가 있고 같은 그룹에 매핑된
        # 제주반도체/해성디에스/한미반도체[장비사]는 없어서, 예전 방식이면 5개사 전부
        # 상관계수 폴백으로 넘어가 SK하이닉스[전사매출에 낸드/파운드리 등이 섞여
        # 좁은 카테고리와의 상관계수가 오히려 낮게 나옴, corr=0.11]가 부당하게
        # 제외되고 제주반도체[매출 3천억대의 군소기업, corr=0.321]가 살아남는 역설이
        # 실측 확인됨 — 사용자 지적). 이제 삼성/하이닉스처럼 실측 점유율이 있는
        # 회사는 그 값을 그대로 쓰고(58%+42%=100%로 이미 꽉 차므로 나머지 3개사는
        # 자동으로 0), 점유율 데이터가 없는 "나머지" 회사들끼리만 남은 비중
        # (1-알려진점유율합, 0 미만이면 0)을 상관계수 필터 후 매출비례로 나눈다.
        weight_by_key: Dict[str, float] = {}
        for prefix, companies in prefix_companies.items():
            companies = sorted(companies)
            hs_keys = [hs for hs, sc in raw_map_rows if _prefix(hs) == prefix]
            known_share: Dict[str, float] = {}
            for sc in companies:
                pct = next((share[f"{hs}|{sc}"] for hs in hs_keys if f"{hs}|{sc}" in share), None)
                if pct is not None:
                    known_share[sc] = float(pct) / 100.0
            for sc, w in known_share.items():
                weight_by_key[f"{prefix}|{sc}"] = w

            remaining = [sc for sc in companies if sc not in known_share]
            budget = max(0.0, 1.0 - sum(known_share.values()))
            if not remaining or budget <= 0:
                continue

            exp_yoy_q = _quarterly_export_yoy_series(prefix_export.get(prefix, {}))
            relevant = [sc for sc in remaining if _is_relevant(sc, exp_yoy_q)]
            if not relevant:
                continue   # 나머지 전원이 무관 — 잔여 비중은 아무에게도 배정 안 함
            n = max(1, len(relevant))
            known = [revenue_map[sc] for sc in relevant if sc in revenue_map]
            if known:
                avg_known = sum(known) / len(known)
                proxy = {sc: revenue_map.get(sc, avg_known) for sc in relevant}
                total = sum(proxy.values()) or 1.0
                for sc in relevant:
                    weight_by_key[f"{prefix}|{sc}"] = budget * proxy[sc] / total
            else:
                for sc in relevant:
                    weight_by_key[f"{prefix}|{sc}"] = budget / n

        result: Dict[str, Dict[str, float]] = {}
        for prefix, export_by_ym in prefix_export.items():
            for sc in prefix_companies.get(prefix, ()):
                key = f"{prefix}|{sc}"
                if key not in weight_by_key:
                    continue   # 상관계수 필터로 제외된 기업 — 이 그룹 신호 미부여
                weight = weight_by_key[key]
                bucket = result.setdefault(sc, {})
                for ym, val in export_by_ym.items():
                    bucket[ym] = bucket.get(ym, 0.0) + val * weight
        return result
    except Exception:
        return {}




def _get_export_yoy(trade_sc: Dict[str, float], ref_ym: str) -> Optional[float]:
    """
    주어진 period_ym 기준으로 YoY 수출 증가율 계산.
    ref_ym: 'YYYY-MM' 형식, 1년 전 동일 월과 비교.
    """
    if not trade_sc or ref_ym not in trade_sc:
        return None
    y, m = int(ref_ym[:4]), int(ref_ym[5:7])
    ya_ym = f"{y - 1}-{m:02d}"
    if ya_ym not in trade_sc:
        return None
    base = trade_sc[ya_ym]
    if base <= 0:
        return None
    return (trade_sc[ref_ym] - base) / base * 100.0




def _date_to_ym(date_str: str, lag_months: int = 2) -> str:
    """
    날짜 문자열('YYYY-MM-DD')을 2개월 전 ym('YYYY-MM')으로 변환.
    무역통계는 약 1-2개월 후 공표 → 2개월 지연 적용.
    """
    y, m = int(date_str[:4]), int(date_str[5:7])
    m -= lag_months
    if m <= 0:
        m += 12
        y -= 1
    return f"{y}-{m:02d}"




def _load_material_cost_events(conn, stock_codes: list) -> "Dict[str, list]":
    """분기별 매입재료비/재고자산(dart_cost_quarterly) + 매출(financial_data)로
    '매입재료비 3중검증' 이벤트를 종목별로 사전계산한다.

    2026-09-06: tenbagger_engine.py에 이미 있는 "Codex event study"(2026-06-21)
    검증 로직(단독 YoY는 무의미/100%+ 급증은 오히려 역관계 -19.4%, 25~100% 구간에서
    매출+15%↑·재고감소 동시 확인 시에만 유효)을 분기 단위(dart_cost_quarterly)로
    옮겨 point-in-time 이벤트 리스트로 만든다. composite에는 이 신호가 전혀 없었음.
    전체 종목 10,052건 walk-forward 검증(2026-09-06): WATCH_COST_INFLATION류 신호가
    전체 무작위 베이스라인(평균+8.8%/승률9.3%) 대비 평균+17.6%/승률13.8%로 확인.

    반환: {stock_code: [(avail_date, bonus_pts, label), ...] 날짜 오름차순}
    """
    if not stock_codes:
        return {}
    ph = ",".join("?" * len(stock_codes))
    rows = conn.execute(
        f"""SELECT stock_code, fiscal_year, fiscal_quarter, material_cost_krw, inventory_assets_krw
            FROM dart_cost_quarterly
            WHERE stock_code IN ({ph}) AND report_type='CFS'
            ORDER BY stock_code, fiscal_year, fiscal_quarter""",
        list(stock_codes),
    ).fetchall()
    by_code: Dict[str, list] = {}
    for r in rows:
        by_code.setdefault(r[0], []).append(r[1:])

    out: Dict[str, list] = {}
    for code, qrows in by_code.items():
        events = []
        for i in range(4, len(qrows)):
            y, q, mat, inv = qrows[i]
            py, pq, p_mat, p_inv = qrows[i - 4]
            if py != y - 1 or pq != q or not p_mat or p_mat <= 0 or not mat:
                continue
            yoy = (mat - p_mat) / p_mat * 100
            if not (25.0 <= yoy <= 100.0):
                continue
            avail = _release_date(int(y), int(q), False, code)
            inv_ok = None
            if inv and p_inv and p_inv > 0:
                inv_ok = (inv - p_inv) / p_inv < 0.0
            bonus = 1
            label = f"매입재료비YoY+{yoy:.0f}%(단독)"
            if inv_ok:
                bonus = 3
                label = f"매입재료비YoY+{yoy:.0f}%+재고감소(복합)"
            events.append((avail, bonus, label))
        if events:
            events.sort(key=lambda x: x[0])
            out[code] = events
    return out


def _load_backlog_surge_events(conn, stock_codes: list) -> "Dict[str, list]":
    """수주잔고(order_backlog) QoQ/YoY 급증 이벤트를 종목별로 사전계산.

    2026-09-06: dart_tenbagger_triggers_quarterly의 BACKLOG_SURGE 트리거를 전체
    종목 walk-forward로 재검증한 결과(n=789) 평균+17.6%/승률14.1% — 전체 무작위
    베이스라인(평균+8.8%/승률9.3%) 대비 뚜렷한 양의 신호로 확인돼 반영.

    반환: {stock_code: [(avail_date, bonus_pts, label), ...] 날짜 오름차순}
    """
    if not stock_codes:
        return {}
    ph = ",".join("?" * len(stock_codes))
    rows = conn.execute(
        f"""SELECT ob.stock_code, ob.year, ob.quarter, ob.backlog_amount
            FROM order_backlog ob
            JOIN dart_backlog_quarterly dbq
              ON dbq.stock_code=ob.stock_code AND dbq.fiscal_year=ob.year
             AND dbq.fiscal_quarter=ob.quarter
            WHERE ob.stock_code IN ({ph}) AND ob.backlog_amount > 0
              AND dbq.backlog_confidence >= 0.95
            ORDER BY ob.stock_code, ob.year, ob.quarter""",
        list(stock_codes),
    ).fetchall()
    by_code: Dict[str, list] = {}
    for r in rows:
        by_code.setdefault(r[0], []).append(r[1:])

    out: Dict[str, list] = {}
    for code, qrows in by_code.items():
        events = []
        for i in range(1, len(qrows)):
            y, q, amt = qrows[i]
            _py, _pq, p_amt = qrows[i - 1]
            if not p_amt or p_amt <= 0 or not amt:
                continue
            qoq = (amt - p_amt) / p_amt * 100
            if qoq < 30.0:
                continue
            avail = _release_date(int(y), int(q), False, code)
            events.append((avail, 2, f"수주잔고QoQ+{qoq:.0f}%"))
        if events:
            events.sort(key=lambda x: x[0])
            out[code] = events
    return out


def _make_material_backlog_bonus_fn(conn):
    """entry_bonus_fn(code, day)->float 팩토리 (v2.py/value.py의 use_piotroski_bonus/
    use_peg_bonus 등과 동일 관례). composite.py에서 2026-09-06 채택된 매입재료비
    3중검증(+1~+3)/수주잔고 QoQ 급증(+2) 이벤트 중 최고값을 진입우선순위 보너스로
    재사용 — 이벤트 없는 종목은 0(기존 동작과 동일, 페널티 아님)."""
    codes = [r[0] for r in conn.execute(
        "SELECT DISTINCT stock_code FROM dart_cost_quarterly "
        "UNION SELECT DISTINCT stock_code FROM order_backlog"
    ).fetchall()]
    material_map = _load_material_cost_events(conn, codes) if codes else {}
    backlog_map = _load_backlog_surge_events(conn, codes) if codes else {}

    def _fn(code: str, day: str) -> float:
        best = 0.0
        for ev_date, pts, _label in material_map.get(code, ()):
            if ev_date > day:
                continue
            if (datetime.strptime(day, "%Y-%m-%d") - datetime.strptime(ev_date, "%Y-%m-%d")).days > 365:
                continue
            best = max(best, pts)
        for ev_date, pts, _label in backlog_map.get(code, ()):
            if ev_date > day:
                continue
            if (datetime.strptime(day, "%Y-%m-%d") - datetime.strptime(ev_date, "%Y-%m-%d")).days > 180:
                continue
            best = max(best, pts)
        return best

    return _fn


def _load_contract_win_events(conn, stock_codes: list) -> "Dict[str, list]":
    """단일공급계약(dart_contracts) 공시를 종목별로 사전계산.

    2026-09-06: 전체 종목 5,845건 walk-forward 검증 — 반직관적으로 계약규모/매출
    비율이 작을수록(이미 매출 기반이 탄탄한 회사) 좋고, 매출의 60%+를 차지하는
    초대형 단일계약(사업 전체가 계약 하나에 좌우되는 불안정한 소형주 신호)일수록
    나빴다: 0~5%→평균+32.9%/승률23.7%/함정6.0%, 60%+→평균+3.6%/승률10.0%/함정19.0%
    (전체 무작위 베이스라인 평균+8.8%/승률9.3%/함정12.4%). 비율 구간별 차등 보너스.

    반환: {stock_code: [(disclosed_date, bonus_pts, label), ...] 날짜 오름차순}
    """
    if not stock_codes:
        return {}
    ph = ",".join("?" * len(stock_codes))
    rows = conn.execute(
        f"""SELECT stock_code, disclosed_at, contract_ratio_pct
            FROM dart_contracts
            WHERE stock_code IN ({ph}) AND contract_ratio_pct IS NOT NULL
              AND contract_ratio_pct > 0 AND disclosed_at IS NOT NULL""",
        list(stock_codes),
    ).fetchall()
    out: Dict[str, list] = {}
    for code, disclosed_at, ratio in rows:
        raw = str(disclosed_at).strip()
        if len(raw) >= 10 and raw[4] == '-' and raw[7] == '-':
            d = raw[:10]
        elif len(raw) == 8 and raw.isdigit():
            d = f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}"
        else:
            continue
        ratio = float(ratio)
        if ratio < 5:
            pts = 3
        elif ratio < 15:
            pts = 2
        elif ratio < 60:
            pts = 1
        else:
            pts = 0
        if pts <= 0:
            continue
        out.setdefault(code, []).append((d, pts, f"단일계약공시(매출비{ratio:.0f}%)"))
    for code in out:
        out[code].sort(key=lambda x: x[0])
    return out


def load_contract_momentum_events(conn, start_date: str, end_date: str,
                                  data_asof_ts: str | None = None) -> list[dict]:
    """Read the contract-momentum signal source through the common reader.

    The direct strategy path uses this adapter so its BT-FIX branch contains
    no SQL or current-ledger fallback.  Contract disclosures are event inputs,
    not price/financial facts; the disclosure/update cutoff is still applied
    here for point-in-time replay.
    """
    cutoff = data_asof_ts or "9999-12-31 23:59:59"
    rows = conn.execute(
        """SELECT rcept_no, stock_code, disclosed_at, COALESCE(report_nm,''),
                      COALESCE(contract_ratio_pct,0), COALESCE(is_overseas,0),
                      COALESCE(ai_score,0), COALESCE(contract_amount_krw,0),
                      contract_start, contract_end, id, created_at, updated_at,
                      corrects_rcept_no, corrected_by_rcept_no
                 FROM dart_contracts
                WHERE stock_code GLOB '[0-9][0-9][0-9][0-9][0-9][0-9]'
                  AND contract_ratio_pct IS NOT NULL
                  AND COALESCE(is_correction,0)=0
                  AND COALESCE(updated_at,created_at) <= ?
                  AND disclosed_at IS NOT NULL""", (cutoff,)
    ).fetchall()
    out = []
    for row in rows:
        (rcept_no, code, disclosed_at, report_nm, ratio, overseas, ai_score,
         amount, contract_start, contract_end, row_id, created_at, updated_at,
         corrects_no, corrected_by_no) = row
        raw = "".join(ch for ch in str(disclosed_at or "") if ch.isdigit())
        if len(raw) < 8:
            continue
        day = f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}"
        if day < start_date or day > end_date:
            continue
        out.append({"rcept_no": rcept_no, "stock_code": str(code), "disclosed_at": day,
                    "report_nm": report_nm, "contract_ratio_pct": float(ratio or 0),
                    "is_overseas": int(overseas or 0), "ai_score": float(ai_score or 0),
                    "contract_amount_krw": float(amount or 0),
                    "contract_start": contract_start, "contract_end": contract_end,
                    "row_id": row_id, "created_at": created_at, "updated_at": updated_at,
                    "corrects_rcept_no": corrects_no, "corrected_by_rcept_no": corrected_by_no})
    return out


def load_pit_universe_intervals(conn, stock_codes: list[str]) -> dict[str, list[tuple]]:
    """Load security-master intervals for the PIT adjusted-price loader."""
    if not stock_codes:
        return {}
    ph = ",".join("?" for _ in stock_codes)
    out: dict[str, list[tuple]] = {}
    for code, effective_from, effective_to, is_tradable, security_type, quality in conn.execute(
        f"""SELECT stock_code,effective_from,effective_to,is_tradable,security_type,interval_quality
                FROM security_master_history WHERE stock_code IN ({ph})
                ORDER BY stock_code,effective_from""", stock_codes
    ).fetchall():
        out.setdefault(str(code), []).append(
            (effective_from, effective_to, is_tradable, security_type, quality))
    return out


def load_trade_amounts(conn, stock_codes: list[str], start: str, end: str) -> dict[tuple, float]:
    """Read exchange turnover for an already-loaded price universe."""
    if not stock_codes:
        return {}
    ph = ",".join("?" for _ in stock_codes)
    return {(str(code), str(day)[:10]): float(amount or 0)
            for code, day, amount in conn.execute(
                f"""SELECT stock_code,date,COALESCE(trade_amount,0)
                       FROM price_history WHERE stock_code IN ({ph})
                        AND date>=? AND date<=?""", [*stock_codes, start, end]
            ).fetchall()}


def _load_segment_divergence_events(conn, stock_codes: list) -> "Dict[str, list]":
    """사업부문별 매출(segment_revenue, 연간) 다이버전스 이벤트를 종목별로 사전계산.

    다이버전스 = (가장 빠르게 성장한 세그먼트의 YoY%) - (전사 매출 YoY%).
    특정 사업부가 전사 실적보다 훨씬 빠르게 크고 있다는 뜻 — 아직 전체 매출에는
    다 드러나지 않은 "숨은 성장엔진" 신호.

    2026-09-06: 전체 종목 10,470건 walk-forward 검증 — 다이버전스 20%p 이상 구간이
    평균+31~34%/승률24~26%/함정2.8~2.9%로 이번 세션 전체 최강 신호로 확인
    (다이버전스 없음/음수: 평균+2.5%/승률9.1%/함정16.6%, 전체 무작위 베이스라인
    평균+8.8%/승률9.3%/함정12.4%). 20%p 미만은 베이스라인과 비슷해 보너스 없음.

    반환: {stock_code: [(avail_date, bonus_pts, label), ...] 날짜 오름차순}
    """
    if not stock_codes:
        return {}
    ph = ",".join("?" * len(stock_codes))
    seg_rows = conn.execute(
        f"""SELECT stock_code, year, segment_name, revenue
            FROM segment_revenue
            WHERE stock_code IN ({ph}) AND quarter=0
              AND revenue IS NOT NULL AND revenue > 0""",
        list(stock_codes),
    ).fetchall()
    by_seg: Dict[tuple, dict] = {}
    for sc, y, seg, rev in seg_rows:
        by_seg.setdefault((sc, seg), {})[int(y)] = float(rev)

    rev_rows = conn.execute(
        f"""SELECT stock_code, year, revenue
            FROM {preferred_period_source('financial_data', 'f')} f
            WHERE stock_code IN ({ph}) AND is_annual=1
              AND revenue IS NOT NULL AND revenue > 0""",
        list(stock_codes),
    ).fetchall()
    total_rev: Dict[str, dict] = {}
    for sc, y, rev in rev_rows:
        total_rev.setdefault(sc, {})[int(y)] = float(rev)

    codes_years = set((sc, y) for (sc, _seg), yd in by_seg.items() for y in yd)
    by_code_years: Dict[str, set] = {}
    for sc, y in codes_years:
        by_code_years.setdefault(sc, set()).add(y)

    out: Dict[str, list] = {}
    for sc, years in by_code_years.items():
        events = []
        for y in sorted(years):
            py = y - 1
            best_seg_growth = None
            for (s2, _seg), yd in by_seg.items():
                if s2 != sc or y not in yd or py not in yd or yd[py] <= 0:
                    continue
                g = (yd[y] - yd[py]) / yd[py] * 100
                if best_seg_growth is None or g > best_seg_growth:
                    best_seg_growth = g
            tr = total_rev.get(sc, {})
            if best_seg_growth is None or y not in tr or py not in tr or tr[py] <= 0:
                continue
            total_growth = (tr[y] - tr[py]) / tr[py] * 100
            divergence = best_seg_growth - total_growth
            if divergence < 20.0:
                continue
            avail = f"{y + 1}-03-31"
            events.append((avail, 3, f"세그먼트다이버전스+{divergence:.0f}%p"))
        if events:
            events.sort(key=lambda x: x[0])
            out[sc] = events
    return out


def _score_stock(
    i: int, sim_start_i: int,
    dates: list, prices: list, volumes: list,
    frn_net: list, inst_net: list, fin_rows: list,
    code: str = None,
    dilution_map: "Dict[str, list]" = None,
    buyback_map: "Dict[str, list]" = None,
    patent_map: "Dict[str, list]" = None,
    material_map: "Dict[str, list]" = None,
    backlog_map: "Dict[str, list]" = None,
    contract_map: "Dict[str, list]" = None,
    segment_map: "Dict[str, list]" = None,
    weights: "Dict[str, float]" = None,
) -> int:
    """
    종목 품질 점수 (0~100 + 이벤트 보정 -6~+6, material_map/backlog_map 사용 시 추가 +5).

    material_map/backlog_map: 2026-09-06 신규(opt-in, 기본 None=기존과 동일).
    _load_material_cost_events()/_load_backlog_surge_events() 참조 — 매입재료비
    3중검증(+1~+3)과 수주잔고 QoQ 급증(+2) 이벤트를 반영한다.

    weights: 2026-09-04 신규(opt-in, 기본 None=기존 배점 100% 동일). 컴포넌트별
    배율 딕셔너리 — 키: turnaround/trend/volume/supply/value(각 기본 1.0, 0으로
    주면 해당 컴포넌트 완전 비활성화 = ablation 테스트용). 사용자 지적대로 기존
    35/25/15/20/5 배점이 최적이라는 근거가 없어, 각 컴포넌트를 껐다 켰다 하며
    실제 기여도를 걸어(walk-forward)로 재검증하기 위해 도입.

    [흑자전환] +35점 최대:
      현재 최근 분기 OP > 30억       → +15점
      직전 분기도 OP > 30억          → +10점
      1년 전 동기 OP < 10억 (전환)   → +10점

    [추세 정배열] +25점 최대:
      현재가 > MA20 > MA60           → +15점
      현재가 > MA120                 → +10점

    [거래량 급등] +15점:
      10일 평균 대비 1.5배+          → +10점
      10일 평균 대비 2.0배+          → +5점 추가

    [수급 확인] +20점 최대:
      기관 5일 순매수 양수           → +10점
      외국인 5일 순매수 양수         → +10점

    [가치 보너스] +5점:
      Graham 할인 20%+ OR PBR<1.2   → +5점

    [이벤트 보정] (code + 각 map이 주어졌을 때만, 기본 비활성):
      +특허/기술이전/R&D/라이선스(365일 이내, dart_rd_patent_signals) 최대 +3점
        — tech_transfer/license +3, patent +2, rd_contract +1 (최고값만 반영)
      +자사주 매입/신탁/소각(180일 이내, treasury_buyback) 최대 +3점
        — 소각(cancellation) +3, 취득결정/취득결과/acquisition/trust +2 (최고값만 반영)
      -희석위험(365일 이내 CB/BW/EB/RIGHTS, dilution_events, 실질 미발행 공시 제외) 최대 -6점
        — 1~2건 -3점, 3건 이상 -6점

    기준 점수: 60점 이상 = 매수 신호
    """
    if i < sim_start_i or i < 60:
        return 0
    curr = prices[i]
    if curr <= 0:
        return 0

    # ── [절대 모멘텀 사전 필터] ──
    # 3개월(-15%) 또는 1개월(-5%) 심한 하락주 진입 금지
    if i >= 63:
        ret3m = (curr - prices[i-63]) / prices[i-63]
        if ret3m < -0.15:
            return 0   # 3개월 -15% 이상 하락
    if i >= 21:
        ret1m = (curr - prices[i-21]) / prices[i-21]
        if ret1m < -0.05:
            return 0   # 1개월 -5% 이상 하락

    _w = weights or {}
    _w_ta   = _w.get('turnaround', 1.0)
    _w_tr   = _w.get('trend', 1.0)
    _w_vol  = _w.get('volume', 1.0)
    _w_sup  = _w.get('supply', 1.0)
    _w_val  = _w.get('value', 1.0)

    score = 0

    # ── [흑자전환] ──
    available = [r for r in fin_rows
                 if not r[9] and r[1] in (1, 2, 3, 4)
                 and (r[10] if len(r) > 10 and r[10] else _release_date(r[0], r[1], bool(r[9]))) <= dates[i]]
    available.sort(key=lambda r: (r[0], r[1]), reverse=True)
    if len(available) >= 1:
        op0 = available[0][3]
        rev0 = available[0][2]
        if op0 and op0 >= 3_000_000_000:
            score += 15 * _w_ta
            if len(available) >= 2:
                op1 = available[1][3]
                if op1 and op1 >= 3_000_000_000:
                    score += 10 * _w_ta
            # 1년 전 적자 (흑자전환)
            y0, q0 = available[0][0], available[0][1]
            ya_cands = [r for r in fin_rows
                        if r[1] == q0 and r[0] == y0 - 1 and not r[9]
                        and (r[10] if len(r) > 10 and r[10] else _release_date(r[0], r[1], bool(r[9]))) <= dates[i]]
            if ya_cands:
                op_ya = ya_cands[0][3]
                if op_ya is not None and op_ya < 1_000_000_000:
                    score += 10 * _w_ta
    else:
        return 0   # 재무 데이터 없으면 0점

    # ── [추세] ──
    ma20  = _ma(prices[max(0, i-19):i+1], 20)
    ma60  = _ma(prices[max(0, i-59):i+1], 60)
    ma120 = _ma(prices[max(0, i-119):i+1], 120) if i >= 120 else None
    if ma20 and ma60 and curr > ma20 > ma60:
        score += 15 * _w_tr
    if ma120 and curr > ma120:
        score += 10 * _w_tr

    # ── [거래량] ──
    vol_window = [v for v in volumes[max(0, i-9):i] if v and v > 0]
    if vol_window and volumes[i] and volumes[i] > 0:
        avg10v = sum(vol_window) / len(vol_window)
        if avg10v > 0:
            ratio = volumes[i] / avg10v
            if ratio >= 1.5:
                score += 10 * _w_vol
            if ratio >= 2.0:
                score += 5 * _w_vol

    # ── [수급] — 기관+외국인 동반 순매수가 핵심 ──
    if i >= 5:
        inst5 = sum(inst_net[i-4:i+1])
        frn5  = sum(frn_net[i-4:i+1])
        if inst5 > 0 and frn5 > 0:
            score += 20 * _w_sup   # 동반 순매수: 강한 수급 확인 (20점)
        elif inst5 > 0 or frn5 > 0:
            score += 5 * _w_sup    # 한쪽만: 약한 수급 (5점)

    # ── [가치 보너스] ──
    fin_latest = _get_financial_as_of(fin_rows, dates[i])
    if fin_latest:
        _y, _q, _rev, _op, eps, bps, _eq, _ni, _roe, _ann, *_ = fin_latest
        if eps and eps > 0 and bps and bps > 0:
            import math as _m2
            graham_iv = _m2.sqrt(22.5 * eps * bps)
            if graham_iv > 0 and curr <= graham_iv * 0.80:
                score += 5 * _w_val
            else:
                pbr = curr / bps
                if pbr < 1.2:
                    score += 5 * _w_val

    # ── [이벤트 보정] — code + 각 map이 주어졌을 때만 (기본 비활성, opt-in) ──
    if code:
        asof = dates[i]
        if patent_map is not None:
            best = 0
            for ev_date, sig_type in patent_map.get(code, ()):
                if ev_date > asof:
                    continue
                if (datetime.strptime(asof, "%Y-%m-%d") - datetime.strptime(ev_date, "%Y-%m-%d")).days > 365:
                    continue
                pts = {"tech_transfer": 3, "license": 3, "patent": 2, "rd_contract": 1}.get(sig_type, 0)
                best = max(best, pts)
            score += best
        if buyback_map is not None:
            best = 0
            for ev_date, ev_type in buyback_map.get(code, ()):
                if ev_date > asof:
                    continue
                if (datetime.strptime(asof, "%Y-%m-%d") - datetime.strptime(ev_date, "%Y-%m-%d")).days > 180:
                    continue
                if ev_type in ("소각", "cancellation"):
                    best = max(best, 3)
                elif ev_type in ("취득결정", "취득결과", "acquisition", "trust"):
                    best = max(best, 2)
            score += best
        if dilution_map is not None:
            cutoff = (datetime.strptime(asof, "%Y-%m-%d") - timedelta(days=365)).strftime("%Y-%m-%d")
            cnt = sum(1 for d in dilution_map.get(code, ()) if cutoff <= d <= asof)
            if cnt >= 3:
                score -= 6
            elif cnt >= 1:
                score -= 3
        if material_map is not None:
            best = 0
            for ev_date, pts, _label in material_map.get(code, ()):
                if ev_date > asof:
                    continue
                if (datetime.strptime(asof, "%Y-%m-%d") - datetime.strptime(ev_date, "%Y-%m-%d")).days > 365:
                    continue
                best = max(best, pts)
            score += best
        if backlog_map is not None:
            best = 0
            for ev_date, pts, _label in backlog_map.get(code, ()):
                if ev_date > asof:
                    continue
                if (datetime.strptime(asof, "%Y-%m-%d") - datetime.strptime(ev_date, "%Y-%m-%d")).days > 180:
                    continue
                best = max(best, pts)
            score += best
        if contract_map is not None:
            best = 0
            for ev_date, pts, _label in contract_map.get(code, ()):
                if ev_date > asof:
                    continue
                if (datetime.strptime(asof, "%Y-%m-%d") - datetime.strptime(ev_date, "%Y-%m-%d")).days > 180:
                    continue
                best = max(best, pts)
            score += best
        if segment_map is not None:
            best = 0
            for ev_date, pts, _label in segment_map.get(code, ()):
                if ev_date > asof:
                    continue
                if (datetime.strptime(asof, "%Y-%m-%d") - datetime.strptime(ev_date, "%Y-%m-%d")).days > 365:
                    continue
                best = max(best, pts)
            score += best

    return round(score)




_SECTOR_GROUPS: dict = {
    "전력기기": {"codes": ["267260", "010120", "298040", "017040", "103590", "033100", "000500", "001440"]},
    "원자력": {"codes": ["034020", "052690", "051600", "105840", "032820", "046120", "094820", "457550", "126720"]},
    "화장품/뷰티": {"codes": ["241710", "051900", "090430", "078520", "161890", "027050", "003350"]},
    "의료기기/미용": {"codes": ["214150", "214450", "278470", "336570", "149980", "145020"]},
    "반도체": {"codes": ["005930", "000660", "042700", "166090", "240810", "058470", "009150", "357780", "089030", "039030"]},
    "기판패키지": {"codes": ["222800", "353200", "095340", "007810", "007660", "195870"]},
    "2차전지": {"codes": ["247540", "006400", "373220", "086520", "066970", "003670"]},
    "방산": {"codes": ["047810", "012450", "272210", "064350", "000880", "079550"]},
    "조선": {"codes": ["009540", "329180", "010140", "042660"]},
    "바이오": {"codes": ["207940", "068270", "000100", "326030", "302440", "196170", "298380", "141080"]},
}


_sector_score_memo: dict = {}  # (sector_key, ym) → score  캐시

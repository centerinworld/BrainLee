# GEOREV2 — nightly geographic revenue failure

## Evidence

- Input path: `/Volumes/Realtek_NVME/stock_dashboard/runtime`; output path: `/Volumes/Realtek_NVME/stock_dashboard/runtime/research_outputs/plan_20261120/GEOREV2/`.
- Run id: `geo_rev_20261130_035956` from the read-only dry-run below.
- Runtime HEAD: `ff5fd7b2e476514d852fd041dad52f692e629fee`, from `git -C /Volumes/Realtek_NVME/stock_dashboard/runtime rev-parse HEAD`.
- Runner: `~/Library/LaunchAgents/com.stock-dashboard.numeric-recollect-dart.plist`; its `ProgramArguments` invoke `/Volumes/Realtek_NVME/stock_dashboard/runtime/scripts/review/daily_numeric_recollect.sh dart`.
- Log: `/Volumes/Realtek_NVME/stock_dashboard/runtime/research_outputs/financial_rereview_20261002/daily_numeric_recollect.log`.

The command `rg -n -C 12 '2026-11-29|2026-11-30|build_geo_revenue_xbrl|Traceback|IdleInTransactionSessionTimeout|rc=1' /Volumes/Realtek_NVME/stock_dashboard/runtime/research_outputs/financial_rereview_20261002/daily_numeric_recollect.log` returned the 2026-11-29 builder at lines 32047–32089: `2026-11-29 01:27:20 ▶ ... build_geo_revenue_xbrl_20261005.py`, followed by `psycopg.errors.IdleInTransactionSessionTimeout: terminating connection due to idle-in-transaction timeout`, `psycopg.OperationalError: the connection is lost`, and `2026-11-29 01:43:20 ◀ rc=1`. The same command returned later runs, including the 2026-11-30 builder traceback at lines 33003–33045 and its `rc=1`; the following step completed with `rc=0`.

## Cause and fix

At HEAD, the script opened one connection before parsing all ZIP files. That connection remained idle in a transaction during CPU/file work, so PostgreSQL's idle-in-transaction timeout killed it before the write phase. The fix uses a short-lived read-only lookup connection, closes it before parsing, and opens a fresh connection only for write mode after parsing. `--dry-run` therefore never opens a write connection.

## Verification

- Baseline proof: `git -C /Volumes/Realtek_NVME/stock_dashboard/runtime grep -n 'test_dry_run_skips_public_table_writes' -- tests/test_build_geo_revenue_xbrl_20261005.py` returned `tests/test_build_geo_revenue_xbrl_20261005.py:11:def test_dry_run_skips_public_table_writes(monkeypatch, capsys)`.
- The new tests are in the same staged diff: `test_connection_is_closed_before_parsing` and `test_write_connection_is_opened_only_after_parsing`.
- No write mode was run. The read-only command `(set -a; . /Volumes/Realtek_NVME/stock_dashboard/runtime/.env; set +a; export PGOPTIONS='-c default_transaction_read_only=on'; /Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python scripts/review/build_geo_revenue_xbrl_20261005.py --dry-run)` exited `0` with `geo_rev_20261130_035956 dry-run 연간 XBRL 10,622건 {"지역 매출 주석 없음": 9517, "identity_ok": 1555, "mismatch": 141, "지역 주석 있으나 국내 구분 없음": 44, "domestic_only": 39} 표시 가능 종목 692`.
- Required focused test command: `(set -a; . /Volumes/Realtek_NVME/stock_dashboard/runtime/.env; set +a; /Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python -m pytest -q tests/test_build_geo_revenue_xbrl_20261005.py)` → `3 passed`, exit `0`.

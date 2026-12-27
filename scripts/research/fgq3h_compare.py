#!/usr/bin/env python3
"""Resumable FnGuide 2026Q3 snapshot fetch and read-only comparison.

The script deliberately keeps the external snapshots on disk and never writes
to the application database.  It is safe to stop and rerun: completed codes
are skipped and progress is flushed after every code.
"""
from __future__ import annotations

import argparse, csv, gzip, json, os, sqlite3, sys, time
from pathlib import Path
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
SOURCE = ROOT / "research_outputs/plan_20261120/FGQ3"
DB = ROOT / "stock.db"
FIELDS = ("revenue", "operating_profit", "net_income", "total_assets", "total_equity", "operating_cf_q", "capex_q")

def fnguide_basis(field: str) -> str:
    """Return the period basis represented by the retained FnGuide field."""
    if field in {"operating_cf_q", "capex_q"}:
        return "standalone_quarter_from_cumulative"
    return "quarter_snapshot"

sys.path.insert(0, str(ROOT))

def _codes_from_files() -> list[str]:
    found: set[str] = set()
    for p in SOURCE.rglob("*"):
        if not p.is_file() or p.suffix not in {".csv", ".json", ".jsonl"}:
            continue
        try:
            if p.suffix == ".csv":
                with p.open(newline="", encoding="utf-8") as f:
                    for row in csv.DictReader(f):
                        for key in ("stock_code", "code", "ticker"):
                            v = str(row.get(key, "")).strip()
                            if v.isdigit() and len(v) == 6: found.add(v)
            else:
                text = p.read_text(encoding="utf-8")
                for token in __import__("re").findall(r"(?<!\d)\d{6}(?!\d)", text): found.add(token)
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
    return sorted(found)


def selected_codes(explicit: list[str] | None = None) -> list[str]:
    if explicit is not None:
        return sorted({str(code).zfill(6) for code in explicit if str(code).strip().isdigit() and len(str(code).strip()) <= 6})
    from db_compat import connect_primary_db
    try:
        with connect_primary_db(readonly=True) as con:
            rows = con.execute("""SELECT stock_code FROM stock_universe
                WHERE COALESCE(stock_type, '') = '보통주'
                  AND COALESCE(market, '') IN ('유가증권', '코스피', 'KOSPI', '코스닥', 'KOSDAQ')
                  AND COALESCE(stock_name, '') NOT LIKE '%스팩%'
                  AND COALESCE(stock_name, '') NOT LIKE '%SPAC%'
                  AND COALESCE(stock_name, '') NOT LIKE '%ETF%'
                  AND COALESCE(stock_name, '') NOT LIKE '%ETN%'
                ORDER BY stock_code""").fetchall()
        common = [str(r[0]).zfill(6) for r in rows]
        if common:
            return common
    except Exception:
        pass
    codes = _codes_from_files()
    # FGQ3's selected-list file was not retained in the previous run.  Recover
    # the same-sized universe from the read-only stock master, preserving the
    # already selected codes first so existing work is always resumed.
    if len(codes) < 600:
        try:
            with connect_primary_db(readonly=True) as con:
                rows = con.execute("SELECT stock_code FROM stock_master WHERE stock_code IS NOT NULL ORDER BY stock_code").fetchall()
            codes = list(dict.fromkeys(codes + [str(r[0]).zfill(6) for r in rows]))
        except Exception:
            pass
    # The database is optional in review/compare-only environments.  The
    # retained ticker cache is the canonical fallback for FGQ3's 600 input.
    if len(codes) < 600:
        p = ROOT / "ticker_cache.csv"
        if p.exists():
            with p.open(encoding="utf-8") as f:
                cached = [str(r[0]).zfill(6) for r in csv.reader(f)
                          if r and r[0].strip().isdigit() and len(r[0].strip()) <= 6]
            codes = list(dict.fromkeys(codes + cached))
    return codes[:600]


def save_progress(progress: dict) -> None:
    tmp = OUT / "progress.json.tmp"
    tmp.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(OUT / "progress.json")


def selectable_status(status: str) -> bool:
    """Return whether a code should be attempted on this run."""
    return status == "" or status.startswith("error:")


def _today_key() -> str:
    return time.strftime("%Y-%m-%d")


def fetch(args: argparse.Namespace) -> dict:
    from collectors.fnguide_financial_collector import fetch_fnguide_all
    import api_rate_limiter
    from db_compat import connect_primary_db
    # Keep quota bookkeeping beside this run's checkpoints.
    api_rate_limiter._STATE_FILE = OUT / "api_quota_state.json"
    api_rate_limiter._STATE_LOCK_FILE = OUT / "api_quota_state.json.lock"
    api_rate_limiter.api_limiter._STATE_FILE = api_rate_limiter._STATE_FILE
    api_rate_limiter.api_limiter._STATE_LOCK_FILE = api_rate_limiter._STATE_LOCK_FILE
    OUT.mkdir(parents=True, exist_ok=True); snapdir = OUT / "snapshots"; snapdir.mkdir(exist_ok=True)
    codes = selected_codes(); progress_path = OUT / "progress.json"
    progress = json.loads(progress_path.read_text()) if progress_path.exists() else {"selected": len(codes), "done": {}, "blocked": False}
    if "done" not in progress:
        progress["done"] = {str(c): "fetched" for c in progress.get("fetched", [])}
        progress["blocked"] = bool(progress.get("stopped", False))
    progress["selected"] = len(codes)
    for old_code, old_status in list(progress["done"].items()):
        if old_code not in set(codes) and str(old_status).startswith("error:"):
            progress["done"][old_code] = "skipped_noncommon"
    started = time.monotonic(); new = 0
    today = _today_key()
    quota = progress.setdefault("daily_fetches", {})
    quota[today] = int(quota.get(today, 0))
    for code in codes:
        target = snapdir / f"{code}.json"
        prior = SOURCE / "snap" / f"{code}.json"
        if not target.exists() and prior.exists():
            target.write_bytes(prior.read_bytes())
            progress["done"][code] = "carried_forward"
        status = progress["done"].get(code, "")
        if target.exists() or status in {"fetched", "carried_forward"}:
            continue
        if not selectable_status(status):
            continue
        if quota[today] >= 300:
            progress["quota_cap_reached"] = True
            break
        if time.monotonic() - started >= args.max_seconds: break
        if new and args.delay: time.sleep(args.delay)
        quota[today] += 1
        progress["attempted_this_run"] = int(progress.get("attempted_this_run", 0)) + 1
        save_progress(progress)
        try:
            data = fetch_fnguide_all(code, "CFS", annual_only=False)
            if not data: raise RuntimeError("empty")
            target.write_text(json.dumps(data, ensure_ascii=False, default=str), encoding="utf-8")
            progress["done"][code] = "fetched"; new += 1
        except HTTPError as exc:
            progress["done"][code] = f"http_{exc.code}"
            if exc.code in (403, 429): progress["blocked"] = True; save_progress(progress); break
        except Exception as exc:
            progress["done"][code] = f"error:{type(exc).__name__}:{exc}"
        save_progress(progress)
    progress["last_run_fetched"] = new; progress["last_run_seconds"] = round(time.monotonic() - started, 3)
    progress["average_seconds_per_attempt"] = round(progress["last_run_seconds"] / max(1, progress.get("attempted_this_run", 0)), 3)
    progress["snapshots"] = len(list(snapdir.glob("*.json")))
    save_progress(progress); return progress


def _num(v):
    try: return None if v in (None, "", "-") else float(v)
    except (TypeError, ValueError): return None

def _snapshot_quarter(data, year=2026, quarter=3):
    """Read the collector's quarterly table, preserving BS and cumulative CF."""
    if isinstance(data, dict) and isinstance(data.get("snapshot"), dict):
        legacy = data["snapshot"].get(f"q{quarter}")
        if isinstance(legacy, dict):
            return legacy
    payload = data.get("data", data) if isinstance(data, dict) else {}
    q = payload.get("quarterly", {}) if isinstance(payload, dict) else {}
    y = q.get(str(year), q.get(year, {})) if isinstance(q, dict) else {}
    row = y.get(str(quarter), y.get(quarter, {})) if isinstance(y, dict) else {}
    return row if isinstance(row, dict) else {}

def _quarter_value(data, field, year=2026, quarter=3):
    row = _snapshot_quarter(data, year, quarter)
    value = _num(row.get(field))
    if value is not None:
        return value
    # FnGuide's Q table is cumulative for CF rows. Derive the standalone quarter.
    if field in {"operating_cf_q", "capex_q"}:
        base = field[:-2]
        current = _num(row.get(base))
        prior = _snapshot_quarter(data, year, quarter - 1)
        previous = _num(prior.get(base))
        return current - previous if current is not None and previous is not None else None
    return _num(row.get(field))

def _pg_fnguide_snapshots(con):
    """Read retained FnGuide rows only; never fetch or write in compare mode."""
    rows = con.execute("""SELECT * FROM financial_source_snapshot
        WHERE year=2026 AND quarter IN (2,3) AND is_annual=0
          AND source_url LIKE '%fnguide%'
        ORDER BY stock_code, quarter, CASE WHEN report_type='CFS' THEN 0 ELSE 1 END, id DESC""").fetchall()
    out = {}
    for row in rows:
        code = str(row['stock_code']).zfill(6)
        q = int(row['quarter'])
        key = (code, q)
        if key in out: continue
        out[key] = {k: row[k] for k in ('revenue','operating_profit','net_income','total_assets','total_equity','operating_cf','capex')}
    return {code: {'data': {'quarterly': {2026: {q: value for (c, q), value in out.items() if c == code}}}} for code in {c for c, _ in out}}


def _dart_raw_paths(code: str) -> list[str]:
    base = ROOT.parent / "data_raw" / "dart_fnltt"
    if not base.exists():
        return []
    direct = base / code / "2026_3_CFS.json.gz"
    return [str(direct)] if direct.exists() else sorted(str(p) for p in base.glob(f"*/{code}/2026_3_CFS.json.gz"))


def _dart_raw_paths_for_quarter(code: str, quarter: int) -> list[str]:
    base = ROOT.parent / "data_raw" / "dart_fnltt"
    direct = base / code / f"2026_{quarter}_CFS.json.gz"
    return [str(direct)] if direct.exists() else sorted(str(p) for p in base.glob(f"*/{code}/2026_{quarter}_CFS.json.gz"))


def _dart_value(code: str, field: str):
    if field == "operating_cf_q":
        # OpenDART CFS cash-flow rows are cumulative YTD.  Keep the raw
        # account identity and compute Q3 as current YTD minus Q2 YTD.
        aid = "ifrs-full_CashFlowsFromUsedInOperatingActivities"
        labels = {"영업활동현금흐름", "영업활동으로 인한 현금흐름"}
        values = []
        for quarter in (3, 2):
            paths = _dart_raw_paths(code) if quarter == 3 else _dart_raw_paths_for_quarter(code, quarter)
            for raw in paths:
                try:
                    with gzip.open(raw, "rt", encoding="utf-8") as fh:
                        hits = [r for r in json.load(fh)
                                if r.get("sj_div") == "CF"
                                and (r.get("account_id") == aid or r.get("account_nm") in labels)]
                    if hits:
                        row = hits[0]
                        value = _num(row.get("thstrm_add_amount") or row.get("thstrm_amount"))
                        if value is not None:
                            values.append(value)
                except (OSError, ValueError, TypeError, json.JSONDecodeError):
                    pass
        if len(values) == 2:
            return values[0] - values[1]
    names = {"revenue": {"매출액", "수익(매출액)"}, "operating_profit": {"영업이익"},
             "net_income": {"당기순이익", "당기순이익(손실)"}, "total_assets": {"자산총계"},
             "total_equity": {"자본총계"}}
    for raw in _dart_raw_paths(code):
        try:
            with gzip.open(raw, "rt", encoding="utf-8") as fh:
                hits = [r for r in json.load(fh) if r.get("account_nm") in names.get(field, set())]
            if hits:
                return _num(hits[0].get("thstrm_add_amount") or hits[0].get("thstrm_amount"))
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            pass
    return None


def _preferred_financial_row(con, code: str):
    """Return the period row on the same CFS-first basis as KPI consumers."""
    return con.execute(
        "SELECT * FROM financial_data "
        "WHERE stock_code=? AND year=2026 AND quarter=3 AND is_annual=false "
        "AND (report_type IN ('CFS', 'OFS') OR report_type IS NULL) "
        "ORDER BY CASE WHEN report_type='CFS' THEN 0 "
        "WHEN report_type IS NULL THEN 1 ELSE 2 END, id DESC LIMIT 1",
        (code,),
    ).fetchone()


def _preferred_cash_flow_row(con, code: str, quarter: int):
    """Return the non-annual CFS row for a quarter, with OFS as fallback."""
    return con.execute(
        "SELECT * FROM cash_flow_data "
        "WHERE stock_code=? AND year=2026 AND quarter=? AND is_annual=false "
        "AND (report_type IN ('CFS', 'OFS') OR report_type IS NULL) "
        "ORDER BY CASE WHEN report_type='CFS' THEN 0 "
        "WHEN report_type IS NULL THEN 1 ELSE 2 END, id DESC LIMIT 1",
        (code, quarter),
    ).fetchone()


def compare() -> dict:
    import sqlite3
    from db_compat import connect_primary_db
    snapdir = OUT / "snapshots"; rows = []; counts = {f: {s: 0 for s in ("match", "missing-in-ours", "differs", "external-missing")} for f in FIELDS}
    common = set(selected_codes())
    skipped_noncommon = 0
    with connect_primary_db(readonly=True) as con:
        con.row_factory = sqlite3.Row
        pg = _pg_fnguide_snapshots(con)
        paths = {p.stem: p for p in sorted(snapdir.glob("*.json"))}
        for code, ext in pg.items():
            paths.setdefault(code, None)
        for code, p in sorted(paths.items()):
            if code not in common:
                skipped_noncommon += 1
                continue
            if p is not None:
                ext = json.loads(p.read_text(encoding="utf-8"))
            else:
                ext = pg[code]
            dbrow = _preferred_financial_row(con, code)
            cf3 = _preferred_cash_flow_row(con, code, 3)
            for field in FIELDS:
                source_field = field[:-2] if field in {"operating_cf_q", "capex_q"} else field
                ev = _quarter_value(ext, field) if field in {"operating_cf_q", "capex_q"} else _num(_snapshot_quarter(ext).get(source_field))
                if field in ("operating_cf_q", "capex_q"):
                    col = field
                    # cash_flow_data.*_q is already the standalone quarter.
                    ov = _num(cf3[col] if cf3 and col in cf3.keys() else None)
                else:
                    ov = _num(dbrow[field] if dbrow and field in dbrow.keys() else None)
                status = "external-missing" if ev is None else ("missing-in-ours" if ov is None else ("match" if abs(ev-ov) <= 2_000_000 else "differs"))
                counts[field][status] += 1; rows.append({"stock_code": code, "field": field, "fnguide_basis": fnguide_basis(field), "ours_db": ov, "dart": _dart_value(code, field), "fnguide": ev, "status": status, "dart_raw_cache_paths": _dart_raw_paths(code)})
    rows.sort(key=lambda r: abs((r["ours_db"] or 0) - (r["fnguide"] or 0)), reverse=True)
    (OUT / "comparison.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    result = {"snapshots": len(list(snapdir.glob("*.json"))) + len(pg), "compared_snapshots": len(rows) // len(FIELDS), "skipped_noncommon": skipped_noncommon, "counts": counts, "top30": rows[:30]}
    (OUT / "summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"); return result


def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--max-seconds", type=int, default=2400); ap.add_argument("--delay", type=float, default=1.0); ap.add_argument("--compare-only", action="store_true"); args = ap.parse_args()
    progress = {"selected": len(selected_codes()), "snapshots": 0} if args.compare_only else fetch(args)
    result = compare(); print(json.dumps({"progress": progress, "comparison": result}, ensure_ascii=False)); return 0

if __name__ == "__main__": raise SystemExit(main())

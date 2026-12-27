#!/usr/bin/env python3
"""Read-only Stockeasy signal replica and daily comparator.

The site side is deliberately fail-closed. A failed request, a missing site
snapshot, or a snapshot that contains only a partial ``site_only`` list is
``site_unavailable``; it is never treated as an empty portfolio.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[2]
SITE_ROOT = ROOT / "research_outputs/stockeasy_site_daily"
MIRROR_ROOT = ROOT / "research_outputs/stockeasy_mirror"
OUT_ROOT = ROOT / "research_outputs/stockeasy_logic_match"
ETF_DB = ROOT / "ETF_check/etf_check.db"
STRATEGIES = ("peak", "momentum", "value")

# The guide describes Momentum Easy as selecting strong stocks belonging to
# leading ETFs, but does not publish the ETF list. Reconstruct that input only
# from PIT ETF composition data, never from evaluated site holdings.
MOMENTUM_SECTOR_ETF_LIMIT = 20
MOMENTUM_POSITION_CAP = 20
MOMENTUM_RS1_MIN = 60.0
MOMENTUM_SECTOR_TERMS = (
    "반도체", "배터리", "이차전지", "2차전지", "바이오", "헬스", "로봇",
    "방산", "우주", "조선", "전력", "원자력", "AI", "소프트웨어", "게임",
    "은행", "증권", "자동차", "화장품", "철강", "미디어", "엔터", "메타버스",
    "친환경", "수소", "소비재", "건설", "기계", "소부장",
)
MOMENTUM_NON_SECTOR_TERMS = (
    "레버리지", "인버스", "인핸스드", "커버드", "선물", "합성", "TR", "200", "300",
    "MSCI", "코리아", "KOSPI", "KOSDAQ", "KRX", "배당", "국채", "회사채", "금리",
    "달러", "골드", "원유", "구리", "차이나", "미국", "일본", "유럽", "글로벌",
    "월배당", "리츠", "채권", "혼합",
)
PEAK_ACTIONABLE_STAGE = "rally"


@dataclass(frozen=True)
class Replay:
    holdings: frozenset[str]
    selected: tuple[dict[str, Any], ...]
    rule_version: str
    pit_date_used: str | None


@dataclass(frozen=True)
class SiteView:
    status: str
    holdings: frozenset[str] | None
    reason: str | None
    source: str | None


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _code(value: Any) -> str:
    token = str(value).strip()
    return token.zfill(6) if token.isdigit() else token


def _codes(rows: Iterable[Any]) -> set[str]:
    out: set[str] = set()
    for row in rows:
        value = row.get("stock_code") if isinstance(row, dict) else str(row).split(" ", 1)[0]
        code = _code(value)
        if code and code.isdigit():
            out.add(code)
    return out


def _site_view(day: str, strategy: str) -> SiteView:
    feature_dir = SITE_ROOT / day
    source = MIRROR_ROOT / f"{day}.json"
    if not feature_dir.is_dir():
        return SiteView("site_unavailable", None, "site_data_missing", str(source))
    if not source.exists():
        return SiteView("site_unavailable", None, "site_snapshot_missing", str(source))
    try:
        document = _load_json(source)
    except (OSError, ValueError, TypeError):
        return SiteView("site_unavailable", None, "site_snapshot_invalid", str(source))
    if not isinstance(document, dict) or not isinstance(document.get("strategies"), dict):
        return SiteView("site_unavailable", None, "site_snapshot_invalid", str(source))
    raw = document["strategies"].get(strategy)
    if not isinstance(raw, dict) or raw.get("site_ok") is not True or raw.get("site") is None:
        reason = raw.get("reason", "site_query_failed") if isinstance(raw, dict) else "site_query_failed"
        return SiteView("site_unavailable", None, reason, str(source))
    try:
        site_count = int(raw["site"])
    except (KeyError, TypeError, ValueError):
        return SiteView("site_unavailable", None, "site_snapshot_invalid", str(source))
    direct = raw.get("site_holdings")
    if direct is not None:
        holdings = _codes(direct)
    else:
        site_only = _codes(raw.get("site_only", []))
        try:
            ours_count = int(raw.get("ours", 0) or 0)
        except (TypeError, ValueError):
            return SiteView("site_unavailable", None, "site_snapshot_invalid", str(source))
        if ours_count != 0 and site_count != len(site_only):
            return SiteView("site_unavailable", None, "site_holdings_incomplete", str(source))
        holdings = site_only
    if len(holdings) != site_count:
        return SiteView("site_unavailable", None, "site_holdings_count_mismatch", str(source))
    return SiteView("measured", frozenset(holdings), None, str(source))


def _pit_day(day: str) -> Path | None:
    if not SITE_ROOT.exists():
        return None
    exact = SITE_ROOT / day
    if exact.is_dir() and (exact / "rs.json").exists():
        return exact
    candidates = sorted(p for p in SITE_ROOT.iterdir() if p.is_dir() and p.name <= day and (p / "rs.json").exists())
    return candidates[-1] if candidates else None


def _rs_rows(path: Path) -> list[dict[str, Any]]:
    raw = _load_json(path / "rs.json").get("body", {}).get("data", {}).get("rs_list", [])
    rows: list[dict[str, Any]] = []
    for row in raw:
        if len(row) < 15:
            continue
        try:
            rows.append({"code": _code(row[0]), "name": row[1],
                         "rs12": float(row[6] or 0), "rs1": float(row[7] or 0),
                         "rs3": float(row[8] or 0), "rs6": float(row[9] or 0),
                         # Compatibility aliases for older report consumers.
                         "rs": float(row[6] or 0), "rs3m": float(row[8] or 0),
                         "rs6m": float(row[9] or 0),
                         "price": row[13], "change": row[14]})
        except (TypeError, ValueError):
            continue
    return rows


def _market_stage(path: Path, day: str) -> str | None:
    """Return the captured market stage at or before ``day``."""
    monitor = path / "market_monitor.json"
    if not monitor.exists():
        return None
    try:
        rows = _load_json(monitor).get("body", {}).get("data", [])
        eligible = [row for row in rows
                    if isinstance(row, dict) and str(row.get("일자", "")) <= day]
        row = max(eligible, key=lambda item: str(item.get("일자", "")), default=None)
        return str(row.get("stage")) if row and row.get("stage") else None
    except (OSError, TypeError, ValueError):
        return None


def _is_sector_etf(name: str) -> bool:
    return (any(term in name for term in MOMENTUM_SECTOR_TERMS)
            and not any(term in name for term in MOMENTUM_NON_SECTOR_TERMS))


@lru_cache(maxsize=128)
def _momentum_etf_universe(day: str) -> tuple[frozenset[str], tuple[dict[str, Any], ...]]:
    """Build Momentum's universe from the latest successful PIT ETF snapshot."""
    if not ETF_DB.exists():
        return frozenset(), ()
    try:
        with sqlite3.connect(f"file:{ETF_DB}?mode=ro", uri=True) as db:
            snapshot = db.execute(
                "SELECT MAX(base_date) FROM etf_pdf_full_snapshot "
                "WHERE base_date <= ? AND status = 'success'",
                (day.replace("-", ""),),
            ).fetchone()[0]
            if not snapshot:
                return frozenset(), ()
            rows = db.execute(
                """SELECT s.etf_ticker, s.etf_name,
                          SUM(CASE WHEN c.is_domestic_stock = 1
                                   THEN COALESCE(c.valuation_amount, 0) ELSE 0 END) AS domestic_value
                     FROM etf_pdf_full_snapshot s
                     JOIN etf_pdf_full_component c
                       ON c.base_date = s.base_date AND c.etf_ticker = s.etf_ticker
                    WHERE s.base_date = ? AND s.status = 'success'
                    GROUP BY s.etf_ticker, s.etf_name""",
                (snapshot,),
            ).fetchall()
            selected = sorted(
                (row for row in rows if _is_sector_etf(str(row[1])) and float(row[2] or 0) > 0),
                key=lambda row: (-float(row[2] or 0), str(row[0])),
            )[:MOMENTUM_SECTOR_ETF_LIMIT]
            if not selected:
                return frozenset(), ()
            placeholders = ",".join("?" for _ in selected)
            components = db.execute(
                f"""SELECT DISTINCT component_code
                      FROM etf_pdf_full_component
                     WHERE base_date = ? AND etf_ticker IN ({placeholders})
                       AND is_domestic_stock = 1""",
                (snapshot, *(row[0] for row in selected)),
            ).fetchall()
        universe = frozenset(_code(row[0]) for row in components if row[0])
        metadata = tuple({"etf_ticker": str(row[0]), "etf_name": str(row[1]),
                          "domestic_value": float(row[2] or 0), "snapshot": snapshot}
                         for row in selected)
        return universe, metadata
    except (OSError, sqlite3.Error, TypeError, ValueError):
        return frozenset(), ()


def replay_strategy(strategy: str, day: str) -> Replay:
    pit = _pit_day(day)
    if pit is None:
        return Replay(frozenset(), (), "pit_data_missing", None)
    rs = _rs_rows(pit)
    if strategy == "peak":
        raw = _load_json(pit / "new_high.json").get("body", {}).get("data", {}).get("high52_list", [])
        high_codes = {_code(row[0]) for row in raw if row}
        stage = _market_stage(pit, day)
        if stage != PEAK_ACTIONABLE_STAGE:
            chosen = []
            rule = "market_stage=rally AND high52_list AND rs12>=75; otherwise no entry"
        else:
            chosen = [row for row in rs if row["code"] in high_codes and row["rs12"] >= 75]
            chosen.sort(key=lambda row: (-row["rs12"], row["code"]))
            rule = "market_stage=rally AND high52_list AND rs12>=75; rank=rs12 desc,code asc; cap=25"
    elif strategy == "momentum":
        universe, _ = _momentum_etf_universe(day)
        chosen = [row for row in rs if row["code"] in universe and row["rs1"] >= MOMENTUM_RS1_MIN]
        chosen.sort(key=lambda row: (-row["rs1"], -row["rs12"], row["code"]))
        rule = "PIT top-20 sector-ETF components AND rs1>=60; rank=rs1 desc,rs12 desc,code asc; cap=20"
    else:
        return Replay(frozenset(), (), "value_pit_inputs_missing; selected=0 (fail_closed)", pit.name)
    chosen = chosen[:25] if strategy == "peak" else chosen[:MOMENTUM_POSITION_CAP]
    selected = tuple({**row, "rule": rule, "rank": i + 1} for i, row in enumerate(chosen))
    return Replay(frozenset(row["code"] for row in chosen), selected, rule, pit.name)


def _site_only_reason(strategy: str, code: str, day: str) -> dict[str, Any]:
    """Explain the first replica predicate that excludes a site holding."""
    pit = _pit_day(day)
    if strategy == "value":
        return {"reason_code": "value_pit_inputs_missing",
                "detail": "fail-closed: PIT valuation inputs are unavailable"}
    if pit is None:
        return {"reason_code": "pit_data_missing", "detail": "no PIT feature snapshot"}
    rows = {row["code"]: row for row in _rs_rows(pit)}
    row = rows.get(code)
    if row is None:
        return {"reason_code": "not_in_pit_universe", "detail": "stock absent from captured PIT RS universe"}
    if strategy == "momentum":
        universe, _ = _momentum_etf_universe(day)
        if not universe:
            return {"reason_code": "pit_etf_universe_missing",
                    "detail": "no successful PIT ETF composition snapshot"}
        if code not in universe:
            return {"reason_code": "leading_etf_universe",
                    "detail": "not in PIT top-20 sector-ETF constituent universe"}
        if row["rs1"] < MOMENTUM_RS1_MIN:
            return {"reason_code": "rs1_below_60", "detail": f"RS1={row['rs1']:.1f} < 60"}
        return {"reason_code": "rank_cap_or_state", "detail": "passed predicates but was outside the 20-name cap"}
    stage = _market_stage(pit, day)
    if stage != PEAK_ACTIONABLE_STAGE:
        return {"reason_code": "market_regime_gate", "detail": f"market stage {stage or 'missing'} is not rally"}
    try:
        high = _load_json(pit / "new_high.json").get("body", {}).get("data", {}).get("high52_list", [])
        high_codes = {_code(item[0]) for item in high if item}
    except (OSError, TypeError, ValueError):
        high_codes = set()
    if code not in high_codes:
        return {"reason_code": "not_in_high52_list", "detail": "not in captured 52-week high list"}
    if row["rs12"] < 75:
        return {"reason_code": "rs12_below_75", "detail": f"RS12={row['rs12']:.1f} < 75"}
    return {"reason_code": "rank_cap_or_state", "detail": "passed predicates but was outside the 25-name cap"}


def _metrics(site: set[str], replica: set[str], site_entries: set[str] | None = None,
             replica_entries: set[str] | None = None, site_exits: set[str] | None = None,
             replica_exits: set[str] | None = None) -> dict[str, Any]:
    union = site | replica
    intersection = site & replica
    return {"site_count": len(site), "replica_count": len(replica), "intersection": len(intersection),
            "holdings_jaccard": len(intersection) / len(union) if union else 1.0,
            "precision": len(intersection) / len(replica) if replica else (1.0 if not site else 0.0),
            "recall": len(intersection) / len(site) if site else (1.0 if not replica else 0.0),
            "exact_match": site == replica,
            "entry_match": None if site_entries is None or replica_entries is None else site_entries == replica_entries,
            "exit_match": None if site_exits is None or replica_exits is None else site_exits == replica_exits,
            "site_entries": None if site_entries is None else sorted(site_entries),
            "replica_entries": None if replica_entries is None else sorted(replica_entries),
            "site_exits": None if site_exits is None else sorted(site_exits),
            "replica_exits": None if replica_exits is None else sorted(replica_exits)}


def _event_sets(current: frozenset[str], previous: frozenset[str] | None) -> tuple[set[str] | None, set[str] | None]:
    if previous is None:
        return None, None
    return set(current - previous), set(previous - current)


def compare_day(day: str, prior: str | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {"date": day, "source": "stockeasy_mirror_snapshot+pit_features",
                              "independent_replay": True, "strategies": {}}
    for strategy in STRATEGIES:
        site = _site_view(day, strategy)
        replica = replay_strategy(strategy, day)
        previous = _site_view(prior, strategy) if prior else None
        prior_holdings = previous.holdings if previous and previous.status == "measured" else None
        if site.status != "measured":
            result["strategies"][strategy] = {"status": "site_unavailable", "site_reason": site.reason,
                "site_source": site.source, "excluded_from_match_denominator": True, "metrics": None,
                "site_holdings": None, "replica_holdings": sorted(replica.holdings),
                "replica_selected": list(replica.selected), "rule": replica.rule_version,
                "pit_date_used": replica.pit_date_used, "mismatches": [], "event_status": "site_unavailable"}
            continue
        site_entries, site_exits = _event_sets(site.holdings, prior_holdings)
        previous_replica = replay_strategy(strategy, prior) if prior else None
        replica_entries, replica_exits = _event_sets(replica.holdings, previous_replica.holdings if previous_replica else None)
        mismatches: list[dict[str, Any]] = []
        for code in sorted(set(site.holdings) - set(replica.holdings)):
            mismatches.append({"stock_code": code, "kind": "site_only", "rule": replica.rule_version,
                               **_site_only_reason(strategy, code, day)})
        for code in sorted(set(replica.holdings) - set(site.holdings)):
            row = next((item for item in replica.selected if item["code"] == code), {})
            mismatches.append({"stock_code": code, "kind": "replica_only", "rule": row.get("rule", replica.rule_version),
                               "rank": row.get("rank"), "reason_code": "site_not_holding",
                               "detail": "replica predicates passed; site did not hold"})
        result["strategies"][strategy] = {"status": "measured", "excluded_from_match_denominator": False,
            "metrics": _metrics(set(site.holdings), set(replica.holdings), site_entries, replica_entries, site_exits, replica_exits),
            "site_holdings": sorted(site.holdings), "replica_holdings": sorted(replica.holdings),
            "replica_selected": list(replica.selected), "rule": replica.rule_version,
            "pit_date_used": replica.pit_date_used, "mismatches": mismatches,
            "event_status": "derived_from_holdings_delta" if prior_holdings is not None else "site_event_ledger_unavailable"}
        if strategy == "momentum":
            result["strategies"][strategy]["pit_etf_universe"] = list(_momentum_etf_universe(day)[1])
    return result


SCHEMA = """CREATE TABLE IF NOT EXISTS stockeasy_logic_match_daily (
 date DATE NOT NULL, strategy TEXT NOT NULL, status TEXT NOT NULL, site_reason TEXT,
 rule_version TEXT NOT NULL, site_count INTEGER, replica_count INTEGER,
 holdings_jaccard DOUBLE PRECISION, precision_value DOUBLE PRECISION, recall DOUBLE PRECISION,
 exact_match BOOLEAN, entry_match BOOLEAN, exit_match BOOLEAN, payload_json JSONB NOT NULL,
 PRIMARY KEY (date, strategy));
CREATE TABLE IF NOT EXISTS stockeasy_logic_mismatch (
 date DATE NOT NULL, strategy TEXT NOT NULL, stock_code TEXT NOT NULL, kind TEXT NOT NULL,
 rule TEXT NOT NULL, detail_json JSONB NOT NULL, PRIMARY KEY (date, strategy, stock_code, kind));"""


def migration_dry_run() -> dict[str, Any]:
    return {"applied": False, "statements": [statement.strip() for statement in SCHEMA.split(";") if statement.strip()],
            "approval_required_for_apply": True, "primary_store": "PostgreSQL"}


def apply_migration(approval_ref: str | None = None) -> dict[str, Any]:
    if os.environ.get("STOCKEASY_LOGIC_MATCH_APPROVED") != "1" or not approval_ref:
        raise SystemExit("--apply requires STOCKEASY_LOGIC_MATCH_APPROVED=1 and --approval-ref")
    from db_compat import connect_primary_db
    with connect_primary_db() as conn:
        for statement in SCHEMA.split(";"):
            if statement.strip():
                conn.execute(statement)
    return {"applied": True, "approval_ref": approval_ref, "primary_store": "PostgreSQL"}


def write_job(day: str, root: Path = ROOT / "research_outputs") -> Path:
    out = root / f"plan_auto_{day}"
    text = ("# SE-CALIB auto-correction\n" f"DATE={day}\nROUNDS=3\n"
            "Adjust only the pure replica rules; replay ALL accumulated comparable days; "
            "report per-day before/after; reject any change that lowers any prior day.\n")
    for directory, filename in (("task", "se_calib_task.job"), ("rev", "se_calib_rev.job"), ("queue_NAME", "se_calib_queue.job")):
        target = out / directory
        target.mkdir(parents=True, exist_ok=True)
        (target / filename).write_text(text, encoding="utf-8")
    return out


def site_data_dates(until: str, start: str | None = None) -> list[str]:
    if not SITE_ROOT.exists():
        return []
    return sorted(p.name for p in SITE_ROOT.iterdir() if p.is_dir() and p.name <= until and (start is None or p.name >= start))


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("date"):
            rows.append(row)
    return rows


def _write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for row in sorted(rows, key=lambda item: (str(item.get("date", "")), json.dumps(item, sort_keys=True))):
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def run(days: list[str], output_root: Path = OUT_ROOT) -> list[dict[str, Any]]:
    output_root.mkdir(parents=True, exist_ok=True)
    daily_path = output_root / "daily.jsonl"
    mismatch_path = output_root / "mismatches.jsonl"
    daily_by_date = {row["date"]: row for row in _read_jsonl(daily_path)}
    mismatch_by_key = {
        (row.get("date"), row.get("strategy"), row.get("stock_code"), row.get("kind")): row
        for row in _read_jsonl(mismatch_path)
    }
    results: list[dict[str, Any]] = []
    previous_comparable: str | None = None
    for day in days:
        row = compare_day(day, previous_comparable)
        results.append(row)
        if any(v["status"] == "measured" and not v["metrics"]["exact_match"] for v in row["strategies"].values()):
            write_job(day, output_root.parent)
        if any(v["status"] == "measured" for v in row["strategies"].values()):
            previous_comparable = day
        daily_by_date[day] = row
        for strategy, value in row["strategies"].items():
            for mismatch in value["mismatches"]:
                payload = {"date": day, "strategy": strategy, **mismatch}
                key = (day, strategy, payload.get("stock_code"), payload.get("kind"))
                mismatch_by_key[key] = payload
    _write_jsonl(daily_path, daily_by_date.values())
    _write_jsonl(mismatch_path, mismatch_by_key.values())
    return results


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date")
    parser.add_argument("--backfill")
    parser.add_argument("--output-root", type=Path, default=OUT_ROOT)
    parser.add_argument("--migration-dry-run", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--approval-ref")
    args = parser.parse_args()
    if args.migration_dry_run:
        print(json.dumps(migration_dry_run(), indent=2))
        return
    if args.apply:
        print(json.dumps(apply_migration(args.approval_ref), indent=2))
        return
    if not args.date:
        parser.error("--date is required unless --migration-dry-run/--apply is used")
    days = site_data_dates(args.date, args.backfill)
    if args.date not in days:
        days.append(args.date)
    print(json.dumps(run(sorted(set(days)), args.output_root), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

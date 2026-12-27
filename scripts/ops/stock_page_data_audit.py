#!/usr/bin/env python3
"""Read-only per-stock freshness and correctness audit for the domestic stock page.

Only GETs to the local API are made.  Database access is optional and, when used,
is through ``connect_primary_db(readonly=True)`` solely to build the sample.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
FRONTEND_APP = ROOT / "frontend" / "src" / "App.jsx"
DEFAULT_BASE = "http://127.0.0.1:8000"
OUTPUT = ROOT / "research_outputs" / "stock_page_data_audit_latest.md"

ENDPOINTS = {
    "stock-bundle": "/api/dashboard/stock-bundle/{code}",
    "stock-insight": "/api/tenbagger/stock-insight/{code}",
    "major-holders": "/api/insider/major/{code}?limit=50",
    "market-info": "/api/dashboard/market-info/{code}",
    "short-sell": "/api/buy-candidates/short-sell/{code}",
    "kiwoom-summary": "/api/kiwoom/summary/{code}",
    "kiwoom-conditions": "/api/signals/kiwoom-conditions",
    "hs-signals": "/hs/api/signals/company/{code}",
}

# These are the response fields actually used by the cards in App.jsx.  Aliases
# make a field-name mismatch actionable instead of treating a supported fallback
# (for example repror -> holder_name) as an empty card.
CARD_FIELDS: dict[str, dict[str, tuple[str, ...]]] = {
    "major-holders": {
        "holder name": ("holder_name", "repror"),
        "holder quantity": ("stkqy", "current_qty"),
        "holder ratio": ("hold_ratio", "stkrt"),
    },
    "stock-insight": {
        "credit history": ("credit_balance",),
        "credit date": ("date", "as_of"),
        "credit quantity": ("qty", "credit_balance_qty"),
        "valuation": ("valuation",),
    },
    "kiwoom-summary": {
        "credit card": ("credit_balance",),
        "credit ratio": ("credit_ratio",),
        "credit quantity": ("credit_balance_qty",),
        "flow analysis": ("flow_analysis",),
        "condition membership": ("condition_membership",),
    },
    "short-sell": {
        "borrow balance": ("borrow_bal_pct", "today"),
        "short quantity": ("short_today",),
    },
    "hs-signals": {
        "HS items": ("products", "hs_items", "items", "signals"),
        "mapping status": ("export_mapping_exists", "mapping_status", "mapping_type", "provisional"),
    },
}

DATE_KEY = re.compile(r"(?:^|_|-)(?:date|dt|asof|as_at|updated|captured|detected|disclosed|event_at|rcept|기준|일자)(?:$|_|-)", re.I)
DATE_VALUE = re.compile(r"\b(?:19|20)\d{2}[-/.]\d{1,2}[-/.]\d{1,2}")
FRONTEND_FIELD = re.compile(r"\b(?:stockKiwoom|shortData|majorHolders|si|flow|conditions)\??\.([A-Za-z_][A-Za-z0-9_]*)")

# These endpoints expose disclosure/event dates, not source-check timestamps.
# A quiet issuer can therefore have an old rcept_dt after a successful fetch.
EVENT_DATE_ONLY_ENDPOINTS = {"major-holders", "stock-insight"}


@dataclass
class EndpointAudit:
    endpoint: str
    status: int | str
    latest_date: str | None = None
    age_business_days: int | None = None
    freshness_basis: str = "payload_as_of"
    data_points: int = 0
    null_fields: int = 0
    empty_fields: int = 0
    flags: list[str] = field(default_factory=list)
    payload: Any = None


@dataclass
class StockAudit:
    code: str
    name: str | None = None
    sample_sources: list[str] = field(default_factory=list)
    endpoints: list[EndpointAudit] = field(default_factory=list)
    findings: list[str] = field(default_factory=list)


def business_days_since(as_of: date, today: date | None = None) -> int:
    """Count Monday-Friday dates strictly after as_of through today."""
    today = today or date.today()
    if as_of >= today:
        return 0
    cursor, count = as_of + timedelta(days=1), 0
    while cursor <= today:
        if cursor.weekday() < 5:
            count += 1
        cursor += timedelta(days=1)
    return count


def last_business_day(day: date) -> date:
    """Return the latest Mon-Fri date on or before ``day``."""
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def _date_from(value: Any) -> date | None:
    text = str(value) if value is not None else ""
    compact = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", text.strip())
    if compact:
        try:
            return date(int(compact.group(1)), int(compact.group(2)), int(compact.group(3)))
        except ValueError:
            return None
    match = DATE_VALUE.search(text) if text else None
    if not match:
        return None
    try:
        return datetime.strptime(match.group(0).replace("/", "-").replace(".", "-"), "%Y-%m-%d").date()
    except ValueError:
        return None


def extract_as_of_dates(value: Any, key: str = "") -> list[date]:
    found: list[date] = []
    if isinstance(value, Mapping):
        for child_key, child in value.items():
            found.extend(extract_as_of_dates(child, str(child_key)))
    elif isinstance(value, list):
        for child in value:
            found.extend(extract_as_of_dates(child, key))
    elif DATE_KEY.search(key):
        parsed = _date_from(value)
        if parsed:
            found.append(parsed)
    return found


def _walk(value: Any, path: str = "") -> Iterable[tuple[str, Any]]:
    if isinstance(value, Mapping):
        for key, child in value.items():
            child_path = f"{path}.{key}" if path else str(key)
            yield from _walk(child, child_path)
    elif isinstance(value, list):
        yield path, value
        for index, child in enumerate(value[:200]):
            yield from _walk(child, f"{path}[{index}]")
    else:
        yield path, value


def count_null_empty(value: Any) -> tuple[int, int, list[str]]:
    nulls = empties = 0
    examples: list[str] = []
    for path, child in _walk(value):
        if child is None:
            nulls += 1
            if len(examples) < 8:
                examples.append(f"{path}=null")
        elif isinstance(child, str) and not child.strip():
            empties += 1
            if len(examples) < 8:
                examples.append(f"{path}=empty")
    return nulls, empties, examples


def count_data_points(value: Any) -> int:
    """Return the largest meaningful array length in a response."""
    lengths = [len(child) for _, child in _walk(value) if isinstance(child, list) and child and all(isinstance(x, Mapping) for x in child)]
    return max(lengths, default=0)


def _flatten_keys(value: Any) -> set[str]:
    keys: set[str] = set()
    if isinstance(value, Mapping):
        for key, child in value.items():
            keys.add(str(key))
            keys.update(_flatten_keys(child))
    elif isinstance(value, list):
        for child in value[:200]:
            keys.update(_flatten_keys(child))
    return keys


def frontend_fields() -> set[str]:
    try:
        text = FRONTEND_APP.read_text(encoding="utf-8")
    except OSError:
        return set()
    return set(FRONTEND_FIELD.findall(text))


def field_mismatches(endpoint: str, payload: Any) -> list[str]:
    keys = _flatten_keys(payload)
    mismatches: list[str] = []
    for label, aliases in CARD_FIELDS.get(endpoint, {}).items():
        if any(alias in keys for alias in aliases):
            continue
        mismatches.append(f"{label}: frontend expects {'/'.join(aliases)}, response keys do not contain any")
    return mismatches


def _find_named_arrays(payload: Any, names: tuple[str, ...]) -> list[Mapping[str, Any]]:
    rows: list[Mapping[str, Any]] = []
    for path, value in _walk(payload):
        if path.split(".")[-1] in names and isinstance(value, list):
            rows.extend(x for x in value if isinstance(x, Mapping))
    return rows


def correctness_flags(code: str, responses: Mapping[str, Any]) -> list[str]:
    flags: list[str] = []
    insight = responses.get("stock-insight") or {}
    credit = _find_named_arrays(insight, ("credit_balance",))
    meta = insight.get("credit_balance_meta") if isinstance(insight, Mapping) else None
    denominator = (meta or {}).get("denominator_shares") if isinstance(meta, Mapping) else None
    if credit and denominator:
        for row in credit:
            qty, ratio = row.get("qty"), row.get("ratio_pct", row.get("ratio"))
            if qty is not None and ratio is not None:
                expected = float(qty) / float(denominator) * 100
                if abs(expected - float(ratio)) > 0.2:
                    flags.append(f"credit ratio inconsistent: {ratio} vs qty/shares {expected:.4f}")
                    break
    major = responses.get("major-holders") or {}
    if isinstance(major, Mapping):
        rows = major.get("current_holders") or major.get("history") or major.get("latest") or []
        if isinstance(rows, list) and rows:
            for row in rows:
                if not isinstance(row, Mapping):
                    continue
                qty = row.get("stkqy", row.get("current_qty"))
                ratio = row.get("stkrt", row.get("hold_ratio"))
                shares = row.get("shares_outstanding") or row.get("denominator_shares")
                if qty is not None and ratio is not None and shares:
                    expected = float(qty) / float(shares) * 100
                    if abs(expected - float(ratio)) > 0.3:
                        flags.append(f"major-holder ratio inconsistent: {ratio} vs qty/shares {expected:.3f}")
                        break
    hs = responses.get("hs-signals") or {}
    if any("provisional" in str(item).lower() or "잠정" in str(item) for _, item in _walk(hs)):
        flags.append("provisional HS/export mapping present")
    return flags


def audit_payload(endpoint: str, payload: Any, status: int | str, today: date | None = None) -> EndpointAudit:
    latest = max(extract_as_of_dates(payload), default=None)
    nulls, empties, _ = count_null_empty(payload)
    row = EndpointAudit(endpoint, status, latest.isoformat() if latest else None,
                        business_days_since(latest, today) if latest else None,
                        "event_date_only" if endpoint in EVENT_DATE_ONLY_ENDPOINTS else "payload_as_of",
                        count_data_points(payload), nulls, empties, payload=payload)
    if isinstance(status, int) and status >= 400:
        row.flags.append(f"HTTP {status}")
    if row.age_business_days is not None and row.age_business_days > 3 and row.freshness_basis == "payload_as_of":
        row.flags.append(f"stale >3 business days ({row.age_business_days})")
    elif row.age_business_days is not None and row.freshness_basis == "event_date_only":
        row.flags.append("event/report date only; collection freshness not assessed")
    if row.data_points and row.data_points < 8:
        row.flags.append(f"chart/data points <8 ({row.data_points})")
    row.flags.extend(field_mismatches(endpoint, payload))
    if payload in (None, {}, []):
        row.flags.append("empty response")
    return row


def audit_credit_balance(payload: Any, status: int | str, today: date | None = None) -> EndpointAudit:
    """Audit credit observations separately from stock-insight event dates."""
    today = today or date.today()
    rows = _find_named_arrays(payload, ("credit_balance",))
    latest = max((d for d in (_date_from(row.get("as_of", row.get("date"))) for row in rows) if d is not None), default=None)
    latest = latest if latest else None
    comparison_day = last_business_day(today)
    age = business_days_since(latest, comparison_day) if latest else None
    row = EndpointAudit(
        "credit_balance", status, latest.isoformat() if latest else None, age,
        "credit_balance_as_of", len(rows), 0, 0, payload=payload,
    )
    if isinstance(status, int) and status >= 400:
        row.flags.append(f"HTTP {status}")
    # ka10013 only returns days with credit activity, so a stock whose balance
    # dropped to 0 has no newer rows.  When the latest observation is a zero
    # balance, judge freshness by when the series was last collected instead.
    if latest is not None and age is not None and age > 5:
        latest_rows = [r for r in rows if _date_from(r.get("as_of", r.get("date"))) == latest]
        collected = max(
            (d for d in (_date_from(r.get("collected_at")) for r in rows) if d is not None),
            default=None,
        )
        zero_latest = bool(latest_rows) and all(
            (r.get("qty") in (0, 0.0)) for r in latest_rows
        )
        if zero_latest and collected is not None:
            collected_age = business_days_since(collected, comparison_day)
            if collected_age <= 5:
                row.age_business_days = collected_age
                row.freshness_basis = "collected_at_zero_balance"
                row.flags.append(f"info: zero balance since {latest.isoformat()}; collected {collected.isoformat()}")
                age = collected_age
    if age is not None and age > 5:
        row.flags.append(f"credit_balance stale >5 business days ({age})")
    if row.data_points and row.data_points < 8:
        row.flags.append(f"chart/data points <8 ({row.data_points})")
    if not rows:
        row.flags.append("empty credit_balance")
    return row


def fetch_json(path: str, base_url: str = DEFAULT_BASE, timeout: float = 15.0) -> tuple[int | str, Any]:
    request = Request(base_url.rstrip("/") + path, method="GET", headers={"Accept": "application/json"})
    try:
        with urlopen(request, timeout=timeout) as response:
            return int(response.status), json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        return exc.code, None
    except (URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as exc:
        return type(exc).__name__, None


def _db_rows(conn: Any, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    try:
        return [dict(row) for row in conn.execute(sql, params).fetchall()]
    except Exception:
        return []


def select_sample(*, include_db: bool = True, seed: int = 20261129) -> dict[str, list[str]]:
    samples: dict[str, list[str]] = {"explicit": ["172670"], "top20": [], "random20": [], "watchlist": []}
    if not include_db:
        return samples
    try:
        from db_compat import connect_primary_db
        conn = connect_primary_db(readonly=True, timeout=10)
    except Exception:
        return samples
    try:
        top = _db_rows(conn, """
            SELECT stock_code FROM (
              SELECT stock_code, market_cap, ROW_NUMBER() OVER (PARTITION BY stock_code ORDER BY base_date DESC) rn
              FROM stock_universe WHERE stock_code ~ '^[0-9]{6}$' AND market_cap IS NOT NULL
            ) x WHERE rn=1 ORDER BY market_cap DESC LIMIT 20
        """)
        samples["top20"] = [str(r["stock_code"]) for r in top]
        random.seed(seed)
        random_rows = _db_rows(conn, """
            SELECT stock_code FROM (
              SELECT stock_code, market, ROW_NUMBER() OVER (PARTITION BY stock_code ORDER BY base_date DESC) rn
              FROM stock_universe WHERE market IN ('KOSPI','KOSDAQ') AND stock_code ~ '^[0-9]{6}$'
            ) x WHERE rn=1 ORDER BY random() LIMIT 20
        """)
        samples["random20"] = [str(r["stock_code"]) for r in random_rows]
        watch = _db_rows(conn, "SELECT stock_code FROM watchlist ORDER BY stock_code")
        samples["watchlist"] = [str(r["stock_code"]) for r in watch]
    finally:
        conn.close()
    return samples


def audit_stock(code: str, sources: list[str], *, base_url: str = DEFAULT_BASE, timeout: float = 15.0,
                fetcher: Callable[[str, str, float], tuple[int | str, Any]] = fetch_json,
                today: date | None = None) -> StockAudit:
    result = StockAudit(code=code, sample_sources=sources)
    responses: dict[str, Any] = {}
    for name, template in ENDPOINTS.items():
        path = template.format(code=code)
        status, payload = fetcher(path, base_url, timeout)
        result.endpoints.append(audit_payload(name, payload, status, today))
        if name == "stock-insight":
            result.endpoints.append(audit_credit_balance(payload, status, today))
        responses[name] = payload
        if isinstance(payload, Mapping) and not result.name:
            result.name = payload.get("stock_name") or payload.get("company_name") or payload.get("name")
    result.findings.extend(correctness_flags(code, responses))
    return result


def _cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def write_report(results: list[StockAudit], samples: Mapping[str, list[str]], output: Path = OUTPUT, today: date | None = None) -> Path:
    today = today or date.today()
    output.parent.mkdir(parents=True, exist_ok=True)
    stale: dict[str, list[tuple[str, int, str]]] = {}
    lines = [f"# Stock page data audit ({today:%Y-%m-%d})", "",
             "Read-only GET audit against `http://127.0.0.1:8000`; DB sample selection, when available, used `connect_primary_db(readonly=True)`.", "",
             f"Sample: {len(results)} unique stocks; explicit={len(samples.get('explicit', []))}, top20={len(samples.get('top20', []))}, random20={len(samples.get('random20', []))}, watchlist={len(samples.get('watchlist', []))}.", ""]
    for result in sorted(results, key=lambda item: item.code):
        lines += [f"## {result.code}{' — ' + result.name if result.name else ''}", "",
                  f"Sample sources: {', '.join(result.sample_sources) or 'unknown'}", "",
                  "| Severity | Section | HTTP | Latest as-of | Age (business days) | Points | Nulls | Empty | Findings |",
                  "|---|---|---:|---|---:|---:|---:|---:|---|"]
        for item in sorted(result.endpoints, key=lambda x: (0 if x.flags else 1, x.endpoint)):
            severity = "S1" if any(flag.startswith("HTTP") for flag in item.flags) else ("S2" if any("stale" in flag or "mismatch" in flag or "inconsistent" in flag for flag in item.flags) else ("S3" if any(not flag.startswith("info:") for flag in item.flags) else "S4"))
            lines.append("| " + " | ".join(map(_cell, [severity, item.endpoint, item.status, item.latest_date or "—", item.age_business_days if item.age_business_days is not None else "—", item.data_points, item.null_fields, item.empty_fields, "; ".join(item.flags) or "—"])) + " |")
            if item.age_business_days is not None and (
                (item.freshness_basis == "payload_as_of" and item.age_business_days > 3)
                or (item.endpoint == "credit_balance" and item.age_business_days > 5)
            ):
                stale.setdefault(item.endpoint, []).append((result.code, item.age_business_days, "; ".join(item.flags)))
        if result.findings:
            lines += ["", "Correctness findings:", "", *[f"- {finding}" for finding in result.findings]]
        lines.append("")
    lines += ["## Aggregate: freshness-eligible sections stale >3 business days", "", "Event/report dates from `major-holders` (`dart_major_holders.rcept_dt`, fallback `dart_insider_holdings.rcept_dt`) and `stock-insight` are informational only; they are not collection timestamps and are excluded from this aggregate.", "", "| Rank | Section | Stocks affected | Max age (business days) | Evidence |", "|---:|---|---:|---:|---|"]
    ranking = sorted(stale.items(), key=lambda pair: (-len(pair[1]), -max(x[1] for x in pair[1]), pair[0]))
    for rank, (section, rows) in enumerate(ranking, 1):
        evidence = ", ".join(f"{code} ({age}d)" for code, age, _ in sorted(rows, key=lambda x: -x[1])[:12])
        lines.append(f"| {rank} | {section} | {len(rows)} | {max(x[1] for x in rows)} | {evidence} |")
    if not ranking:
        lines.append("| — | none | 0 | 0 | no sections exceeded 3 business days |")
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codes", help="comma-separated override; otherwise use the requested sample")
    parser.add_argument("--no-db", action="store_true", help="skip optional read-only DB sample selection")
    parser.add_argument("--base-url", default=DEFAULT_BASE, help="must remain the local API by default")
    parser.add_argument("--timeout", type=float, default=15.0)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args(argv)
    if not args.base_url.rstrip("/").startswith(DEFAULT_BASE):
        parser.error("AJ is restricted to HTTP GET against http://127.0.0.1:8000")
    samples = select_sample(include_db=not args.no_db)
    if args.codes:
        samples = {"explicit": [code.strip() for code in args.codes.split(",") if code.strip()]}
    by_code: dict[str, list[str]] = {}
    for source, codes in samples.items():
        for code in codes:
            by_code.setdefault(code, []).append(source)
    results = [audit_stock(code, sources, base_url=args.base_url, timeout=args.timeout) for code, sources in sorted(by_code.items())]
    path = write_report(results, samples, args.output)
    print(f"audited {len(results)} stocks -> {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

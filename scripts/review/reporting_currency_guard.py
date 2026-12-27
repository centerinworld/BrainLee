"""Fail-closed reporting-currency decisions for financial repair CLIs.

`stock_collection_config.fs_quirk:reporting_currency` is the authoritative
source.  The config value may be a bare ISO code (the only form eligible for
automatic conversion) or an annotated historical state such as
``USD→KRW 환산완료`` / ``CNY→KRW 부분 환산``.  Only bare USD and CNY are
convertible; every other non-KRW state is held.
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

CONFIG_KEY = "fs_quirk:reporting_currency"
CONVERTIBLE_CURRENCIES = frozenset({"USD", "CNY"})
KNOWN_CURRENCIES = frozenset({
    "KRW", "USD", "CNY", "JPY", "GBP", "EUR", "HKD", "TWD", "SGD",
    "AUD", "CAD", "CHF",
})
_TOKEN_RE = re.compile(r"^([A-Z]{3})(?![A-Z])")


@dataclass(frozen=True)
class ReportingCurrencyDecision:
    stock_code: str
    raw_value: str | None
    currency: str | None
    status: str
    reason: str

    @property
    def conversion_allowed(self) -> bool:
        return self.status == "CONVERTIBLE"

    @property
    def depreciation_held(self) -> bool:
        # A config row is itself evidence of foreign reporting history.  Even
        # an "already converted" value must not be replaced from pre-FX DART.
        return not (self.status == "KRW" and (self.raw_value or "").upper() == "KRW")


def classify_reporting_currency(stock_code: str, value: object) -> ReportingCurrencyDecision:
    raw = None if value is None else str(value).strip()
    if not raw:
        return ReportingCurrencyDecision(str(stock_code), raw, None, "MISSING", "blank reporting currency")

    upper = raw.upper()
    match = _TOKEN_RE.match(upper)
    currency = match.group(1) if match else None
    if currency is None or currency not in KNOWN_CURRENCIES:
        return ReportingCurrencyDecision(str(stock_code), raw, currency, "UNKNOWN", "unrecognised reporting currency")

    if "→" in upper or "->" in upper:
        if "부분" in upper:
            return ReportingCurrencyDecision(str(stock_code), raw, currency, "PARTIAL", "partial FX conversion")
        if "환산완료" in upper:
            return ReportingCurrencyDecision(str(stock_code), raw, currency, "ALREADY_CONVERTED", "already converted to KRW")
        return ReportingCurrencyDecision(str(stock_code), raw, currency, "REVIEW_REQUIRED", "annotated FX state")

    if upper != currency:
        return ReportingCurrencyDecision(str(stock_code), raw, currency, "REVIEW_REQUIRED", "annotated currency requires review")
    if currency == "KRW":
        return ReportingCurrencyDecision(str(stock_code), raw, currency, "KRW", "KRW reporting currency")
    if currency in CONVERTIBLE_CURRENCIES:
        return ReportingCurrencyDecision(str(stock_code), raw, currency, "CONVERTIBLE", "bare supported currency")
    return ReportingCurrencyDecision(str(stock_code), raw, currency, "KNOWN_UNSUPPORTED", "known currency without approved conversion path")


def load_reporting_currency_rows(conn) -> list[tuple[str, object]]:
    rows = conn.execute(
        "SELECT stock_code, config_value FROM stock_collection_config "
        "WHERE config_key=? ORDER BY stock_code, config_value",
        (CONFIG_KEY,),
    ).fetchall()
    return [(str(row[0]), row[1] if len(row) > 1 else None) for row in rows]


def classify_config_rows(rows) -> dict[str, ReportingCurrencyDecision]:
    by_code: dict[str, dict[str, object]] = defaultdict(dict)
    for row in rows:
        code = str(row[0])
        value = row[1] if len(row) > 1 else None
        normalized = None if value is None or not str(value).strip() else str(value).strip()
        identity = "" if normalized is None else normalized.upper()
        by_code[code].setdefault(identity, normalized)

    decisions: dict[str, ReportingCurrencyDecision] = {}
    for code in sorted(by_code):
        values = list(by_code[code].values())
        if len(values) > 1:
            rendered = " | ".join("<NULL>" if v is None else str(v).strip() for v in values)
            decisions[code] = ReportingCurrencyDecision(code, rendered, None, "AMBIGUOUS", "conflicting reporting-currency rows")
        else:
            decisions[code] = classify_reporting_currency(code, values[0])
    return decisions


def decisions_from_connection(conn) -> dict[str, ReportingCurrencyDecision]:
    return classify_config_rows(load_reporting_currency_rows(conn))


def conversion_candidate_codes(decisions: dict[str, ReportingCurrencyDecision]) -> set[str]:
    return {code for code, decision in decisions.items() if decision.conversion_allowed}


def conversion_held_codes(decisions: dict[str, ReportingCurrencyDecision]) -> set[str]:
    return set(decisions) - conversion_candidate_codes(decisions)


def depreciation_held_codes(decisions: dict[str, ReportingCurrencyDecision]) -> set[str]:
    return {code for code, decision in decisions.items() if decision.depreciation_held}


def summary(decisions: dict[str, ReportingCurrencyDecision]) -> dict:
    by_status: dict[str, list[str]] = defaultdict(list)
    by_currency: dict[str, list[str]] = defaultdict(list)
    for code, decision in sorted(decisions.items()):
        by_status[decision.status].append(code)
        by_currency[decision.currency or "NONE"].append(code)
    return {
        "config_rows": len(decisions),
        "status_counts": dict(sorted(Counter(d.status for d in decisions.values()).items())),
        "status_codes": dict(sorted(by_status.items())),
        "currency_codes": dict(sorted(by_currency.items())),
        "conversion_candidates": sorted(conversion_candidate_codes(decisions)),
        "conversion_held": sorted(conversion_held_codes(decisions)),
        "depreciation_held": sorted(depreciation_held_codes(decisions)),
    }


def summary_line(decisions: dict[str, ReportingCurrencyDecision]) -> str:
    return "보고통화 가드: " + json.dumps(summary(decisions), ensure_ascii=False, sort_keys=True)

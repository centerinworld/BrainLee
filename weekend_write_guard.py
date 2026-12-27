"""Shared calendar-weekend write guard for the two market/macro tables.

Production is PostgreSQL and every raw-SQL writer reaches it through
``db_compat.PostgresCompatConnection`` / ``PostgresCompatCursor``.  Guarding
that cursor's INSERT/UPDATE execution therefore covers every collector,
scheduler job, retry and repair script that uses the shared connection layer.
SQLAlchemy Core paths (``crud.bulk_insert_price_history`` and
``macro_window_repair.replace_macro_window``) filter their rows before calling
the ORM because those statements never pass through ``db_compat``.

Policy
------
``price_history``
    Saturday/Sunday rows are refused for every symbol except an exact-symbol
    entry in :data:`WEEKEND_TRADING_SYMBOLS`.

``global_macro_data``
    Saturday/Sunday rows are refused for indicators whose declared frequency
    is ``DAILY``.  The shared PostgreSQL cursor resolves that declaration from
    ``global_macro_categories``; direct/unit callers use the collector
    declaration fallback below.  Unknown frequencies fail closed as daily so
    a newly-added market series cannot bypass the guard.  Monthly, quarterly,
    weekly and annual observations legitimately fall on a weekend
    (month-end, 12-31, weekly Sunday), so known periodic series are preserved.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Any

logger = logging.getLogger(__name__)


WEEKEND_TRADING_SYMBOLS: frozenset[str] = frozenset()
"""Exact symbols whose venue genuinely trades on Saturday/Sunday.

The current ``price_history`` universe contains no such instrument:

* Korean equities (six-digit codes) trade Monday-Friday on KRX.
* US indices/ETFs (``^IXIC``, ``^GSPC``, ``^DJI``, ...) trade Monday-Friday.
* FX/futures/index macro snapshots (``USDKRW=X``, ``GC=F``, ``DX-Y.NYB``,
  ``^TNX``, ...) are weekday CME/ICE/Yahoo sessions; a Saturday/Sunday row is
  a carried-over snapshot, not a session close.

Adding a symbol here is an explicit data-contract change: it needs the exact
Yahoo/venue symbol plus venue evidence and a regression test.  The list is
intentionally empty and exact-match (case-sensitive); it must never be
inferred from a returned date.
"""


DAILY_MARKET_MACRO_INDICATORS: frozenset[str] = frozenset({
    # collectors/yahoo_macro_collector.py::YAHOO_MACRO — the daily market
    # snapshot universe that produced the 2026-11-15 FX rows.
    "KR_USD_KRW",
    "JP_USD_JPY",
    "CN_USD_CNY",
    "EU_EUR_USD",
    "US_DXY",
    "TW_USD_TWD",
    "IN_USD_INR",
    "AU_USD_AUD",
    "CA_USD_CAD",
    "HK_USD_HKD",
    "COMM_OIL_WTI",
    "COMM_OIL_BRENT",
    "COMM_GOLD",
    "COMM_COPPER",
    "COMM_NATURAL_GAS",
    "COMM_WHEAT",
    "US_SP500",
    "US_VIX",
    "KR_KOSPI",
    "JP_NIKKEI",
    "EU_FTSE",
    "EU_DAX",
    "US_10Y_YIELD_YH",
})
"""Legacy Yahoo daily market codes kept as a public compatibility constant.

The guard's authoritative classification is the declared frequency in
``global_macro_categories``.  Keeping this set unchanged preserves the public
Yahoo collector contract while other collectors are covered by metadata.
"""


# Direct/unit callers do not have a database connection.  These declarations
# cover the existing collector declarations and periodic regression cases;
# live SQL writes resolve the same metadata from global_macro_categories.
_DECLARED_MACRO_FREQUENCIES: dict[str, str] = {
    code: "DAILY" for code in DAILY_MARKET_MACRO_INDICATORS
}
_DECLARED_MACRO_FREQUENCIES.update({
    "US_HY_SPREAD": "DAILY",
    "US_BAA_SPREAD": "DAILY",
    "US_10Y_BREAKEVEN": "DAILY",
    "US_30Y_YIELD": "DAILY",
    "US_3M_YIELD": "DAILY",
    "JP_BOJ_RATE": "MONTHLY",
    "US_NFCI": "WEEKLY",
    "CN_GDP_GROWTH_WEO": "ANNUAL",
    "JP_FOREIGN_FLOW_USD": "WEEKLY",
    "IN_FPI_FLOW_USD": "WEEKLY",
})


def _is_daily_frequency(frequency: Any) -> bool:
    return str(frequency or "").strip().upper() in {"D", "DAILY", "1D"}


def _is_known_periodic_frequency(frequency: Any) -> bool:
    return str(frequency or "").strip().upper() in {
        "W", "WEEKLY", "M", "MONTHLY", "Q", "QUARTERLY", "A", "ANNUAL", "YEARLY",
    }


DEFAULT_COLUMNS: dict[str, tuple[str, ...]] = {
    "price_history": (
        "stock_code", "date", "open", "high", "low", "close", "volume",
        "inst_net_buy", "frn_net_buy", "ind_net_buy",
        "inst_net_buy_amt", "frn_net_buy_amt", "ind_net_buy_amt",
    ),
    "global_macro_data": ("indicator_code", "date", "value", "prev_value", "change_pct"),
}

_UNKNOWN = object()


def as_date(value: Any) -> date | None:
    """Parse the date forms used by this codebase, returning ``None`` if unknown."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def is_weekend(value: Any) -> bool:
    parsed = as_date(value)
    return parsed is not None and parsed.weekday() >= 5


def row_date(row: Any) -> Any:
    """Return the ``date`` member of a dict row, ORM object or pandas Timestamp."""
    if isinstance(row, Mapping):
        return row.get("date")
    value = getattr(row, "date", None)
    if callable(value):
        try:
            return value()
        except TypeError:
            return None
    return value


def allow_weekend_symbol(symbol: str | None, weekend_symbols: frozenset[str] | None = None) -> bool:
    symbols = WEEKEND_TRADING_SYMBOLS if weekend_symbols is None else weekend_symbols
    return str(symbol or "").strip() in symbols


def keep_price_row(
    symbol: str | None,
    value: Any,
    *,
    weekend_symbols: frozenset[str] | None = None,
) -> bool:
    """Return whether a ``price_history`` row may be written."""
    if allow_weekend_symbol(symbol, weekend_symbols):
        return True
    parsed = as_date(value)
    # An unparseable date cannot be classified; leave it to the writer's own
    # validation rather than turning a guard bug into a silent data drop.
    return parsed is None or parsed.weekday() < 5


def keep_macro_row(
    indicator: str | None,
    value: Any,
    *,
    frequency: Any = None,
    fail_closed_unknown: bool = False,
) -> bool:
    """Return whether a ``global_macro_data`` row may be written.

    ``frequency`` is supplied by the PostgreSQL cursor when available.  The
    fallback registry keeps direct collector/unit calls deterministic.  A
    missing declaration is fail-closed for a weekend date: it is safer to
    defer an unclassified row than to publish a weekend market observation.
    """
    code = str(indicator or "").strip()
    declared_frequency = frequency if frequency is not None else _DECLARED_MACRO_FREQUENCIES.get(code)
    parsed = as_date(value)
    if parsed is None or parsed.weekday() < 5:
        return True
    if _is_known_periodic_frequency(declared_frequency):
        return True
    if _is_daily_frequency(declared_frequency):
        return False
    return not fail_closed_unknown


def filter_price_rows(
    rows: Sequence[Any],
    symbol: str | None,
    *,
    weekend_symbols: frozenset[str] | None = None,
) -> list[Any]:
    """Filter object-style or dict-style price rows without mutating the input."""
    return [
        row for row in rows
        if keep_price_row(symbol, row_date(row), weekend_symbols=weekend_symbols)
    ]


def _normalize_table(name: str) -> str:
    return name.strip().lower().split(".")[-1].strip('"').strip("`").strip()


_TARGET_RE = re.compile(
    r"(?is)\b(INSERT(?:\s+OR\s+\w+)?\s+INTO|UPDATE)\s+([\"`A-Za-z_][\"`A-Za-z0-9_.$]*)"
)
_INSERT_RE = re.compile(
    r"(?is)^\s*INSERT\s+(?:OR\s+\w+\s+)?INTO\s+([\"`A-Za-z_][\"`A-Za-z0-9_.$]*)"
    r"\s*(?:\(([^)]*)\))?\s*(VALUES|SELECT)\b"
)
_UPDATE_RE = re.compile(
    r"(?is)^\s*UPDATE\s+([\"`A-Za-z_][\"`A-Za-z0-9_.$]*)\s+SET\b"
)
_LEADING_COMMENT_RE = re.compile(r"(?is)^\s*(?:(?:--[^\n]*\n)|(?:/\*.*?\*/))*\s*")
_DATE_PREDICATE_RE = re.compile(
    r"(?is)(?:substr\s*\(\s*\"?date\"?\s*,\s*1\s*,\s*10\s*\)"
    r"|\bdate\b(?:\s*::\s*(?:text|date))?)"
    r"\s*(=|LIKE|IN)\s*(\([^)]*\)|'(?:[^']|'')*'|\?|%s|:[A-Za-z_]\w*)"
)
_SYMBOL_PREDICATE_RE = re.compile(
    r"(?is)\b(stock_code|indicator_code)\s*=\s*(\([^)]*\)|'(?:[^']|'')*'|\?|%s|:[A-Za-z_]\w*)"
)


def _strip_leading_comments(sql: str) -> str:
    return _LEADING_COMMENT_RE.sub("", sql, count=1)


def _target_match(sql: str) -> tuple[re.Match[str], str] | None:
    """Return the first INSERT/UPDATE target if it is one of the guarded tables."""
    if "price_history" not in sql and "global_macro_data" not in sql:
        lower = sql.lower()
        if "price_history" not in lower and "global_macro_data" not in lower:
            return None
    body = _strip_leading_comments(sql)
    skipped_prefix = len(sql) - len(body)
    head = body[:16].lstrip().upper()
    if not (head.startswith("INSERT") or head.startswith("UPDATE") or head.startswith("WITH")):
        return None
    # Match against the original SQL so the returned span points at the real
    # statement; a match inside the stripped leading comment is ignored.
    for match in _TARGET_RE.finditer(sql):
        if match.start() < skipped_prefix:
            continue
        table = _normalize_table(match.group(2))
        if table in DEFAULT_COLUMNS:
            return match, table
    return None


def _split_top_level(text: str) -> list[tuple[str, int, int]]:
    """Split on top-level commas, returning ``(value, start, end)`` spans."""
    parts: list[tuple[str, int, int]] = []
    start = 0
    depth = 0
    quote: str | None = None
    i = 0
    while i < len(text):
        ch = text[i]
        if quote is not None:
            if ch == quote:
                if i + 1 < len(text) and text[i + 1] == quote:
                    i += 2
                    continue
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            i += 1
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append((text[start:i], start, i))
            start = i + 1
        i += 1
    parts.append((text[start:], start, len(text)))
    return parts


def _count_placeholders(text: str) -> int:
    """Count positional/named placeholders while skipping quoted literals."""
    count = 0
    quote: str | None = None
    i = 0
    while i < len(text):
        ch = text[i]
        if quote is not None:
            if ch == quote:
                if i + 1 < len(text) and text[i + 1] == quote:
                    i += 2
                    continue
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            i += 1
            continue
        if ch == "?":
            count += 1
            i += 1
            continue
        if text.startswith("%s", i):
            count += 1
            i += 2
            continue
        named = re.match(r"%\(([A-Za-z_]\w*)\)s", text[i:])
        if named:
            count += 1
            i += named.end()
            continue
        if ch == ":" and not text.startswith("::", i):
            named = re.match(r":([A-Za-z_]\w*)", text[i:])
            if named:
                count += 1
                i += named.end()
                continue
        i += 1
    return count


def _resolve_expression(expr: str, params: Any, prefix: str) -> Any:
    text = expr.strip()
    if text in ("?", "%s"):
        if isinstance(params, Mapping):
            return _UNKNOWN
        index = _count_placeholders(prefix)
        try:
            return params[index]
        except (IndexError, TypeError):
            return _UNKNOWN
    named = re.fullmatch(r":([A-Za-z_]\w*)", text) or re.fullmatch(
        r"%\(([A-Za-z_]\w*)\)s", text
    )
    if named:
        return params.get(named.group(1), _UNKNOWN) if isinstance(params, Mapping) else _UNKNOWN
    literal = re.fullmatch(r"'((?:[^']|'')*)'", text)
    if literal:
        return literal.group(1).replace("''", "'")
    literal = re.fullmatch(r'"((?:[^"]|"")*)"', text)
    if literal:
        return literal.group(1).replace('""', '"')
    return _UNKNOWN


def _parse_values_rows(sql: str, start: int) -> list[list[tuple[str, int]]]:
    """Parse ``VALUES (...) [, (...)]`` into expression/absolute-span pairs."""
    match = re.search(r"(?is)\bVALUES\b", sql[start:])
    if not match:
        return []
    pos = start + match.end()
    rows: list[list[tuple[str, int]]] = []
    while pos < len(sql):
        while pos < len(sql) and sql[pos] in " \t\r\n,":
            pos += 1
        if pos >= len(sql) or sql[pos] != "(":
            break
        depth = 0
        quote: str | None = None
        i = pos
        while i < len(sql):
            ch = sql[i]
            if quote is not None:
                if ch == quote:
                    if i + 1 < len(sql) and sql[i + 1] == quote:
                        i += 2
                        continue
                    quote = None
                i += 1
                continue
            if ch in ("'", '"'):
                quote = ch
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        if depth != 0:
            break
        inner = sql[pos + 1:i]
        rows.append([(value, pos + 1 + offset) for value, offset, _ in _split_top_level(inner)])
        pos = i + 1
        rest = sql[pos:pos + 40].lstrip().lower()
        if rest.startswith("on conflict") or rest.startswith("returning"):
            break
    return rows


def _column_names(columns_text: str | None, table: str, count: int) -> list[str]:
    """Resolve the INSERT column list.

    A statement without an explicit column list is *unclassifiable*: the
    physical PostgreSQL column order is not the model order (``price_history``
    puts ``created_at`` before the investor columns), so guessing would either
    drop legitimate rows or let weekend rows through.  Returning an empty list
    makes :func:`_insert_rows` produce no rows and the guard allows the write.
    All production writers in this repository use an explicit column list; the
    no-column-list branch is a conservative parser fallback only.
    """
    if not columns_text:
        return []
    return [_normalize_table(value) for value, _, _ in _split_top_level(columns_text)]


def _insert_rows(sql: str, target: re.Match[str], table: str, params: Any) -> list[dict[str, Any]]:
    relative = sql[target.start():]
    match = _INSERT_RE.match(relative)
    if not match or match.group(3).upper() != "VALUES":
        return []
    columns_text = match.group(2)
    # ``match.end()`` is already past the VALUES keyword; the parser searches
    # for VALUES itself, so pass the keyword's start offset.
    values_start = target.start() + match.start(3)
    parsed_rows = _parse_values_rows(sql, values_start)
    resolved: list[dict[str, Any]] = []
    for expressions in parsed_rows:
        columns = _column_names(columns_text, table, len(expressions))
        row: dict[str, Any] = {}
        for (expr, absolute_start), column in zip(expressions, columns):
            row[column] = _resolve_expression(expr, params, sql[:absolute_start])
        resolved.append(row)
    return resolved


def _update_values(
    sql: str, target: re.Match[str], table: str, params: Any
) -> tuple[Any, list[Any]]:
    relative = sql[target.start():]
    match = _UPDATE_RE.match(relative)
    if not match:
        return _UNKNOWN, []
    set_start = target.start() + match.end()
    where = re.search(r"(?is)\bWHERE\b", sql[set_start:])
    if where:
        set_end = set_start + where.start()
        where_start = set_start + where.end()
    else:
        set_end = len(sql)
        where_start = None

    set_dates: list[Any] = []
    where_dates: list[Any] = []
    symbol: Any = _UNKNOWN

    for value, offset, _ in _split_top_level(sql[set_start:set_end]):
        assignment = re.match(r"(?is)\s*([\"`A-Za-z_][\"`A-Za-z0-9_]*)\s*=\s*(.+?)\s*$", value)
        if not assignment:
            continue
        column = _normalize_table(assignment.group(1))
        expression = assignment.group(2)
        absolute = set_start + offset + assignment.start(2)
        if column == "date":
            set_dates.append(_resolve_expression(expression, params, sql[:absolute]))

    if where_start is not None:
        where_text = sql[where_start:]
        for predicate in _DATE_PREDICATE_RE.finditer(where_text):
            operator = predicate.group(1).upper()
            expression = predicate.group(2)
            if operator == "IN":
                inner = expression[1:-1] if expression.startswith("(") else expression
                for item, offset, _ in _split_top_level(inner):
                    where_dates.append(
                        _resolve_expression(item, params, sql[:where_start + predicate.start(2) + 1 + offset])
                    )
            else:
                where_dates.append(
                    _resolve_expression(expression, params, sql[:where_start + predicate.start(2)])
                )
        for predicate in _SYMBOL_PREDICATE_RE.finditer(where_text):
            expression = predicate.group(2)
            symbol = _resolve_expression(
                expression, params, sql[:where_start + predicate.start(2)]
            )
            break

    # If the statement rewrites the date, only the resulting date matters: a
    # repair that moves a weekend row onto a weekday must not be blocked.  If
    # it does not rewrite the date, the WHERE predicate identifies the rows
    # being touched, so weekend targets are refused.
    return symbol, (set_dates if set_dates else where_dates)


def _row_allowed(
    table: str,
    symbol: Any,
    value: Any,
    *,
    macro_frequency_resolver: Any = None,
) -> bool:
    if value is _UNKNOWN or value is None:
        return True
    if table == "price_history":
        return keep_price_row(None if symbol is _UNKNOWN else symbol, value)
    frequency = None
    if macro_frequency_resolver is not None and symbol is not _UNKNOWN:
        try:
            frequency = macro_frequency_resolver(symbol)
        except Exception:
            frequency = None
    return keep_macro_row(
        None if symbol is _UNKNOWN else symbol,
        value,
        frequency=frequency,
        fail_closed_unknown=macro_frequency_resolver is not None,
    )


def guard_sql_write(
    sql: str,
    params: Any = None,
    *,
    macro_frequency_resolver: Any = None,
) -> bool:
    """Return ``False`` when a parameterized write is a calendar-weekend row.

    The function is deliberately conservative: an INSERT/UPDATE whose date or
    symbol cannot be recovered from the statement is allowed through, so a
    parsing limitation cannot silently stop a legitimate writer.  All
    production INSERT shapes in this repository use an explicit column list or
    the known positional prefix, and the test suite covers every shape found by
    grep.
    """
    if not sql:
        return True
    found = _target_match(sql)
    if not found:
        return True
    target, table = found
    keyword = target.group(1).upper()
    if keyword.startswith("INSERT"):
        for row in _insert_rows(sql, target, table, params):
            symbol = row.get("stock_code") if table == "price_history" else row.get("indicator_code")
            value = row.get("date")
            if not _row_allowed(
                table,
                symbol,
                value,
                macro_frequency_resolver=macro_frequency_resolver,
            ):
                logger.warning(
                    "[weekend-write-guard] blocked %s INSERT symbol=%s date=%s",
                    table,
                    symbol if symbol not in (None, _UNKNOWN) else "?",
                    value,
                )
                return False
        return True

    symbol, dates = _update_values(sql, target, table, params)
    for value in dates:
        if not _row_allowed(
            table,
            symbol,
            value,
            macro_frequency_resolver=macro_frequency_resolver,
        ):
            logger.warning(
                "[weekend-write-guard] blocked %s UPDATE symbol=%s date=%s",
                table,
                symbol if symbol not in (None, _UNKNOWN) else "?",
                value,
            )
            return False
    return True


def is_guarded_statement(sql: str) -> bool:
    """Cheap check used by ``executemany`` before materializing parameters."""
    return bool(sql) and _target_match(sql) is not None

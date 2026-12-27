"""BT-FIX P1-6 survivorship contract.

This module is pure apart from the explicit read-only DB loader.  It is used by
the rebase run-set only; legacy backtests keep their historical behavior.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any, Iterable, Mapping
from btfix_runsets import ALLOWED_PREFIXES, is_allowed

REBASE_PREFIX = ALLOWED_PREFIXES[0]
CONTRACT_VERSION = "btfix-p1-6-v2"


class UnknownTerminalState(ValueError):
    """The engine cannot safely decide how a position leaves the universe."""


@dataclass(frozen=True)
class DelistingEvent:
    stock_code: str
    event_date: str | None
    terminal_state: str
    source: str
    source_record: str
    stable_id: str | None = None
    successor_stock_code: str | None = None
    outcome_type: str | None = None
    exchange_ratio: float | None = None
    cash_per_share: float | None = None
    declared_haircut: float | None = None
    event_kind: str = "delisting"
    krx_event_date: str | None = None
    outcome_event_date: str | None = None
    date_conflict: bool = False

    def __post_init__(self) -> None:
        if not self.stock_code or not self.source or not self.source_record:
            raise ValueError("a delisting event requires stock_code, source and source_record")

    def payload(self) -> dict[str, Any]:
        return asdict(self)


def enabled(run_set_id: str | None) -> bool:
    return is_allowed(run_set_id)


def enforce(run_set_id: str | None, requested: bool | None) -> bool:
    """Make survivorship handling mandatory for the rebase run-set only."""
    if not enabled(run_set_id):
        if requested is True:
            raise ValueError("BT-FIX P1-6 requires an approved BT-FIX run_set_id")
        return False
    if requested is False:
        raise ValueError("BT-FIX P1-6 is mandatory for an approved BT-FIX run_set")
    return True


def _text(value: Any) -> str | None:
    value = str(value or "").strip()
    return value[:10] if value else None


def load_events(conn, stock_codes: Iterable[str], start_date: str, end_date: str,
                *, as_of_date: str | None = None) -> dict[str, DelistingEvent]:
    """Load terminal evidence without writing or inferring from price gaps.

    ``krx_security_reference.effective_to`` is the authoritative event date
    when it is sourced from the KRX delisting reference.  Confirmed outcome
    rows enrich the event and provide an explicit successor/cash record.
    """
    codes = sorted({str(code) for code in stock_codes if code})
    if not codes:
        return {}
    ph = ",".join("?" for _ in codes)
    cutoff = min(_text(end_date) or end_date, _text(as_of_date) or end_date)
    events: dict[str, DelistingEvent] = {}
    # The legacy tables do not have an issuer-id column.  ISIN is the only
    # stable identity already present in the live read path, so use the
    # successor's ISIN for a merger/exchange when the retired code has no
    # current stock_universe row.  Never manufacture an identity from a name.
    isin_by_code: dict[str, str] = {}
    try:
        for code, isin in conn.execute(
            "SELECT stock_code, isin_code FROM stock_universe "
            "WHERE isin_code IS NOT NULL AND TRIM(isin_code) <> ''"
        ).fetchall():
            isin_by_code[str(code)] = str(isin).strip()
    except Exception:
        # Small SQLite fixtures and older snapshots may not carry stock_universe.
        pass
    rows = conn.execute(
        f"""SELECT stock_code, effective_to, source, source_note
              FROM krx_security_reference
             WHERE stock_code IN ({ph})
               AND effective_to <> ''
               AND effective_to <= ?
               AND source = 'FinanceDataReader:KRX-DELISTING'""",
        codes + [cutoff],
    ).fetchall()
    for code, event_date, source, note in rows:
        event_day = _text(event_date)
        if event_day:
            events[str(code)] = DelistingEvent(
                stock_code=str(code), event_date=event_day,
                terminal_state="delisted", source=str(source),
                source_record=f"krx_security_reference:{code}:{event_day}",
                stable_id=(f"isin:{isin_by_code[str(code)]}"
                           if str(code) in isin_by_code else None),
                krx_event_date=event_day,
            )
    outcome_rows = conn.execute(
        f"""SELECT stock_code, event_date, outcome_type, successor_stock_code,
                       exchange_ratio, successor_reference_date, cash_per_share
                  FROM delisting_outcomes
                 WHERE stock_code IN ({ph}) AND status='confirmed'
                   AND (event_date IS NULL OR event_date <= ?)""",
        codes + [cutoff],
    ).fetchall()
    for code, outcome_day, kind, successor, ratio, successor_day, cash in outcome_rows:
        code = str(code)
        event_day = _text(outcome_day)
        prior = events.get(code)
        stable_id = (
            f"isin:{isin_by_code.get(code)}" if isin_by_code.get(code)
            else (f"isin:{isin_by_code.get(str(successor))}" if successor and isin_by_code.get(str(successor)) else None)
        )
        if prior is None:
            # An outcome without a dated terminal event is not enough to make
            # a held position executable; retain it as an explicitly unknown
            # event so the engine fails closed rather than inventing a date.
            events[code] = DelistingEvent(
                stock_code=code, event_date=event_day, terminal_state=(
                    "delisted_for_cause" if str(kind or "") in {
                        "delisted_for_cause", "delisting_for_cause"
                    } else ("delisted" if event_day else "unknown")
                ),
                source="delisting_outcomes", source_record=f"delisting_outcomes:{code}",
                stable_id=stable_id,
                successor_stock_code=str(successor) if successor else None,
                outcome_type=str(kind) if kind else None,
                exchange_ratio=float(ratio) if ratio is not None else None,
                cash_per_share=float(cash) if cash is not None else None,
                declared_haircut=None,
                outcome_event_date=event_day,
            )
        else:
            date_conflict = bool(event_day and prior.event_date and event_day != prior.event_date)
            events[code] = DelistingEvent(
                **{**prior.payload(), "event_date": event_day or prior.event_date,
                   "terminal_state": (
                       "delisted_for_cause" if str(kind or "") in {
                           "delisted_for_cause", "delisting_for_cause"
                       } else prior.terminal_state
                   ),
                   "successor_stock_code": str(successor) if successor else None,
                   "outcome_type": str(kind) if kind else None,
                   "exchange_ratio": float(ratio) if ratio is not None else None,
                   "cash_per_share": float(cash) if cash is not None else None,
                   "declared_haircut": prior.declared_haircut,
                   "stable_id": prior.stable_id or stable_id,
                   "krx_event_date": prior.krx_event_date or prior.event_date,
                   "outcome_event_date": event_day,
                   "date_conflict": date_conflict}
            )
            # KRX's official delisting date is authoritative when both sources
            # exist.  Keep the outcome date and conflict as provenance.
            if prior.krx_event_date:
                events[code] = DelistingEvent(
                    **{**events[code].payload(), "event_date": prior.krx_event_date}
                )
    return events


def terminal_exit(event: DelistingEvent, *, last_traded_price: float | None,
                  declared_haircut: float | None = None,
                  reference_price: float | None = None) -> tuple[float, str]:
    """Return the terminal price, refusing an undated or invented exit."""
    if not event.event_date:
        raise UnknownTerminalState(f"{event.stock_code}: delisting date is unknown")
    if last_traded_price is not None and float(last_traded_price) > 0:
        return float(last_traded_price), "last_traded_price"
    if event.outcome_type in {"cash_buyout", "share_exchange"}:
        if event.cash_per_share is not None and event.cash_per_share > 0:
            return float(event.cash_per_share), "declared_cash_outcome"
    if (declared_haircut is not None
            and event.terminal_state in {"delisted_for_cause", "delisting_for_cause"}
            and reference_price is not None and float(reference_price) > 0
            and 0 <= float(declared_haircut) <= 1):
        return float(reference_price) * (1.0 - float(declared_haircut)), "declared_cause_haircut"
    raise UnknownTerminalState(f"{event.stock_code}: no executable terminal price")


def load_late_terminal_events(conn, last_bar_by_code: Mapping[str, str],
                              *, grace_days: int = 10) -> dict[str, DelistingEvent]:
    """Find delisting evidence that lands just after a stock's last traded bar.

    A KRX delisting is recorded with an *effective* date that can fall on the
    first non-trading day after the last trade (``effective_to`` = last covered
    day, or the next calendar day in the FDR mirror).  ``load_events`` only
    accepts events dated on or before the backtest end, so a name whose tape
    stops two trading days before period end had no event inside the window and
    the engine raised ``UnknownTerminalState`` even though the evidence exists.

    This loader is deliberately tied to the observed tape: an event is accepted
    only when its date is within ``grace_days`` of that stock's last bar.
    Anything further away is not evidence about why the tape stopped, so the
    caller still fails closed.  ``KRX_OPEN_API_DAILY_HISTORY`` is the
    authoritative date; the FinanceDataReader delisting date is retained as
    provenance.
    """
    codes = sorted({str(code) for code, day in last_bar_by_code.items() if code and day})
    if not codes:
        return {}
    ph = ",".join("?" for _ in codes)
    events: dict[str, DelistingEvent] = {}
    try:
        rows = conn.execute(
            f"""SELECT stock_code, effective_to, source
                  FROM krx_security_reference
                 WHERE stock_code IN ({ph})
                   AND effective_to <> ''""",
            tuple(codes),
        ).fetchall()
    except Exception:
        return {}
    by_code: dict[str, list[tuple[str, str]]] = {}
    for record in rows:
        code = str(record[0])
        day = _text(record[1])
        if day:
            by_code.setdefault(code, []).append((day, str(record[2] or "")))
    for code, records in by_code.items():
        last_bar = _text(last_bar_by_code.get(code))
        if not last_bar:
            continue
        in_grace = [(day, source) for day, source in records
                    if abs(_day_gap(last_bar, day)) <= int(grace_days)]
        if not in_grace:
            continue
        official = sorted((day, source) for day, source in in_grace
                          if source.startswith("KRX_OPEN_API"))
        mirror = sorted((day, source) for day, source in in_grace
                        if source == "FinanceDataReader:KRX-DELISTING")
        chosen = official[0] if official else mirror[0]
        events[code] = DelistingEvent(
            stock_code=code, event_date=chosen[0], terminal_state="delisted",
            source=chosen[1],
            source_record=f"krx_security_reference:{code}:{chosen[0]}:{chosen[1]}",
            krx_event_date=(official[0][0] if official else None),
            outcome_event_date=(mirror[0][0] if mirror else None),
            date_conflict=bool(official and mirror and official[0][0] != mirror[0][0]),
        )
    return events


def _day_gap(left: str, right: str) -> int:
    """Signed calendar-day gap ``right - left`` for ISO dates."""
    from datetime import date as _date
    try:
        return (_date.fromisoformat(right[:10]) - _date.fromisoformat(left[:10])).days
    except Exception:
        return 10 ** 6


def terminal_index(event: DelistingEvent, dates: list[str], volumes: list[float]) -> int:
    """Return the last genuinely traded bar on or before the event date."""
    if not event.event_date:
        raise UnknownTerminalState(f"{event.stock_code}: delisting date is unknown")
    candidates = [
        i for i, (day, volume) in enumerate(zip(dates, volumes))
        if _text(day) and _text(day) <= event.event_date and float(volume or 0) > 0
    ]
    if candidates:
        return candidates[-1]
    # A cause-delisting haircut is explicitly allowed to use the last known
    # close when no positive-volume bar exists.  The caller records the basis;
    # ordinary delistings still fail closed without an executable traded bar.
    if event.terminal_state in {"delisted_for_cause", "delisting_for_cause"}:
        known_close = [i for i, day in enumerate(dates)
                       if _text(day) and _text(day) <= event.event_date]
        if known_close:
            return known_close[-1]
    raise UnknownTerminalState(f"{event.stock_code}: no executable terminal price")
    return candidates[-1]


def event_is_due(event: DelistingEvent, day: str) -> bool:
    """Whether a dated event must be applied on this simulation day.

    The engine calls this before requiring a stock bar for ``day``.  That is
    important for stale post-event rows: a missing event-day bar must not let
    a held position survive until period-end cleanup.
    """
    return bool(event.event_date and _text(day) and _text(day) >= event.event_date)


def load_restriction_events(conn, stock_codes: Iterable[str], start_date: str,
                            end_date: str, *, as_of_date: str | None = None) -> list[DelistingEvent]:
    """Enumerate dated suspension/administrative intervals from the DB.

    These are not terminal events and therefore do not force a terminal exit.
    They are nevertheless part of the survivorship denominator and a missing
    interval boundary blocks promotion instead of silently dropping a cohort.
    """
    codes = sorted({str(code) for code in stock_codes if code})
    if not codes:
        return []
    cutoff = min(_text(end_date) or end_date, _text(as_of_date) or end_date)
    ph = ",".join("?" for _ in codes)
    try:
        rows = conn.execute(
            f"""SELECT stock_code, effective_from, effective_to, is_tradable,
                              security_type, interval_quality
                         FROM security_master_history
                        WHERE stock_code IN ({ph})
                          AND (effective_from IS NULL OR effective_from <= ?)
                          AND (effective_to IS NULL OR effective_to >= ?)
                          AND (COALESCE(is_tradable, 1) = 0
                               OR lower(COALESCE(security_type, '')) LIKE '%관리%'
                               OR lower(COALESCE(security_type, '')) LIKE '%administr%'
                               OR lower(COALESCE(interval_quality, '')) LIKE '%관리%'
                               OR lower(COALESCE(interval_quality, '')) LIKE '%administr%')""",
            codes + [cutoff, _text(start_date) or start_date],
        ).fetchall()
    except Exception:
        return []
    out: list[DelistingEvent] = []
    for code, effective_from, effective_to, is_tradable, security_type, quality in rows:
        kind_text = f"{security_type or ''} {quality or ''}".lower()
        kind = "administrative" if ("관리" in kind_text or "administr" in kind_text) else "suspension"
        day = _text(effective_from)
        out.append(DelistingEvent(
            stock_code=str(code), event_date=day, terminal_state=kind,
            source="security_master_history",
            source_record=f"security_master_history:{code}:{effective_from}:{effective_to or ''}",
            event_kind=kind,
        ))
    return out


def stable_identity(event: DelistingEvent) -> str:
    """Use an explicit stable identity, otherwise the original code."""
    return str(event.stable_id or event.stock_code)


def link_successor_identity(events: Mapping[str, DelistingEvent]) -> dict[str, str]:
    identities = {code: stable_identity(event) for code, event in events.items()}
    for event in events.values():
        if event.successor_stock_code and event.outcome_type in {"share_exchange", "merger"}:
            identities[event.successor_stock_code] = stable_identity(event)
    return identities


def _trade_is_affected(trade: Mapping[str, Any], events: Mapping[str, DelistingEvent],
                       identity_map: Mapping[str, str]) -> bool:
    code = str(trade.get("stock_code") or "")
    event = events.get(code)
    mapped = identity_map.get(code) or trade.get("stable_identity")
    if event is None and mapped:
        event = next((item for item in events.values()
                      if stable_identity(item) == str(mapped)), None)
    event_day = _text(event.event_date) if event is not None else None
    entry_day = _text(trade.get("entry_date"))
    exit_day = _text(trade.get("exit_date"))
    terminal_event_day = _text(trade.get("terminal_event_date"))
    # A completed trade before the event is not affected.  This also applies
    # to successor-code trades matched through stable identity: identity
    # linkage must not turn every trade for that issuer into an affected one.
    if not (event_day and entry_day):
        return False
    if entry_day > event_day:
        return False
    # A forced terminal exit is deliberately recorded on the last traded bar,
    # which can precede the event date.  Its explicit event-date provenance is
    # the authoritative evidence that the position was open at the event.
    if terminal_event_day == event_day or trade.get("delisted"):
        return True
    return bool(exit_day and event_day <= exit_day)


def _replay_trade_ledger(rows: list[Mapping[str, Any]], initial_capital: float,
                        slot_limit: int) -> dict[str, Any]:
    """Replay observed trades with cash and slot constraints.

    This is a counterfactual over the observed selection stream: it respects
    entry cash and overlapping slots, but cannot invent replacement candidates
    that were not present in the immutable trade artifact.
    """
    cash = float(initial_capital or 0)
    active: list[tuple[str, float, float, float]] = []
    accepted = 0
    for trade in sorted(rows, key=lambda t: (_text(t.get("entry_date")) or "", _text(t.get("exit_date")) or "")):
        entry = _text(trade.get("entry_date")) or ""
        exit_day = _text(trade.get("exit_date")) or entry
        still_active = []
        for active_exit_day, _entry, cost, profit in active:
            if active_exit_day <= entry:
                cash += cost + profit
            else:
                still_active.append((active_exit_day, _entry, cost, profit))
        active = still_active
        if trade.get("cost") is not None:
            cost = float(trade.get("cost") or 0)
        else:
            cost = float(trade.get("entry_price", 0) or 0) * float(trade.get("qty") or 0)
        if cost <= 0 or len(active) >= max(1, slot_limit) or cost > cash:
            continue
        cash -= cost
        active.append((exit_day, entry, cost, float(trade.get("profit_amt") or 0)))
        accepted += 1
    for _exit_day, _entry, cost, profit in active:
        cash += cost + profit
    return {"accepted_trade_count": accepted, "ending_cash": round(cash, 8),
            "return_pct": round((cash / initial_capital - 1) * 100, 4) if initial_capital else None}


def survivorship_report(trades: Iterable[Mapping[str, Any]], events: Mapping[str, DelistingEvent],
                        initial_capital: float,
                        identity_map: Mapping[str, str] | None = None,
                        restriction_events: Iterable[DelistingEvent] | None = None) -> dict[str, Any]:
    rows = list(trades)
    identity_map = dict(identity_map or link_successor_identity(events))
    affected = [t for t in rows if _trade_is_affected(t, events, identity_map)]
    denom = float(initial_capital or 0)
    # Preserve the maximum observed concurrent position count in both legs.
    # This models slot pressure without pretending that replacement candidates
    # are available in a trade-only artifact.
    slot_limit = 1
    for row in rows:
        entry = _text(row.get("entry_date")) or ""
        concurrent = sum(
            1 for other in rows
            if (_text(other.get("entry_date")) or "") <= entry <= (_text(other.get("exit_date")) or "")
        )
        slot_limit = max(slot_limit, concurrent)
    with_replay = _replay_trade_ledger(rows, denom, slot_limit)
    without_replay = _replay_trade_ledger([t for t in rows if t not in affected], denom, slot_limit)
    restrictions = list(restriction_events or [])
    restriction_by_code = {e.stock_code: e for e in restrictions}
    restricted = [t for t in rows if _trade_is_affected(t, restriction_by_code, identity_map)]
    suspension_codes = sorted({e.stock_code for e in restrictions if e.event_kind == "suspension"})
    administrative_codes = sorted({e.stock_code for e in restrictions if e.event_kind == "administrative"})
    return {
        "trade_count": len(rows),
        "affected_trade_count": len(affected),
        "affected_stock_codes": sorted({str(t.get("stock_code")) for t in affected}),
        "affected_stable_identities": sorted({
            str(t.get("stable_identity") or (identity_map or {}).get(t.get("stock_code"), t.get("stock_code")))
            for t in affected
        }),
        "return_with_delisted_pct": with_replay["return_pct"],
        "return_without_delisted_pct": without_replay["return_pct"],
        "bias_magnitude_pct_points": round(
            with_replay["return_pct"] - without_replay["return_pct"], 4
        ) if with_replay["return_pct"] is not None and without_replay["return_pct"] is not None else None,
        "unknown_terminal_state_count": sum(1 for e in events.values() if not e.event_date),
        "restriction_cohort_count": len(restrictions),
        "suspension_stock_codes": suspension_codes,
        "administrative_stock_codes": administrative_codes,
        "restricted_trade_count": len(restricted),
        "unknown_restriction_date_count": sum(1 for e in restrictions if not e.event_date),
        "promotion_blocked": (
            any(not e.event_date for e in events.values())
            or any(not e.event_date for e in restrictions)
        ),
        "counterfactual_replay": {
            "method": "observed_trade_stream_cash_replay",
            "rerun_with_affected_names_excluded": True,
            "with_affected": with_replay,
            "without_affected": without_replay,
            "bias_magnitude_pct_points": round(
                (with_replay["return_pct"] - without_replay["return_pct"]), 4
            ) if with_replay["return_pct"] is not None and without_replay["return_pct"] is not None else None,
            "replacement_selection_available": False,
        },
    }

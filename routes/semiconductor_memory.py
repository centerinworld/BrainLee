"""Public read API for TrendForce DRAM/NAND spot prices."""
from __future__ import annotations

from typing import Iterable

from fastapi import APIRouter

from db_compat import connect_primary_db
from endpoint_swr_cache import endpoint_swr_cache
from memory_price_datacenter import build_datacenter_payload, history_gaps
from memory_price_items import canonical_memory_item

MAX_HISTORY_POINTS = 800

# Stable display order for the rows users use as data-center/server proxies.
# These are display metadata only; the underlying observations and values are
# unchanged and the fields are additive to the existing API contract.
REPRESENTATIVE_ITEMS = (
    "DDR5 RDIMM 32GB 4800/5600",
    "DDR5 16Gb (2Gx8) 4800/5600",
    "DDR5 16Gb (2Gx8) eTT",
    "DDR4 16Gb (2Gx8) 3200",
    "MLC 64Gb",
    "TLC 512Gb",
    "TLC 256Gb",
)
_REPRESENTATIVE_ORDER = {item: index for index, item in enumerate(REPRESENTATIVE_ITEMS)}


def _bounded_history(rows: list[dict], *, limit: int = MAX_HISTORY_POINTS) -> list[dict]:
    """Keep recent daily points; evenly downsample only if a caller exceeds the cap."""
    if len(rows) <= limit:
        return rows
    step = (len(rows) - 1) / float(limit - 1)
    indexes = sorted({round(index * step) for index in range(limit)})
    return [rows[index] for index in indexes]

router = APIRouter()


def _is_missing_relation_error(exc: Exception) -> bool:
    code = str(getattr(exc, "pgcode", "") or "")
    message = str(exc).lower()
    return code == "42p01" or "no such table" in message or "relation" in message and "does not exist" in message


def _is_missing_column_error(exc: Exception) -> bool:
    code = str(getattr(exc, "pgcode", "") or "")
    message = str(exc).lower()
    return code == "42703" or "no such column" in message or "column" in message and "does not exist" in message


def _as_text(value) -> str | None:
    return None if value is None else str(value)[:10]


def _proxy_rows(rows: Iterable[dict]) -> list[dict]:
    return [
        {"date": _as_text(row.get("date")), "value": row.get("value")}
        for row in rows
        if row.get("date") is not None and row.get("value") is not None
    ]


def _item_section(item: str) -> tuple[bool, int | None, str]:
    order = _REPRESENTATIVE_ORDER.get(item)
    if order is None:
        return False, None, "other"
    return True, order, "representative"


def build_memory_price_payload(
    snapshot_rows: Iterable[dict],
    *,
    dram_export_unit: Iterable[dict] = (),
    memory_export_unit: Iterable[dict] = (),
    datacenter_observed_rows: Iterable[dict] | None = None,
    reference_rows: Iterable[dict] = (),
) -> dict:
    """Shape snapshots into the stable API envelope.

    Kept pure so fixture-based tests can validate history and fallback notes
    without importing FastAPI or opening the primary database.
    """
    snapshot_rows = list(snapshot_rows)
    grouped: dict[tuple[str, str], list[dict]] = {}
    for row in snapshot_rows:
        market = str(row.get("market") or "").lower()
        item = canonical_memory_item(str(row.get("item") or "").strip(), market=market, segment=row.get("segment"))
        if market not in {"dram", "nand"} or not item:
            continue
        grouped.setdefault((market, item), []).append(dict(row))

    shaped: dict[str, list[dict]] = {"dram": [], "nand": []}
    first_dates: list[str] = []
    latest_dates: list[str] = []
    for (market, item), rows in sorted(
        grouped.items(),
        key=lambda pair: (_item_section(pair[0][1])[0] is False,
                          _item_section(pair[0][1])[1] if _item_section(pair[0][1])[1] is not None else 999,
                          pair[0][0], pair[0][1]),
    ):
        rows.sort(key=lambda row: _as_text(row.get("price_date")) or "")
        all_history = [
            {"date": _as_text(row.get("price_date")), "value": row.get("session_avg")}
            for row in rows
            if row.get("price_date") is not None and row.get("session_avg") is not None
        ]
        history = _bounded_history(all_history)
        if not history:
            continue
        observed_history = [{"date": point["date"]} for point in all_history]
        gaps = history_gaps(observed_history, date_key="date", cadence_days=1)
        latest = rows[-1]
        first_date = history[0]["date"]
        history_points = len(history)
        observation_count = len(all_history)
        representative, representative_order, section = _item_section(item)
        note = None
        if history_points < 5:
            note = f"일별 스냅샷을 {first_date} 부터 누적 중"
            first_dates.append(first_date)
        latest_date = _as_text(latest.get("price_date"))
        if latest_date:
            latest_dates.append(latest_date)
        shaped[market].append({
            "item": item,
            "market": market,
            "price": latest.get("session_avg"),
            "change_pct": latest.get("session_change_pct"),
            "high": latest.get("daily_high"),
            "low": latest.get("daily_low"),
            "history": history,
            "history_points": history_points,
            "observation_count": observation_count,
            "representative": representative,
            "representative_order": representative_order,
            "section": section,
            "first_date": first_date,
            "source_url": latest.get("source_url"),
            "source": str(latest.get("source") or "unknown"),
            "history_note": note,
            "cadence_days": 1,
            "gaps": gaps,
            "max_gap_days": max((gap["days_apart"] for gap in gaps), default=0),
            "history_gaps": gaps,
            "history_gap_count": len(gaps),
            "history_gap_days": max((gap["days_apart"] for gap in gaps), default=0),
            "sparse_history": bool(gaps),
        })

    top_history_note = None
    if first_dates:
        top_history_note = f"일별 스냅샷을 {min(first_dates)} 부터 누적 중"
    as_of = max(latest_dates) if latest_dates else None
    payload = {
        "as_of": as_of,
        "dram": shaped["dram"],
        "nand": shaped["nand"],
        "proxy": {
            "dram_export_unit": _proxy_rows(dram_export_unit),
            "memory_export_unit": _proxy_rows(memory_export_unit),
        },
        "source": "TrendForce DRAMeXchange spot",
        "history_note": top_history_note,
        "note": "현물 가격은 TrendForce DRAMeXchange 공개 표의 Session Average입니다. 무료 과거 이력은 제공되지 않아 수집 시점부터 일별 스냅샷을 누적합니다.",
    }
    if datacenter_observed_rows is not None or reference_rows:
        payload["datacenter"] = build_datacenter_payload(
            datacenter_observed_rows if datacenter_observed_rows is not None else snapshot_rows,
            reference_rows,
        )
    return payload


def _compute_memory_prices() -> dict:
    conn = connect_primary_db(timeout=10, readonly=True)
    try:
        # Read two years of daily history; the pure payload builder applies
        # the 800-point per-item cap and only downsamples beyond that.
        try:
            snapshot_result = conn.execute(
                """SELECT price_date, market, segment, item, daily_high, daily_low,
                          session_high, session_low, session_avg, session_change_pct, source_url,
                          source
                   FROM memory_price_daily
                   WHERE price_date >= CURRENT_DATE - INTERVAL '730 days'
                   ORDER BY market, item, price_date""",
            ).fetchall()
            snapshot_rows = [
                dict(zip(("price_date", "market", "segment", "item", "daily_high", "daily_low",
                          "session_high", "session_low", "session_avg", "session_change_pct",
                          "source_url", "source"), row))
                for row in snapshot_result
            ]
        except Exception as exc:
            if _is_missing_relation_error(exc):
                snapshot_rows = []
            elif _is_missing_column_error(exc):
                # W18 tables created before provenance was added remain
                # readable; only this known schema-compatibility case falls
                # back. Connection/permission/corruption errors propagate as
                # HTTP 500 and are never converted into cached empty data.
                try:
                    snapshot_result = conn.execute(
                        """SELECT price_date, market, segment, item, daily_high, daily_low,
                                  session_high, session_low, session_avg, session_change_pct, source_url
                           FROM memory_price_daily
                           ORDER BY market, item, price_date""",
                    ).fetchall()
                except Exception as fallback_exc:
                    if _is_missing_relation_error(fallback_exc):
                        snapshot_result = []
                    else:
                        raise
                snapshot_rows = [
                    dict(zip(("price_date", "market", "segment", "item", "daily_high", "daily_low",
                              "session_high", "session_low", "session_avg", "session_change_pct",
                              "source_url"), row))
                    for row in snapshot_result
                ]
                for row in snapshot_rows:
                    # Pre-provenance W18 rows are legacy/live observations,
                    # not archived Wayback captures. Keep the uncertainty
                    # explicit and never infer Wayback from the table shape.
                    row["source"] = "unknown"
            else:
                raise

        reference_rows = []
        try:
            reference_result = conn.execute(
                """SELECT reference_date, product, price, unit, kind, source_name,
                          source_url, publication_date, evidence_phrase, confidence, note,
                          superseded, display_default, qoq_low, qoq_high, band_source
                   FROM memory_price_reference
                   ORDER BY product, reference_date, source_name""",
            ).fetchall()
            reference_columns = ("date", "product", "price", "unit", "kind", "source_name",
                                 "source_url", "publication_date", "evidence_phrase", "confidence", "note",
                                 "superseded", "display_default", "qoq_low", "qoq_high", "band_source")
        except Exception as exc:
            if _is_missing_relation_error(exc):
                reference_result = []
                reference_columns = ()
            elif _is_missing_column_error(exc):
                reference_result = conn.execute(
                    """SELECT reference_date, product, price, unit, kind, source_name,
                              source_url, confidence, note
                       FROM memory_price_reference
                       ORDER BY product, reference_date, source_name""",
                ).fetchall()
                reference_columns = ("date", "product", "price", "unit", "kind", "source_name",
                                     "source_url", "confidence", "note")
            else:
                raise
        reference_rows = [dict(zip(reference_columns, row)) for row in reference_result]

        proxy_rows = {"MQ_DRAM_PROXY": [], "MQ_MEMORY_SEMI_UNIT_EXPORT": []}
        try:
            proxy_result = conn.execute(
                """SELECT indicator_code, date, value
                   FROM global_macro_data
                   WHERE indicator_code IN (?, ?) AND value IS NOT NULL
                   ORDER BY indicator_code, date""",
                tuple(proxy_rows),
            ).fetchall()
        except Exception as exc:
            if _is_missing_relation_error(exc):
                proxy_result = []
            else:
                raise
        for code, period, value in proxy_result:
            proxy_rows[code].append({"date": period, "value": value})
        payload = build_memory_price_payload(
            snapshot_rows,
            dram_export_unit=proxy_rows["MQ_DRAM_PROXY"],
            memory_export_unit=proxy_rows["MQ_MEMORY_SEMI_UNIT_EXPORT"],
        )
        payload["datacenter"] = build_datacenter_payload(snapshot_rows, reference_rows)
        return payload
    finally:
        conn.close()


@router.get("/memory-prices")
def get_memory_prices() -> dict:
    """Return spot rows, accumulated history, and long-term export proxies."""
    return endpoint_swr_cache.get(("semiconductor-memory-prices",), _compute_memory_prices, 300)

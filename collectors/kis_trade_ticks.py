"""Raw-first market-trade tick contract.

This module deliberately does not claim that the current KIS client can fetch
historical market ticks.  A transport is injected by the caller so a KIS or
Kiwoom adapter can be validated independently before collection is enabled.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable


SCHEMA_VERSION = "trade_ticks_v1"
SOURCE = "KIS_TRADE_TICK"
KIS_REALTIME_TR_ID = "H0STCNT0"
RAW_ROOT = Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/kis_trade_ticks")
REQUIRED_TICK_FIELDS = ("stock_code", "traded_at", "price", "quantity")


@dataclass(frozen=True)
class TradeTick:
    stock_code: str
    traded_at: str
    price: float
    quantity: float
    cumulative_volume: float | None = None
    cumulative_value: float | None = None
    side: str | None = None
    market_session: str = "REGULAR"
    source: str = SOURCE
    sequence: str | None = None


# KIS H0STCNT0 wire order.  MARKET_CLS_CODE was added by KIS for the
# KRX/NXT session distinction; unknown trailing fields are retained by the
# raw envelope and do not invalidate the normalized tick.
KIS_H0STCNT0_FIELDS = (
    "MKSC_SHRN_ISCD", "STCK_CNTG_HOUR", "STCK_PRPR", "PRDY_VRSS_SIGN",
    "PRDY_VRSS", "PRDY_CTRT", "WGHN_AVRG_STCK_PRC", "STCK_OPRC",
    "STCK_HGPR", "STCK_LWPR", "ASKP1", "BIDP1", "CNTG_VOL", "ACML_VOL",
    "ACML_TR_PBMN", "SELN_CNTG_CSNU", "SHNU_CNTG_CSNU", "NTBY_CNTG_CSNU",
    "CTTR", "SELN_CNTG_SMTN", "SHNU_CNTG_SMTN", "CCLD_DVSN", "SHNU_RATE",
    "PRDY_VOL_VRSS_ACML_VOL_RATE", "OPRC_HOUR", "OPRC_VRSS_PRPR_SIGN",
    "OPRC_VRSS_PRPR", "HGPR_HOUR", "HGPR_VRSS_PRPR_SIGN", "HGPR_VRSS_PRPR",
    "LWPR_HOUR", "LWPR_VRSS_PRPR_SIGN", "LWPR_VRSS_PRPR", "BSOP_DATE",
    "NEW_MKOP_CLS_CODE", "TRHT_YN", "ASKP_RSQN1", "BIDP_RSQN1",
    "TOTAL_ASKP_RSQN", "TOTAL_BIDP_RSQN", "VOL_TNRT",
    "PRDY_SMNS_HOUR_ACML_VOL", "PRDY_SMNS_HOUR_ACML_VOL_RATE",
    "HOUR_CLS_CODE", "MRKT_TRTM_CLS_CODE", "VI_STND_PRC", "MARKET_CLS_CODE",
)


def run_id_for_date(target_date: str, scope: str = "all") -> str:
    return f"kis_trade_ticks_{str(target_date).replace('-', '')}_{scope}"


def _first(row: dict[str, Any], *names: str) -> Any:
    for name in names:
        if name in row and row[name] not in (None, ""):
            return row[name]
    return None


def normalize_tick(row: dict[str, Any], stock_code: str, source: str = SOURCE) -> TradeTick | None:
    if not isinstance(row, dict):
        return None
    raw_time = _first(row, "traded_at", "trade_time", "stck_cntg_hour", "timestamp")
    price = _first(row, "price", "trade_price", "stck_prpr", "cntg_pric")
    quantity = _first(row, "quantity", "trade_quantity", "cntg_vol", "stck_cntg_vol")
    if raw_time in (None, "") or price in (None, "") or quantity in (None, ""):
        return None
    try:
        price_num = float(price)
        quantity_num = float(quantity)
    except (TypeError, ValueError):
        return None
    if price_num <= 0 or quantity_num <= 0:
        return None
    return TradeTick(
        stock_code=str(_first(row, "stock_code", "code", "item") or stock_code),
        traded_at=str(raw_time),
        price=price_num,
        quantity=quantity_num,
        cumulative_volume=_number(_first(row, "cumulative_volume", "acml_vol")),
        cumulative_value=_number(_first(row, "cumulative_value", "acml_tr_pbmn")),
        # Side is intentionally nullable.  Do not infer aggressor side from price.
        side=_side(_first(row, "side", "trade_side", "seln_bytn")),
        market_session=str(_first(row, "market_session", "session") or "REGULAR"),
        source=source,
        sequence=_text(_first(row, "sequence", "seq", "stck_cntg_seq")),
    )


def _number(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _text(value: Any) -> str | None:
    return None if value in (None, "") else str(value)


def _side(value: Any) -> str | None:
    if value in (None, ""):
        return None
    text = str(value).upper()
    return text if text in {"BUY", "SELL", "B", "S", "1", "2"} else "UNKNOWN"


def parse_kis_h0stcnt0_row(
    row: dict[str, Any] | list[Any] | tuple[Any, ...],
    *,
    trade_date: str,
    received_at: str | None = None,
) -> tuple[TradeTick | None, dict[str, Any]]:
    """Parse one official KIS H0STCNT0 row without inferring trade direction.

    KIS WebSocket frames are commonly pipe-delimited arrays.  Dict frames are
    accepted as well, which makes replay tests independent of the WebSocket
    library.  The full raw row must remain in the caller's gzip envelope.
    """
    raw: dict[str, Any]
    if isinstance(row, (list, tuple)):
        raw = {name: value for name, value in zip(KIS_H0STCNT0_FIELDS, row)}
    elif isinstance(row, dict):
        raw = dict(row)
    else:
        return None, {"error_code": "ROW_TYPE_INVALID"}
    code = str(raw.get("MKSC_SHRN_ISCD") or raw.get("stock_code") or "")
    hhmmss = str(raw.get("STCK_CNTG_HOUR") or raw.get("traded_at") or "")
    if len(hhmmss) == 6 and trade_date:
        traded_at = f"{trade_date}T{hhmmss[:2]}:{hhmmss[2:4]}:{hhmmss[4:6]}+09:00"
    else:
        traded_at = hhmmss
    normalized = {
        "stock_code": code,
        "traded_at": traded_at,
        "price": raw.get("STCK_PRPR") or raw.get("price"),
        "quantity": raw.get("CNTG_VOL") or raw.get("quantity"),
        "cumulative_volume": raw.get("ACML_VOL"),
        "cumulative_value": raw.get("ACML_TR_PBMN"),
        "market_session": raw.get("MARKET_CLS_CODE") or raw.get("market_session") or "UNKNOWN",
        "sequence": raw.get("sequence") or raw.get("STCK_CNTG_SEQ"),
    }
    tick = normalize_tick(normalized, code, source=KIS_REALTIME_TR_ID)
    if tick is None:
        return None, {"error_code": "TICK_FIELDS_INVALID", "raw": raw}
    return tick, {"raw": raw, "received_at": received_at or datetime.now(timezone.utc).isoformat()}


def classify_response(payload: Any) -> tuple[str, str, list[dict[str, Any]]]:
    """Separate transport/request failure from payload completeness."""
    if not isinstance(payload, dict):
        return "permanent_failure", "incomplete", []
    status = int(payload.get("_http_status") or 200)
    if payload.get("_auth_error") or status in {401, 403}:
        return "permanent_failure", "incomplete", []
    if payload.get("_request_failed") or status == 429 or status >= 500:
        return "retryable", "incomplete", []
    rows = payload.get("ticks") or payload.get("output") or payload.get("output1") or []
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, list) or not rows:
        return "success", "incomplete", []
    rows = [row for row in rows if isinstance(row, dict)]
    return "success", "complete" if rows else "incomplete", rows


def canonical_tick(tick: TradeTick) -> dict[str, Any]:
    return asdict(tick)


def tick_fingerprint(tick: TradeTick, raw_row: dict[str, Any] | None = None) -> str:
    """Fingerprint the normalized tick and raw row; sequence disambiguates repeats."""
    body = {"schema_version": SCHEMA_VERSION, "tick": canonical_tick(tick), "raw": raw_row or {}}
    encoded = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def idempotency_key(tick: TradeTick, fingerprint: str) -> tuple[str, str, float, float, str, str]:
    return (tick.stock_code, tick.traded_at, tick.price, tick.quantity, tick.source, tick.sequence or fingerprint)


def save_raw(root: Path, target_date: str, stock_code: str, payload: dict[str, Any], attempt: int) -> tuple[Path, str]:
    folder = root / target_date
    folder.mkdir(parents=True, exist_ok=True)
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()
    digest = hashlib.sha256(body).hexdigest()
    base = folder / f"{stock_code}.json.gz"
    path = base if not base.exists() else folder / f"{stock_code}.retry{attempt}.{digest[:8]}.json.gz"
    with gzip.open(path, "wb") as stream:
        stream.write(body)
    return path, digest


def collect_one(
    stock_code: str,
    target_date: str,
    run_id: str,
    request: Callable[[str], dict[str, Any]],
    *,
    raw_root: Path = RAW_ROOT,
    sleep: Callable[[float], None] = time.sleep,
    max_attempts: int = 2,
) -> dict[str, Any]:
    """Collect raw response only; database persistence is a later approved step."""
    last: dict[str, Any] = {"stock_code": stock_code, "run_id": run_id}
    for attempt in range(1, max_attempts + 1):
        payload = request(stock_code) or {}
        request_status, payload_status, rows = classify_response(payload)
        path, raw_sha256 = save_raw(raw_root, target_date, stock_code, payload, attempt)
        last.update({"request_status": request_status, "payload_status": payload_status,
                     "raw_path": str(path), "raw_sha256": raw_sha256, "attempt_count": attempt})
        if request_status == "permanent_failure":
            return last
        if request_status == "retryable" or payload_status == "incomplete":
            if attempt < max_attempts:
                sleep(min(8.0, 2.0 ** (attempt - 1)))
                continue
            last["retryable"] = request_status == "retryable"
            return last
        normalized = []
        for row in rows:
            tick = normalize_tick(row, stock_code)
            if tick is not None:
                normalized.append({"tick": canonical_tick(tick), "fingerprint": tick_fingerprint(tick, row), "raw": row})
        last["normalization_status"] = "parsed" if normalized else "rejected"
        last["ticks"] = normalized
        if not normalized:
            last["payload_status"] = "incomplete"
        return last
    return last


def aggregate_ticks(ticks: Iterable[TradeTick], interval_minutes: int = 1) -> list[dict[str, Any]]:
    """Build deterministic bars without inventing side or future values."""
    if interval_minutes not in {1, 5}:
        raise ValueError("interval_minutes must be 1 or 5")
    groups: dict[tuple[str, str], list[TradeTick]] = {}
    for tick in sorted(ticks, key=lambda item: (item.stock_code, item.traded_at)):
        parsed = datetime.fromisoformat(tick.traded_at.replace("Z", "+00:00"))
        minute = (parsed.minute // interval_minutes) * interval_minutes
        bucket = parsed.replace(second=0, microsecond=0, minute=minute).isoformat()
        groups.setdefault((tick.stock_code, bucket), []).append(tick)
    result = []
    for (stock_code, bucket), rows in groups.items():
        total_qty = sum(row.quantity for row in rows)
        turnover = sum(row.price * row.quantity for row in rows)
        known_sides = [row for row in rows if row.side in {"BUY", "B", "1", "SELL", "S", "2"}]
        result.append({
            "stock_code": stock_code, "bar_start": bucket, "interval_minutes": interval_minutes,
            "open": rows[0].price, "high": max(row.price for row in rows),
            "low": min(row.price for row in rows), "close": rows[-1].price,
            "volume": total_qty, "turnover": turnover, "trade_count": len(rows),
            "vwap": turnover / total_qty if total_qty else None,
            "buy_volume": sum(row.quantity for row in known_sides if row.side in {"BUY", "B", "1"}) if known_sides else None,
            "sell_volume": sum(row.quantity for row in known_sides if row.side in {"SELL", "S", "2"}) if known_sides else None,
        })
    return result


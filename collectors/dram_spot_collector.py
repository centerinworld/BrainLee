"""Collect TrendForce / DRAMeXchange DRAM and NAND spot prices.

The public TrendForce pages do not expose free historical spot prices. This
collector therefore keeps a small, idempotent daily snapshot table and also
continues the legacy DRAM mirrors used by the quant catalog.

The parser identifies tables by their header row instead of relying on page
order. ``--fixture-dir`` is provided for offline replays and tests; the normal
command fetches the two public pages.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime
import logging
from pathlib import Path
import re
from typing import Iterable

import requests
from bs4 import BeautifulSoup

from db_compat import connect_primary_db
from memory_price_items import normalize_memory_item

logger = logging.getLogger(__name__)

DRAM_SOURCE_URL = "https://www.trendforce.com/price/dram/dram_spot"
NAND_SOURCE_URL = "https://www.trendforce.com/price/flash/flash_spot"
SOURCE_URL = DRAM_SOURCE_URL  # compatibility alias


@dataclass(frozen=True)
class DramSpotSpec:
    code: str
    quant_key: str
    item: str
    name: str
    name_en: str
    importance: int


# Existing behavior: these six DDR rows are mirrored into the legacy macro and
# quant tables. The new daily table stores every raw DRAM spot-chip row found.
SPECS = [
    DramSpotSpec("MQ_DRAM_SPOT_DDR5_16GB_4800", "market:dram:spot:ddr5_16gb_4800", "DDR5 16Gb (2Gx8) 4800/5600", "DDR5 16Gb 4800/5600 현물가", "DDR5 16Gb 4800/5600 DRAM Spot Price", 3),
    DramSpotSpec("MQ_DRAM_SPOT_DDR5_16GB_ETT", "market:dram:spot:ddr5_16gb_ett", "DDR5 16Gb (2Gx8) eTT", "DDR5 16Gb eTT 현물가", "DDR5 16Gb eTT DRAM Spot Price", 2),
    DramSpotSpec("MQ_DRAM_SPOT_DDR4_16GB_3200", "market:dram:spot:ddr4_16gb_3200", "DDR4 16Gb (2Gx8) 3200", "DDR4 16Gb 3200 현물가", "DDR4 16Gb 3200 DRAM Spot Price", 3),
    DramSpotSpec("MQ_DRAM_SPOT_DDR4_8GB_3200", "market:dram:spot:ddr4_8gb_3200", "DDR4 8Gb (1Gx8) 3200", "DDR4 8Gb 3200 현물가", "DDR4 8Gb 3200 DRAM Spot Price", 3),
    DramSpotSpec("MQ_DRAM_SPOT_DDR4_8GB_ETT", "market:dram:spot:ddr4_8gb_ett", "DDR4 8Gb (1Gx8) eTT", "DDR4 8Gb eTT 현물가", "DDR4 8Gb eTT DRAM Spot Price", 2),
    DramSpotSpec("MQ_DRAM_SPOT_DDR3_4GB_1600", "market:dram:spot:ddr3_4gb_1600", "DDR3 4Gb 512Mx8 1600/1866", "DDR3 4Gb 1600/1866 현물가", "DDR3 4Gb 1600/1866 DRAM Spot Price", 1),
]

# Four stable NAND mirror codes; matching is based on item text.
NAND_MIRROR_DEFS = (
    ("MQ_NAND_SPOT_MLC_64GB", ("mlc", "64gb")),
    ("MQ_NAND_SPOT_MLC_32GB", ("mlc", "32gb")),
    ("MQ_NAND_SPOT_TLC_256GB", ("tlc", "256gb")),
    ("MQ_NAND_SPOT_TLC_512GB", ("tlc", "512gb")),
)


def _to_float(raw: str | None) -> float | None:
    if raw is None:
        return None
    match = re.search(r"[-+]?\d+(?:\.\d+)?", str(raw).replace(",", ""))
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def _parse_percent(raw: str | None) -> float | None:
    """Parse ``▲``, ``▼`` and ``—`` percentage cells."""
    if raw is None:
        return None
    text = str(raw).replace(",", "").strip()
    value = _to_float(text)
    if value is None:
        return None
    if "▼" in text and value > 0:
        return -value
    if "▲" in text and value < 0:
        return abs(value)
    if "—" in text:
        return 0.0 if value == 0 else value
    return value


class MemorySpotCollectionError(RuntimeError):
    """Raised when the two-market collection run is incomplete."""


def _parse_update_date(text: str, *, fallback: str | None = None) -> str | None:
    match = re.search(r"Last\s+Update\s+(\d{4}-\d{2}-\d{2})", text, re.I)
    # A local clock date is not evidence of the source observation date.  A
    # missing source date must therefore remain missing and fail closed at the
    # parser boundary.
    return match.group(1) if match else fallback


def _header_key(header: str) -> str:
    return re.sub(r"\s+", " ", str(header or "").strip().lower())


def _header_indexes(headers: list[str]) -> dict[str, int] | None:
    normalized = [_header_key(h) for h in headers]
    if "item" not in normalized:
        return None
    result: dict[str, int] = {"item": normalized.index("item")}

    def first(*names: str) -> int | None:
        for name in names:
            if name in normalized:
                return normalized.index(name)
        return None

    # TrendForce uses daily/weekly labels and also a shorter High/Low/Average.
    high = first("daily high", "weekly high", "session high", "high")
    low = first("daily low", "weekly low", "session low", "low")
    avg = first("session average", "average")
    change = first("session change", "average change", "change")
    if avg is None or high is None or low is None:
        return None
    result.update({"high": high, "low": low, "avg": avg})
    if change is not None:
        result["change"] = change
    result["session_high"] = first("session high") or high
    result["session_low"] = first("session low") or low
    return result


def _is_memory_spot_item(market: str, item: str) -> bool:
    text = re.sub(r"\s+", " ", item).strip()
    lower = text.lower()
    if market == "dram":
        return bool(re.search(r"(?:ddr|gddr)\s*\d", lower))
    if any(token in lower for token in ("microsd", "ssd", "msata", "pcie", "emmc", "ufs")):
        return False
    return bool(re.search(r"\b\d+\s*gb\b", text, re.I) or re.match(r"^(?:slc|mlc|tlc)\b", lower))


def parse_spot_html(html: str, market: str, source_url: str) -> tuple[str, list[dict]]:
    """Parse one page and return ``(price_date, normalized_rows)``."""
    soup = BeautifulSoup(html, "html.parser")
    price_date = _parse_update_date(soup.get_text(" ", strip=True))
    if not price_date:
        raise ValueError(f"{market} spot page has no source update date")
    deduped: dict[str, dict] = {}
    for table in soup.find_all("table"):
        header_row = next((tr for tr in table.find_all("tr") if tr.find_all("th")), None)
        if header_row is None:
            continue
        headers = [cell.get_text(" ", strip=True) for cell in header_row.find_all("th")]
        indexes = _header_indexes(headers)
        if indexes is None:
            continue
        for tr in table.find_all("tr"):
            if tr is header_row:
                continue
            cells = [cell.get_text(" ", strip=True) for cell in tr.find_all("td")]
            if len(cells) <= max(indexes.values()):
                continue
            item = re.sub(r"\s+", " ", cells[indexes["item"]]).strip()
            if not item or not _is_memory_spot_item(market, item):
                continue
            item, segment = normalize_memory_item(item, market=market, segment="spot")
            session_avg = _to_float(cells[indexes["avg"]])
            if session_avg is None:
                continue
            high = _to_float(cells[indexes["high"]])
            low = _to_float(cells[indexes["low"]])
            deduped.setdefault(item, {
                "price_date": price_date,
                "market": market,
                "segment": segment,
                "item": item,
                "daily_high": high,
                "daily_low": low,
                "session_high": _to_float(cells[indexes["session_high"]]),
                "session_low": _to_float(cells[indexes["session_low"]]),
                "session_avg": session_avg,
                "session_change_pct": _parse_percent(cells[indexes["change"]]) if "change" in indexes else None,
                "source_url": source_url,
            })
    return price_date, list(deduped.values())


def _fetch_html(url: str) -> str:
    response = requests.get(url, timeout=25, headers={"User-Agent": "Mozilla/5.0 (stock-dashboard memory spot collector)"})
    response.raise_for_status()
    return response.text


def _load_pages(fixture_dir: str | Path | None = None) -> dict[str, str]:
    if fixture_dir:
        root = Path(fixture_dir)
        return {
            "dram": (root / "dram_spot.html").read_text(encoding="utf-8"),
            "nand": (root / "flash_spot.html").read_text(encoding="utf-8"),
        }
    return {"dram": _fetch_html(DRAM_SOURCE_URL), "nand": _fetch_html(NAND_SOURCE_URL)}


def _fetch_spot_rows() -> tuple[str, list[dict]]:
    """Backward-compatible DRAM-only helper used by older callers/tests."""
    update_date, rows = parse_spot_html(_fetch_html(DRAM_SOURCE_URL), "dram", DRAM_SOURCE_URL)
    spec_by_item = {spec.item: spec for spec in SPECS}
    return update_date, [
        {"spec": spec_by_item[row["item"]], "date": update_date, "value": row["session_avg"],
         "daily_high": row["daily_high"], "daily_low": row["daily_low"],
         "session_high": row["session_high"], "session_low": row["session_low"],
         "change_pct": row["session_change_pct"]}
        for row in rows if row["item"] in spec_by_item
    ]


def ensure_memory_price_daily_table(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS memory_price_daily (
            price_date DATE NOT NULL,
            market TEXT NOT NULL,
            segment TEXT NOT NULL DEFAULT 'spot',
            item TEXT NOT NULL,
            daily_high REAL,
            daily_low REAL,
            session_high REAL,
            session_low REAL,
            session_avg REAL,
            session_change_pct REAL,
            source_url TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'live',
            collected_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (price_date, market, item)
        )
        """
    )
    # W18 may already have created the table without provenance.  Upgrade the
    # table in-place when this writer is explicitly run; public GETs never
    # create or alter the table.
    try:
        columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(memory_price_daily)").fetchall()}
    except Exception:
        columns = set()
    if not columns:
        try:
            columns = {
                str(row[0]) for row in conn.execute(
                    "SELECT column_name FROM information_schema.columns WHERE table_name = 'memory_price_daily'"
                ).fetchall()
            }
        except Exception:
            columns = set()
    if columns and "source" not in columns:
        conn.execute("ALTER TABLE memory_price_daily ADD COLUMN source TEXT DEFAULT 'live'")


def upsert_memory_price_rows(conn, rows: Iterable[dict], *, collected_at: str | None = None) -> int:
    """Idempotently store normalized daily snapshots; safe for SQLite/PG compat."""
    rows = list(rows)
    if not rows:
        return 0
    ensure_memory_price_daily_table(conn)
    collected_at = collected_at or datetime.now().isoformat(timespec="seconds")
    for row in rows:
        conn.execute(
            """
            INSERT INTO memory_price_daily
              (price_date, market, segment, item, daily_high, daily_low,
               session_high, session_low, session_avg, session_change_pct,
               source_url, source, collected_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (price_date, market, item) DO UPDATE SET
              segment=excluded.segment, daily_high=excluded.daily_high,
              daily_low=excluded.daily_low, session_high=excluded.session_high,
              session_low=excluded.session_low, session_avg=excluded.session_avg,
              session_change_pct=excluded.session_change_pct, source_url=excluded.source_url,
              source=excluded.source, collected_at=excluded.collected_at
            """,
            (row["price_date"], row["market"], row.get("segment", "spot"), row["item"],
             row.get("daily_high"), row.get("daily_low"), row.get("session_high"),
             row.get("session_low"), row.get("session_avg"), row.get("session_change_pct"),
             row["source_url"], row.get("source", "live"), collected_at),
        )
    return len(rows)


def _nand_mirror(row: dict) -> tuple[str, str] | None:
    text = re.sub(r"\s+", " ", row["item"].lower())
    for code, tokens in NAND_MIRROR_DEFS:
        if all(token in text for token in tokens):
            return code, row["item"]
    return None


def _upsert_legacy_mirror(conn, *, code: str, quant_key: str, item: str, name: str,
                          name_en: str, importance: int, row: dict, replacement_family: str) -> None:
    conn.execute(
        """
        INSERT INTO global_macro_categories
          (code,name,name_en,category,subcategory,unit,source,source_code,frequency,importance)
        VALUES (?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(code) DO UPDATE SET name=excluded.name, name_en=excluded.name_en,
          category=excluded.category, subcategory=excluded.subcategory, unit=excluded.unit,
          source=excluded.source, source_code=excluded.source_code,
          frequency=excluded.frequency, importance=excluded.importance
        """,
        (code, name, name_en, "MARKET_QUANT", replacement_family.upper(), "USD",
         "TrendForce/DRAMeXchange", item, "DAILY", importance),
    )
    conn.execute(
        """
        INSERT INTO quant_major_indicator_catalog
          (indicator_key, epic_indicator_name, frequency, base_unit, status,
           replacement_family, source_system, collector_path, exactness, priority, notes, enabled)
        VALUES (?, ?, 'Daily', 'USD', 'ready_existing', ?, 'TrendForce/DRAMeXchange',
                'collectors/dram_spot_collector.py', 'public_spot_session_average', 'P0', ?, 1)
        ON CONFLICT(indicator_key) DO UPDATE SET epic_indicator_name=excluded.epic_indicator_name,
          frequency=excluded.frequency, base_unit=excluded.base_unit, status=excluded.status,
          replacement_family=excluded.replacement_family, source_system=excluded.source_system,
          collector_path=excluded.collector_path, exactness=excluded.exactness,
          priority=excluded.priority, notes=excluded.notes, enabled=excluded.enabled,
          updated_at=CURRENT_TIMESTAMP
        """,
        (quant_key, name, replacement_family,
         "Actual TrendForce/DRAMeXchange public spot-market session average; not export-unit proxy."),
    )
    prev = conn.execute(
        "SELECT value FROM global_macro_data WHERE indicator_code = ? AND date < ? ORDER BY date DESC LIMIT 1",
        (code, row["price_date"]),
    ).fetchone()
    prev_value = float(prev[0]) if prev and prev[0] is not None else None
    change_pct = row.get("session_change_pct")
    if change_pct is None and prev_value not in (None, 0):
        change_pct = (row["session_avg"] - prev_value) / abs(prev_value) * 100.0
    conn.execute(
        """
        INSERT INTO global_macro_data (indicator_code, date, value, prev_value, change_pct)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(indicator_code, date) DO UPDATE SET value=excluded.value,
          prev_value=excluded.prev_value, change_pct=excluded.change_pct
        """,
        (code, row["price_date"], row["session_avg"], prev_value, change_pct),
    )
    conn.execute(
        """
        INSERT INTO quant_major_indicator_series
          (indicator_key, period, series_name, value, unit, source_name, source_detail, quality)
        VALUES (?, ?, ?, ?, 'USD', 'TrendForce/DRAMeXchange', ?, 'actual_spot_session_average')
        ON CONFLICT(indicator_key, period, series_name, source_name) DO UPDATE SET value=excluded.value,
          unit=excluded.unit, source_detail=excluded.source_detail, quality=excluded.quality,
          updated_at=CURRENT_TIMESTAMP
        """,
        (quant_key, row["price_date"], item, row["session_avg"],
         f"{row['source_url']}; daily_high={row['daily_high']}; daily_low={row['daily_low']}; "
         f"session_high={row['session_high']}; session_low={row['session_low']}; update_date={row['price_date']}"),
    )


def collect_memory_prices(*, fixture_dir: str | Path | None = None, conn=None,
                          mirror_legacy: bool = True) -> int:
    """Fetch/parse both pages and write the daily snapshot plus legacy mirrors."""
    pages: dict[str, str] = {}
    failures: dict[str, str] = {}
    for market, source_url in (("dram", DRAM_SOURCE_URL), ("nand", NAND_SOURCE_URL)):
        try:
            if fixture_dir:
                path = Path(fixture_dir) / ("dram_spot.html" if market == "dram" else "flash_spot.html")
                pages[market] = path.read_text(encoding="utf-8")
            else:
                pages[market] = _fetch_html(source_url)
        except Exception as exc:
            logger.exception("%s spot source fetch failed", market.upper())
            failures[market] = f"fetch: {type(exc).__name__}: {exc}"

    parsed: list[dict] = []
    for market, source_url in (("dram", DRAM_SOURCE_URL), ("nand", NAND_SOURCE_URL)):
        if market not in pages:
            continue
        try:
            price_date, rows = parse_spot_html(pages[market], market, source_url)
        except (ValueError, TypeError, AttributeError) as exc:
            logger.exception("%s spot page parse failed", market.upper())
            failures[market] = f"parse: {type(exc).__name__}: {exc}"
            continue
        if not rows:
            logger.warning("%s spot table returned no recognizable rows", market.upper())
            failures[market] = "parse: no recognizable rows"
            continue
        logger.info("%s spot parsed %d rows for %s", market.upper(), len(rows), price_date)
        parsed.extend(rows)

    if failures:
        status = "partial" if parsed else "failed"
        detail = "; ".join(f"{market}={reason}" for market, reason in sorted(failures.items()))
        message = f"TrendForce DRAM/NAND spot run {status}: {detail}; parsed_rows={len(parsed)}"
        _log(status, len(parsed), message)
        raise MemorySpotCollectionError(message)

    owns_conn = conn is None
    conn = conn or connect_primary_db(timeout=30)
    try:
        upsert_memory_price_rows(conn, parsed)
        mirrored = 0
        if mirror_legacy:
            spec_by_item = {spec.item: spec for spec in SPECS}
            for row in (r for r in parsed if r["market"] == "dram" and r["item"] in spec_by_item):
                spec = spec_by_item[row["item"]]
                _upsert_legacy_mirror(conn, code=spec.code, quant_key=spec.quant_key, item=spec.item,
                                      name=spec.name, name_en=spec.name_en, importance=spec.importance,
                                      row=row, replacement_family="dram_spot")
                mirrored += 1
            for row in (r for r in parsed if r["market"] == "nand"):
                match = _nand_mirror(row)
                if not match:
                    continue
                code, item = match
                quant_key = f"market:nand:spot:{code.removeprefix('MQ_NAND_SPOT_').lower()}"
                _upsert_legacy_mirror(conn, code=code, quant_key=quant_key, item=item,
                                      name=f"NAND {item} 현물가", name_en=f"{item} NAND Spot Price",
                                      importance=2, row=row, replacement_family="nand_spot")
                mirrored += 1
        if mirror_legacy:
            conn.execute(
                "INSERT INTO global_macro_collection_log (source, status, records, message) VALUES ('dram_spot', 'ok', ?, ?)",
                (len(parsed), f"TrendForce DRAM/NAND spot; snapshots={len(parsed)} mirrors={mirrored}"),
            )
        conn.commit()
        logger.info("Memory spot collected: snapshots=%d mirrors=%d", len(parsed), mirrored)
        return len(parsed)
    finally:
        if owns_conn:
            conn.close()


def collect_dram_spot() -> int:
    """Compatibility entry point; now collects DRAM and NAND in one run."""
    return collect_memory_prices()


def _log(status: str, records: int, message: str = "") -> None:
    conn = None
    try:
        conn = connect_primary_db(timeout=10)
        conn.execute(
            "INSERT INTO global_macro_collection_log (source, status, records, message) VALUES ('dram_spot', ?, ?, ?)",
            (status, records, message),
        )
        conn.commit()
    except Exception:
        logger.exception("Unable to write memory spot failure log")
    finally:
        if conn is not None:
            conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Collect TrendForce DRAM/NAND spot prices")
    parser.add_argument("--fixture-dir", help="offline directory containing dram_spot.html and flash_spot.html")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO)
    count = collect_memory_prices(fixture_dir=args.fixture_dir)
    print(f"메모리 현물가 수집 완료: {count}건")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

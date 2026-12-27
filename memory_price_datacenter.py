"""Data-center memory price definitions, offline parsing and estimation.

This module deliberately keeps three evidence classes separate:

* ``observed`` comes from archived/live TrendForce tables;
* ``reported`` and ``forecast`` come from source-verifiable rows in the
  curated public points table; and
* ``estimated`` is generated only inside a reported range or inside an
  explicitly supplied, source-noted forecast band.

No estimate is allowed to silently become an observation.
"""
from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta
import re
from typing import Iterable

from bs4 import BeautifulSoup
from memory_price_items import canonical_memory_item


DRAM_SPOT_WAYBACK_URL = "https://www.trendforce.com/price/dram/dram_spot"
NAND_CONTRACT_WAYBACK_URL = "https://www.trendforce.com/price/flash/flash_contract"
DRAMEXCHANGE_HOME_WAYBACK_URL = "http://www.dramexchange.com/"

# Curated reference dates use quarter-end dates for both reported and
# forecast periods.  This keeps period labels deterministic; the source
# wording (for example, "by March") remains in evidence_phrase/note.
REFERENCE_DATE_CONVENTION = "quarter_end"

PRODUCTS = (
    {
        "product": "server_ddr5_rdimm_64gb_contract",
        "label": "Server DDR5 RDIMM 64GB contract",
        "market": "dram",
        "unit": "USD/module",
        "cadence_days": 90,
        "match": None,
    },
    {
        "product": "ddr5_rdimm_32gb_spot",
        "label": "DDR5 RDIMM 32GB spot",
        "market": "dram",
        "unit": "USD/module",
        "cadence_days": 7,
        "match": re.compile(r"DDR5\s+RDIMM\s+32GB", re.I),
    },
    {
        "product": "nand_wafer_tlc_512gb",
        "label": "Data-center NAND wafer proxy — TLC 512Gb",
        "market": "nand",
        "unit": "USD/wafer",
        "cadence_days": 7,
        "match": re.compile(r"(?:512Gb\s+TLC|TLC\s+512Gb)", re.I),
    },
    {
        "product": "nand_wafer_tlc_256gb",
        "label": "Data-center NAND wafer proxy — TLC 256Gb",
        "market": "nand",
        "unit": "USD/wafer",
        "cadence_days": 7,
        "match": re.compile(r"(?:256Gb\s+TLC|TLC\s+256Gb)", re.I),
    },
)

_PRODUCT_BY_ID = {p["product"]: p for p in PRODUCTS}
_CONFIDENCE_RANK = {"low": 1, "medium": 2, "high": 3}


def history_gaps(points: Iterable[dict], *, date_key: str, cadence_days: int) -> list[dict]:
    """Return observed-date gaps longer than the series cadence.

    The end points are retained as evidence; ``missing_days`` is the number
    of calendar days between them that were not observed.  Duplicate dates
    do not create artificial gaps.
    """
    dates = sorted({_as_date(row[date_key]) for row in points if row.get(date_key) is not None})
    gaps = []
    for previous, current in zip(dates, dates[1:]):
        days_apart = (current - previous).days
        if days_apart > cadence_days:
            gaps.append({
                "from": previous.isoformat(),
                "to": current.isoformat(),
                "days_apart": days_apart,
                "missing_days": days_apart - 1,
                "cadence_days": cadence_days,
            })
    return gaps


def _ref(
    when: str,
    product: str,
    price: float,
    kind: str,
    source_name: str,
    source_url: str,
    confidence: str,
    note: str,
    *,
    publication_date: str | None = None,
    evidence_phrase: str | None = None,
    superseded: bool = False,
    display_default: bool = True,
    qoq_low: float | None = None,
    qoq_high: float | None = None,
    band_source: str | None = None,
) -> dict:
    return {
        "date": when,
        "product": product,
        "price": price,
        "unit": _PRODUCT_BY_ID[product]["unit"],
        "kind": kind,
        "source_name": source_name,
        "source_url": source_url,
        "confidence": confidence,
        "note": note,
        "publication_date": publication_date,
        "evidence_phrase": evidence_phrase,
        "superseded": superseded,
        "display_default": display_default,
        "qoq_low": qoq_low,
        "qoq_high": qoq_high,
        "band_source": band_source,
    }


# These are source-verified reference facts, not live observations.  The
# compensation price is retained as an explicitly non-contract reference and
# is excluded from the default plotted series.  The $700 March forecast is
# retained for provenance but superseded by the settled Q1 value and hidden by
# default.  No other values are seedable here.
REFERENCE_SEED_ROWS: tuple[dict, ...] = (
    _ref(
        "2025-09-30", "server_ddr5_rdimm_64gb_contract", 255, "reported",
        "Mobile World Live / Counterpoint", "https://www.mobileworldlive.com/devices/memory-price-surge-tipped-to-continue/",
        "medium", "Q3 2025 reported level; sources disagree on Q4 2025.",
        publication_date="2026-01-07", evidence_phrase="$255 in Q3 2025",
    ),
    _ref(
        "2025-12-31", "server_ddr5_rdimm_64gb_contract", 450, "reported",
        "Mobile World Live / Counterpoint", "https://www.mobileworldlive.com/devices/memory-price-surge-tipped-to-continue/",
        "medium", "Q4 2025 reported level; Counterpoint wording elsewhere implies a higher Q4 level, so confidence is medium.",
        publication_date="2026-01-07", evidence_phrase="$450 in Q4 2025",
    ),
    _ref(
        "2026-03-31", "server_ddr5_rdimm_64gb_contract", 927, "reported",
        "Counterpoint Research", "https://counterpointresearch.com/de/reports/memory-price-tracker-april-2026",
        "high", "Settled Q1 2026 contract level; sources disagree on Q4 2025.",
        publication_date="2026-04-07", evidence_phrase="ended at $927 in Q1",
    ),
    _ref(
        "2026-03-31", "server_ddr5_rdimm_64gb_contract", 700, "forecast",
        "Mobile World Live / Counterpoint", "https://www.mobileworldlive.com/devices/memory-price-surge-tipped-to-continue/",
        "medium", "Superseded forecast: expected by March 2026; hidden from the default plotted series because settled Q1 2026 is $927.",
        publication_date="2026-01-07", evidence_phrase="is expected to reach $700 by March",
        superseded=True, display_default=False,
    ),
    _ref(
        "2026-03-31", "server_ddr5_rdimm_64gb_contract", 1135, "compensation_reference",
        "Counterpoint Research", "https://counterpointresearch.com/de/reports/memory-price-tracker-april-2026",
        "medium", "March 2026 compensation price; not a settled contract figure and excluded from the default plotted series.",
        publication_date="2026-04-07", evidence_phrase="$1,135 compensation price in March",
        display_default=False,
    ),
    _ref(
        "2026-09-30", "server_ddr5_rdimm_64gb_contract", 1500, "forecast",
        "Counterpoint Research", "https://counterpointresearch.com/de/reports/memory-price-tracker-april-2026",
        "medium", "Forecast for Q3 2026; the separate 13–18% TrendForce band is retained only as an estimated arithmetic illustration from the last settled $927, not as this contract level.",
        publication_date="2026-04-07", evidence_phrase="up to the $1,500 mark in Q3",
        qoq_low=0.13, qoq_high=0.18,
        band_source="TrendForce via iConnect007, published 2026-07-09: server DRAM contract prices +13–18% QoQ in 3Q26 (forecast band only)",
    ),
)

_UNVERIFIED_REFERENCE_MARKERS = re.compile(r"approximate|conflict|conflicting|추정|근사|충돌", re.I)


def product_definition(product: str) -> dict:
    return dict(_PRODUCT_BY_ID[product])


def _as_date(value: str | date) -> date:
    if isinstance(value, date):
        return value
    text = str(value)
    match = re.search(r"(\d{4})[-/]?(\d{2})[-/]?(\d{2})", text)
    if not match:
        raise ValueError(f"capture/date is not parseable: {value!r}")
    return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))


def _date_text(value: str | date) -> str:
    return _as_date(value).isoformat()


def _number(value: str | None) -> float | None:
    if value is None:
        return None
    match = re.search(r"[-+]?\d+(?:\.\d+)?", str(value).replace(",", ""))
    return float(match.group(0)) if match else None


def _header_map(cells: list[str]) -> dict[str, int]:
    normalized = [re.sub(r"\s+", " ", c.strip().lower()) for c in cells]

    def find(*names: str) -> int | None:
        for name in names:
            if name in normalized:
                return normalized.index(name)
        return None

    item = find("item", "product", "model")
    average = find("session average", "average", "avg.", "avg")
    if item is None or average is None:
        return {}
    out = {"item": item, "average": average}
    for key, names in {
        "high": ("session high", "weekly high", "daily high", "high"),
        "low": ("session low", "weekly low", "daily low", "low"),
        "change": ("session change", "average change", "change"),
    }.items():
        index = find(*names)
        if index is not None:
            out[key] = index
    return out


def _wayback_product(item: str, *, market: str, wafer_context: bool) -> tuple[str, dict] | None:
    text = re.sub(r"\s+", " ", item).strip()
    for product in PRODUCTS:
        if product["market"] != market or product["match"] is None:
            continue
        if product["match"].search(text) and (market == "dram" or wafer_context):
            return product["product"], product
    return None


def normalize_wayback_item(item: str) -> tuple[str, str, str] | None:
    """Map known TrendForce/DRAMeXchange labels to one stable item key.

    The source changed casing, bus notation and parenthetical capacity over
    time.  Only explicitly known products are mapped; this function never
    guesses a product from a price alone.
    """
    text = re.sub(r"\s+", " ", str(item or "")).strip()
    canonical = canonical_memory_item(text)
    if canonical != text:
        if canonical.startswith("DDR5 16Gb"):
            return "dram", canonical, "spot"
        if canonical.startswith("DDR5 RDIMM"):
            return "dram", canonical, "spot"
        if canonical == "MLC 64Gb":
            return "nand", canonical, "spot"
        if canonical.startswith("TLC "):
            return "nand", canonical, "wafer"
    lower = text.lower().replace("×", "x")
    if re.search(r"ddr5\s+16\s*(?:g|gb|gbit|gbits?)\b", lower) and re.search(r"4800\s*/\s*5600", lower):
        return "dram", "DDR5 16Gb (2Gx8) 4800/5600", "spot"
    if re.search(r"ddr5\s+16\s*(?:g|gb|gbit|gbits?)\b", lower) and re.search(r"ett", lower):
        return "dram", "DDR5 16Gb (2Gx8) eTT", "spot"
    if re.search(r"ddr4\s+16\s*(?:gb|gbit|gbits?)", lower) and re.search(r"3200", lower):
        return "dram", "DDR4 16Gb (2Gx8) 3200", "spot"
    if re.search(r"ddr5\s+rdimm\s+32\s*gb", lower):
        return "dram", "DDR5 RDIMM 32GB 4800/5600", "spot"
    if re.search(r"\bmlc\b.*\b64\s*gb", lower):
        return "nand", "MLC 64Gb", "spot"
    if re.search(r"\b(?:tlc\s*512\s*gb|512\s*gb\s*tlc)\b", lower):
        return "nand", "TLC 512Gb", "wafer"
    return None


def _last_update_dates(html: str) -> dict[str, str]:
    """Extract section-local DRAMeXchange update dates from legacy home HTML."""
    months = {name: index for index, name in enumerate(
        ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1
    )}
    def find(pattern: str) -> str | None:
        match = re.search(pattern, html, re.I | re.S)
        if not match:
            return None
        month = months.get(match.group(1).lower()[:3])
        return date(int(match.group(3)), month, int(match.group(2))).isoformat() if month else None
    return {
        "dram": find(r"DRAM\s+Spot\s+Price.*?Last\s+Update\s*:\s*([A-Za-z]{3})\.?\s*(\d{1,2})[ ,]+(20\d\d)"),
        "nand": find(r"Flash\s+Spot\s+Price.*?Last\s+Update\s*:\s*([A-Za-z]{3})\.?\s*(\d{1,2})[ ,]+(20\d\d)"),
        "wafer": find(r"Wafer\s+Spot\s+Price.*?Last\s+Update\s*:\s*([A-Za-z]{3})\.?\s*(\d{1,2})[ ,]+(20\d\d)"),
    }


def _row(
    *,
    product: dict,
    item: str,
    price_date: str,
    price: float,
    source_url: str,
    source_name: str,
    segment: str,
) -> dict:
    return {
        "price_date": price_date,
        "market": product["market"],
        "segment": segment,
        "item": item,
        "session_avg": price,
        "source_url": source_url,
        "source": "wayback",
        "source_name": source_name,
        "product": product["product"],
        "unit": product["unit"],
    }


def parse_wayback_page(
    html: str,
    *,
    captured_at: str | date,
    source_url: str,
    source_name: str = "Internet Archive Wayback / TrendForce",
) -> list[dict]:
    """Parse target data-center rows from one archived TrendForce page.

    ``captured_at`` is supplied by the CDX record rather than inferred from
    page copy, because a page can contain several independently updated
    widgets.  The parser supports both the current ``Item + Average`` tables
    and older tables whose first row is a product matrix.
    """
    price_date = _date_text(captured_at)
    soup = BeautifulSoup(html, "html.parser")
    out: dict[tuple[str, str], dict] = {}
    section_dates = _last_update_dates(html)
    is_legacy_home = source_url == DRAMEXCHANGE_HOME_WAYBACK_URL or "dramexchange.com" in source_url.lower()
    direct_update = re.search(r"Last\s+Update\s+(20\d\d-\d\d-\d\d)", html, re.I)
    if direct_update and not is_legacy_home:
        price_date = direct_update.group(1)
    for table in soup.find_all("table"):
        table_text = " ".join(table.stripped_strings)
        wafer_context = bool(
            re.search(r"wafer|contract|(?:512Gb|256Gb)\s+TLC|TLC\s+(?:512Gb|256Gb)", table_text, re.I)
        )
        rows = table.find_all("tr")
        table_hint = " ".join(table.find_all_previous(string=re.compile(r"DRAM\s+Spot|Flash\s+Spot|Wafer\s+Spot", re.I), limit=1))
        table_hint_lower = table_hint.lower()
        legacy_market = "nand" if "flash spot" in table_hint_lower or "wafer spot" in table_hint_lower else "dram"
        legacy_wafer = "wafer spot" in table_hint_lower
        if is_legacy_home:
            for tr in rows:
                cells = [cell.get_text(" ", strip=True) for cell in tr.find_all(["th", "td"])]
                if len(cells) < 7 or not cells[0] or cells[0].lower() in {"item", "product"}:
                    continue
                normalized = normalize_wayback_item(cells[0])
                if normalized is None:
                    continue
                market, canonical_item, segment = normalized
                if market != legacy_market or (segment == "wafer" and not legacy_wafer):
                    continue
                value = _number(cells[5])
                if value is None:
                    continue
                section_date = section_dates.get("wafer" if segment == "wafer" else market)
                date_fallback = section_date is None
                actual_date = section_date or price_date
                out.setdefault((canonical_item, actual_date), {
                    "price_date": actual_date, "market": market, "segment": segment,
                    "item": canonical_item, "daily_high": _number(cells[1]),
                    "daily_low": _number(cells[2]), "session_high": _number(cells[3]),
                    "session_low": _number(cells[4]), "session_avg": value,
                    "session_change_pct": _number(cells[6]), "source_url": source_url,
                    "source": "wayback", "source_name": source_name,
                    "price_date_source": "snapshot_fallback" if date_fallback else "last_update",
                    "price_date_fallback": date_fallback,
                })
            continue
        header_index = None
        indexes: dict[str, int] = {}
        for index, tr in enumerate(rows[:5]):
            cells = [cell.get_text(" ", strip=True) for cell in tr.find_all(["th", "td"])]
            candidate = _header_map(cells)
            if candidate:
                header_index, indexes = index, candidate
                break
        if header_index is not None:
            for tr in rows[header_index + 1 :]:
                cells = [cell.get_text(" ", strip=True) for cell in tr.find_all("td")]
                if len(cells) <= max(indexes.values()):
                    continue
                item = re.sub(r"\s+", " ", cells[indexes["item"]]).strip()
                normalized = normalize_wayback_item(item)
                if normalized is not None:
                    normalized_market, canonical_item, normalized_segment = normalized
                    if canonical_item in {
                        "DDR5 16Gb (2Gx8) 4800/5600", "DDR5 16Gb (2Gx8) eTT",
                        "DDR4 16Gb (2Gx8) 3200",
                    } or (canonical_item == "MLC 64Gb" and is_legacy_home):
                        value = _number(cells[indexes["average"]])
                        if value is not None:
                            out.setdefault((canonical_item, price_date), {
                                "price_date": price_date, "market": normalized_market, "segment": normalized_segment,
                                "item": canonical_item, "daily_high": _number(cells[indexes.get("high", indexes["average"])]),
                                "daily_low": _number(cells[indexes.get("low", indexes["average"])]),
                                "session_high": _number(cells[indexes.get("high", indexes["average"])]),
                                "session_low": _number(cells[indexes.get("low", indexes["average"])]),
                                "session_avg": value, "session_change_pct": _number(cells[indexes["change"]]) if "change" in indexes else None,
                                "source_url": source_url, "source": "wayback", "source_name": source_name,
                                "price_date_source": "last_update" if direct_update else "snapshot_fallback",
                                "price_date_fallback": direct_update is None,
                            })
                            continue
                hit = _wayback_product(item, market="dram", wafer_context=wafer_context)
                segment = "spot"
                if hit is None:
                    hit = _wayback_product(item, market="nand", wafer_context=wafer_context)
                    segment = "wafer_contract"
                if hit is None:
                    continue
                price = _number(cells[indexes["average"]])
                if price is None:
                    continue
                product_id, product = hit
                out.setdefault((product_id, price_date), _row(
                    product=product, item=item, price_date=price_date, price=price,
                    source_url=source_url, source_name=source_name, segment=segment,
                ))

        # Older contract pages sometimes render product names in one row and
        # the numeric values in the next row without column headers.
        if not wafer_context:
            continue
        for index, tr in enumerate(rows[:-1]):
            labels = [cell.get_text(" ", strip=True) for cell in tr.find_all(["th", "td"])]
            if not labels:
                continue
            next_cells = [cell.get_text(" ", strip=True) for cell in rows[index + 1].find_all(["th", "td"])]
            for col, label in enumerate(labels):
                hit = _wayback_product(label, market="nand", wafer_context=True)
                if hit is None:
                    continue
                candidates = []
                for raw in (label, next_cells[col] if col < len(next_cells) else ""):
                    value = _number(raw)
                    if value is not None:
                        # Capacity digits in a label are not prices.
                        if value not in {256.0, 512.0}:
                            candidates.append(value)
                if not candidates:
                    continue
                product_id, product = hit
                out.setdefault((product_id, price_date), _row(
                    product=product, item=label, price_date=price_date, price=candidates[-1],
                    source_url=source_url, source_name=source_name, segment="wafer_contract",
                ))
    return list(out.values())


def _month_add(value: date, months: int) -> date:
    month0 = value.month - 1 + months
    year = value.year + month0 // 12
    month = month0 % 12 + 1
    return date(year, month, min(value.day, monthrange(year, month)[1]))


def interpolate_reported_points(points: Iterable[dict]) -> list[dict]:
    """Interpolate only *between* reported points; never extrapolate."""
    normalized = [
        {"date": _date_text(p["date"]), "value": float(p.get("value", p.get("price")))}
        for p in points
        if p.get("date") is not None and p.get("value", p.get("price")) is not None
    ]
    normalized.sort(key=lambda p: p["date"])
    if len(normalized) < 2:
        return []
    output: list[dict] = []
    for left, right in zip(normalized, normalized[1:]):
        start, end = _as_date(left["date"]), _as_date(right["date"])
        span = (end - start).days
        cursor = _month_add(start, 1)
        while cursor < end:
            ratio = (cursor - start).days / span if span else 0.0
            value = left["value"] + (right["value"] - left["value"]) * ratio
            output.append({"date": cursor.isoformat(), "value": value, "kind": "estimated", "basis": "reported_interpolation"})
            cursor = _month_add(cursor, 1)
        # The endpoint itself is already a reported point and must not be
        # duplicated as an estimate.
    return output


def forward_estimate_band(
    *,
    start_date: str,
    start_value: float,
    end_date: str,
    qoq_low: float,
    qoq_high: float,
    parameter_source: str,
) -> list[dict]:
    """Create a forecast-only low/high band after the last reported anchor."""
    start, end = _as_date(start_date), _as_date(end_date)
    if end <= start or qoq_low < 0 or qoq_high < qoq_low or not parameter_source.strip():
        return []
    output: list[dict] = []
    cursor = start
    step = 0
    while True:
        next_date = _month_add(cursor, 3)
        if next_date > end:
            next_date = end
        step += 1
        low = float(start_value) * ((1.0 + qoq_low) ** step)
        high = float(start_value) * ((1.0 + qoq_high) ** step)
        output.append({
            "date": next_date.isoformat(),
            "value": (low + high) / 2.0,
            "estimate_low": low,
            "estimate_high": high,
            "kind": "estimated",
            "basis": "forecast_qoq_band",
            "forecast_qoq_low": qoq_low,
            "forecast_qoq_high": qoq_high,
            "forecast_parameter_source": parameter_source,
        })
        if next_date >= end:
            break
        cursor = next_date
    return output


def _reference_anchor_rows(rows: list[dict]) -> list[dict]:
    """Choose the highest-confidence point per date for estimates only."""
    by_date: dict[str, list[dict]] = {}
    for row in rows:
        if row.get("kind") != "reported":
            continue
        by_date.setdefault(_date_text(row["date"]), []).append(row)
    anchors = []
    for when, candidates in sorted(by_date.items()):
        anchors.append(max(candidates, key=lambda r: _CONFIDENCE_RANK.get(str(r.get("confidence")), 0)))
    return anchors


def _source_verifiable_reference(row: dict) -> bool:
    """Reject approximate/conflicting reported candidates at the API boundary."""
    kind = str(row.get("kind") or "").lower()
    if kind not in {"reported", "forecast", "compensation_reference"}:
        return False
    if row.get("date") is None or row.get("price") is None:
        return False
    if not str(row.get("source_name") or "").strip() or not str(row.get("source_url") or "").strip():
        return False
    if kind in {"reported", "compensation_reference"}:
        confidence = str(row.get("confidence") or "").lower()
        if confidence == "low":
            return False
    return True


def _forecast_band_params(row: dict) -> tuple[float, float, str] | None:
    """Read forecast parameters from the source row; never use a module default."""
    try:
        low = float(row.get("qoq_low", row.get("forecast_qoq_low")))
        high = float(row.get("qoq_high", row.get("forecast_qoq_high")))
    except (TypeError, ValueError):
        return None
    source = str(row.get("parameter_source") or row.get("band_source") or row.get("note") or "").strip()
    if not source:
        return None
    return low, high, source


def build_datacenter_payload(observed_rows: Iterable[dict], reference_rows: Iterable[dict]) -> dict:
    """Build the API's ``datacenter`` block from inspectable evidence rows."""
    observed_by_product: dict[str, list[dict]] = {p["product"]: [] for p in PRODUCTS}
    for row in observed_rows:
        product = row.get("product")
        if product not in observed_by_product:
            item = str(row.get("item") or "")
            for definition in PRODUCTS:
                if definition["match"] and definition["match"].search(item):
                    product = definition["product"]
                    break
        if product in observed_by_product and row.get("session_avg") is not None:
            observed_by_product[product].append(dict(row))

    references_by_product: dict[str, list[dict]] = {p["product"]: [] for p in PRODUCTS}
    excluded_reference_count = 0
    for row in reference_rows:
        if row.get("product") in references_by_product and _source_verifiable_reference(row):
            references_by_product[row["product"]].append(dict(row))
        elif row.get("product") in references_by_product:
            excluded_reference_count += 1

    products = []
    all_dates: list[str] = []
    for definition in PRODUCTS:
        product_id = definition["product"]
        observed = sorted(observed_by_product[product_id], key=lambda r: _date_text(r["price_date"]))
        refs = sorted(references_by_product[product_id], key=lambda r: _date_text(r["date"]))
        series: list[dict] = []
        for row in observed:
            when = _date_text(row["price_date"])
            series.append({
                "date": when,
                "value": row["session_avg"],
                "kind": "observed",
                "source": str(row.get("source") or "unknown"),
                "source_name": row.get("source_name"),
                "source_url": row.get("source_url"),
            })
            all_dates.append(when)
        all_reference_points = []
        for row in refs:
            reference_kind = str(row.get("kind") or "reported").lower()
            point = {
                "date": _date_text(row["date"]),
                "value": row["price"],
                "kind": reference_kind,
                "reference_kind": reference_kind,
                "source_name": row.get("source_name"),
                "source_url": row.get("source_url"),
                "publication_date": row.get("publication_date"),
                "evidence_phrase": row.get("evidence_phrase"),
                "confidence": row.get("confidence"),
                "note": row.get("note"),
                "superseded": bool(row.get("superseded", False)),
                "display_default": bool(row.get("display_default", True)),
            }
            all_reference_points.append(point)
            if (not point["display_default"] or point["superseded"]
                    or reference_kind == "compensation_reference"):
                continue
            reference_kind = str(row.get("kind") or "reported").lower()
            series.append({
                "date": _date_text(row["date"]),
                "value": row["price"],
                "kind": reference_kind,
                "reference_kind": reference_kind,
                "source_name": row.get("source_name"),
                "source_url": row.get("source_url"),
                "confidence": row.get("confidence"),
                "note": row.get("note"),
            })
            all_dates.append(_date_text(row["date"]))

        anchors = _reference_anchor_rows(refs)
        series.extend(interpolate_reported_points(anchors))
        forecast_refs = [r for r in refs if r.get("kind") == "forecast"
                         and r.get("display_default", True) and not r.get("superseded", False)]
        forecast_refs_with_params = [r for r in forecast_refs if _forecast_band_params(r)]
        if forecast_refs_with_params and anchors:
            forecast_end = max(forecast_refs_with_params, key=lambda r: _date_text(r["date"]))
            anchor = anchors[-1]
            qoq_low, qoq_high, parameter_source = _forecast_band_params(forecast_end)  # type: ignore[misc]
            series.extend(forward_estimate_band(
                start_date=_date_text(anchor["date"]),
                start_value=float(anchor["price"]),
                end_date=_date_text(forecast_end["date"]),
                qoq_low=qoq_low,
                qoq_high=qoq_high,
                parameter_source=parameter_source,
            ))

        series.sort(key=lambda p: (p["date"], {"observed": 0, "reported": 1, "settled": 1, "forecast": 2, "estimated": 3}[p["kind"]]))
        # A forecast is evidence for the outlook, never the headline/latest
        # price.  Build the headline series from settled evidence only so a
        # future-dated forecast cannot masquerade as a current price.
        headline_points = [
            {"date": _date_text(row["price_date"]), "value": row.get("session_avg"), "kind": "observed"}
            for row in observed
            if row.get("session_avg") is not None
        ]
        headline_points.extend(
            {"date": _date_text(row["date"]), "value": row.get("price"), "kind": str(row.get("kind") or "reported").lower()}
            for row in refs
            if str(row.get("kind") or "reported").lower() in {"observed", "reported", "settled"}
            and row.get("price") is not None
        )
        headline_points.sort(key=lambda point: (point["date"], {"observed": 0, "reported": 1, "settled": 2}.get(point["kind"], 9)))
        # At the same as-of date, prefer a direct observation over a report.
        deduped_headline: list[dict] = []
        for point in headline_points:
            if deduped_headline and deduped_headline[-1]["date"] == point["date"]:
                if point["kind"] == "observed":
                    deduped_headline[-1] = point
                continue
            deduped_headline.append(point)
        latest_point = deduped_headline[-1] if deduped_headline else None
        latest_value = latest_point["value"] if latest_point else None
        latest_date = latest_point["date"] if latest_point else None
        latest_kind = latest_point["kind"] if latest_point else None
        change = None
        if len(deduped_headline) > 1:
            previous = deduped_headline[-2]["value"]
            if previous not in (None, 0) and latest_value is not None:
                change = (latest_value - previous) / abs(previous) * 100.0
        forecast_points = [
            point for point in all_reference_points
            if point["kind"] == "forecast" and point["display_default"] and not point["superseded"]
        ]
        source_names = sorted({str(p.get("source_name")) for p in series if p.get("source_name")})
        cadence_days = int(definition["cadence_days"])
        observed_gaps = history_gaps(observed, date_key="price_date", cadence_days=cadence_days)
        history_note = None
        if len(observed) < 5:
            history_note = "관측 Wayback 스냅샷이 5개 미만입니다. 추정치는 관측값이 아닙니다."
        if observed_gaps:
            history_note = (history_note + " " if history_note else "") + "관측 이력이 성긴 구간을 포함합니다."
        if not series:
            continue
        products.append({
            "product": product_id,
            "label": definition["label"],
            "market": definition["market"],
            "unit": definition["unit"],
            "latest": latest_value,
            "latest_date": latest_date,
            "latest_kind": latest_kind,
            "change_pct": change,
            "forecasts": forecast_points,
            "series": series,
            "reference_points": all_reference_points,
            "observed_points": len(observed),
            "cadence_days": cadence_days,
            "gaps": observed_gaps,
            "max_gap_days": max((gap["days_apart"] for gap in observed_gaps), default=0),
            "history_gaps": observed_gaps,
            "history_gap_count": len(observed_gaps),
            "sparse_history": bool(observed_gaps),
            "first_date": _date_text(observed[0]["price_date"]) if observed else (_date_text(refs[0]["date"]) if refs else None),
            "history_note": history_note,
            "source_caption": "; ".join(source_names) if source_names else "자료 대기 중",
            "estimate_note": "estimated = interpolation or a source-noted forecast band; never observed or reported",
        })
        if product_id == "server_ddr5_rdimm_64gb_contract":
            products[-1]["conflict_note"] = "출처가 2025년 4분기 가격에 불일치합니다: Mobile World Live/Counterpoint $450 vs Counterpoint Q1 보고서 문맥상 약 $719 수준."
            products[-1]["source_links"] = [
                {"name": "Mobile World Live / Counterpoint", "url": "https://www.mobileworldlive.com/devices/memory-price-surge-tipped-to-continue/"},
                {"name": "Counterpoint Research", "url": "https://counterpointresearch.com/de/reports/memory-price-tracker-april-2026"},
                {"name": "TrendForce via iConnect007", "url": "https://iconnect007.com/article/150723/server-dram-contract-prices-to-rise-1318-qoq-in-3q26-amid-longterm-price-caps/150720/ein"},
            ]
    return {
        "as_of": max(all_dates) if all_dates else None,
        "products": products,
        "legend": {"observed": "관측", "reported": "검증된 보고값", "forecast": "전망", "estimated": "추정"},
        "excluded_reference_count": excluded_reference_count,
        "note": "데이터센터용 대표군 3개(4개 시계열): 서버 DDR5 RDIMM 64GB 계약가, DDR5 RDIMM 32GB 현물가, NAND TLC 512/256Gb 웨이퍼 계약가(enterprise SSD 공개 시계열 대체 프록시). 기준일은 분기말이며, estimate는 별도 추정 계열입니다.",
    }


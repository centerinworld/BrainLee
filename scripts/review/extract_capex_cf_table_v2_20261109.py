#!/usr/bin/env python3
"""Read-only, table-scoped CapEx extraction from saved DART document ZIPs."""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

CAPEX_WORDS = ("유형자산", "건설중인자산", "토지", "건물", "구축물", "기계장치", "차량운반구", "비품", "집기", "시설장치")
EXCLUDE_WORDS = ("무형자산", "투자부동산", "사용권", "보증금", "처분", "매각")


def _text(node) -> str:
    return " ".join(node.stripped_strings)


def _number(value: str):
    value = value.replace(",", "").replace(" ", "").strip()
    if not value or value in {"-", "–", "—"}:
        return None
    negative = value.startswith("(") and value.endswith(")")
    try:
        n = float(value.strip("()"))
    except ValueError:
        return None
    return -n if negative else n


def _unit(text: str):
    for word, multiplier in (("백만원", 1_000_000), ("천원", 1_000), ("억원", 100_000_000)):
        if word in text:
            return word, multiplier
    return "원", 1


def parse_html(raw: str) -> list[dict]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(raw, "html.parser")
    tables = []
    for table_no, table in enumerate(soup.find_all("table")):
        table_text = _text(table)
        before = " ".join(_text(x) for x in table.find_all_previous(["h1", "h2", "h3", "h4", "p"], limit=4)[::-1])
        context = f"{before} {table_text[:500]}"
        title = before[-500:]
        # In document.xml the table often contains the CF sections but not the
        # page heading "현금흐름표"; the investment cash-flow label is the
        # structural fallback in that case.
        if ("현금흐름표" not in context and "투자활동으로 인한 현금흐름" not in table_text) or "투자활동" not in table_text:
            continue
        if any(word in title for word in ("유형자산 변동", "유형자산의 변동", "주석")):
            continue
        unit, multiplier = _unit(table_text)
        scope = "scope_unknown"
        if "연결" in context and "별도" not in context:
            scope = "CFS"
        elif "별도" in context and "연결" not in context:
            scope = "OFS"
        rows = []
        for tr in table.find_all("tr"):
            # DART document.xml uses custom TE cells rather than HTML td/th.
            cells = [_text(c) for c in tr.find_all(["th", "td", "te"])]
            if not cells:
                continue
            name = cells[0]
            if not any(word in name for word in CAPEX_WORDS):
                continue
            if "취득" not in name and "증가" not in name and "구입" not in name:
                continue
            if any(word in name for word in EXCLUDE_WORDS):
                continue
            nums = [_number(x) for x in re.findall(r"\(?-?\d[\d,]*\)?|[-–—]", " | ".join(cells))]
            rows.append({"account_nm": name, "cells": cells, "values": nums, "unit": unit, "multiplier": multiplier, "normalized_values": [None if n is None else n * multiplier for n in nums]})
        if rows:
            tables.append({"table_no": table_no, "title": title, "unit": unit, "multiplier": multiplier, "scope": scope, "rows": rows})
    return tables


def parse_zip(path: str | Path) -> dict:
    path = Path(path)
    with zipfile.ZipFile(path) as archive:
        docs = [n for n in archive.namelist() if n.lower().endswith((".xml", ".html", ".htm"))]
        tables = []
        for name in docs:
            raw = archive.read(name)
            text = raw.decode("utf-8", errors="ignore")
            if "<" not in text:
                text = raw.decode("cp949", errors="ignore")
            tables.extend({"document": name, **t} for t in parse_html(text))
    return {"path": str(path), "tables": tables, "table_count": len(tables), "scope": tables[0]["scope"] if len({t["scope"] for t in tables}) == 1 and tables else "scope_unknown"}


def extract(path: str | Path) -> list[dict]:
    """Return only rows from scoped cash-flow investment tables."""
    result = parse_zip(path)
    return [row for table in result["tables"] for row in table["rows"]]

"""Read-only, fail-closed product-mix row audit.

The input is JSON (an object with ``scope`` and ``rows`` or a bare row list).
The output is JSONL, one result per source row, in source order.  This module
does not import db_utils and cannot write company_product_mix.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

AGGREGATES = {"소계", "계", "합계", "총계", "전체", "매출액", "매출총액", "영업수익"}
GEOGRAPHY = {"내수", "수출", "국내", "해외", "국내외", "내국", "외국"}
CHANNEL = {"직접판매", "대리점", "온라인", "오프라인", "도매", "소매", "판매"}


def _norm(value: object) -> str:
    return re.sub(r"\s+", "", str(value or "")).strip()


def classify_row(row: dict, *, seen_scopes: set[tuple] | None = None) -> dict:
    """Classify one source row without using numeric coincidence as evidence."""
    label = _norm(row.get("label", row.get("product_name")))
    category = _norm(row.get("category"))
    hierarchy = [_norm(x) for x in row.get("hierarchy", []) if _norm(x)]
    units = _norm(row.get("unit"))
    source = str(row.get("source_identity", row.get("source", "")))
    scope = (str(row.get("company", row.get("stock_code", ""))),
             str(row.get("year", "")), str(row.get("statement", "")),
             source, label)
    reasons: list[str] = []
    if not label:
        cls, reasons = "unknown", ["MISSING_LABEL"]
    elif not row.get("company", row.get("stock_code")) or not row.get("year") or not row.get("statement"):
        cls, reasons = "unknown", ["MISSING_SCOPE"]
    elif row.get("period") and str(row["period"]) not in {str(row.get("year")), "annual", "FY"}:
        cls, reasons = "unknown", ["MIXED_PERIOD"]
    elif row.get("percentage") is not None:
        try:
            pct = float(str(row["percentage"]).replace(",", ""))
            if not 0 <= pct <= 100:
                raise ValueError
        except (TypeError, ValueError):
            cls, reasons = "unknown", ["MALFORMED_PERCENTAGE"]
    elif any(x in AGGREGATES for x in [label, category] + hierarchy):
        cls, reasons = "aggregate", ["AGGREGATE_LABEL"]
    elif label in GEOGRAPHY or category in GEOGRAPHY:
        cls, reasons = "geography", ["GEOGRAPHY_LABEL"]
    elif label in CHANNEL or category in CHANNEL:
        cls, reasons = "channel", ["SALES_CHANNEL_LABEL"]
    elif hierarchy and any(x in AGGREGATES | GEOGRAPHY | CHANNEL for x in hierarchy):
        cls, reasons = "unknown", ["CONFLICTING_HIERARCHY"]
    elif not units:
        cls, reasons = "unknown", ["MISSING_UNIT"]
    else:
        cls, reasons = "product", ["PRODUCT_LABEL_WITH_SCOPE"]

    held = False
    duplicate = seen_scopes is not None and scope in seen_scopes
    if duplicate:
        held, reasons = True, reasons + ["DUPLICATE_SOURCE_ROW"]
    if cls == "unknown":
        held = True
    if cls in {"unknown", "aggregate"} and any(r in reasons for r in ("MIXED_PERIOD", "CONFLICTING_HIERARCHY")):
        held = True
    return {"source_order": row.get("source_order"), "source_identity": source,
            "company": scope[0], "year": scope[1], "statement": scope[2],
            "label": label, "class": cls, "reason_codes": reasons, "held": held}


def audit(payload: dict | list[dict]) -> list[dict]:
    rows = payload if isinstance(payload, list) else payload.get("rows", [])
    seen: set[tuple] = set()
    out = []
    for i, row in enumerate(rows):
        item = dict(row)
        item.setdefault("source_order", i)
        result = classify_row(item, seen_scopes=seen)
        scope = (result["company"], result["year"], result["statement"],
                 result["source_identity"], result["label"])
        seen.add(scope)
        out.append(result)

    # Numeric equality is only a corroborating signal after both rows are
    # semantically classified as aggregates.  Keep and hold the whole group
    # when different source identities or labels create a double-total case.
    total_groups: dict[tuple, list[dict]] = {}
    for result, row in zip(out, rows):
        if result["class"] != "aggregate":
            continue
        amount = row.get("amount", row.get("revenue"))
        try:
            amount_key = round(float(str(amount).replace(",", "")), 12)
        except (TypeError, ValueError):
            continue
        key = (result["company"], result["year"], result["statement"], amount_key)
        total_groups.setdefault(key, []).append(result)
    for group in total_groups.values():
        if len(group) > 1 and len({(x["source_identity"], x["label"]) for x in group}) > 1:
            for result in group:
                result["held"] = True
                result["reason_codes"].append("DOUBLE_TOTAL_AMBIGUITY")
    return out


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Read-only product-mix row audit")
    ap.add_argument("input", type=Path)
    args = ap.parse_args(argv)
    payload = json.loads(args.input.read_text(encoding="utf-8"))
    for result in audit(payload):
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

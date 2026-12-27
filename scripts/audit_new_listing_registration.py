"""Read-only new-listing registration consistency audit.

The input is a JSON fixture, not a database connection.  This makes the
contract deterministic and guarantees audit mode cannot write production data.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

FIELDS = ("universe", "history", "price")


def _day(value: str) -> date:
    return date.fromisoformat(value[:10])


def audit_registration(fixture: dict) -> dict:
    expected = {str(r["code"]).strip().upper(): r for r in fixture.get("symbols", [])}
    stores = {name: fixture.get(name, []) for name in FIELDS}
    gaps: dict[str, list[dict]] = defaultdict(list)

    def add(category: str, code: str, store: str, detail: str) -> None:
        gaps[category].append({"code": code, "store": store, "detail": detail})

    for code, spec in sorted(expected.items()):
        listed = _day(spec["listed_from"])
        retired = _day(spec["retired_from"]) if spec.get("retired_from") else None
        for store in FIELDS:
            rows = [r for r in stores[store] if str(r.get("code", "")).upper() == code]
            keys = [tuple(sorted(r.items())) for r in rows]
            if not rows:
                add("missing", code, store, "no rows")
            for key, count in sorted(Counter(keys).items()):
                if count > 1:
                    add("duplicate", code, store, f"identical_rows={count}")
            for row in rows:
                observed = _day(row.get("date") or row.get("effective_from") or row.get("trade_date"))
                if observed < listed:
                    add("premature", code, store, f"{observed.isoformat()} before listed_from={listed.isoformat()}")
                if retired and observed >= retired:
                    add("retired", code, store, f"{observed.isoformat()} on/after retired_from={retired.isoformat()}")
        history = [r for r in stores["history"] if str(r.get("code", "")).upper() == code]
        for row in history:
            start = _day(row["effective_from"])
            end = _day(row["effective_to"]) if row.get("effective_to") else None
            if start < listed:
                add("premature", code, "history", f"effective_from={start.isoformat()} before listed_from")
            if retired and (end is None or end > retired):
                add("retired", code, "history", f"effective_to={row.get('effective_to') or 'open'} crosses retirement")

    for category in gaps:
        gaps[category].sort(key=lambda x: (x["code"], x["store"], x["detail"]))
    return {"symbols": sorted(expected), "counts": {k: len(gaps.get(k, [])) for k in ("missing", "premature", "duplicate", "retired")}, "gaps": dict(gaps), "read_only": True}


def render_report(result: dict) -> str:
    lines = ["# New-listing registration audit", "", "Status: READ-ONLY (fixture comparison; no production DB writes)", "", "## Counts", "", "| Category | Rows |", "|---|---:|"]
    lines += [f"| {k} | {result['counts'][k]} |" for k in ("missing", "premature", "duplicate", "retired")]
    lines += ["", "## Gaps", ""]
    for category in ("missing", "premature", "duplicate", "retired"):
        lines.append(f"### {category}")
        rows = result["gaps"].get(category, [])
        if rows:
            lines.extend(f"- `{r['code']}` / {r['store']}: {r['detail']}" for r in rows)
        else:
            lines.append("- none")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("fixture", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    result = audit_registration(json.loads(args.fixture.read_text()))
    output = render_report(result)
    if args.report:
        args.report.write_text(output)
    else:
        print(output, end="")
    print(json.dumps(result, sort_keys=True), file=__import__("sys").stderr)


if __name__ == "__main__":
    main()

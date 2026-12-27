#!/usr/bin/env python3
"""Build the ST-07 retired/discarded strategy inventory.

This is a deterministic, read-only catalog boundary.  It does not import the
backtest runner, open a database, or mutate a registry.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

CLASSES = {"data_error", "poor_performance", "overfitting"}
REQUIRED = {"strategy_key", "status", "reason", "source_record"}
ROW_RE = re.compile(r"^\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*(retired|discarded)\s*\|", re.I)


class InventoryError(ValueError):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_catalog(path: Path | None, repo_root: Path) -> tuple[list[dict[str, Any]], str, str]:
    if path is not None:
        raw = path.read_bytes()
        payload = json.loads(raw)
        rows = payload.get("strategies", payload) if isinstance(payload, dict) else payload
        if not isinstance(rows, list):
            raise InventoryError("catalog must be a list or an object with strategies")
        return rows, str(path), sha256_bytes(raw)

    source = repo_root / "docs/Stock_Strategy.md"
    raw = source.read_bytes()
    rows: list[dict[str, Any]] = []
    for line_no, line in enumerate(raw.decode("utf-8").splitlines(), 1):
        match = ROW_RE.match(line)
        if match:
            key, label, status = (value.strip() for value in match.groups())
            rows.append({
                "strategy_key": key,
                "status": status.lower(),
                "reason": "retired_status_only",
                "source_record": f"docs/Stock_Strategy.md:{line_no}",
                "label": label,
                "run_set": None,
            })
    return rows, str(source.relative_to(repo_root)), sha256_bytes(raw)


def classify(row: dict[str, Any]) -> tuple[str, list[dict[str, str]]]:
    key = str(row["strategy_key"])
    evidence: list[dict[str, str]] = []
    for item in row.get("evidence") or []:
        if not isinstance(item, dict) or item.get("class") not in CLASSES:
            raise InventoryError(f"unknown evidence class for {key}")
        evidence.append({
            "path": str(item.get("path", row["source_record"])),
            "locator": str(item.get("locator", "recorded evidence")),
            "class": str(item["class"]),
        })
    classes = {item["class"] for item in evidence}
    if len(classes) > 1:
        raise InventoryError(f"conflicting evidence for {key}: {sorted(classes)}")
    return (next(iter(classes)) if classes else "unclassified"), evidence


def build(rows: list[dict[str, Any]], source: str, input_sha256: str) -> dict[str, Any]:
    seen: set[str] = set()
    output: list[dict[str, Any]] = []
    for raw in rows:
        if not isinstance(raw, dict) or not REQUIRED.issubset(raw):
            raise InventoryError("each catalog row requires strategy_key/status/reason/source_record")
        key = str(raw["strategy_key"]).strip()
        if not key or key in seen:
            raise InventoryError(f"duplicate strategy identity: {key!r}")
        seen.add(key)
        status = str(raw["status"]).lower()
        if status not in {"retired", "discarded"}:
            continue
        retest_class, evidence = classify(raw)
        output.append({
            "strategy_key": key,
            "status": status,
            "reason": str(raw["reason"]),
            "source_record": str(raw["source_record"]),
            "run_set": raw.get("run_set"),
            "retest_class": retest_class,
            "evidence": evidence,
            "runnable": raw.get("runnable"),
            "dependencies": sorted(raw.get("dependencies") or []),
        })
    output.sort(key=lambda item: item["strategy_key"])
    counts = {"catalog_rows": len(rows), "retired_or_discarded": len(output)}
    for name in ("data_error", "poor_performance", "overfitting", "unclassified"):
        counts[name] = sum(item["retest_class"] == name for item in output)
    return {
        "schema_version": "st07.v1",
        "task": "ST-07",
        "mode": "read_only_catalog_snapshot",
        "input": {"source": source, "sha256": input_sha256},
        "counts": counts,
        "side_effects": {"db_writes": 0, "backtest_executions": 0, "external_calls": 0},
        "strategies": output,
    }


def render_report(inv: dict[str, Any]) -> str:
    lines = [
        "# ST-07 retired strategy inventory", "",
        f"Input SHA-256: `{inv['input']['sha256']}`", "",
        "Read-only deterministic inventory; no database, backtest, registry, promotion, or external calls.", "",
        "| strategy_key | status | retest_class | reason | source | run-set |",
        "|---|---|---|---|---|---|",
    ]
    for row in inv["strategies"]:
        lines.append("| {strategy_key} | {status} | {retest_class} | {reason} | {source_record} | {run_set} |".format(**row))
    lines.extend([
        "", "## Manifest", "", f"- Inventory rows: `{len(inv['strategies'])}` (unique by strategy_key)",
        f"- Counts: `{json.dumps(inv['counts'], sort_keys=True)}`",
        "- Side effects: DB writes 0; backtest executions 0; external calls 0.",
        "- Missing or contradictory class evidence is `unclassified` (fail closed).",
    ])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", type=Path)
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    rows, source, digest = load_catalog(args.catalog, args.repo_root)
    inventory = build(rows, source, digest)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(inventory, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(render_report(inventory), encoding="utf-8")
    print(json.dumps({"rows": len(inventory["strategies"]), "input_sha256": digest, "output": str(args.output)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Deterministic, read-only classifier for `financial_field_verification` 미분류 cells.

This is the 2026-10-06 C3 audit entrypoint, rebuilt as an evidence-only CLI.  It
does not change financial rows, verification flags, or schema.  Every output row
carries a primary reason code, all supporting reason codes, the CFS/OFS and
period basis it used, unit provenance, and a confidence.  Missing evidence is
reported as insufficient, never promoted to a correction.

Inputs
------
Production (default)
    Reads ``financial_field_verification`` with ``status='원인 조사'`` and
    ``cause='미분류'`` through a **read-only** primary connection, ordered by
    ``(stock_code, year, quarter, report_type, field)``.

Fixture / audit replay
    ``--verification-json`` accepts JSON, JSONL, or CSV rows.  ``--config-json``
    supplies fiscal month / reporting currency / unit-scale facts.  ``--dart-jsonl``
    may be repeated.  Fixture mode never imports or connects to the database.

DART evidence precedence
------------------------
Only ``ok=true`` DART records with CFS/OFS are evidence.  Records are grouped by
``(stock_code, year, quarter, report_type)`` and the lowest priority tier wins:

    0  OFS-extra files / caller-supplied explicit files
    1  dart_cf_full.jsonl, dart_cf_2016_2022.jsonl
    2  older overlapping period files

Records with the same key and same winning tier must agree byte-for-field; a
same-tier disagreement is ``duplicate_dart_conflict`` and fails closed.  Lower
tier records are never merged field-by-field.  A lower-tier disagreement is
surfaced as ``source_precedence_conflict`` and downgrades confidence.

Outputs
-------
CSV rows sorted by ``(stock_code, year, quarter, report_type, field)`` plus a
deterministic JSON summary on stdout (and optionally ``--summary-json``).
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import math
import sys
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "research_outputs" / "financial_rereview_20261002"
DEFAULT_OUTPUT = SRC / "unclassified_fields_20261006.csv"
SCHEMA_VERSION = "unclassified_field_audit.v1"

KEY = {
    "revenue": "revenue",
    "operating_profit": "operating_profit",
    "net_income": "ni_parent",
    "total_assets": "total_assets",
    "total_liabilities": "total_liabilities",
    "total_equity": "equity_parent",
    "operating_cf": "ocf",
    "investing_cf": "icf",
    "financing_cf": "fcf",
    "capex": "capex",
    "depreciation": "depreciation",
    "depreciation_amortization": "depreciation",
}
ALT = {"net_income": "ni_total", "total_equity": "equity_total"}

DEFAULT_DART_NAMES = (
    "dart_cf_2016_2022.jsonl",
    "dart_cf_full.jsonl",
    "dart_cf_ofs_extra.jsonl",
    "dart_cf_ofs_extra_2021_2022.jsonl",
    "dart_cf_ofs_extra_annual_2023_2024.jsonl",
)
SOURCE_PRIORITY = {
    "dart_cf_ofs_extra.jsonl": 0,
    "dart_cf_ofs_extra_2021_2022.jsonl": 0,
    "dart_cf_ofs_extra_annual_2023_2024.jsonl": 0,
    "dart_cf_full.jsonl": 1,
    "dart_cf_2016_2022.jsonl": 1,
    "dart_cf_nondec_2026_CFS.jsonl": 1,
    "dart_cf_nondec_2026_OFS.jsonl": 1,
    "dart_cf_2016_2020.jsonl": 2,
    "dart_cf_2021_2022.jsonl": 2,
}
DEFAULT_PRIORITY = 0

ABS_TOL_KRW = 2_000_000.0
NAVER_ABS_TOL = 100_000_000.0
NAVER_REL_TOL = 0.005
FX_REL_TOL = 0.005
UNIT_SCALES = (1_000.0, 1_000_000.0, 1_000_000_000.0)

CSV_FIELDS = [
    "stock_code", "year", "quarter", "period_label", "report_type", "fs_basis",
    "field", "db_value", "fnguide_value", "naver_value", "dart_value",
    "dart_restated_value", "dart_restated_from_year", "dart_account",
    "dart_source", "unit_label", "unit_scale_config", "unit_scale_ratio",
    "status", "primary_reason_code", "reason_codes", "confidence",
    "candidate_action", "evidence_text",
]


class InputError(ValueError):
    """Invalid or conflicting caller input; the CLI must not classify it."""


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _code(value: Any) -> str:
    value = _text(value)
    return value.zfill(6) if value.isdigit() and len(value) <= 6 else value


def _int(value: Any, name: str) -> int:
    if value is None or (isinstance(value, str) and not value.strip()):
        raise InputError(f"missing integer field: {name}")
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise InputError(f"invalid integer field {name}: {value!r}") from exc


def _num(value: Any, name: str = "value") -> float | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        raise InputError(f"invalid numeric field {name}: {value!r}")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise InputError(f"invalid numeric field {name}: {value!r}") from exc
    if not math.isfinite(number):
        raise InputError(f"non-finite numeric field {name}: {value!r}")
    return number


def _fs(value: Any) -> str:
    raw = _text(value)
    upper = raw.upper()
    if upper in ("CFS", "OFS"):
        return upper
    if raw in ("연결", "연결재무제표"):
        return "CFS"
    if raw in ("별도", "별도재무제표"):
        return "OFS"
    return upper


def _period_label(quarter: int) -> str:
    if quarter == 0:
        return "FY"
    if quarter in (1, 2, 3):
        return f"Q{quarter}"
    if quarter == 4:
        return "DERIVED_Q4"
    return "UNKNOWN"


def _fingerprint(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _num_map(value: Any) -> dict[str, float]:
    if not isinstance(value, dict):
        return {}
    out: dict[str, float] = {}
    for key, item in value.items():
        number = _num(item, f"dart.{key}")
        if number is not None:
            out[str(key)] = number
    return out


def _close(a: float | None, b: float | None, *, rel_tol: float = 0.0,
           abs_tol: float = ABS_TOL_KRW) -> bool:
    if a is None or b is None:
        return False
    return abs(a - b) <= max(abs_tol, abs(b) * rel_tol)


def _close_naver(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return False
    return abs(a - b) <= max(NAVER_ABS_TOL, abs(b) * NAVER_REL_TOL)


def _unit_scale_mismatch(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or b == 0:
        return None
    ratio = abs(a / b)
    for scale in UNIT_SCALES:
        if abs(ratio / scale - 1.0) <= 0.005 or abs(ratio * scale - 1.0) <= 0.005:
            return scale
    return None


def _source_priority(path: Path) -> int:
    return SOURCE_PRIORITY.get(path.name, DEFAULT_PRIORITY)


def _source_name(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return path.name


def _read_text_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise InputError(f"input file does not exist: {path}")
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        value = json.loads(text or "[]")
        if isinstance(value, dict):
            value = value.get("rows", value.get("verification_rows", []))
        if not isinstance(value, list):
            raise InputError(f"JSON input must be an array or contain rows: {path}")
        return [dict(row) for row in value]
    if path.suffix.lower() == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _normalise_verification(row: dict[str, Any]) -> dict[str, Any]:
    code = _code(row.get("stock_code", row.get("code")))
    if not code:
        raise InputError("verification row is missing stock_code")
    report_type_raw = _text(row.get("report_type", row.get("fs")))
    report_type = _fs(report_type_raw)
    field = _text(row.get("field"))
    if not field:
        raise InputError(f"verification row is missing field: {code}")
    quarter = _int(row.get("quarter"), "quarter")
    if quarter not in (0, 1, 2, 3, 4):
        raise InputError(f"invalid quarter for {code}: {quarter}")
    unit = _text(row.get("unit", row.get("unit_label")))
    return {
        "stock_code": code,
        "year": _int(row.get("year"), "year"),
        "quarter": quarter,
        "report_type": report_type,
        "report_type_raw": report_type_raw,
        "field": field,
        "db_value": _num(row.get("db_value", row.get("db")), "db_value"),
        "fnguide_value": _num(row.get("fnguide_value", row.get("fnguide")), "fnguide_value"),
        "naver_value": _num(row.get("naver_value", row.get("naver")), "naver_value"),
        "unit": unit,
        "unit_scale": _num(row.get("unit_scale"), "unit_scale"),
    }


def load_verification_rows(path: Path) -> tuple[list[dict[str, Any]], int]:
    rows = [_normalise_verification(row) for row in _read_text_rows(path)]
    grouped: dict[tuple, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in rows:
        grouped[(row["stock_code"], row["year"], row["quarter"],
                 row["report_type"], row["field"])].append(row)
    deduped: list[dict[str, Any]] = []
    identical = 0
    for key, group in sorted(grouped.items()):
        fingerprints = {_fingerprint(row) for row in group}
        if len(fingerprints) > 1:
            raise InputError(
                "conflicting duplicate verification rows for "
                f"{key}: {len(group)} rows with {len(fingerprints)} distinct payloads"
            )
        identical += len(group) - 1
        deduped.append(min(group, key=_fingerprint))
    deduped.sort(key=lambda row: (
        row["stock_code"], row["year"], row["quarter"],
        row["report_type"], row["field"],
    ))
    return deduped, identical


def load_dart(paths: Iterable[Path]) -> dict[str, Any]:
    ordered = sorted((Path(p) for p in paths), key=lambda p: (str(p), p.name))
    grouped: dict[tuple, list[dict[str, Any]]] = collections.defaultdict(list)
    skipped_ok_false = 0
    for path in ordered:
        if not path.exists():
            raise InputError(f"DART JSONL file does not exist: {path}")
        source = _source_name(path)
        priority = _source_priority(path)
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise InputError(f"invalid DART JSONL {path}:{line_no}: {exc}") from exc
            if not record.get("ok"):
                skipped_ok_false += 1
                continue
            fs = _fs(record.get("fs"))
            if fs not in ("CFS", "OFS"):
                continue
            key = (
                _code(record.get("code")),
                _int(record.get("year"), "dart.year"),
                _int(record.get("q"), "dart.q"),
                fs,
            )
            payload = {
                "vals": _num_map(record.get("vals")),
                "vals_prev": _num_map(record.get("vals_prev")),
            }
            grouped[key].append({
                "payload": payload,
                "fingerprint": _fingerprint(payload),
                "source": source,
                "priority": priority,
                "line_no": line_no,
            })

    evidence: dict[tuple, dict[str, Any]] = {}
    conflicts: set[tuple] = set()
    identical_duplicates = 0
    lower_priority_conflicts = 0
    lower_priority_superseded = 0
    for key, records in sorted(grouped.items()):
        winning_priority = min(record["priority"] for record in records)
        winners = [record for record in records if record["priority"] == winning_priority]
        winning_fingerprints = {record["fingerprint"] for record in winners}
        if len(winning_fingerprints) > 1:
            conflicts.add(key)
            continue
        winner = min(winners, key=lambda r: (r["source"], r["line_no"]))
        identical_duplicates += len(winners) - 1
        winners_fp = winner["fingerprint"]
        lower = [record for record in records if record["priority"] > winning_priority]
        lower_priority_superseded += len(lower)
        differing_lower = [record for record in lower
                           if record["fingerprint"] != winners_fp]
        lower_priority_conflicts += len(differing_lower)
        evidence[key] = {
            "payload": winner["payload"],
            "source": winner["source"],
            "priority": winning_priority,
            "superseded": sorted({record["source"] for record in lower}),
            "lower_priority_conflict": bool(differing_lower),
            "lower_priority_sources": sorted({record["source"] for record in differing_lower}),
        }

    fs_index: dict[tuple, set[str]] = collections.defaultdict(set)
    period_index: dict[tuple, set[int]] = collections.defaultdict(set)
    for code, year, quarter, fs in evidence:
        fs_index[(code, year, quarter)].add(fs)
        period_index[(code, year, fs)].add(quarter)
    return {
        "evidence": evidence,
        "conflicts": conflicts,
        "fs_index": fs_index,
        "period_index": period_index,
        "stats": {
            "dart_files": len(ordered),
            "dart_records_ok": sum(len(records) for records in grouped.values()),
            "dart_skipped_not_ok": skipped_ok_false,
            "dart_duplicate_identical": identical_duplicates,
            "dart_conflicting_keys": len(conflicts),
            "dart_lower_priority_superseded": lower_priority_superseded,
            "dart_lower_priority_conflicts": lower_priority_conflicts,
        },
    }


def load_config(path: Path | None) -> dict[str, Any]:
    config: dict[str, Any] = {
        "fiscal_month": {},
        "reporting_currency": {},
        "unit_scale_fixed": {},
        "dart_unit_error": set(),
    }
    if path is None:
        return config
    if not path.exists():
        raise InputError(f"config file does not exist: {path}")
    raw = json.loads(path.read_text(encoding="utf-8") or "{}")
    if not isinstance(raw, dict):
        raise InputError("config JSON must be an object")
    for name in ("fiscal_month", "reporting_currency", "unit_scale_fixed"):
        value = raw.get(name, {})
        if not isinstance(value, dict):
            raise InputError(f"config.{name} must be an object")
        config[name] = {_code(code): _text(item) for code, item in value.items()}
    unit_errors = raw.get("dart_unit_error", [])
    if isinstance(unit_errors, dict):
        unit_errors = [code for code, value in unit_errors.items() if value]
    if isinstance(unit_errors, str):
        unit_errors = [unit_errors]
    config["dart_unit_error"] = {_code(code) for code in unit_errors}
    return config


def load_db_rows_and_config() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Read the production source through a read-only connection only."""
    from db_compat import connect_primary_db  # local import: fixture mode never loads it

    conn = connect_primary_db(timeout=600, readonly=True)
    try:
        rows = [dict(row) for row in conn.execute(
            """SELECT stock_code, year, quarter, report_type, field,
                      db_value, fnguide_value, naver_value
               FROM financial_field_verification
               WHERE status='원인 조사' AND COALESCE(cause,'')='미분류'
               ORDER BY stock_code, year, quarter, report_type, field"""
        ).fetchall()]
        config: dict[str, Any] = {
            "fiscal_month": {}, "reporting_currency": {},
            "unit_scale_fixed": {}, "dart_unit_error": set(),
        }
        mapping = {
            "fs_quirk:fiscal_month": "fiscal_month",
            "fs_quirk:reporting_currency": "reporting_currency",
            "fs_quirk:unit_scale_fixed": "unit_scale_fixed",
        }
        for code, key, value in conn.execute(
            """SELECT stock_code, config_key, config_value
               FROM stock_collection_config
               WHERE config_key IN ('fs_quirk:fiscal_month','fs_quirk:reporting_currency',
                                    'fs_quirk:unit_scale_fixed','fs_quirk:dart_unit_error')
               ORDER BY stock_code, config_key"""
        ).fetchall():
            code = _code(code)
            if key == "fs_quirk:dart_unit_error":
                config["dart_unit_error"].add(code)
            else:
                config[mapping[key]][code] = _text(value)
        return rows, config
    finally:
        conn.close()


def _account_value(values: dict[str, float], field: str) -> tuple[float | None, str, str]:
    primary = KEY[field]
    if primary in values:
        return values[primary], primary, "primary"
    alternate = ALT.get(field)
    if alternate and alternate in values:
        return values[alternate], alternate, "alternate"
    return None, primary, "missing"


def _unit_error_configured(config: dict[str, Any], code: str) -> bool:
    return code in config.get("dart_unit_error", set())


def _result(row: dict[str, Any], *, primary: str, reasons: list[str], status: str,
            confidence: str, candidate_action: str, evidence: list[str],
            dart_value: float | None = None, restated: float | None = None,
            restated_from: int | None = None, dart_account: str = "",
            dart_source: str = "", fs_basis: str = "",
            unit_label: str = "", unit_scale_config: float | None = None,
            unit_scale_ratio: float | None = None) -> dict[str, Any]:
    ordered: list[str] = []
    for reason in [primary, *reasons]:
        if reason and reason not in ordered:
            ordered.append(reason)
    return {
        "stock_code": row["stock_code"],
        "year": row["year"],
        "quarter": row["quarter"],
        "period_label": _period_label(row["quarter"]),
        "report_type": row.get("report_type") or row.get("report_type_raw", ""),
        "fs_basis": fs_basis or f"requested={row.get('report_type') or row.get('report_type_raw') or 'unknown'}",
        "field": row["field"],
        "db_value": row.get("db_value"),
        "fnguide_value": row.get("fnguide_value"),
        "naver_value": row.get("naver_value"),
        "dart_value": dart_value,
        "dart_restated_value": restated,
        "dart_restated_from_year": restated_from,
        "dart_account": dart_account,
        "dart_source": dart_source,
        "unit_label": unit_label,
        "unit_scale_config": unit_scale_config,
        "unit_scale_ratio": unit_scale_ratio,
        "status": status,
        "primary_reason_code": primary,
        "reason_codes": ordered,
        "confidence": confidence,
        "candidate_action": candidate_action,
        "evidence_text": "; ".join(item for item in evidence if item),
    }


def classify_row(row: dict[str, Any], dart: dict[str, Any],
                 config: dict[str, Any]) -> dict[str, Any]:
    code = row["stock_code"]
    year = row["year"]
    quarter = row["quarter"]
    fs = row["report_type"]
    field = row["field"]
    fiscal_month = config["fiscal_month"].get(code, "12")
    reporting_currency = config["reporting_currency"].get(code, "KRW")
    configured_scale = _num(
        config["unit_scale_fixed"].get(code, "1"), "unit_scale_fixed"
    ) or 1.0
    unit_label = row.get("unit") or reporting_currency or "KRW"
    unit_scale_config = row.get("unit_scale") or configured_scale
    fs_basis = f"requested={fs or row.get('report_type_raw') or 'unknown'}"
    reasons: list[str] = []
    evidence: list[str] = []

    def finish(primary: str, status: str, confidence: str = "low",
               action: str = "none", **kwargs: Any) -> dict[str, Any]:
        return _result(
            row, primary=primary, reasons=reasons, status=status,
            confidence=confidence, candidate_action=action, evidence=evidence,
            fs_basis=fs_basis, unit_label=unit_label,
            unit_scale_config=unit_scale_config, **kwargs,
        )

    if field not in KEY:
        evidence.append(f"field {field!r} has no approved DART account mapping")
        return finish("unsupported_field", "insufficient_evidence")

    if fiscal_month != "12":
        evidence.append(f"fiscal_month={fiscal_month}; DART annual/quarter alignment is not assumed")
        return finish("fiscal_calendar_mismatch", "insufficient_evidence")

    if quarter == 4:
        evidence.append("quarter=4 is a derived period; no exact DART 3-month Q4 cell is used")
        return finish("derived_period_no_evidence", "insufficient_evidence")

    if fs not in ("CFS", "OFS"):
        evidence.append(f"report_type={fs or 'empty'!r}; CFS/OFS basis is required")
        return finish("fs_basis_missing", "insufficient_evidence")

    key = (code, year, quarter, fs)
    if key in dart["conflicts"]:
        alt_fs = sorted(dart["fs_index"].get((code, year, quarter), set()) - {fs})
        if alt_fs:
            fs_basis = f"requested={fs};available={','.join(alt_fs)}"
        evidence.append(
            "conflicting DART evidence at the same precedence tier for "
            f"({code},{year},{quarter},{fs})"
        )
        return finish("duplicate_dart_conflict", "insufficient_evidence")

    record = dart["evidence"].get(key)
    if record is None:
        alt_fs = sorted(dart["fs_index"].get((code, year, quarter), set()) - {fs})
        alt_periods = sorted(dart["period_index"].get((code, year, fs), set()) - {quarter})
        if alt_fs:
            fs_basis = f"requested={fs};available={','.join(alt_fs)}"
            evidence.append(
                f"no exact DART {fs} evidence; same period exists only for {','.join(alt_fs)}"
            )
            primary = "missing_dart_fs_mismatch"
        elif alt_periods:
            evidence.append(
                f"no exact DART quarter={quarter} evidence; same fiscal year/fs exists for "
                f"quarter(s) {','.join(str(q) for q in alt_periods)}"
            )
            primary = "missing_dart_period_mismatch"
        else:
            evidence.append(f"no DART record for exact key ({code},{year},{quarter},{fs})")
            primary = "missing_dart_evidence"
        if row.get("fnguide_value") is None:
            reasons.append("missing_fnguide_evidence")
        if row.get("db_value") is None:
            reasons.append("missing_db_evidence")
        return finish(primary, "insufficient_evidence")

    payload = record["payload"]
    dart_value, dart_account, account_basis = _account_value(payload["vals"], field)
    dart_source = record["source"]
    if account_basis == "alternate":
        evidence.append(
            f"primary account {KEY[field]} absent; alternate account {dart_account} used"
        )
    if record.get("lower_priority_conflict"):
        reasons.append("source_precedence_conflict")
        evidence.append(
            "lower-priority DART evidence differs in "
            f"{','.join(record['lower_priority_sources'])}; canonical tier retained"
        )
    if dart_value is None:
        evidence.append(f"DART record lacks account {dart_account or KEY[field]}")
        return finish(
            "missing_dart_account_evidence", "insufficient_evidence",
            dart_value=None, dart_account=dart_account, dart_source=dart_source,
        )

    restated = None
    restated_from = None
    if quarter == 0:
        next_key = (code, year + 1, 0, fs)
        next_record = dart["evidence"].get(next_key)
        if next_record is not None:
            restated = next_record["payload"]["vals_prev"].get(dart_account)
            restated_from = year + 1 if restated is not None else None

    fnguide = row.get("fnguide_value")
    db_value = row.get("db_value")
    naver = row.get("naver_value")
    evidence.append(
        f"db={db_value!r}; fnguide={fnguide!r}; dart={dart_value!r}; "
        f"source={dart_source}; account={dart_account}"
    )

    if fnguide is None:
        evidence.append("FnGuide value absent; no classification is inferred")
        return finish(
            "missing_fnguide_evidence", "insufficient_evidence",
            dart_value=dart_value, restated=restated, restated_from=restated_from,
            dart_account=dart_account, dart_source=dart_source,
        )
    if db_value is None:
        evidence.append("DB value absent; missing DB evidence is not a DB error")
        return finish(
            "missing_db_evidence", "insufficient_evidence",
            dart_value=dart_value, restated=restated, restated_from=restated_from,
            dart_account=dart_account, dart_source=dart_source,
        )

    rel_tol = FX_REL_TOL if reporting_currency and reporting_currency.upper() != "KRW" else 0.0
    if naver is not None and not _close_naver(naver, fnguide):
        evidence.append(
            f"Naver={naver!r} disagrees with FnGuide={fnguide!r} beyond the secondary-source tolerance"
        )
        return finish(
            "source_disagreement_naver", "disagreement",
            dart_value=dart_value, restated=restated, restated_from=restated_from,
            dart_account=dart_account, dart_source=dart_source,
        )

    scale = (_unit_scale_mismatch(dart_value, db_value)
             or _unit_scale_mismatch(dart_value, fnguide)
             or _unit_scale_mismatch(db_value, fnguide))
    if scale is not None:
        evidence.append(f"values differ by a {scale:g}x unit scale; unit basis is unresolved")
        return finish(
            "unit_scale_mismatch", "insufficient_evidence",
            dart_value=dart_value, restated=restated, restated_from=restated_from,
            dart_account=dart_account, dart_source=dart_source, unit_scale_ratio=scale,
        )
    if configured_scale != 1.0:
        evidence.append(
            f"configured unit_scale_fixed={configured_scale:g}; raw values are not compared"
        )
        return finish(
            "unit_scale_configured", "insufficient_evidence",
            dart_value=dart_value, restated=restated, restated_from=restated_from,
            dart_account=dart_account, dart_source=dart_source,
        )
    if _unit_error_configured(config, code):
        evidence.append(
            "fs_quirk:dart_unit_error is configured for this stock; unit evidence is unresolved"
        )
        return finish(
            "unit_error_configured", "insufficient_evidence",
            dart_value=dart_value, restated=restated, restated_from=restated_from,
            dart_account=dart_account, dart_source=dart_source,
        )

    dart_matches_fnguide = _close(dart_value, fnguide, rel_tol=rel_tol)
    dart_matches_db = _close(dart_value, db_value, rel_tol=rel_tol)
    db_matches_fnguide = _close(db_value, fnguide, rel_tol=rel_tol)

    if account_basis == "alternate":
        if dart_matches_fnguide and db_matches_fnguide:
            evidence.append("alternate account matches FnGuide and DB; basis label preserved")
            return finish(
                "definition_account_basis", "classified", "medium", "definition_candidate_for_review",
                dart_value=dart_value, restated=restated, restated_from=restated_from,
                dart_account=dart_account, dart_source=dart_source,
            )
        if dart_matches_fnguide and not db_matches_fnguide:
            evidence.append("alternate account matches FnGuide but DB does not; primary account absent")
            return finish(
                "definition_account_basis_ambiguous", "insufficient_evidence",
                dart_value=dart_value, restated=restated, restated_from=restated_from,
                dart_account=dart_account, dart_source=dart_source,
            )
        if dart_matches_db and not db_matches_fnguide:
            evidence.append("alternate account matches DB; FnGuide differs by definition")
            return finish(
                "definition_mismatch", "classified", "medium", "definition_candidate_for_review",
                dart_value=dart_value, restated=restated, restated_from=restated_from,
                dart_account=dart_account, dart_source=dart_source,
            )

    if dart_matches_fnguide and not db_matches_fnguide:
        evidence.append("DART and FnGuide agree; DB differs (evidence-only candidate, no apply)")
        return finish(
            "db_error_evidence", "classified", "high", "db_value_candidate_for_review",
            dart_value=dart_value, restated=restated, restated_from=restated_from,
            dart_account=dart_account, dart_source=dart_source,
        )
    if quarter == 0 and restated is not None and _close(restated, fnguide, rel_tol=rel_tol) \
            and not dart_matches_fnguide:
        evidence.append(
            f"next-year prior-period restatement ({restated_from}) matches FnGuide; "
            "current-period DART does not"
        )
        return finish(
            "restatement_evidence", "classified", "medium", "restatement_candidate_for_review",
            dart_value=dart_value, restated=restated, restated_from=restated_from,
            dart_account=dart_account, dart_source=dart_source,
        )
    if dart_matches_db and not db_matches_fnguide:
        evidence.append("DART and DB agree; FnGuide differs (definition difference)")
        return finish(
            "definition_mismatch", "classified", "high", "definition_candidate_for_review",
            dart_value=dart_value, restated=restated, restated_from=restated_from,
            dart_account=dart_account, dart_source=dart_source,
        )
    if dart_matches_fnguide and db_matches_fnguide:
        evidence.append("all available values agree; no open classification")
        return finish(
            "already_consistent", "classified", "high",
            dart_value=dart_value, restated=restated, restated_from=restated_from,
            dart_account=dart_account, dart_source=dart_source,
        )
    evidence.append("all three values differ; no correction is inferred")
    return finish(
        "source_disagreement", "disagreement",
        dart_value=dart_value, restated=restated, restated_from=restated_from,
        dart_account=dart_account, dart_source=dart_source,
    )


def _csv_cell(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, list):
        return ";".join(str(item) for item in value)
    return value


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({name: _csv_cell(row.get(name)) for name in CSV_FIELDS})


def _summary(rows: list[dict[str, Any]], dart_stats: dict[str, int],
             verification_duplicates: int, output: Path) -> dict[str, Any]:
    counts = collections.Counter(row["primary_reason_code"] for row in rows)
    reason_counts = collections.Counter(
        reason for row in rows for reason in row["reason_codes"]
    )
    status_counts = collections.Counter(row["status"] for row in rows)
    return {
        "schema_version": SCHEMA_VERSION,
        "read_only": True,
        "db_writes": 0,
        "total": len(rows),
        "counts": dict(sorted(counts.items())),
        "reason_counts": dict(sorted(reason_counts.items())),
        "status_counts": dict(sorted(status_counts.items())),
        "duplicates": {
            "verification_identical": verification_duplicates,
            **dart_stats,
        },
        "output_file": output.name,
    }


def _default_dart_paths() -> list[Path]:
    return [SRC / name for name in DEFAULT_DART_NAMES if (SRC / name).exists()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true",
                        help="permanently disabled; this audit is read-only")
    parser.add_argument("--verification-json", type=Path,
                        help="fixture verification rows (JSON/JSONL/CSV)")
    parser.add_argument("--config-json", type=Path,
                        help="fixture fiscal/currency/unit config")
    parser.add_argument("--dart-jsonl", type=Path, action="append", default=None,
                        help="DART evidence JSONL (repeatable)")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--summary-json", type=Path)
    parser.add_argument("--forbid-db", action="store_true",
                        help="fail instead of opening the production database")
    args = parser.parse_args(argv)

    if args.apply:
        parser.error("--apply is permanently disabled; this audit never writes financial data or flags")

    try:
        if args.verification_json is not None:
            rows, verification_duplicates = load_verification_rows(args.verification_json)
            config = load_config(args.config_json)
            dart_paths = args.dart_jsonl if args.dart_jsonl else _default_dart_paths()
        else:
            if args.forbid_db:
                parser.error("--forbid-db refused: production mode would open the primary database")
            raw_rows, config = load_db_rows_and_config()
            rows = [_normalise_verification(row) for row in raw_rows]
            rows.sort(key=lambda row: (
                row["stock_code"], row["year"], row["quarter"],
                row["report_type"], row["field"],
            ))
            verification_duplicates = 0
            dart_paths = args.dart_jsonl if args.dart_jsonl else _default_dart_paths()
        if not dart_paths:
            parser.error("no DART evidence files found; pass --dart-jsonl")

        dart = load_dart(dart_paths)
        classified = [classify_row(row, dart, config) for row in rows]
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    classified.sort(key=lambda row: (
        row["stock_code"], row["year"], row["quarter"],
        row["report_type"], row["field"], row["primary_reason_code"],
    ))
    _write_csv(args.output, classified)
    summary = _summary(classified, dart["stats"], verification_duplicates, args.output)
    text = json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    if args.summary_json:
        args.summary_json.parent.mkdir(parents=True, exist_ok=True)
        args.summary_json.write_text(text, encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

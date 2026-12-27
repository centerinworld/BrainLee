"""Fail-closed D&A component evidence contract (phase 1).

This module is deliberately independent of the operating writers.  It provides
the one validation boundary that future writers must call before proposing a
value; phase 1 only exercises it in shadow/fake paths and changes no operating
tables.
"""
from __future__ import annotations

import hashlib
import gzip
import json
import re
from dataclasses import asdict, dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Iterable, Mapping

try:  # Works both as a script-local import and as a repository import.
    from depreciation_rules import depreciation_values, is_depreciation_account
except ModuleNotFoundError:  # pragma: no cover - exercised by package imports
    from scripts.review.depreciation_rules import depreciation_values, is_depreciation_account


def _shared_depreciation_values(rows, value_getter, *, allow_intangible: bool = False):
    """Adapt DA-evidence-only account labels to the unchanged C14 helper.

    ``depreciation_rules`` is the shared C14 boundary and must remain byte-
    identical to HEAD.  Evidence additionally carries intangible amortization
    as a separate component, so only this local wrapper maps those already
    partitioned rows to a C14-compatible label before delegating numeric
    coercion, absolute-value handling, and placeholder skipping to HEAD.
    """
    adapted = []
    for row in rows:
        name = str(row.get("account_nm") or row.get("account_name") or "")
        if allow_intangible and re.search(r"무형|intangible", name, re.I):
            adapted_name = "유형자산감가상각비"
        else:
            adapted_name = name
        if row.get("account_nm") == adapted_name:
            adapted.append(row)
        else:
            adapted.append({**row, "account_nm": adapted_name})
    def safe_value_getter(row):
        try:
            value = value_getter(row)
            return None if value is None else float(value)
        except (TypeError, ValueError):
            return None

    return depreciation_values(adapted, safe_value_getter)


class ComponentState(str, Enum):
    PRESENT = "present"
    ABSENT_PROVEN = "absent_proven"
    NOT_COLLECTED = "not_collected"


C14_COMPONENTS = ("ppe", "rou", "investment", "idle")
COMPONENTS = C14_COMPONENTS + ("intangible",)
COMBINED_COMPONENTS = {
    "depreciation": C14_COMPONENTS,
    "depreciation_amortization": COMPONENTS,
}
PERIOD_BASES = {"annual", "ytd", "3m"}
REPORT_TYPES = {"CFS", "OFS"}


@dataclass(frozen=True)
class CellKey:
    stock_code: str
    year: int
    quarter: int
    report_type: str
    field: str


@dataclass(frozen=True)
class ComponentEvidence:
    cell: CellKey
    component: str
    state: ComponentState
    value: float | None
    unit: str | None
    period_start: str | None
    period_end: str | None
    period_basis: str
    rcept_no: str | None
    account_ids: tuple[str, ...]
    account_names: tuple[str, ...]
    raw_file: str | None
    raw_sha256: str | None
    rule_version: str = "C14+intangible-amortization/v1"
    section_collected: bool = False
    section_scan_ok: bool = False
    section_scan_result: str | None = None
    source_revision: str = ""
    target_table: str = "unknown"
    target_row_id: str = "unknown"
    fetched_at: str | None = None
    fetch_status: str = "ok"

    def __post_init__(self) -> None:
        if self.component not in COMPONENTS:
            raise ValueError(f"unknown component: {self.component}")
        if self.state is ComponentState.PRESENT and self.value is None:
            raise ValueError("present evidence requires value")
        if self.state is ComponentState.ABSENT_PROVEN and not (
            self.section_collected and self.section_scan_ok and self.rcept_no
            and self.raw_file and self.raw_sha256 and self.section_scan_result
        ):
            raise ValueError(
                "absent_proven requires tied raw file/hash and section scan result"
            )
        if self.state is not ComponentState.NOT_COLLECTED and not (self.raw_file and self.raw_sha256):
            raise ValueError("collected evidence requires raw_file and raw_sha256")
        if self.raw_sha256 and not re.fullmatch(r"[0-9a-fA-F]{64}", self.raw_sha256):
            raise ValueError("raw_sha256 must be a 64-character hexadecimal SHA-256")
        if self.period_basis not in PERIOD_BASES:
            raise ValueError(f"unsupported period_basis: {self.period_basis}")
        if self.cell.report_type not in REPORT_TYPES:
            raise ValueError(f"unsupported report_type: {self.cell.report_type}")
        if not self.source_revision:
            raise ValueError("source_revision is required")
        if not self.target_table or not self.target_row_id:
            raise ValueError("target table/row identity is required")
        if self.fetch_status not in {"ok", "missing", "error", "not_collected"}:
            raise ValueError("unsupported fetch_status")

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["cell"] = asdict(self.cell)
        result["state"] = self.state.value
        result["account_ids"] = list(self.account_ids)
        result["account_names"] = list(self.account_names)
        return result


def classify_account_rows(
    rows: Iterable[Mapping[str, Any]],
    *,
    component: str | None = None,
    value_getter: Any = None,
) -> tuple[str, float | None, tuple[str, ...], tuple[str, ...]]:
    """Classify a raw account slice using C14 plus intangible amortization.

    C14 covers PP&E/ROU/investment-property/idle-asset depreciation.  Intangible
    amortization is intentionally separate: it is included only for the combined
    D&A field and never silently folded into the CF adjustment total.
    """
    valid_components = set(C14_COMPONENTS) | {"intangible"}
    if component is not None and component not in valid_components:
        raise ValueError(f"unknown account component: {component}")

    def row_component(name: str) -> str | None:
        compact = re.sub(r"\s", "", name)
        if re.search(r"무형|intangible", compact, re.I) and re.search(r"상각|amort", compact, re.I):
            return "intangible"
        if not is_depreciation_account(name):
            return None
        # C14 sub-classification is ordered from the specific asset class to
        # the generic PP&E bucket so one row can never count twice.
        if re.search(r"사용권|right.?of.?use|lease", compact, re.I):
            return "rou"
        if re.search(r"투자부동산|investment.?property", compact, re.I):
            return "investment"
        if re.search(r"운휴자산|idle.?asset", compact, re.I):
            return "idle"
        return "ppe"

    matched: list[Mapping[str, Any]] = []
    for row in rows:
        name = str(row.get("account_nm") or row.get("account_name") or "")
        classified = row_component(name)
        if classified is not None and (component is None and classified in valid_components or classified == component):
            matched.append(row)
    if not matched:
        return "absent_proven", None, (), ()
    getter = value_getter or (lambda row: row.get("value", row.get("amount")))
    # The shared helper owns qualification, numeric coercion, absolute-value
    # semantics, and placeholder handling. Local logic only partitions the
    # already-qualified C14 rows into disjoint subclasses.
    values = _shared_depreciation_values(
        matched,
        getter,
        allow_intangible=component == "intangible" or (component is None and any(
            row_component(str(r.get("account_nm") or r.get("account_name") or "")) == "intangible"
            for r in matched
        )),
    )
    amount = sum(values) if values else None
    ids = tuple(sorted({str(r.get("account_id")) for r in matched if r.get("account_id") is not None}))
    names = tuple(sorted({str(r.get("account_nm") or r.get("account_name")) for r in matched}))
    return "present", amount, ids, names


def make_evidence(
    *,
    cell: CellKey,
    component: str,
    rows: Iterable[Mapping[str, Any]],
    rcept_no: str | None,
    period_basis: str,
    period_start: str | None,
    period_end: str | None,
    unit: str | None,
    raw_file: str | None,
    raw_sha256: str | None,
    source_revision: str,
    section_collected: bool,
    section_scan_ok: bool,
    section_scan_result: str | None = None,
    value_getter: Any = None,
    target_table: str = "unknown",
    target_row_id: str = "unknown",
    fetched_at: str | None = None,
    fetch_status: str | None = None,
) -> ComponentEvidence:
    state, value, ids, names = classify_account_rows(rows, component=component, value_getter=value_getter)
    if not section_collected or not section_scan_ok or not rcept_no:
        state = ComponentState.NOT_COLLECTED.value
    effective_fetch_status = fetch_status or ("ok" if state != ComponentState.NOT_COLLECTED.value else "not_collected")
    return ComponentEvidence(
        cell=cell,
        component=component,
        state=ComponentState(state),
        value=value,
        unit=unit,
        period_start=period_start,
        period_end=period_end,
        period_basis=period_basis,
        rcept_no=rcept_no,
        account_ids=ids,
        account_names=names,
        raw_file=raw_file,
        raw_sha256=raw_sha256,
        section_collected=section_collected,
        section_scan_ok=section_scan_ok,
        section_scan_result=section_scan_result,
        source_revision=source_revision,
        target_table=target_table,
        target_row_id=str(target_row_id),
        fetched_at=fetched_at,
        fetch_status=effective_fetch_status,
    )


DEFAULT_RAW_ROOT = Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt")


def locate_raw_artifact(cell: CellKey, raw_root: Path = DEFAULT_RAW_ROOT) -> Path | None:
    """Locate the already-collected DART filing artifact; never fetches."""
    direct = raw_root / str(cell.stock_code) / f"{cell.year}_{cell.quarter}_{cell.report_type}.json.gz"
    # A neighboring filing is never evidence for this cell.  In particular,
    # do not use a sole-file fallback: absence proof must stay bound to the
    # exact stock/year/quarter/report-type artifact requested by the target.
    return direct if direct.is_file() else None


def _validate_artifact_identity(rows: Iterable[Mapping[str, Any]], cell: CellKey) -> str:
    """Return the single filing id only when raw rows identify this target."""
    rows = list(rows)
    if not rows:
        raise ValueError("raw artifact is empty; filing identity is unproven")
    expected_report_code = {0: "11011", 1: "11013", 2: "11012", 3: "11014", 4: "11011"}[cell.quarter]
    filing_ids = {str(row.get("rcept_no")) for row in rows if row.get("rcept_no")}
    years = {str(row.get("bsns_year")) for row in rows if row.get("bsns_year") is not None}
    report_codes = {str(row.get("reprt_code")) for row in rows if row.get("reprt_code") is not None}
    if len(filing_ids) != 1 or years != {str(cell.year)} or report_codes != {expected_report_code}:
        raise ValueError(
            "raw artifact filing identity does not match target "
            f"({cell.stock_code},{cell.year},{cell.quarter},{cell.report_type})"
        )
    return next(iter(filing_ids))


def _raw_rows(path: Path) -> list[Mapping[str, Any]]:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        payload = json.load(fh)
    return payload if isinstance(payload, list) else []


def shadow_evidence_for_cell(
    cell: CellKey,
    component: str,
    *,
    raw_root: Path = DEFAULT_RAW_ROOT,
    target_table: str = "financial_data",
    target_row_id: str = "unknown",
    fetched_at: str | None = None,
) -> ComponentEvidence:
    """Read-only proof adapter from the collected raw filing store.

    ``absent_proven`` is possible only after an existing artifact is reopened,
    hashed, and its CF adjustment rows are scanned successfully.
    """
    path = locate_raw_artifact(cell, raw_root)
    if path is None:
        return make_evidence(cell=cell, component=component, rows=[], rcept_no=None,
            period_basis="annual" if cell.quarter == 0 else "ytd", period_start=None,
            period_end=None, unit=None, raw_file=None, raw_sha256=None,
            source_revision="shadow-missing", section_collected=False, section_scan_ok=False,
            target_table=target_table, target_row_id=target_row_id, fetched_at=fetched_at,
            fetch_status="missing")
    raw_bytes = path.read_bytes()
    digest = hashlib.sha256(raw_bytes).hexdigest()
    try:
        rows = _raw_rows(path)
        filing_rcept_no = _validate_artifact_identity(rows, cell)
        section = [r for r in rows if r.get("sj_div") in (None, "CF") or "현금흐름" in str(r.get("sj_nm") or "")]
        rcept = _validate_artifact_identity(section, cell) if section else filing_rcept_no
        return make_evidence(cell=cell, component=component, rows=section, rcept_no=rcept,
            period_basis="annual" if cell.quarter == 0 else "ytd", period_start=None,
            period_end=None, unit="KRW", raw_file=str(path), raw_sha256=digest,
            source_revision=f"shadow:{digest}", section_collected=True, section_scan_ok=True,
            section_scan_result="line-found-or-absent-after-readonly-scan",
            value_getter=lambda r: r.get("thstrm_amount", r.get("value")),
            target_table=target_table, target_row_id=target_row_id, fetched_at=fetched_at,
            fetch_status="ok")
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        return make_evidence(cell=cell, component=component, rows=[], rcept_no=None,
            period_basis="annual" if cell.quarter == 0 else "ytd", period_start=None,
            period_end=None, unit=None, raw_file=str(path), raw_sha256=digest,
            source_revision=f"shadow-error:{digest}", section_collected=False, section_scan_ok=False,
            target_table=target_table, target_row_id=target_row_id, fetched_at=fetched_at,
            fetch_status="error")


def provenance_key(evidence: ComponentEvidence) -> tuple[Any, ...]:
    """The DB unique key: one component observation per source revision."""
    return (*asdict(evidence.cell).values(), evidence.component, evidence.source_revision)


def validate_provenance_batch(rows: Iterable[ComponentEvidence]) -> list[ComponentEvidence]:
    rows = list(rows)
    components = [row.component for row in rows]
    if len(components) != len(set(components)):
        raise ValueError("duplicate component observation (revisions must agree before writing)")
    keys = [provenance_key(row) for row in rows]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate provenance key")
    for row in rows:
        if row.state is ComponentState.ABSENT_PROVEN and not (
            row.rcept_no and row.section_collected and row.section_scan_ok
            and row.raw_file and row.raw_sha256 and row.section_scan_result
        ):
            raise ValueError("absent_proven requires successful section evidence")
    return rows


def writer_boundary(
    *,
    field: str,
    components: Iterable[ComponentEvidence],
    expected_old_value: Any = ...,
    current_value: Any = ...,
) -> float:
    """Validate a future operating write and return its deterministic total.

    This is the mandatory boundary for phase-2 writers.  It is not wired into
    existing collectors in phase 1; callers receive a fail-closed exception if
    evidence is incomplete or an expected-old-value guard is missing/mismatched.
    """
    if field not in COMBINED_COMPONENTS:
        raise ValueError(f"unsupported D&A field: {field}")
    rows = validate_provenance_batch(components)
    if len({row.component for row in rows}) != len(rows):
        raise ValueError("duplicate component observation")
    by_component = {row.component: row for row in rows}
    unexpected = sorted(set(by_component) - set(COMBINED_COMPONENTS[field]))
    if unexpected:
        raise ValueError(f"unexpected components for {field}: {','.join(unexpected)}")
    selected_present = list(by_component.values())
    if selected_present:
        identities = [
            (row.cell.stock_code, row.cell.year, row.cell.quarter, row.cell.report_type,
             row.cell.field, row.period_basis, row.period_start, row.period_end,
             row.rcept_no, row.source_revision)
            for row in selected_present
        ]
        if any(identity != identities[0] for identity in identities[1:]):
            raise ValueError("mixed provenance identity: report/period/filing/revision/cell mismatch")
    missing = [name for name in COMBINED_COMPONENTS[field] if name not in by_component]
    if missing:
        raise ValueError(f"missing components: {','.join(missing)}")
    blocked = [
        name
        for name in COMBINED_COMPONENTS[field]
        if by_component[name].state is ComponentState.NOT_COLLECTED
    ]
    if blocked:
        raise ValueError(f"not_collected components: {','.join(blocked)}")
    selected = [by_component[name] for name in COMBINED_COMPONENTS[field]]
    if any(row.cell.field != field for row in selected):
        raise ValueError("cell field does not match requested D&A field")
    if expected_old_value is ... or current_value is ... or current_value != expected_old_value:
        raise ValueError("expected-old-value guard failed")
    return sum(
        float(by_component[name].value or 0)
        for name in COMBINED_COMPONENTS[field]
    )


def component_evidence_from_values(
    *,
    cell: CellKey,
    values: Mapping[str, Any],
    source_revision: str,
    raw_file: str,
    raw_sha256: str,
    rcept_no: str,
    period_basis: str,
    unit: str = "KRW",
    target_table: str = "financial_data",
    target_row_id: str = "unknown",
) -> list[ComponentEvidence]:
    """Build explicit component observations for an approved writer.

    This is intentionally a one-to-one adapter.  It never searches for a
    subset of numbers that happens to fit a target; the caller must provide
    each named C14/intangible component independently.
    """
    required = COMBINED_COMPONENTS[cell.field]
    missing = [name for name in required if name not in values]
    if missing:
        raise ValueError(f"missing explicit D&A components: {','.join(missing)}")
    return [
        ComponentEvidence(
            cell=cell, component=name,
            state=ComponentState.PRESENT if values[name] is not None else ComponentState.ABSENT_PROVEN,
            value=None if values[name] is None else float(values[name]),
            unit=unit, period_start=None, period_end=None,
            period_basis=period_basis, rcept_no=rcept_no,
            account_ids=(), account_names=(), raw_file=raw_file,
            raw_sha256=raw_sha256, section_collected=True,
            section_scan_ok=True, section_scan_result="explicit-component-observation",
            source_revision=source_revision, target_table=target_table,
            target_row_id=str(target_row_id),
        )
        for name in required
    ]


def guarded_update(
    conn,
    table: str,
    row_id: int,
    *,
    field: str,
    components: Iterable[ComponentEvidence],
    current_value: Any,
    candidate_value: Any = None,
    apply: bool = False,
    approval_ref: str | None = None,
    writer: str,
) -> dict[str, Any]:
    """Validate a D&A total, emit evidence, and optionally call safe_update.

    ``apply`` defaults to false so every caller has an observational path.
    The write path is deliberately centralized here: approved cells are then
    protected by ``write_protection.safe_update`` even when a caller forgets
    to use the legacy collector alias.
    """
    normalized = []
    for row in components:
        if isinstance(row, ComponentEvidence):
            normalized.append(row)
            continue
        data = dict(row)
        cell_data = data.get("cell", {})
        data["cell"] = cell_data if isinstance(cell_data, CellKey) else CellKey(**cell_data)
        data["state"] = data["state"] if isinstance(data["state"], ComponentState) else ComponentState(data["state"])
        for key in ("account_ids", "account_names"):
            data[key] = tuple(data.get(key) or ())
        normalized.append(ComponentEvidence(**data))
    rows = validate_provenance_batch(normalized)
    total = writer_boundary(
        field=field, components=rows,
        expected_old_value=current_value, current_value=current_value,
    )
    if candidate_value is not None and abs(float(candidate_value) - total) > 0.5:
        raise ValueError("candidate does not equal approved component sum")
    result: dict[str, Any] = {
        "dry_run": not apply, "field": field, "value": total,
        "components": [row.to_dict() for row in rows],
        "db_writes": 0,
    }
    if apply:
        from write_protection import safe_update
        result["write"] = safe_update(
            conn, table, int(row_id), {field: total},
            approval_ref=approval_ref, writer=writer,
        )
        result["db_writes"] = int(bool(result["write"].get("updated")))
    return result


def batch_fingerprint(rows: Iterable[ComponentEvidence]) -> str:
    payload = [row.to_dict() for row in validate_provenance_batch(rows)]
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


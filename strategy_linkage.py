"""Fail-closed linkage audit for official strategy-center reproducibility artifacts.

This module is deliberately read-only.  It treats the selected run-set and its
six component specs as the authority; artifacts are evidence only when their
declared identity exactly matches that authority.
"""
from __future__ import annotations

import json
from collections import Counter


REPRO_ARTIFACT = "reproducibility"


def _details(row):
    if isinstance(row, dict):
        value = row.get("details_json")
    else:
        try:
            value = row["details_json"]
        except (IndexError, TypeError, KeyError):
            value = row[0]
    try:
        return json.loads(value or "{}")
    except (TypeError, ValueError):
        return {}


def _spec_identity(spec):
    params = spec.get("parameter_json") or {}
    if isinstance(params, str):
        try:
            params = json.loads(params)
        except ValueError:
            params = {}
    snapshot = params.get("_source_snapshot") or {}
    code = params.get("_code_fingerprint") or params.get("code_fingerprint")
    if isinstance(code, dict):
        code = json.dumps(code, sort_keys=True, separators=(",", ":"))
    return {
        "strategy": spec.get("strategy"),
        "period": spec.get("period_label") or f"{spec.get('start_date')}~{spec.get('end_date')}",
        "start_date": spec.get("start_date"),
        "end_date": spec.get("end_date"),
        "run_hash": spec.get("run_hash"),
        "suite_hash": spec.get("suite_hash"),
        "code_fingerprint": code,
        "data_fingerprint": snapshot.get("fingerprint") or snapshot.get("data_fingerprint"),
        "pit_fingerprint": snapshot.get("revision_fingerprint") or snapshot.get("pit_fingerprint"),
    }


def audit_official_suite_linkage(conn, registry_rows):
    """Return component-level linkage results for selected strategy-center suites.

    Reason codes are stable API values: missing_artifact, duplicate_artifact,
    identity_mismatch, period_mismatch, code_fingerprint_mismatch,
    data_fingerprint_mismatch, pit_fingerprint_mismatch, and linked.
    """
    selected = {row["run_hash"]: row for row in registry_rows
                if row.get("report_type", "strategy_center") == "strategy_center"}
    if not selected:
        return {"linked": False, "items": [], "summary": {"missing_artifact": 0}}
    members = conn.execute(
        """SELECT m.suite_hash,m.period_label,m.run_hash,s.strategy,
                  r.start_date,r.end_date,s.parameter_json
             FROM backtest_run_set_members m
             JOIN backtest_run_specs s ON s.run_hash=m.run_hash
             JOIN backtest_runs r ON r.run_id=s.run_id
            WHERE m.suite_hash IN ({})""".format(",".join("?" for _ in selected)),
        tuple(selected),
    ).fetchall()
    artifacts = conn.execute(
        "SELECT run_hash,artifact_type,details_json FROM run_verification_artifacts WHERE artifact_type=?",
        (REPRO_ARTIFACT,),
    ).fetchall()
    by_run = {}
    for row in artifacts:
        d = _details(row)
        by_run.setdefault(row[0], []).append(d)
    items = []
    for row in members:
        # ``CompatRow`` deliberately supports named and positional access but
        # is not a mapping; build the small projection explicitly so the same
        # read path works for SQLite and PostgreSQL.
        values = {key: row[key] for key in (
            "suite_hash", "period_label", "run_hash", "strategy",
            "start_date", "end_date", "parameter_json",
        )}
        expected = _spec_identity(values)
        candidates = by_run.get(values["run_hash"], [])
        if not candidates:
            items.append({**expected, "status": "unlinked", "reason": "missing_artifact"})
            continue
        if len(candidates) != 1:
            items.append({**expected, "status": "unlinked", "reason": "duplicate_artifact",
                          "artifact_count": len(candidates)})
            continue
        artifact = candidates[0]
        checks = [
            ("strategy", "identity_mismatch"),
            ("run_set_id", "identity_mismatch"),
            ("period", "period_mismatch"),
            ("code_fingerprint", "code_fingerprint_mismatch"),
            ("data_fingerprint", "data_fingerprint_mismatch"),
            ("pit_fingerprint", "pit_fingerprint_mismatch"),
        ]
        actual = {
            "strategy": artifact.get("strategy"),
            "run_set_id": artifact.get("suite_hash") or artifact.get("run_set_id"),
            "period": artifact.get("period") or artifact.get("period_label"),
            "code_fingerprint": artifact.get("code_fingerprint"),
            "data_fingerprint": artifact.get("data_fingerprint") or artifact.get("source_fingerprint"),
            "pit_fingerprint": artifact.get("pit_fingerprint") or artifact.get("revision_fingerprint"),
        }
        expected_values = {**expected, "run_set_id": expected["suite_hash"]}
        reason = next((reason for key, reason in checks
                       if not actual.get(key) or actual.get(key) != expected_values.get(key)), None)
        items.append({**expected, "status": "linked" if reason is None else "unlinked",
                      "reason": "linked" if reason is None else reason})
    summary = Counter(item["reason"] for item in items)
    return {"linked": bool(items) and all(item["status"] == "linked" for item in items),
            "items": items, "summary": dict(summary)}

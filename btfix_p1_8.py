"""BT-FIX P1-8 reproducibility and result-capture contracts.

The contract is deliberately opt-in.  Only run sets whose id starts with
Approved BT-FIX run-sets use these checks; legacy backtests retain their
existing behaviour.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
import sys
from importlib import metadata
from pathlib import Path
from typing import Any
from btfix_runsets import ALLOWED_PREFIXES, is_allowed

RUN_SET_PREFIX = ALLOWED_PREFIXES[0]
MANIFEST_VERSION = "btfix-p1-8-v1"
METRIC_FIELDS = ("total_return_pct", "max_drawdown_pct", "total_trades", "win_rate")


def is_btfix_run_set(run_set_id: Any) -> bool:
    return is_allowed(run_set_id)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def sha256_json(value: Any) -> str:
    return sha256_bytes(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                   separators=(",", ":"), default=str).encode("utf-8"))


def _git(*args: str, root: Path) -> str:
    return subprocess.check_output(["git", *args], cwd=root, text=True).strip()


def git_state(root: Path) -> dict[str, Any]:
    """Return commit and a content hash of tracked and non-ignored dirty files."""
    commit = _git("rev-parse", "HEAD", root=root)
    status = _git("status", "--porcelain=v1", "-z", root=root)
    entries = []
    for raw in status.split("\0"):
        if not raw:
            continue
        path_text = raw[3:] if len(raw) >= 3 else raw
        path = root / path_text
        if path.is_file():
            digest = sha256_file(path)
        elif path.is_dir():
            parts = []
            for child in sorted(p for p in path.rglob("*") if p.is_file()):
                parts.append((str(child.relative_to(root)), sha256_file(child)))
            digest = sha256_json(parts)
        else:
            digest = "missing"
        entries.append((raw[:2], path_text, digest))
    return {
        "commit": commit,
        "dirty": bool(entries),
        "dirty_tree_sha256": sha256_json(entries) if entries else None,
        "status_count": len(entries),
    }


def _package_versions() -> dict[str, str]:
    return {dist.metadata["Name"]: dist.version for dist in sorted(
        metadata.distributions(), key=lambda d: (d.metadata["Name"] or "").lower()
    ) if dist.metadata.get("Name")}


def _hash_declared_files(root: Path, names: list[str]) -> dict[str, str | None]:
    result = {}
    for name in names:
        path = Path(name)
        if not path.is_absolute():
            path = root / path
        if not path.is_file():
            raise RuntimeError(f"BT-FIX P1-8 declared input is missing: {name}")
        result[name] = sha256_file(path)
    return result


def build_run_manifest(*, root: Path, run_id: str, strategy: str,
                       params: dict[str, Any], source_snapshot: dict[str, Any],
                       data_revision_extras: dict[str, Any],
                       config_path: str | None = None,
                       rule_files: list[str] | None = None) -> dict[str, Any]:
    state = git_state(root)
    config_hash = None
    config_path_value = config_path
    if config_path:
        config = Path(config_path)
        if not config.is_file():
            raise RuntimeError(f"BT-FIX P1-8 config is missing: {config_path}")
        config_hash = sha256_file(config)
    declared_rules = list(rule_files or [
        "btfix_p1_7.py", "btfix_p1_7_decision_rule.json", "btfix_p1_8.py"
    ])
    seeds = {k: params[k] for k in sorted(params) if "seed" in k.lower()}
    for key in ("PYTHONHASHSEED", "BT_RANDOM_SEED"):
        if key in os.environ:
            seeds[key] = os.environ[key]
    snapshot = {"source_snapshot": source_snapshot, "data_revision_extras": data_revision_extras}
    return {
        "manifest_version": MANIFEST_VERSION,
        "run_id": run_id,
        "run_set_id": params.get("run_set_id"),
        "strategy": strategy,
        "code": state,
        "config": {"path": config_path_value, "sha256": config_hash},
        "rule_files": _hash_declared_files(root, declared_rules),
        "db_snapshot": {
            "snapshot_id": source_snapshot.get("fingerprint") or source_snapshot.get("revision_fingerprint"),
            "data_fingerprint": sha256_json(snapshot),
            "source_snapshot": source_snapshot,
            "data_revision_extras": data_revision_extras,
        },
        "parameters": params,
        "seeds": seeds,
        "runtime": {"python": sys.version, "packages": _package_versions()},
        "file_sink_only": True,
    }


def enforce_engine_boundary(*, root: Path, run_set_id: Any, file_sink: str | None,
                            allow_dirty: bool = False) -> dict[str, Any] | None:
    """Fail closed for new run sets before any engine DB lifecycle call."""
    if not is_btfix_run_set(run_set_id):
        return None
    if not file_sink:
        raise RuntimeError("BT-FIX P1-8 requires BT_FILE_SINK_DIR for new run sets")
    state = git_state(root)
    if state["dirty"] and not allow_dirty:
        raise RuntimeError("BT-FIX P1-8 refuses dirty worktree; pass the run-set dirty flag")
    Path(file_sink).mkdir(parents=True, exist_ok=True)
    return state


def _finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _summary_metrics(text: str) -> dict[str, float | int | None]:
    """Extract only explicitly named legacy summary fields; never use positions."""
    out: dict[str, float | int | None] = {field: None for field in METRIC_FIELDS}
    m = re.search(r"(?:자본수익|수익률)\s*[=:]?\s*([+-]?\d+(?:\.\d+)?)%", text)
    if m:
        out["total_return_pct"] = float(m.group(1))
    m = re.search(r"승률\s*[=:]?\s*([+-]?\d+(?:\.\d+)?)%", text)
    if m:
        out["win_rate"] = float(m.group(1))
    m = re.search(r"(?:거래|매수)\s*[=:]?\s*(\d+)건", text)
    if m:
        out["total_trades"] = int(m.group(1))
    return out


def capture_result_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Normalize a sink result without positional metric shifting.

    A malformed legacy payload is retained as an auditable, incomplete result;
    it is never allowed to masquerade as a valid MDD/trade count.
    """
    raw = payload.get("result") if isinstance(payload.get("result"), dict) else payload
    raw = dict(raw or {})
    errors = []
    metrics: dict[str, Any] = {field: raw.get(field) for field in METRIC_FIELDS}
    if isinstance(metrics["total_return_pct"], str):
        parsed = _summary_metrics(metrics["total_return_pct"])
        for key, value in parsed.items():
            if value is not None:
                metrics[key] = value
        errors.append("legacy_summary_text")
    if not _finite_number(metrics["total_return_pct"]):
        errors.append("total_return_pct_not_numeric")
        metrics["total_return_pct"] = None
    if not _finite_number(metrics["win_rate"]) or not 0 <= float(metrics["win_rate"]) <= 100:
        errors.append("win_rate_invalid")
        metrics["win_rate"] = None
    if not isinstance(metrics["total_trades"], int) or isinstance(metrics["total_trades"], bool) or metrics["total_trades"] < 0:
        errors.append("total_trades_invalid")
        metrics["total_trades"] = None
    if not _finite_number(metrics["max_drawdown_pct"]) or float(metrics["max_drawdown_pct"]) > 0:
        errors.append("max_drawdown_pct_invalid_or_shifted")
        metrics["max_drawdown_pct"] = None
    return {
        "metric_schema_version": MANIFEST_VERSION,
        "status": "complete" if not errors else "incomplete_capture",
        "metrics": metrics,
        "schema_errors": sorted(set(errors)),
        "trades": raw.get("trades") if isinstance(raw.get("trades"), list) else [],
        "equity_curve": raw.get("equity_curve") if isinstance(raw.get("equity_curve"), list) else [],
    }


def write_manifest(sink: str, manifest: dict[str, Any], run_id: str) -> Path:
    path = Path(sink) / f"run_manifest_{run_id}.json"
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True, default=str) + "\n")
    return path

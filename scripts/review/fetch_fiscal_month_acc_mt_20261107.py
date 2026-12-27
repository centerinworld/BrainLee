#!/usr/bin/env python3
"""Bounded, checkpointed DART acc_mt lookup (read-only).

The resolver only ever writes its JSONL checkpoint. It never updates
``stock_collection_config`` and never imports the apply path.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
DEFAULT_OUTPUT = ROOT / "research_outputs/fiscal_month_acc_mt_20261107.jsonl"
CALLER = "fetch_fiscal_month_acc_mt_20261107"
DART_COMPANY_URL = "https://opendart.fss.or.kr/api/company.json"

DEFAULT_LIMIT = 100
DEFAULT_RETRIES = 2
DEFAULT_MAX_TARGET_ATTEMPTS = 3

SUCCESS_STATUSES = frozenset({"SAVED", "NO_DATA_013"})
TERMINAL_FAILURE_STATUSES = frozenset({
    "CORP_CODE_MISSING",
    "CORP_CODE_AMBIGUOUS",
    "INVALID_ACC_MT",
    "INVALID_RESPONSE",
    "DART_ERROR",
    "DUPLICATE_CORP",
    "FAILED_CLOSED",
})
RETRYABLE_STATUSES = frozenset({"ERROR", "TRANSIENT_EXHAUSTED", "LIMITER_BLOCKED"})

_ACC_MT_RE = re.compile(r"^[0-9]{1,2}$")


@dataclass(frozen=True)
class CorpResolution:
    corp_code: str | None
    match: str
    matched_code: str | None = None
    reason: str | None = None


@dataclass
class CheckpointState:
    successes: dict[str, dict[str, Any]] = field(default_factory=dict)
    terminal_failures: dict[str, dict[str, Any]] = field(default_factory=dict)
    transient_failures: dict[str, int] = field(default_factory=dict)
    lines: int = 0
    malformed_lines: int = 0


def _clean_value(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in {"nan", "none"}:
        return None
    return text


def normalize_stock_code(value: Any) -> str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        text = f"{value:06d}"
    elif isinstance(value, float) and value.is_integer():
        text = f"{int(value):06d}"
    else:
        text = _clean_value(value)
        if text is None:
            return None
        text = text.upper()
    if not re.fullmatch(r"[0-9A-Z]{1,6}", text):
        return None
    return text.zfill(6)


def normalize_corp_code(value: Any) -> str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        text = f"{value:08d}"
    elif isinstance(value, float) and value.is_integer():
        text = f"{int(value):08d}"
    else:
        text = _clean_value(value)
    if text is None or not re.fullmatch(r"[0-9]{1,8}", text):
        return None
    return text.zfill(8)


def normalize_targets(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    """Return one deterministic row per stock code, sorted by stable identity."""
    by_code: dict[str, dict[str, str]] = {}
    for row in rows:
        code = normalize_stock_code(row.get("stock_code"))
        if code is None:
            continue
        name = _clean_value(row.get("stock_name")) or ""
        candidate = {"stock_code": code, "stock_name": name}
        prior = by_code.get(code)
        if prior is None or (candidate["stock_name"], candidate["stock_code"]) < (
            prior["stock_name"], prior["stock_code"]
        ):
            by_code[code] = candidate
    return sorted(by_code.values(), key=lambda row: (row["stock_code"], row["stock_name"]))


def parse_acc_mt_detail(payload: Mapping[str, Any]) -> tuple[str | None, str | None, Any]:
    """Return (canonical MM, reason, raw value); never coerce an invalid month."""
    raw = payload.get("acc_mt")
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None, "acc_mt_missing", raw
    if isinstance(raw, bool):
        return None, "acc_mt_invalid", raw
    text = str(raw).strip()
    if not _ACC_MT_RE.fullmatch(text):
        return None, "acc_mt_invalid", raw
    month = int(text)
    if 1 <= month <= 12:
        return f"{month:02d}", None, raw
    return None, "acc_mt_invalid", raw


def parse_acc_mt(payload: Mapping[str, Any]) -> str | None:
    month, _, _ = parse_acc_mt_detail(payload)
    return month


def _mapping_values(mapping: Mapping[str, Any], key: str) -> set[str]:
    if key not in mapping:
        return set()
    value = mapping.get(key)
    if value is None:
        return set()
    if isinstance(value, str):
        cleaned = _clean_value(value)
        return {cleaned} if cleaned is not None else set()
    if isinstance(value, (set, frozenset, list, tuple)):
        return {cleaned for item in value if (cleaned := _clean_value(item)) is not None}
    cleaned = _clean_value(value)
    return {cleaned} if cleaned is not None else set()


def _one_resolution(values: set[str], match: str, matched_code: str | None = None) -> CorpResolution | None:
    if not values:
        return None
    if len(values) > 1:
        return CorpResolution(None, "ambiguous", matched_code, "corp_code_ambiguous")
    return CorpResolution(next(iter(values)), match, matched_code)


def resolve_corp_detail(
    code: str,
    stock_name: str,
    cmap: Mapping[str, Any],
    by_name: Mapping[str, Any],
) -> CorpResolution:
    normalized_code = normalize_stock_code(code) or _clean_value(code) or ""
    resolution = _one_resolution(_mapping_values(cmap, normalized_code), "stock_code", normalized_code)
    if resolution is not None:
        return resolution

    # Preferred/convertible lines often replace the final character of the
    # common-share code. Fiscal month is issuer-level, so this is the first
    # issuer-level fallback before name matching.
    if len(normalized_code) == 6 and normalized_code[-1] != "0":
        common_code = normalized_code[:5] + "0"
        resolution = _one_resolution(_mapping_values(cmap, common_code), "common_stock_code", common_code)
        if resolution is not None:
            return resolution

    name = _clean_value(stock_name) or ""
    variants = [
        re.sub(r"(?:[0-9]+)?우(?:[A-Z])?(?:\(전환\))?$", "", name).strip(),
        re.sub(r"우(?:[A-Z])?(?:\(전환\))?$", "", name).strip(),
        re.sub(r"\(전환\)$", "", name).strip(),
    ]
    name_values: set[str] = set()
    ambiguous = False
    for base in dict.fromkeys(v for v in variants if v):
        values = _mapping_values(by_name, base)
        if len(values) > 1:
            ambiguous = True
        name_values.update(values)
    if ambiguous or len(name_values) > 1:
        return CorpResolution(None, "ambiguous", None, "corp_code_ambiguous")
    if name_values:
        return CorpResolution(next(iter(name_values)), "name_variant", None)
    return CorpResolution(None, "none", None, "corp_code_missing")


def resolve_corp(code: str, stock_name: str, cmap: Mapping[str, Any], by_name: Mapping[str, Any]) -> str | None:
    return resolve_corp_detail(code, stock_name, cmap, by_name).corp_code


def corp_maps(rows: Sequence[Mapping[str, Any]]) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    cmap: dict[str, set[str]] = defaultdict(set)
    by_name: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        corp_code = normalize_corp_code(row.get("corp_code"))
        if corp_code is None:
            continue
        stock_code = normalize_stock_code(row.get("stock_code"))
        corp_name = _clean_value(row.get("corp_name"))
        if stock_code is not None:
            cmap[stock_code].add(corp_code)
        if corp_name is not None:
            by_name[corp_name].add(corp_code)
    return dict(cmap), dict(by_name)


def load_corp_maps(keys: Sequence[str]) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    from dart_key_manager import RotatingOpenDartReader

    labels = [f"KEY{index}" for index in range(1, len(keys) + 1)]
    try:
        reader = RotatingOpenDartReader(keys=list(keys), quota_keys=labels)
        frame = reader.corp_codes
    except Exception as exc:
        raise RuntimeError(f"DART_CORP_CODE_CACHE_FAILED:{type(exc).__name__}") from None
    rows = [
        {"stock_code": stock_code, "corp_name": corp_name, "corp_code": corp_code}
        for stock_code, corp_name, corp_code in zip(
            frame.stock_code, frame.corp_name, frame.corp_code
        )
    ]
    return corp_maps(rows)


def configured_keys() -> list[str]:
    from dart_key_manager import get_dart_api_keys

    keys = get_dart_api_keys()
    if not keys:
        raise SystemExit("no DART key configured")
    return keys


def targets(connect: Callable[..., Any] | None = None) -> list[dict[str, str]]:
    if connect is None:
        from db_compat import connect_primary_db as connect
    conn = connect(readonly=True)
    try:
        rows = conn.execute(
            """SELECT su.stock_code, su.stock_name
               FROM stock_universe su
               LEFT JOIN stock_collection_config c
                 ON c.stock_code = su.stock_code
                AND c.config_key = 'fs_quirk:fiscal_month'
               WHERE c.stock_code IS NULL
                  OR c.config_value IS NULL
                  OR c.config_value = ''
               ORDER BY su.stock_code ASC, su.stock_name ASC"""
        ).fetchall()
    finally:
        conn.close()
    return [{"stock_code": row[0], "stock_name": row[1]} for row in rows]


def load_checkpoint(path: Path) -> CheckpointState:
    state = CheckpointState()
    if not path.exists():
        return state
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not raw_line.strip():
            continue
        state.lines += 1
        try:
            record = json.loads(raw_line)
        except Exception:
            state.malformed_lines += 1
            continue
        if not isinstance(record, dict):
            state.malformed_lines += 1
            continue
        code = normalize_stock_code(record.get("stock_code"))
        if code is None:
            continue
        status = str(record.get("status") or "")
        if status == "SAVED" and parse_acc_mt_detail(record)[0] is None:
            # Legacy checkpoints may hold an invented/non-calendar month.
            # Never reuse it; refetch so the result is either valid or closed.
            continue
        if status in SUCCESS_STATUSES:
            state.successes[code] = record
        elif status in TERMINAL_FAILURE_STATUSES:
            state.terminal_failures[code] = record
        elif status == "TRANSIENT_EXHAUSTED":
            # Legacy ``ERROR`` records mixed quota, mapping and transport
            # failures, so they are retried but never counted as target
            # exhaustion. Only the bounded new status advances this counter.
            state.transient_failures[code] = state.transient_failures.get(code, 0) + 1
    return state


def append_record(path: Path, record: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False) + "\n"
    with path.open("a", encoding="utf-8") as handle:
        if path.stat().st_size and not _ends_with_newline(path):
            handle.write("\n")
        handle.write(line)
        handle.flush()
        os.fsync(handle.fileno())


def _ends_with_newline(path: Path) -> bool:
    with path.open("rb") as handle:
        handle.seek(-1, os.SEEK_END)
        return handle.read(1) == b"\n"


def _base_record(target: Mapping[str, str], now: Callable[[], datetime]) -> dict[str, Any]:
    return {
        "stock_code": target["stock_code"],
        "stock_name": target["stock_name"],
        "target_id": f"stock_code:{target['stock_code']}",
        "caller": CALLER,
        "read_only": True,
        "db_writes": 0,
        "processed_at": now().isoformat(),
    }


def _safe_message(value: Any, keys: Sequence[str] = ()) -> str | None:
    if value is None:
        return None
    text = str(value)
    for key in keys:
        if key:
            text = text.replace(key, "[REDACTED]")
    return text[:200]


def fetch_company_month(
    corp_code: str,
    keys: Sequence[str],
    limiter: Any,
    http_get: Callable[..., Any],
    sleep: Callable[[float], None],
    *,
    timeout: float,
    retries: int,
    retry_backoff: float,
) -> dict[str, Any]:
    """Call company.json with bounded key rotation and bounded retries."""
    labels = [f"KEY{index}" for index in range(1, len(keys) + 1)]
    queue = deque(labels)
    exhausted: set[str] = set()
    attempts = 0
    transient_failures = 0
    quota_blocked = 0
    last_reason: str | None = None
    max_attempts = max(1, len(labels) * (max(0, retries) + 1))

    while queue and attempts < max_attempts:
        label = queue.popleft()
        if label in exhausted:
            continue
        if not limiter.wait("DART", quota_key=label, caller=CALLER):
            exhausted.add(label)
            quota_blocked += 1
            continue

        key_index = int(label[3:]) - 1
        attempts += 1
        try:
            response = http_get(
                DART_COMPANY_URL,
                params={"crtfc_key": keys[key_index], "corp_code": corp_code},
                timeout=timeout,
            )
        except Exception as exc:
            last_reason = f"transport_{type(exc).__name__}"
            transient_failures += 1
            if attempts < max_attempts:
                if retry_backoff > 0:
                    sleep(retry_backoff * (2 ** min(transient_failures - 1, 3)))
                queue.append(label)
            continue

        try:
            status_code = int(getattr(response, "status_code", 0) or 0) if response is not None else 0
        except (TypeError, ValueError):
            status_code = 0
        if status_code == 429 or status_code in (403, 503):
            report_block = getattr(limiter, "report_block", None)
            if callable(report_block):
                report_block("DART")
            last_reason = f"http_{status_code}"
            transient_failures += 1
            if attempts < max_attempts:
                if retry_backoff > 0:
                    sleep(retry_backoff * (2 ** min(transient_failures - 1, 3)))
                queue.append(label)
            continue
        if response is None or status_code >= 500 or status_code == 0:
            last_reason = f"http_{status_code or 'none'}"
            transient_failures += 1
            if attempts < max_attempts:
                if retry_backoff > 0:
                    sleep(retry_backoff * (2 ** min(transient_failures - 1, 3)))
                queue.append(label)
            continue
        if status_code != 200:
            return {
                "status": "DART_ERROR",
                "reason": f"http_{status_code}",
                "http_status": status_code,
                "http_attempts": attempts,
                "quota_key": label,
                "retryable": False,
            }

        try:
            body = response.json()
        except Exception:
            return {
                "status": "INVALID_RESPONSE",
                "reason": "invalid_json",
                "http_status": status_code,
                "http_attempts": attempts,
                "quota_key": label,
                "retryable": False,
            }
        if not isinstance(body, Mapping):
            return {
                "status": "INVALID_RESPONSE",
                "reason": "non_object_json",
                "http_status": status_code,
                "http_attempts": attempts,
                "quota_key": label,
                "retryable": False,
            }

        dart_status = str(body.get("status") or "")
        if dart_status == "020":
            exhausted.add(label)
            quota_blocked += 1
            last_reason = "dart_status_020"
            continue
        if dart_status == "013":
            return {
                "status": "NO_DATA_013",
                "response_status": dart_status,
                "message": _safe_message(body.get("message"), keys),
                "endpoint": "company.json",
                "http_status": status_code,
                "http_attempts": attempts,
                "quota_key": label,
                "retryable": False,
            }
        if dart_status == "000":
            month, reason, _ = parse_acc_mt_detail(body)
            if month is not None:
                return {
                    "status": "SAVED",
                    "acc_mt": month,
                    "response_status": dart_status,
                    "endpoint": "company.json",
                    "http_status": status_code,
                    "http_attempts": attempts,
                    "quota_key": label,
                    "retryable": False,
                }
            return {
                "status": "INVALID_ACC_MT",
                "reason": reason,
                "response_status": dart_status,
                "http_status": status_code,
                "http_attempts": attempts,
                "quota_key": label,
                "retryable": False,
            }
        if dart_status in {"800", "900"}:
            last_reason = f"dart_status_{dart_status}"
            transient_failures += 1
            if attempts < max_attempts:
                if retry_backoff > 0:
                    sleep(retry_backoff * (2 ** min(transient_failures - 1, 3)))
                queue.append(label)
            continue
        return {
            "status": "DART_ERROR",
            "response_status": dart_status or None,
            "message": _safe_message(body.get("message"), keys),
            "http_status": status_code,
            "http_attempts": attempts,
            "quota_key": label,
            "retryable": False,
        }

    if quota_blocked >= len(labels) or attempts == 0:
        return {
            "status": "LIMITER_BLOCKED",
            "reason": "rate_limiter_refused_all_keys",
            "http_attempts": attempts,
            "retryable": True,
        }
    return {
        "status": "TRANSIENT_EXHAUSTED",
        "reason": last_reason or "bounded_retry_exhausted",
        "http_attempts": attempts,
        "retryable": True,
    }


def _preferred_primary_code(codes: Sequence[str]) -> str:
    return min(codes, key=lambda code: (not code.endswith("0"), code))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT,
                        help=f"maximum new checkpoint records this run (default: {DEFAULT_LIMIT})")
    parser.add_argument("--offset", type=int, default=0,
                        help="stable zero-based start in the ordered target list")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT,
                        help="append-only JSONL checkpoint path")
    parser.add_argument("--retries", type=int, default=DEFAULT_RETRIES,
                        help=f"bounded retries per key (default: {DEFAULT_RETRIES})")
    parser.add_argument("--retry-backoff", type=float, default=1.0,
                        help="base seconds for bounded exponential backoff")
    parser.add_argument("--timeout", type=float, default=30.0, help="DART request timeout seconds")
    parser.add_argument("--max-target-attempts", type=int, default=DEFAULT_MAX_TARGET_ATTEMPTS,
                        help="maximum failed invocations before FAILED_CLOSED is recorded")
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    target_loader: Callable[[], Sequence[Mapping[str, Any]]] | None = None,
    corp_loader: Callable[[Sequence[str]], tuple[Mapping[str, Any], Mapping[str, Any]]] | None = None,
    keys: Sequence[str] | None = None,
    http_get: Callable[..., Any] | None = None,
    limiter: Any | None = None,
    sleep: Callable[[float], None] | None = None,
    now: Callable[[], datetime] | None = None,
) -> dict[str, Any]:
    args = _parser().parse_args(argv)
    if args.limit < 1:
        raise SystemExit("--limit must be >= 1")
    if args.offset < 0:
        raise SystemExit("--offset must be >= 0")
    if args.retries < 0:
        raise SystemExit("--retries must be >= 0")
    if args.retry_backoff < 0:
        raise SystemExit("--retry-backoff must be >= 0")
    if args.timeout <= 0:
        raise SystemExit("--timeout must be > 0")
    if args.max_target_attempts < 1:
        raise SystemExit("--max-target-attempts must be >= 1")

    if http_get is None:
        import requests

        http_get = requests.get
    if limiter is None:
        from api_rate_limiter import api_limiter as limiter
    sleep = sleep or time.sleep
    now = now or (lambda: datetime.now(timezone.utc))
    target_loader = target_loader or targets
    if corp_loader is None:
        corp_loader = load_corp_maps

    rows = normalize_targets(target_loader())
    checkpoint = load_checkpoint(args.output)
    start = min(args.offset, len(rows))
    selected = rows[start:]
    unresolved = [
        target for target in selected
        if target["stock_code"] not in checkpoint.successes
        and target["stock_code"] not in checkpoint.terminal_failures
    ]
    if unresolved:
        if keys is None:
            keys = configured_keys()
        else:
            keys = list(keys)
        if not keys:
            raise SystemExit("no DART key configured")
        cmap, by_name = corp_loader(keys)
    else:
        keys = []
        cmap, by_name = {}, {}

    resolutions: dict[str, CorpResolution] = {}
    grouped: dict[str, list[tuple[Mapping[str, str], CorpResolution]]] = defaultdict(list)
    for target in unresolved:
        code = target["stock_code"]
        if code in checkpoint.successes or code in checkpoint.terminal_failures:
            continue
        resolution = resolve_corp_detail(code, target["stock_name"], cmap, by_name)
        resolutions[code] = resolution
        if resolution.corp_code is not None:
            grouped[resolution.corp_code].append((target, resolution))

    representative: dict[str, str] = {}
    for corp_code, items in grouped.items():
        # ``grouped`` preserves the deterministic target order, so the first
        # member is processed before every duplicate in the same issuer group.
        representative[corp_code] = items[0][0]["stock_code"]

    successful_codes: dict[str, set[str]] = defaultdict(set)
    for code, record in checkpoint.successes.items():
        corp_code = normalize_corp_code(record.get("corp_code"))
        if corp_code is None:
            corp_code = resolve_corp_detail(
                code, str(record.get("stock_name") or ""), cmap, by_name
            ).corp_code
        if corp_code is not None:
            successful_codes[corp_code].add(code)
    successful_corpora = {
        corp_code: _preferred_primary_code(sorted(codes))
        for corp_code, codes in successful_codes.items()
    }
    terminal_corpora: dict[str, tuple[str, dict[str, Any]]] = {}
    for code, record in checkpoint.terminal_failures.items():
        if record.get("status") == "DUPLICATE_CORP":
            continue
        corp_code = normalize_corp_code(record.get("corp_code"))
        if corp_code is None:
            corp_code = resolve_corp_detail(
                code, str(record.get("stock_name") or ""), cmap, by_name
            ).corp_code
        if corp_code is not None:
            terminal_corpora.setdefault(corp_code, (code, record))

    counts: Counter[str] = Counter()
    records_written = 0
    already_checkpointed = 0
    api_calls = 0
    first_retryable_index: int | None = None
    last_scanned = start - 1
    stopped_reason: str | None = None

    for index, target in enumerate(selected, start=start):
        if records_written >= args.limit:
            break
        code = target["stock_code"]
        if code in checkpoint.successes or code in checkpoint.terminal_failures:
            already_checkpointed += 1
            last_scanned = index
            continue

        record = _base_record(target, now)
        resolution = resolutions[code]
        if resolution.corp_code is None:
            ambiguous = resolution.reason == "corp_code_ambiguous"
            record.update({
                "status": "CORP_CODE_AMBIGUOUS" if ambiguous else "CORP_CODE_MISSING",
                "reason": resolution.reason,
                "corp_match": resolution.match,
                "no_api_call": True,
                "http_attempts": 0,
                "retryable": False,
            })
            append_record(args.output, record)
            counts[record["status"]] += 1
            records_written += 1
            last_scanned = index
            continue

        corp_code = resolution.corp_code
        record.update({"corp_code": corp_code, "corp_match": resolution.match})
        if resolution.matched_code is not None:
            record["matched_stock_code"] = resolution.matched_code

        terminal_primary = terminal_corpora.get(corp_code)
        primary_code = (
            successful_corpora.get(corp_code)
            or (terminal_primary[0] if terminal_primary else None)
            or representative[corp_code]
        )
        if primary_code != code:
            if corp_code in successful_corpora:
                record.update({
                    "status": "DUPLICATE_CORP",
                    "reason": "issuer_already_resolved",
                    "primary_stock_code": primary_code,
                    "no_api_call": True,
                    "http_attempts": 0,
                    "retryable": False,
                })
            elif terminal_primary is not None:
                primary_code, primary_record = terminal_primary
                record.update({
                    "status": str(primary_record.get("status") or "FAILED_CLOSED"),
                    "reason": f"primary_{primary_record.get('reason') or 'failed'}",
                    "primary_stock_code": primary_code,
                    "primary_status": primary_record.get("status"),
                    "no_api_call": True,
                    "http_attempts": 0,
                    "retryable": False,
                })
            else:
                # The representative has not succeeded (or even run yet). Do
                # not turn an unresolved issuer into a terminal duplicate.
                last_scanned = index
                continue
            append_record(args.output, record)
            counts[record["status"]] += 1
            records_written += 1
            last_scanned = index
            continue

        prior_failures = checkpoint.transient_failures.get(code, 0)
        if prior_failures >= args.max_target_attempts:
            record.update({
                "status": "FAILED_CLOSED",
                "reason": "max_target_attempts_exhausted",
                "prior_failures": prior_failures,
                "no_api_call": True,
                "http_attempts": 0,
                "retryable": False,
            })
            terminal_corpora[corp_code] = (code, dict(record))
            append_record(args.output, record)
            counts[record["status"]] += 1
            records_written += 1
            last_scanned = index
            continue

        result = fetch_company_month(
            corp_code,
            keys,
            limiter,
            http_get,
            sleep,
            timeout=args.timeout,
            retries=args.retries,
            retry_backoff=args.retry_backoff,
        )
        record.update(result)
        append_record(args.output, record)
        if record["status"] in SUCCESS_STATUSES:
            successful_corpora[corp_code] = code
        elif record["status"] in TERMINAL_FAILURE_STATUSES:
            terminal_corpora[corp_code] = (code, dict(record))
        api_calls += int(result.get("http_attempts", 0))
        counts[record["status"]] += 1
        records_written += 1
        last_scanned = index
        if record["status"] in RETRYABLE_STATUSES and first_retryable_index is None:
            first_retryable_index = index
        if record["status"] == "LIMITER_BLOCKED":
            stopped_reason = "limiter_blocked"
            break

    return {
        "output": str(args.output),
        "read_only": True,
        "db_writes": 0,
        "total_targets": len(rows),
        "offset": args.offset,
        "limit": args.limit,
        "selected_targets": len(selected),
        "records_written": records_written,
        "already_checkpointed": already_checkpointed,
        "api_calls": api_calls,
        "counts": dict(sorted(counts.items())),
        "checkpoint_lines": checkpoint.lines,
        "checkpoint_malformed_lines": checkpoint.malformed_lines,
        "last_scanned_index": last_scanned,
        "next_offset": (
            first_retryable_index
            if first_retryable_index is not None
            else min(len(rows), last_scanned + 1)
        ),
        "stopped_reason": stopped_reason,
    }


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1:]), ensure_ascii=False))

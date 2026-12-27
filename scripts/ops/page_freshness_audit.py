#!/usr/bin/env python3
"""Read-only freshness audit for GET endpoints used by the two stock pages."""

from __future__ import annotations

import argparse
import json
import re
import time
from datetime import date, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend" / "src"
DEFAULT_BASE = "http://127.0.0.1:8000"
DATE_KEY = re.compile(r"(?:date|dt|asof|updated|기준)", re.I)
DATE_VALUE = re.compile(r"\b(?:19|20)\d{2}[-/.]\d{1,2}[-/.]\d{1,2}(?=\D|$)")
PATH_RE = re.compile(r"fetch\s*\(\s*(?:API|HS_API)?\s*\(?\s*(['\"`])(.*?)\1", re.S)
# Keep the mount prefix when auditing calls made through a mounted app.  The
# older PATH_RE intentionally remains for compatibility with its unit tests.
FETCH_PATH_RE = re.compile(
    r"fetch\s*\(\s*(?P<base>API|HS_API)?\s*\(?\s*"
    r"(?P<quote>['\"`])(?P<path>.*?)(?P=quote)", re.S
)
# GET 이어도 부작용(수집·생성·동기화·실행·삭제·갱신)이 있을 수 있는 경로는 호출하지 않는다.
UNSAFE_PATH = re.compile(
    r"/(run|collect|refresh|sync|generate|analyze|execute|trigger|recompute|rebuild|update|delete|remove|"
    r"commands|import|upload|reset|start|stop|kill|send|notify|apply|approve|login|logout|unlock|admin|ingest|batch|backfill)(/|\\?|$)",
    re.I,
)


def is_unsafe_path(path):
    return bool(UNSAFE_PATH.search(path.split("?")[0] + "/"))


def extract_dates(payload):
    """Return ISO-normalized dates found below date-like keys in JSON data."""
    found = []

    def visit(value, key=""):
        if isinstance(value, dict):
            for child_key, child in value.items():
                visit(child, str(child_key))
        elif isinstance(value, list):
            for child in value:
                visit(child, key)
        elif DATE_KEY.search(key) and isinstance(value, (str, int, float)):
            match = DATE_VALUE.search(str(value))
            if match:
                raw = match.group(0).replace("/", "-").replace(".", "-")
                try:
                    found.append(datetime.strptime(raw, "%Y-%m-%d").date())
                except ValueError:
                    pass

    visit(payload)
    return found


def latest_date(payload):
    dates = extract_dates(payload)
    return max(dates) if dates else None


def _substitute(path):
    # A concrete, harmless sample is sufficient for stock-code placeholders.
    path = re.sub(r"\$\{(?:stockCode|stock_code|code)\}", "005930", path)
    path = re.sub(r"\{(?:stockCode|stock_code|code)\}", "005930", path)
    return path if "${" not in path and not re.search(r"\{[^}]+\}", path) else None


def discover_get_paths():
    paths = set()
    files = sorted(FRONTEND.rglob("*.jsx")) + sorted(FRONTEND.rglob("*.js"))
    for file in files:
        if not file.is_file() or file.suffix not in {".jsx", ".js"}:
            continue
        text = file.read_text(encoding="utf-8")
        for match in FETCH_PATH_RE.finditer(text):
            start, end = match.span()
            window = text[start:min(len(text), end + 500)]
            if re.search(r"method\s*:\s*['\"](?:POST|PUT|PATCH|DELETE)['\"]", window, re.I):
                continue
            path = _substitute(match.group("path"))
            if path and match.group("base") == "HS_API":
                path = "/hs" + path
            if path and (path.startswith("/api/") or path.startswith("/hs/api/")) and not is_unsafe_path(path):
                paths.add(path)
    return sorted(paths)


def audit(paths, base_url=DEFAULT_BASE, timeout=20, today=None):
    today = today or date.today()
    rows = []
    for path in paths:
        if is_unsafe_path(path):  # 방어선: 직접 호출 시에도 부작용 경로는 요청하지 않는다
            rows.append((path, "SKIP", 0.0, None, None, "unsafe path skipped"))
            continue
        started = time.monotonic()
        status, latest, note, payload = "ERR", None, "request failed", None
        try:
            request = Request(base_url.rstrip("/") + path, method="GET")
            with urlopen(request, timeout=timeout) as response:
                status = response.status
                payload = json.loads(response.read().decode("utf-8"))
                latest = latest_date(payload)
                note = "empty payload" if payload in ({}, [], None) else ""
        except HTTPError as exc:
            status, note = exc.code, "HTTP error"
        except (URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as exc:
            note = type(exc).__name__
        latency = time.monotonic() - started
        lag = (today - latest).days if latest else None
        flags = [note] if note else []
        if isinstance(status, int) and status >= 400:
            flags.append("HTTP>=400")
        if lag is not None and lag > 4:
            flags.append(">4 days")
        rows.append((path, status, latency, latest, lag, "; ".join(flags)))
    return rows


def write_report(rows, output_dir=None, today=None):
    today = today or date.today()
    output_dir = Path(output_dir or ROOT / "research_outputs")
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / f"freshness_{today:%Y%m%d}.md"
    lines = [f"# Page freshness audit ({today:%Y-%m-%d})", "", "| Endpoint | HTTP status | Latency (s) | Latest date | Lag (days) | Flags |", "|---|---:|---:|---|---:|---|"]
    for path, status, latency, latest, lag, flags in rows:
        lines.append(f"| `{path}` | {status} | {latency:.3f} | {latest or ''} | {lag if lag is not None else ''} | {flags} |")
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=DEFAULT_BASE)
    parser.add_argument("--output-dir", default=None)
    args = parser.parse_args()
    paths = discover_get_paths()
    report = write_report(audit(paths, args.base_url), args.output_dir)
    print(f"audited {len(paths)} GET endpoints -> {report}")


if __name__ == "__main__":
    main()

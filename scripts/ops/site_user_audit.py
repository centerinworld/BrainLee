#!/usr/bin/env python3
"""Anonymous, read-only browser audit for the Stock Hub and Key Indicator sites.

The browser layer is deliberately small and all evidence classification lives in
plain functions so it can be tested without Chromium or a network connection.
"""

from __future__ import annotations

import argparse
import json
import re
import signal
import subprocess
import sys
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:  # allow `python scripts/ops/site_user_audit.py` (not only pytest with PYTHONPATH)
    sys.path.insert(0, str(ROOT))

from security_gate import OWNER_GET_PATTERN, OWNER_GET_PREFIXES, VIEWER_GET_PREFIXES  # noqa: E402

MODULES_JS = ROOT / "frontend" / "src" / "hub" / "modules.js"
OUTPUT_DIR = ROOT / "research_outputs"

MARKERS = (
    "불러오지 못", "조회 실패", "오류", "실패", "점검 중", "데이터가 없",
    "데이터 없음", "미수집", "NaN", "undefined", "null", "Failed to fetch", "HTTP error",
)
# These are documented labels/copy, not runtime failures. Keep this as the one
# maintained allowlist so new audit exceptions are explicit and reviewable.
MARKER_CONTEXT_ALLOWLIST = (
    re.compile(r"실패\s*시\s*해당\s*로직\s*채택\s*철회"),
    re.compile(r"홀드아웃\s*실패"),
    re.compile(r"실패\s*패턴"),
    re.compile(r"실패\s*수집원\s*0"),
    re.compile(r"최근\s*수집\s*로그가\s*실패인\s*소스"),
    re.compile(r"지연/미수집"),
    re.compile(r"확장계획·미수집"),
    re.compile(r"원재료매입액[^\n]{0,80}미수집"),
    re.compile(r"(?:🇹🇼|대만|🇨🇳|중국)[^\n]{0,100}데이터\s*없음"),
    re.compile(r"카테고리\s+null"),
    re.compile(r"오류·경고"),
    re.compile(r"Financial Services", re.IGNORECASE),
)
# These pages intentionally render roadmap/strategy prose containing words such
# as "오류" and "실패".  The page-level exception is only applied to ordinary
# prose elements; error/empty-state elements and explicit HTTP failures remain
# reportable below.
PROSE_MARKER_PAGE_NAMES = frozenset({
    "lab:exp_roadmap_hardening",
    "lab:strategy_hub_desc",
    "lab:signal_impact",
    "lab:screener",
})
ERROR_TEXT_RE = re.compile(
    r"failed\s+to\s+fetch|networkerror|http\s*(?:error|[45]\d{2})|status\s+of\s+[45]\d{2}",
    re.IGNORECASE,
)
ERROR_CLASS_RE = re.compile(r"(?:^|[-_ ])(?:alert|danger|error|empty|failure|invalid|warning)(?:$|[-_ ])", re.IGNORECASE)
PROSE_CLASS_RE = re.compile(r"(?:^|[-_ ])(?:prose|description|roadmap|markdown|copy)(?:$|[-_ ])", re.IGNORECASE)
NAN_TOKEN_RE = re.compile(r"(?<![A-Za-z])NaN(?![A-Za-z])")
SKIP_TEXT = re.compile(r"삭제|저장|추가|등록|실행|수집|전송|로그아웃|초기화|적용|다운로드|업로드|승인")
DATE_RE = re.compile(r"\b(?:19|20)\d{2}[-/.]\d{1,2}[-/.]\d{1,2}\b")
ISO_DATE_RE = re.compile(r"\b(?:19|20)\d{2}-\d{2}-\d{2}\b")
MODULE_TABS_RE = re.compile(r"tabs\s*:\s*\[([^\]]*)\]", re.S)
STRING_RE = re.compile(r"['\"]([A-Za-z0-9_-]+)['\"]")


@dataclass(frozen=True)
class PageSpec:
    site: str
    name: str
    path: str
    daily: bool = False
    nav_selector: str | None = None


@dataclass
class PageEvidence:
    site: str
    name: str
    url: str
    daily: bool = False
    login_modal: bool = False
    blank_page: bool = False
    api_errors: list[dict[str, Any]] = field(default_factory=list)
    rate_limited: list[dict[str, Any]] = field(default_factory=list)
    markers: list[dict[str, Any]] = field(default_factory=list)
    sparse_tables: list[dict[str, Any]] = field(default_factory=list)
    newest_date: str | None = None
    stale_days: int | None = None
    js_errors: list[str] = field(default_factory=list)
    console_errors: list[str] = field(default_factory=list)
    clicked_tabs: list[str] = field(default_factory=list)
    severity: str = "S4"
    findings: list[str] = field(default_factory=list)
    expected_findings: list[str] = field(default_factory=list)
    expected_login_modal: bool = False
    status: str = "ok"
    error: str | None = None


class AuditTimeout(TimeoutError):
    """Raised when the browser audit exceeds a page or run deadline."""


@contextmanager
def _deadline(seconds: float, *, label: str):
    """Bound synchronous Playwright work (the audit runs in the main thread)."""
    if seconds <= 0:
        raise AuditTimeout(f"{label} timeout")
    previous_handler = signal.getsignal(signal.SIGALRM)

    def _raise_timeout(_signum: int, _frame: Any) -> None:
        raise AuditTimeout(f"{label} timeout after {seconds:g}s")

    signal.signal(signal.SIGALRM, _raise_timeout)
    previous_timer = signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous_handler)
        if previous_timer[0] > 0:
            signal.setitimer(signal.ITIMER_REAL, previous_timer[0], previous_timer[1])


def swap_used_gb(*, runner=subprocess.run) -> float | None:
    """Read macOS swap usage without touching the database or browser."""
    try:
        result = runner(["/usr/bin/vm.swapusage"], capture_output=True, text=True, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"used\s*=\s*([0-9]+(?:\.[0-9]+)?)\s*([MG])", result.stdout, re.IGNORECASE)
    if not match:
        return None
    value = float(match.group(1))
    return value / 1024 if match.group(2).upper() == "M" else value


def swap_guard(*, limit_gb: float = 3.0, runner=subprocess.run, stderr=sys.stderr) -> bool:
    """Return False when swap is above the safe browser-audit limit."""
    used = swap_used_gb(runner=runner)
    if used is not None and used > limit_gb:
        print(f"site user audit skipped: swap usage {used:.2f}GB exceeds {limit_gb:.2f}GB limit", file=stderr)
        return False
    return True


def parse_module_tabs(text: str) -> list[str]:
    """Extract tab keys from MODULES sections without importing frontend JS."""
    tabs: list[str] = []
    for block in MODULE_TABS_RE.findall(text):
        for value in STRING_RE.findall(block):
            if value not in tabs:
                tabs.append(value)
    return tabs


def _module_blocks(text: str) -> dict[str, list[str]]:
    """Return the tabs belonging to each top-level MODULES key."""
    result: dict[str, list[str]] = {}
    body = text.split("export const MODULES", 1)[-1]
    candidates = list(re.finditer(r"(?m)^(?P<indent> *)['\"]?(?P<key>[-\w]+)['\"]?\s*:\s*\{", body))
    if not candidates:
        return result
    top_indent = min(len(match.group("indent")) for match in candidates)
    candidates = [match for match in candidates if len(match.group("indent")) == top_indent]
    for position, match in enumerate(candidates):
        key = match.group("key")
        start = match.end()
        next_start = candidates[position + 1].start() if position + 1 < len(candidates) else len(body)
        chunk = body[start:next_start]
        result[key] = parse_module_tabs(chunk)
    return result


def build_inventory(modules_text: str | None = None) -> list[PageSpec]:
    """Build the anonymous page inventory from frontend tab keys plus fixed sites."""
    text = modules_text if modules_text is not None else MODULES_JS.read_text(encoding="utf-8")
    module_tabs = _module_blocks(text)
    specs = [PageSpec("stockhub", "landing", "/", True, "nav"),
             PageSpec("stockhub", "feedback_board", "/info/feedback_board", False, "nav")]
    paths = {"info": "/info", "lab": "/lab", "stock-llm": "/stock-llm", "admin": "/admin"}
    for module, base in paths.items():
        for tab in module_tabs.get(module, []):
            path = f"{base}/{tab}"
            name = f"{module}:{tab}"
            if not any(item.site == "stockhub" and item.path == path for item in specs):
                specs.append(PageSpec("stockhub", name, path, module in {"info", "lab"}, "nav"))
    specs.append(PageSpec("keyindicator", "keyindicator", "/", True, "#kNav"))
    # Explicit fresh-context coverage for the public 시장 인텔리전스 tab.
    specs.append(PageSpec("keyindicator", "market_intelligence", "/#global", True, "#kNav"))
    return specs


SITE_BASES = {
    "stockhub": "https://stock.leanguy.cloud",
    "keyindicator": "https://newsinfo.cloud",
}


def _same_site(url: str, site: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    site_host = (urlparse(SITE_BASES[site]).hostname or "").lower()
    return host == site_host or host.endswith("." + site_host) or host in {"127.0.0.1", "localhost"}


def _short_element_text(text: str) -> bool:
    return len(" ".join(text.split())) < 80


def _marker_element(raw: Any) -> tuple[str, str, str, str]:
    """Normalize a string or browser element record for marker classification."""
    if isinstance(raw, Mapping):
        return (
            " ".join(str(raw.get("text", "")).split()),
            str(raw.get("tag", "")).lower(),
            str(raw.get("role", "")).lower(),
            f"{raw.get('class_name', raw.get('class', ''))} {raw.get('aria_label', '')}",
        )
    return " ".join(str(raw).split()), "", "", ""


def _has_zero_count_context(text: str, marker: str) -> bool:
    """Ignore a zero-valued status counter, but not a non-zero failure."""
    escaped = re.escape(marker)
    return bool(
        re.search(rf"{escaped}\s*0(?:\s*/\s*\d+)?(?:\s*(?:건|개|회|건수))?\b", text, re.IGNORECASE)
        or re.search(rf"\b0\s*(?:건|개|회|건수)?\s*{escaped}", text, re.IGNORECASE)
    )


def find_visible_markers(
    elements: Iterable[Any], markers: Sequence[str] = MARKERS, *, page_name: str | None = None
) -> list[dict[str, str]]:
    """Find real visible markers while excluding known copy/label counters."""
    found = []
    for raw in elements:
        text, tag, role, class_text = _marker_element(raw)
        if not text or not _short_element_text(text):
            continue
        is_error_element = role == "alert" or bool(ERROR_CLASS_RE.search(class_text))
        is_label = tag in {"th", "label"} or role in {"columnheader", "label"}
        is_known_prose = page_name in PROSE_MARKER_PAGE_NAMES and (
            tag in {"p", "li", "article", "section"}
            or bool(PROSE_CLASS_RE.search(class_text))
            or not class_text.strip()
        )
        candidate_markers = list(markers)
        runtime_match = ERROR_TEXT_RE.search(text)
        if runtime_match and not any(text.lower().find(str(marker).lower()) >= 0 for marker in candidate_markers):
            candidate_markers.append(runtime_match.group(0))
        for marker in candidate_markers:
            if marker == "NaN":
                match = NAN_TOKEN_RE.search(text)
                index = match.start() if match else -1
            else:
                index = text.lower().find(marker.lower())
            if index >= 0:
                # Explicit transport/runtime errors win over all presentation
                # filters, including prose pages and labels.
                if ERROR_TEXT_RE.search(text):
                    pass
                elif is_label or _has_zero_count_context(text, marker):
                    continue
                elif is_known_prose and not is_error_element:
                    continue
                if any(pattern.search(text) for pattern in MARKER_CONTEXT_ALLOWLIST):
                    continue
                found.append({"marker": marker, "context": text[max(0, index - 30):index + len(marker) + 30]})
    return found


def sparse_table_ratio(cells: Iterable[Any]) -> float:
    values = list(cells)
    if not values:
        return 0.0
    sparse = sum(1 for value in values if value is None or str(value).strip() in {"", "-"})
    return sparse / len(values)


def _locked_endpoint(url_or_path: str) -> bool:
    """Return whether a GET API path is protected by the live security gate."""
    path = urlparse(url_or_path).path or url_or_path
    return path.startswith(VIEWER_GET_PREFIXES) or path.startswith(OWNER_GET_PREFIXES) or bool(OWNER_GET_PATTERN.search(path))


def _expected_locked_response(response: Mapping[str, Any]) -> bool:
    return (int(response.get("status", 0)) in {401, 403}
            and str(response.get("method", "GET")).upper() == "GET"
            and _locked_endpoint(str(response.get("url", ""))))


def _filter_locked_console_errors(console_errors: Iterable[str], api_errors: Iterable[Mapping[str, Any]]) -> list[str]:
    """Drop browser resource logs for the same expected locked endpoint."""
    locked_paths = {
        urlparse(str(response.get("url", ""))).path
        for response in api_errors
        if _expected_locked_response(response)
    }
    # Chromium logs "Failed to load resource: ... status of 401 ()" WITHOUT the URL, so a URL match
    # is not always possible: allow as many URL-less 401/403 resource logs as there are expected
    # locked responses.
    budget = sum(1 for response in api_errors if _expected_locked_response(response))
    kept: list[str] = []
    for error in console_errors:
        if "Failed to load resource" in error:
            if any(path and path in error for path in locked_paths):
                continue
            if budget > 0 and ("status of 401" in error or "status of 403" in error):
                budget -= 1
                continue
        kept.append(error)
    return kept


def classify_severity(evidence: Mapping[str, Any]) -> str:
    """Assign the highest-priority finding: S1, S2, S3, or S4."""
    if (evidence.get("login_modal") and not evidence.get("expected_login_modal")) or evidence.get("blank_page"):
        return "S1"
    locked_auth_errors = []
    for response in evidence.get("api_errors", []):
        status = int(response.get("status", 0))
        if _expected_locked_response(response):
            locked_auth_errors.append(response)
            continue
        if status in {401, 403} or status >= 500:
            return "S1"
    if locked_auth_errors:
        return "S3" if not evidence.get("markers") else "S1"
    if evidence.get("markers"):
        return "S2"
    if any(item.get("marker") == "점검 중" for item in evidence.get("markers", [])):
        return "S2"
    if evidence.get("sparse_tables") or (evidence.get("stale_days") or 0) > 7:
        return "S3"
    return "S4"


def newest_iso_date(text: str) -> date | None:
    found = []
    for raw in DATE_RE.findall(text):
        try:
            found.append(datetime.strptime(raw.replace("/", "-").replace(".", "-"), "%Y-%m-%d").date())
        except ValueError:
            pass
    return max(found) if found else None


def _visible_text(page: Any) -> str:
    return page.locator("body").inner_text(timeout=2000)


def _visible_elements(page: Any) -> list[dict[str, str]]:
    locator = page.locator("body *:visible")
    try:
        return locator.evaluate_all("""
            els => els.map(el => ({
                text: el.innerText || '',
                tag: el.tagName || '',
                role: el.getAttribute('role') || '',
                class_name: el.className && typeof el.className === 'string' ? el.className : '',
                aria_label: el.getAttribute('aria-label') || ''
            }))
        """)
    except Exception:
        # Keep compatibility with the small Playwright fakes used by offline
        # tests and with older browser adapters.
        return [{"text": text} for text in locator.all_inner_texts()]


def pace_page_load(last_started: float | None, *, min_interval: float = 2.0,
                   now: float | None = None, sleep_fn=time.sleep,
                   clock_fn=time.monotonic) -> float:
    """Wait until consecutive audit navigations are at least min_interval apart."""
    started = now if now is not None else clock_fn()
    if last_started is not None:
        remaining = min_interval - (started - last_started)
        if remaining > 0:
            sleep_fn(remaining)
            started = clock_fn()
    return started


def audit_page(browser: Any, spec: PageSpec, timeout: float = 9.0, pace_seconds: float = 2.0,
               sleep_fn=time.sleep) -> PageEvidence:
    """Drive one fresh anonymous context. `browser` is a Playwright Browser-like fake in tests."""
    base = SITE_BASES[spec.site]
    url = base.rstrip("/") + spec.path
    evidence = PageEvidence(spec.site, spec.name, url, spec.daily)
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()
    responses: list[dict[str, Any]] = []
    rate_limited: list[dict[str, Any]] = []
    page.on("response", lambda response: (
        rate_limited.append({"url": response.url, "method": response.request.method, "status": response.status})
        if _same_site(response.url, spec.site) and response.status == 429 else
        responses.append({"url": response.url, "method": response.request.method, "status": response.status})
        if _same_site(response.url, spec.site) and response.status >= 400 else None
    ))
    page.on("pageerror", lambda exc: evidence.js_errors.append(str(exc)))
    page.on("console", lambda message: evidence.console_errors.append(message.text) if message.type == "error" else None)
    try:
        def load_once() -> None:
            page.goto(url, wait_until="domcontentloaded", timeout=int(timeout * 1000))
            try:
                page.wait_for_load_state("networkidle", timeout=int(timeout * 1000))
            except Exception:
                pass
            _audit_state(page, evidence, responses, spec)

        _load_with_rate_limit_retry(load_once, rate_limited, sleep_fn=sleep_fn)
        if spec.nav_selector:
            buttons = page.locator(f"{spec.nav_selector} button, {spec.nav_selector} [role='button'], {spec.nav_selector} a")
            count = buttons.count()
            for index in range(count):
                button = buttons.nth(index)
                text = " ".join(button.inner_text().split())
                if not text or SKIP_TEXT.search(text):
                    continue
                try:
                    if pace_seconds > 0:
                        sleep_fn(pace_seconds)
                    button.click(timeout=2000)
                    try:
                        page.wait_for_load_state("networkidle", timeout=int(timeout * 1000))
                    except Exception:
                        pass
                    evidence.clicked_tabs.append(text)
                    _audit_state(page, evidence, responses, spec)
                except Exception as exc:
                    evidence.console_errors.append(f"tab {text}: {type(exc).__name__}")
    finally:
        context.close()
    evidence.api_errors = responses
    evidence.rate_limited = rate_limited
    evidence.console_errors = _filter_locked_console_errors(evidence.console_errors, responses)
    locked_expected = [response for response in responses if _expected_locked_response(response)]
    if locked_expected and not evidence.markers:
        evidence.expected_findings.append("locked endpoint response (anonymous access is intentionally unavailable)")
    if spec.name == "landing" and evidence.login_modal:
        evidence.expected_findings.append("login modal/password prompt (Stock LLM access is intentionally locked)")
        evidence.expected_login_modal = True
    if spec.name == "landing":
        expected = [m for m in evidence.markers if m.get("marker") == "점검 중"]
        if expected:
            evidence.expected_findings.append("점검 중 (Stock LLM access is intentionally locked)")
            evidence.markers = [m for m in evidence.markers if m.get("marker") != "점검 중"]
    if spec.name.startswith("stock-llm:"):
        if evidence.login_modal:
            evidence.expected_findings.append("login modal/password prompt (Stock LLM access is intentionally locked)")
            evidence.expected_login_modal = True
        expected = [m for m in evidence.markers if m.get("marker") == "점검 중"]
        if expected:
            evidence.expected_findings.append("점검 중 (Stock LLM access is intentionally locked)")
            evidence.markers = [m for m in evidence.markers if m.get("marker") != "점검 중"]
    evidence.severity = classify_severity(asdict(evidence))
    evidence.findings = _finding_labels(evidence)
    return evidence


def _load_with_rate_limit_retry(load_once, rate_limited: list[dict[str, Any]], *,
                                sleep_fn=time.sleep) -> None:
    """Load once, then retry exactly once after a 429 without hiding it."""
    load_once()
    if rate_limited:
        sleep_fn(2.0)
        load_once()


def _audit_state(page: Any, evidence: PageEvidence, responses: list[dict[str, Any]], spec: PageSpec, include_date: bool = True) -> None:
    elements = _visible_elements(page)
    text = "\n".join(_marker_element(element)[0] for element in elements)
    evidence.login_modal = evidence.login_modal or bool(re.search(r"관리자 로그인", text) or page.locator("input[type='password']:visible").count())
    evidence.blank_page = evidence.blank_page or len(text.strip()) == 0
    evidence.markers.extend(find_visible_markers(elements, page_name=spec.name))
    for table_index in range(page.locator("table:visible").count()):
        cells = page.locator("table:visible").nth(table_index).locator("th, td").all_inner_texts()
        ratio = sparse_table_ratio(cells)
        if ratio > 0.40:
            evidence.sparse_tables.append({"table": table_index, "cell_count": len(cells), "sparse_ratio": round(ratio, 3)})
    if include_date and spec.daily:
        latest = newest_iso_date(text)
        previous = datetime.strptime(evidence.newest_date, "%Y-%m-%d").date() if evidence.newest_date else None
        if latest and (previous is None or latest > previous):
            evidence.newest_date = latest.isoformat()
            evidence.stale_days = (date.today() - latest).days


def _finding_labels(evidence: PageEvidence) -> list[str]:
    labels = []
    if evidence.login_modal and not evidence.expected_login_modal: labels.append("login modal/password prompt")
    if evidence.blank_page: labels.append("blank page")
    if any((int(r.get("status", 0)) in {401, 403} and not _expected_locked_response(r)) or int(r.get("status", 0)) >= 500 for r in evidence.api_errors): labels.append("API auth/server error")
    if evidence.rate_limited: labels.append("rate limited")
    if evidence.markers: labels.append("visible error/data marker")
    if evidence.sparse_tables: labels.append("sparse table")
    if evidence.stale_days is not None and evidence.stale_days > 7: labels.append("stale daily date")
    if evidence.js_errors or evidence.console_errors: labels.append("JavaScript/console error")
    labels.extend(f"expected: {finding}" for finding in evidence.expected_findings)
    return labels


def write_reports(rows: Sequence[PageEvidence], output_dir: Path = OUTPUT_DIR, today: date | None = None) -> tuple[Path, Path]:
    today = today or date.today()
    output_dir.mkdir(parents=True, exist_ok=True)
    ordered = sorted(rows, key=lambda row: (row.severity, row.site, row.name))
    json_path = output_dir / f"site_user_audit_{today:%Y%m%d}.json"
    md_path = output_dir / f"site_user_audit_{today:%Y%m%d}.md"
    json_path.write_text(json.dumps([asdict(row) for row in ordered], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    real_s1_s2 = sum(1 for row in rows if row.severity in {"S1", "S2"})
    expected_locked = sum(1 for row in rows if row.severity == "S3" and any("locked endpoint" in item for item in row.expected_findings))
    lines = [f"# Site user audit ({today:%Y-%m-%d})", "", f"Summary: real S1/S2 findings after filtering: {real_s1_s2}; expected locked pages: {expected_locked}", "", "| Severity | Site | Page | Findings |", "|---|---|---|---|"]
    for row in ordered:
        lines.append(f"| {row.severity} | {row.site} | `{row.name}` | {', '.join(row.findings) or 'none'} |")
        if row.api_errors: lines.append(f"|  |  |  | API: `{json.dumps(row.api_errors, ensure_ascii=False)}` |")
        if row.rate_limited: lines.append(f"|  |  |  | Rate limited (audit burst): `{json.dumps(row.rate_limited, ensure_ascii=False)}` |")
        if row.markers: lines.append(f"|  |  |  | Markers: `{json.dumps(row.markers, ensure_ascii=False)}` |")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, md_path


def _write_partial_reports(rows: Sequence[PageEvidence], *, output_dir: Path, stderr: Any) -> tuple[Path, Path]:
    """Persist the rows collected so far; safe to call after every page."""
    paths = write_reports(rows, output_dir=output_dir)
    print(f"partial report: {len(rows)} pages -> {paths[0]} and {paths[1]}", file=stderr)
    return paths


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sites", default="stockhub,keyindicator", help="comma-separated site names")
    parser.add_argument("--only", default=None, help="audit only inventory names/paths containing this substring")
    parser.add_argument("--timeout", type=float, default=9.0, help="per navigation/network-idle wait in seconds")
    parser.add_argument("--page-timeout", type=float, default=120.0, help="hard wall-clock limit for one page, in seconds")
    parser.add_argument("--total-timeout", type=float, default=1800.0, help="hard wall-clock limit for the complete audit, in seconds")
    parser.add_argument("--pace-seconds", type=float, default=2.0, help="minimum gap between page navigations")
    parser.add_argument("--swap-limit-gb", type=float, default=3.0, help="skip when macOS vm.swapusage used exceeds this value")
    args = parser.parse_args(argv)
    if not swap_guard(limit_gb=args.swap_limit_gb, stderr=sys.stderr):
        return 0
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        parser.error("Playwright is required to run the browser audit")
    allowed = {value.strip() for value in args.sites.split(",") if value.strip()}
    specs = [spec for spec in build_inventory() if spec.site in allowed and (not args.only or args.only in spec.name or args.only in spec.path)]
    rows: list[PageEvidence] = []
    started_at = time.monotonic()
    interrupted = False
    try:
        with sync_playwright() as playwright:
            last_started: float | None = None
            for site in sorted(allowed):
                if site not in SITE_BASES:
                    parser.error(f"unknown site: {site}")
                browser = playwright.chromium.launch(headless=True)
                try:
                    for spec in specs:
                        if spec.site != site:
                            continue
                        elapsed = time.monotonic() - started_at
                        if elapsed >= args.total_timeout:
                            raise AuditTimeout(f"total timeout after {args.total_timeout:g}s")
                        last_started = pace_page_load(last_started, min_interval=max(0.0, args.pace_seconds))
                        remaining = args.total_timeout - (time.monotonic() - started_at)
                        page_limit = min(args.page_timeout, remaining)
                        print(f"audit page {len(rows) + 1}/{len(specs)}: {spec.name}", file=sys.stderr, flush=True)
                        try:
                            with _deadline(page_limit, label=f"page {spec.name}"):
                                row = audit_page(browser, spec, args.timeout, max(0.0, args.pace_seconds))
                        except AuditTimeout as exc:
                            row = PageEvidence(spec.site, spec.name, SITE_BASES[spec.site].rstrip("/") + spec.path,
                                                spec.daily, status="timed_out", error=str(exc), severity="S1",
                                                findings=["audit timeout"])
                            print(f"audit page timeout: {spec.name}: {exc}", file=sys.stderr, flush=True)
                        except Exception as exc:
                            row = PageEvidence(spec.site, spec.name, SITE_BASES[spec.site].rstrip("/") + spec.path,
                                                spec.daily, status="error", error=f"{type(exc).__name__}: {exc}", severity="S1",
                                                findings=["audit exception"])
                            print(f"audit page error: {spec.name}: {row.error}", file=sys.stderr, flush=True)
                        rows.append(row)
                        print(f"audit page complete: {spec.name} ({row.status})", file=sys.stderr, flush=True)
                        _write_partial_reports(rows, output_dir=OUTPUT_DIR, stderr=sys.stderr)
                finally:
                    browser.close()
    except (AuditTimeout, KeyboardInterrupt) as exc:
        interrupted = True
        print(f"audit stopped; retaining partial report ({type(exc).__name__}: {exc})", file=sys.stderr)
    finally:
        json_path, md_path = _write_partial_reports(rows, output_dir=OUTPUT_DIR, stderr=sys.stderr)
    print(f"audited {len(rows)} pages -> {json_path} and {md_path}")
    return 1 if interrupted else 0


if __name__ == "__main__":
    raise SystemExit(main())

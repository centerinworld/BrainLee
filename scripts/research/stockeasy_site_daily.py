"""스탁이지 사이트 중간 산출물 일별 보존 (2026-10-28, 사용자 승인 "1번 허용").

목적: 사이트가 유료로 바뀌어도 우리 로직으로 매수 신호를 찾기 위해, 무료인 지금 사이트가 계산한 재료를 매일 쌓아
'우리 계산 = 사이트 값'을 먼저 맞추고(RS·신고가·시장신호), 그 위에서 '사이트 후보 → 실제 매수' 규칙을 찾는다.

요청 최소화: 장 마감 후 하루 1회, 로그인된 브라우저 세션 1개에서 API 3개(아래)만. 같은 날 이미 저장했으면 요청하지 않음.
  /stockdata/api/v1/rs/dashboard-data           종합 RS(전 종목 RS12·RS1·RS3·RS6, MTT, 섹터·중섹터 RS)
  /stockdata/api/v1/high52/dashboard-data       52주 신고가 목록(피크 후보 원천 후보)
  /stockdata/api/v1/market/market-monitor?days=30  시장신호(지수·20/200일선 하회 비율·신고가/신저가·ADR)
+ 서버 렌더링 화면 2개(데이터 API 없음 — 화면 텍스트 저장): /stock-analysis/new-high-candidates(돌파워치), /etf/sector(ETF 섹터 20일선 신호)
(전략실 보유·거래 원장은 stockeasy_capture_transactions.py가 따로 보존)
열 정의 메모(2026-10-28 전 종목 대조): rs_list 행 = [코드, 이름, 대섹터코드, 대섹터, 중섹터번호, 중섹터, RS12(분기 가중),
RS1(21거래일), RS3, RS6, MTT(0/1), 시총(억), 시장, 종가, 등락률]. RS1은 우리 21거래일·당일 종가 백분위와 차이 중앙값 −0.19점.
출력: research_outputs/stockeasy_site_daily/<YYYY-MM-DD>/<name>.json (원본 그대로)

실패는 run_status.json에 남기고 CLI 종료코드 1을 반환한다. 연결 거부나 etf_code 누락을
성공 산출물로 오인하지 않는다.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

OUT = ROOT / "research_outputs" / "stockeasy_site_daily"
PAGES = {"new_high_candidates": "/stock-analysis/new-high-candidates", "etf_sector": "/etf/sector"}
PATHS = {
    "rs": "/stockdata/api/v1/rs/dashboard-data",
    "new_high": "/stockdata/api/v1/high52/dashboard-data",
    "market_monitor": "/stockdata/api/v1/market/market-monitor?days=30",
}


def failure_reason(error) -> str:
    text = str(error)
    lowered = text.lower()
    if "err_connection_refused" in lowered or "connection refused" in lowered:
        return "connection_refused"
    if "missing_etf_code" in lowered or "missing etf_code" in lowered or "etf_code_missing" in lowered:
        return "missing_etf_code"
    if "etf_code" in lowered and ("required" in lowered or "not found" in lowered or "누락" in text):
        return "missing_etf_code"
    return "site_request_failed"


def run_status(saved: dict, failures: dict) -> str:
    successful = {
        name: value
        for name, value in saved.items()
        if not (isinstance(value, str) and value.startswith("failed:"))
    }
    if failures and successful:
        return "partial"
    if failures:
        return "failed"
    return "saved"


def primary_failure_reason(failures: dict) -> str:
    reasons = [item.get("reason") for item in failures.values() if isinstance(item, dict)]
    for reason in ("connection_refused", "missing_etf_code"):
        if reason in reasons:
            return reason
    return reasons[0] if reasons else "unknown_failure"


def write_run_status(day_dir: Path, day: str, status: str, saved: dict, failures: dict) -> dict:
    receipt = {"date": day, "status": status, "artifact_status": status, "saved": saved,
               "failures": failures, "completed_at": datetime.now().isoformat(timespec="seconds")}
    if failures:
        receipt["reason"] = primary_failure_reason(failures)
    day_dir.mkdir(parents=True, exist_ok=True)
    (day_dir / "run_status.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    return receipt


def main() -> dict:
    from trading_calendar import is_kr_trading_day
    import stockeasy_browser as sb

    now = datetime.now()
    day = now.date().isoformat()
    if not is_kr_trading_day():
        return {"date": day, "status": "holiday"}
    if now.hour < 16:
        return {"date": day, "status": "too_early"}  # RS 갱신 15:49 무렵 → 16시 이후만
    day_dir = OUT / day
    todo = {key: path for key, path in PATHS.items() if not (day_dir / f"{key}.json").exists()}
    pages = {key: path for key, path in PAGES.items() if not (day_dir / f"{key}_text.txt").exists()}
    if not todo and not pages:
        return {"date": day, "status": "already_saved"}
    day_dir.mkdir(parents=True, exist_ok=True)

    saved, failures = {}, {}
    responses = {}
    if todo:
        try:
            fh = sb._lock(wait_sec=120)
            try:
                responses = sb._fetch(list(todo.values()))
            finally:
                fh.close()
        except Exception as exc:
            for name in todo:
                failures[name] = {"reason": failure_reason(exc), "detail": str(exc)[:300]}

    if pages:
        try:
            from playwright.sync_api import sync_playwright
            fh = sb._lock(wait_sec=120)
            try:
                with sync_playwright() as playwright:
                    ctx = playwright.chromium.launch_persistent_context(
                        str(sb.PROFILE), headless=True, **sb.LAUNCH_KW
                    )
                    try:
                        page = ctx.pages[0] if ctx.pages else ctx.new_page()
                        for name, path in pages.items():
                            try:
                                page.goto(
                                    sb.SITE.rstrip("/") + path,
                                    wait_until="networkidle",
                                    timeout=90000,
                                )
                                page.wait_for_timeout(8000)
                                (day_dir / f"{name}_text.txt").write_text(
                                    page.inner_text("body"), encoding="utf-8"
                                )
                                saved[name] = "text"
                                page.wait_for_timeout(2000)
                            except Exception as exc:
                                failures[name] = {
                                    "reason": failure_reason(exc),
                                    "detail": str(exc)[:300],
                                }
                    finally:
                        ctx.close()
            finally:
                fh.close()
        except Exception as exc:
            for name in pages:
                failures.setdefault(
                    name, {"reason": failure_reason(exc), "detail": str(exc)[:300]}
                )

    if todo:
        if not isinstance(responses, dict):
            responses = {}
            detail = "unexpected response type"
            for name in todo:
                failures.setdefault(name, {"reason": "site_request_failed", "detail": detail})
        for name, path in todo.items():
            response = responses.get(path) or {}
            response_error = response.get("error") or response.get("reason")
            if response.get("status") == 200 and response.get("body") and not response_error:
                (day_dir / f"{name}.json").write_text(
                    json.dumps(
                        {
                            "url": path,
                            "fetched_at": now.isoformat(timespec="seconds"),
                            "body": response["body"],
                        },
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
                saved[name] = len(json.dumps(response["body"]))
            elif name not in failures:
                saved[name] = f"failed:{response.get('status')}"
                error = response_error or f"HTTP {response.get('status', 0)}"
                failures[name] = {"reason": failure_reason(error), "detail": str(error)[:300]}

    status = run_status(saved, failures)
    return write_run_status(day_dir, day, status, saved, failures)


def cli() -> int:
    result = main()
    print(json.dumps(result, ensure_ascii=False))
    return 1 if result.get("status") in {"partial", "failed"} else 0


if __name__ == "__main__":
    raise SystemExit(cli())

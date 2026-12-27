#!/usr/bin/env python3
"""Data health watchdog — 업데이트가 조용히 실패하는 것을 매일 찾아 보고하는 감시자 (2026-11-21).

배경: 수집 잡이 실패해도 (a) 잡 원장에 `success_with_warning`/`failed` 로만 남고 아무도 읽지 않았고, (b) 건강 기준이
`kr_price 최소 2000종목` 처럼 느슨해 SK하이닉스를 포함한 85~136종목이 빠져도 healthy 로 보였으며, (c) 별도 저장소의
Key Indicator 경제지표는 감시 대상이 아니라 6/30 이후 멈춰도 알 수 없었다.

이 스크립트는 읽기 전용으로 다음을 점검해 `research_outputs/data_health_latest.json`(+ history jsonl)에 쓰고, fail/warn 을
로그(ERROR/WARNING)로 남긴다. 스케줄러가 매일 09:00·19:45(백필 이후)에 실행하고 `/api/data-health` 가 최신 결과를 보여준다.
  1. kr_price_core      시총 상위 N 종목은 최신 거래일 가격이 100% 있어야 한다(누락 목록 출력). 전체 커버리지 99% 미만이면 warn.
  2. job_failures       최근 36시간 잡 원장의 failed/interrupted(미완료)·하위 스크립트 실패·데이터 계약 경고.
  3. key_indicator_eco  Key Indicator 경제지표 DB 의 지표별 지연(일별 5일, 월별 80일, 분기 150일).
  4. key_indicator_news Key Indicator 뉴스(company/competitor/government/global_intelligence) 최근 3일 신선도.
  5. consensus_fresh    한경 컨센서스 최근 리포트 일자 지연.
  6. us_price           미국 일봉 최신 거래일 지연.
"""
from __future__ import annotations

import json
import re
import sqlite3
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

OUT_DIR = ROOT / "research_outputs"
LEDGER_DB = ROOT / "data" / "collection_health.db"
ECO_DB = Path("/Volumes/Realtek_NVME/AI System/codex/ceo-briefing-platform/data/economic_indicators.db")
CORE_N = 500
ECO_MAX_LAG = {"D": 5, "M": 100, "Q": 150, "A": 400}     # 월별은 한국은행 공표가 약 50일 지연 → 직전 공표월이 100일 안이면 정상
ECO_CODE_LAG = {"GNI_PER_CAPITA": 400}                      # 연 1회 공표 지표(분기 코드지만 값은 연말 기준)
KEY_INDICATOR_DB = Path("/Volumes/Realtek_NVME/AI System/codex/ceo-briefing-platform/data/ceo_briefing.db")
KEY_INDICATOR_NEWS_TYPES = ("company", "competitor", "government", "global_intelligence")


def expected_kr_session(now: datetime, is_trading_day, ready: tuple[int, int] = (19, 30)) -> date:
    """지금 시점에 가격이 이미 있어야 하는 가장 최근 국내 거래일. 당일은 ready 시각(기본 19:30 = 19:15 커버리지 백필 직후) 이후."""
    d = now.date()
    if not (is_trading_day(d) and (now.hour, now.minute) >= ready):
        d -= timedelta(days=1)
    while not is_trading_day(d):
        d -= timedelta(days=1)
    return d


def finding(fid: str, severity: str, title: str, detail: str, items=None) -> dict:
    return {"id": fid, "severity": severity, "title": title, "detail": detail, "items": (items or [])[:30]}


def classify_eco(rows: list[tuple], today: date) -> list[dict]:
    """rows: (code, name, freq, last_date 'YYYY-MM-DD'|'YYYY-Qn'|None). 지표별 지연 판정."""
    stale = []
    for code, name, freq, last in rows:
        # 주기를 알 수 없는 지표는 월별 한도(100일)와 같게 본다 — 의도된 기본값(이전 80 → 100 으로 함께 완화)
        lim = ECO_CODE_LAG.get(code) or ECO_MAX_LAG.get(freq or "M", ECO_MAX_LAG["M"])
        if not last:
            stale.append({"code": code, "name": name, "last": None, "lag_days": None})
            continue
        s = str(last)
        try:
            if "-Q" in s:
                y, q = s.split("-Q")
                dt = date(int(y), int(q) * 3, 28)
            else:
                dt = date.fromisoformat(s[:10])
        except ValueError:
            continue
        lag = (today - dt).days
        if lag > lim:
            stale.append({"code": code, "name": name, "last": s, "lag_days": lag, "limit": lim})
    return stale


# 검사형 잡이 이슈를 "발견해서" 비정상 종료한 경우(고장이 아님). 잡 이름이 맞고, 그 잡의 유효한 최신 리포트에
# 이슈가 실제로 기록돼 있을 때만 인정한다(래퍼 크래시·리포트 없음은 계속 실패).
DATA_ISSUE_RE = re.compile(r"integrity audit failed")
DATA_ISSUE_JOBS = {"재무무결성일일": OUT_DIR / "data_integrity_daily" / "latest_integrity.json"}
US_BASIS_WARNING_RE = re.compile(r"rc=2.*sync_us_daily_quotes_and_factors\.py")


def audit_report_has_issues(path: Path, started_at: str) -> bool:
    """리포트가 이번 실행 이후에 갱신됐고(mtime >= 시작 시각 직전) 실패한 검사 항목이 1개 이상이면 True."""
    try:
        if not path.exists():
            return False
        if path.stat().st_mtime < datetime.fromisoformat(started_at).timestamp() - 60:
            return False
        d = json.loads(path.read_text(encoding="utf-8"))
        return any(isinstance(v, dict) and v.get("pass") is False for v in d.values())
    except (OSError, ValueError, TypeError):
        return False


def summarize_job_runs(runs: list[dict]) -> list[dict]:
    """runs: {job, status, started_at, error, subprocess_failures, datasets}. 같은 잡은 가장 최근 상태만 본다."""
    latest: dict[str, dict] = {}
    for r in sorted(runs, key=lambda x: x["started_at"]):
        latest[r["job"]] = r
    out = []
    for job, r in latest.items():
        sub = r.get("subprocess_failures") or []
        bad_ds = [d.get("label") or d.get("key") for d in (r.get("datasets") or []) if d.get("status") not in (None, "healthy")]
        if (job == "미국일별시세팩터수집" and r["status"] == "success_with_warning"
                and any(US_BASIS_WARNING_RE.search(str(item)) for item in sub)):
            out.append({"job": job, "severity": "warn", "status": "data_issues", "at": r["started_at"],
                        "detail": "미국 주가 수집이 기존 조정 basis 불일치를 발견해 보류함 — 데이터 검토 필요"})
            continue
        if r["status"] == "interrupted" and not sub:
            # 스케줄러 재시작이 실행 중이던 잡을 끊은 경우: 실패가 아니라 "재실행 필요" 경고로 따로 센다
            out.append({"job": job, "severity": "warn", "status": "interrupted", "at": r["started_at"],
                        "detail": (r.get("error") or "")[:160] or "중단됨 — 다음 정규 시각까지 갱신 안 됨, 필요 시 수동 재실행"})
        elif (r["status"] == "failed" and job in DATA_ISSUE_JOBS and DATA_ISSUE_RE.search(r.get("error") or "")
              and audit_report_has_issues(DATA_ISSUE_JOBS[job], r["started_at"])):
            # 검사 잡이 고장 난 게 아니라 "데이터 이슈를 찾아서" 비정상 종료한 경우 — 인프라 실패와 구분해 데이터 이슈로 센다
            out.append({"job": job, "severity": "warn", "status": "data_issues", "at": r["started_at"],
                        "detail": (r.get("error") or "")[:160]})
        elif r["status"] == "failed" or sub:
            out.append({"job": job, "severity": "fail", "status": r["status"], "at": r["started_at"],
                        "detail": (r.get("error") or "")[:160] or "; ".join(sub)[:160]})
        elif r["status"] == "success_with_warning" and bad_ds:
            out.append({"job": job, "severity": "warn", "status": r["status"], "at": r["started_at"],
                        "detail": "데이터 계약 경고: " + ", ".join(map(str, bad_ds))[:160]})
    return out


def check_kr_price(conn, now: datetime) -> list[dict]:
    from trading_calendar import is_kr_trading_day
    exp = expected_kr_session(now, is_kr_trading_day)
    cur = conn.cursor()
    cur.execute("""SELECT stock_code, stock_name, market_cap FROM stock_universe
                   WHERE market IN ('KOSPI','KOSDAQ') AND market_cap IS NOT NULL AND stock_code ~ '^[0-9]{6}$'
                   ORDER BY market_cap DESC LIMIT ?""", (CORE_N,))
    core = [tuple(r) for r in cur.fetchall()]
    cur.execute("SELECT DISTINCT stock_code FROM price_history WHERE date >= ? AND date < ? AND close>0",
                (exp.isoformat(), (exp + timedelta(days=1)).isoformat()))
    have_all = {r[0] for r in cur.fetchall()}
    conn.rollback()
    cur = conn.cursor()
    cur.execute("SELECT stock_code FROM stock_universe WHERE market IN ('KOSPI','KOSDAQ') AND stock_code ~ '^[0-9]{6}$'")
    universe = {r[0] for r in cur.fetchall()}
    conn.rollback()
    have = have_all & universe                    # 지수·보조 행이 커버리지를 부풀리지 않도록 상장 종목만
    missing = [{"code": c, "name": n} for c, n, _ in core if c not in have]
    if missing:
        # 거래정지·상장폐지 진행 종목(최근 30일 거래량 있는 행이 없음)은 '누락'이 아니라 정상 — 제외하고 건수만 알린다
        cur = conn.cursor()
        ph = ",".join("?" for _ in missing)
        cur.execute(f"SELECT stock_code, MAX(CASE WHEN volume>0 THEN date END) FROM price_history WHERE stock_code IN ({ph}) AND date < ? GROUP BY stock_code",
                    tuple(m["code"] for m in missing) + ((exp + timedelta(days=1)).isoformat(),))
        last_trade = {r[0]: (str(r[1])[:10] if r[1] else None) for r in cur.fetchall()}
        conn.rollback()
        cutoff = (exp - timedelta(days=30)).isoformat()
        halted = [m for m in missing if not last_trade.get(m["code"]) or last_trade[m["code"]] < cutoff]
        missing = [m for m in missing if m not in halted]
    else:
        halted = []
    out = []
    if halted:
        out.append(finding("kr_price_halted", "warn", f"시총 상위 {CORE_N} 중 거래정지/상장폐지 진행 {len(halted)}종목(최근 30일 거래 없음)",
                           "누락이 아니라 정지 상태 — 상장폐지·재개 여부만 확인", halted))
    if missing:
        out.append(finding("kr_price_core", "fail", f"국내 주가 {exp} 시총 상위 {CORE_N} 중 {len(missing)}종목 누락",
                           "가격 커버리지백필(19:15)이 못 채운 종목 — 백필 로그·네이버/KIS 응답 확인", missing))
    total = len(universe)
    if total and len(have) < total * 0.99:
        out.append(finding("kr_price_coverage", "warn", f"국내 주가 {exp} 커버리지 {len(have)}/{total} ({len(have) / total:.1%})",
                           "전체 99% 미만(정지·신규상장 제외 여부 확인)"))
    return out


def check_jobs(now: datetime) -> list[dict]:
    if not LEDGER_DB.exists():
        return [finding("job_ledger", "warn", "잡 원장 없음", str(LEDGER_DB))]
    since = (now - timedelta(hours=36)).isoformat(timespec="seconds")
    c = sqlite3.connect(f"file:{LEDGER_DB}?mode=ro", uri=True)
    runs = []
    for job, status, started, err, det in c.execute(
            "SELECT job_name,status,started_at,error,details_json FROM collection_job_runs WHERE started_at>=?", (since,)):
        try:
            d = json.loads(det or "{}")
        except ValueError:
            d = {}
        runs.append({"job": job, "status": status, "started_at": started, "error": err,
                     "subprocess_failures": d.get("subprocess_failures"), "datasets": d.get("datasets")})
    c.close()
    items = summarize_job_runs(runs)
    out = []
    fails = [i for i in items if i["severity"] == "fail"]
    interrupted = [i for i in items if i["severity"] == "warn" and i["status"] == "interrupted"]
    data_issues = [i for i in items if i["status"] == "data_issues"]
    warns = [i for i in items if i["severity"] == "warn" and i["status"] not in ("interrupted", "data_issues")]
    if fails:
        out.append(finding("job_failures", "fail", f"최근 36시간 잡 {len(fails)}개가 마지막 실행에서 실패(또는 하위 스크립트 실패)", "잡 이름·사유 확인 후 원인 수정", fails))
    if interrupted:
        out.append(finding("job_interrupted", "warn", f"스케줄러 재시작으로 중단된 잡 {len(interrupted)}개", "다음 정규 시각까지 갱신이 비므로 필요한 잡은 수동 재실행", interrupted))
    if data_issues:
        out.append(finding("data_issues", "warn", f"검사 잡이 데이터 이슈를 발견한 것 {len(data_issues)}건",
                           "잡 고장이 아니라 원장 값 이슈 — research_outputs/data_integrity_daily/latest_integrity.json(판정 근거)·latest_integrity.txt(사람이 읽는 요약) 확인", data_issues))
    if warns:
        out.append(finding("job_warnings", "warn", f"데이터 계약 경고가 남은 잡 {len(warns)}개", "stale/partial 데이터셋 확인", warns))
    return out


def check_eco(now: datetime) -> list[dict]:
    if not ECO_DB.exists():
        return [finding("key_indicator_eco", "fail", "Key Indicator 경제지표 DB 없음", str(ECO_DB))]
    c = sqlite3.connect(f"file:{ECO_DB}?mode=ro", uri=True)
    rows = list(c.execute("""SELECT e.indicator_code, e.indicator_name, e.frequency, MAX(d.date)
                             FROM economic_indicators e LEFT JOIN indicator_data d ON d.indicator_code=e.indicator_code
                             WHERE e.is_active=1 GROUP BY 1,2,3"""))
    c.close()
    stale = classify_eco(rows, now.date())
    if not stale:
        return []
    return [finding("key_indicator_eco", "fail" if len(stale) >= 3 else "warn",
                    f"Key Indicator 경제지표 {len(stale)}개 지연", "수집 잡(KeyIndicator경제지표)·한국은행 키(ECOS_API_KEY) 확인", stale)]


def _news_date(value: object) -> date | None:
    """Parse the ISO/date forms used by feed_items without relying on SQLite text ordering."""
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return date.fromisoformat(raw[:10])
        except ValueError:
            return None


def check_key_indicator_news(now: datetime, db_path: Path = KEY_INDICATOR_DB) -> list[dict]:
    """Warn when any required Key Indicator feed type lacks a 3-day item.

    Both timestamp columns count: an item is fresh when either
    ``article_published_at`` or ``published_at`` is within the window.
    """
    if not db_path.exists():
        return [finding("key_indicator_news", "warn", "Key Indicator 뉴스 DB 없음", str(db_path))]

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            """SELECT feed_type, article_published_at, published_at
               FROM feed_items
               WHERE feed_type IN (?, ?, ?, ?)""",
            KEY_INDICATOR_NEWS_TYPES,
        ).fetchall()
    finally:
        conn.close()

    latest: dict[str, date | None] = {feed_type: None for feed_type in KEY_INDICATOR_NEWS_TYPES}
    for feed_type, article_published_at, published_at in rows:
        candidates = [_news_date(article_published_at), _news_date(published_at)]
        parsed = [item_date for item_date in candidates if item_date is not None]
        if parsed and (latest[feed_type] is None or max(parsed) > latest[feed_type]):
            latest[feed_type] = max(parsed)

    cutoff = now.date() - timedelta(days=3)
    stale = [
        {
            "feed_type": feed_type,
            "latest": latest[feed_type].isoformat() if latest[feed_type] else None,
            "lag_days": (now.date() - latest[feed_type]).days if latest[feed_type] else None,
        }
        for feed_type in KEY_INDICATOR_NEWS_TYPES
        if latest[feed_type] is None or latest[feed_type] < cutoff
    ]
    if not stale:
        return []
    return [finding(
        "key_indicator_news",
        "warn",
        f"Key Indicator 뉴스 {len(stale)}개 피드 지연/누락",
        "KeyIndicator해외뉴스·회사/경쟁사/정부 뉴스 수집과 RSS/API 상태 확인",
        stale,
    )]


def check_consensus(conn, now: datetime) -> list[dict]:
    cur = conn.cursor()
    cur.execute("SELECT MAX(report_date) FROM consensus_targets")
    last = cur.fetchone()[0]
    conn.rollback()
    if not last:
        return [finding("consensus_fresh", "fail", "한경 컨센서스 데이터 없음", "")]
    lag = (now.date() - date.fromisoformat(str(last)[:10])).days
    # 주말·공휴일 감안해 평일 기준 5일 초과일 때만
    return [finding("consensus_fresh", "warn", f"한경 컨센서스 최근 리포트 {last} ({lag}일 전)", "04:00 수집 잡 확인")] if lag > 5 else []


def check_us_price(conn, now: datetime) -> list[dict]:
    from trading_calendar import is_trading_day
    cur = conn.cursor()
    cur.execute("SELECT MAX(date) FROM us_price_history")
    last = cur.fetchone()[0]
    conn.rollback()
    d = now.date() - timedelta(days=1)
    while not is_trading_day(d, "US"):
        d -= timedelta(days=1)
    if not last or str(last)[:10] < d.isoformat():
        return [finding("us_price", "warn", f"미국 일봉 최신 {last} (기대 {d})", "06:30 동기화 결과 확인 — 오늘 아침 동기화 전이면 정상")]
    return []


def run(now: datetime | None = None) -> dict:
    now = now or datetime.now()
    findings: list[dict] = []
    from db_compat import connect_primary_db
    conn = connect_primary_db(readonly=True)
    try:
        for fn in (check_kr_price, check_consensus, check_us_price):
            try:
                findings += fn(conn, now)
            except Exception as exc:  # noqa: BLE001 - 점검 하나가 죽어도 나머지는 계속, 죽은 사실 자체를 보고
                try:
                    conn.rollback()                 # PostgreSQL: 실패한 트랜잭션을 정리해 다음 점검이 이어서 돌게 한다
                except Exception:  # noqa: BLE001
                    pass
                findings.append(finding(fn.__name__, "fail", f"{fn.__name__} 점검 자체 실패", repr(exc)[:200]))
    finally:
        conn.close()
    for fn in (check_jobs, check_eco, check_key_indicator_news):
        try:
            findings += fn(now)
        except Exception as exc:  # noqa: BLE001
            findings.append(finding(fn.__name__, "fail", f"{fn.__name__} 점검 자체 실패", repr(exc)[:200]))
    result = {"checked_at": now.isoformat(timespec="seconds"),
              "status": "fail" if any(f["severity"] == "fail" for f in findings) else ("warn" if findings else "ok"),
              "counts": {"fail": sum(f["severity"] == "fail" for f in findings), "warn": sum(f["severity"] == "warn" for f in findings)},
              "findings": findings}
    OUT_DIR.mkdir(exist_ok=True)
    (OUT_DIR / "data_health_latest.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    with open(OUT_DIR / "data_health_history.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"checked_at": result["checked_at"], "status": result["status"], "counts": result["counts"],
                             "ids": [f["id"] for f in findings]}, ensure_ascii=False) + "\n")
    return result


def main() -> int:
    r = run()
    print(json.dumps({"status": r["status"], "counts": r["counts"], "titles": [f["title"] for f in r["findings"]]}, ensure_ascii=False, indent=2))
    return 0 if r["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())

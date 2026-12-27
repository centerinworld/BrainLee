"""DART 위험 신호 원장.

공시 목록을 후보로 삼고 본문 파서 결과를 rcept_no에 귀속한다. 실제 API 호출은
호출자가 주입한 ``document_fetcher``를 통해서만 하므로 테스트와 운영 경계를
분리할 수 있다. 이 모듈은 기존 재무 원장을 수정하지 않는다.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from typing import Callable, Iterable

from db_compat import connect_primary_db

DDL = """
CREATE TABLE IF NOT EXISTS dart_risk_signals (
  rcept_no TEXT NOT NULL,
  stock_code TEXT,
  corp_code TEXT,
  rcept_dt TEXT,
  report_nm TEXT NOT NULL,
  risk_type TEXT NOT NULL,
  status TEXT NOT NULL,
  auditor_name TEXT,
  audit_opinion TEXT,
  amount_krw DOUBLE PRECISION,
  counterparty TEXT,
  source_text_hash TEXT,
  source_excerpt TEXT,
  raw_json TEXT,
  parser_version TEXT NOT NULL,
  collected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (rcept_no, risk_type)
)
"""
PARSER_VERSION = "risk_signal_v1"
PATTERNS = {
    "audit_opinion": re.compile(r"감사의견|적정의견|한정의견|의견거절|부적정의견"),
    "auditor_change": re.compile(r"감사인 변경|감사인 선임|감사인 지정"),
    "embezzlement": re.compile(r"횡령|배임"),
    "lawsuit": re.compile(r"소송|판결|가처분|분쟁"),
    "management_designation": re.compile(r"관리종목|투자주의|투자경고|투자위험|거래정지"),
}


def classify_severity(risk_type: str, *, audit_opinion: str | None = None,
                      report_nm: str = "", source_excerpt: str = "",
                      amount_krw: float | None = None) -> tuple[str, str]:
    """Return (severity, reason) without changing the risk ledger schema."""
    text = f"{report_nm} {source_excerpt}"
    if risk_type == "audit_opinion":
        if audit_opinion in {"부적정의견", "의견거절"}:
            return "high", audit_opinion
        if audit_opinion == "한정의견":
            return "medium", audit_opinion
        return "info", audit_opinion or "의견 미확인"
    if risk_type == "embezzlement":
        return "high", "횡령·배임"
    if risk_type == "management_designation":
        if re.search(r"관리종목|상장폐지|상폐|상장폐지사유", text):
            return "high", "관리종목·상폐사유"
        if re.search(r"투자경고|투자위험", text):
            return "medium", "투자경고·위험"
        if re.search(r"투자주의", text):
            return "low", "투자주의"
        if re.search(r"거래정지", text):
            return "medium", "거래정지"
        return "info", "시장조치 미분류"
    if risk_type == "auditor_change":
        if re.search(r"비정기|강제|지정|해임|교체 사유", text):
            return "medium", "비정기 감사인 변경"
        return "info", "정기 감사인 교체"
    if risk_type == "lawsuit":
        ratios = [float(x) for x in re.findall(r"(?:자기자본|자본총계)[^0-9%]{0,30}(\d+(?:\.\d+)?)\s*%", text)]
        if ratios and max(ratios) >= 10:
            return "medium", f"자기자본 대비 {max(ratios):g}%"
        return "low" if amount_krw else "info", "소송금액 확인" if amount_krw else "소송금액 미확인"
    return "info", "분류 규칙 없음"


def ensure_table(conn) -> None:
    conn.execute(DDL)
    conn.commit()


def classify_report(report_nm: str, body: str = "") -> list[str]:
    text = f"{report_nm} {body}"
    return [kind for kind, pattern in PATTERNS.items() if pattern.search(text)]


def parse_core(body: str) -> dict:
    """본문에서 보수적으로 읽을 수 있는 공통 필드만 추출한다."""
    flat = re.sub(r"\s+", " ", body or "")
    amount = None
    m = re.search(r"(?:금액|소송가액|손해액)[^0-9-]{0,20}([0-9][0-9,]*)", flat)
    if m:
        amount = float(m.group(1).replace(",", ""))
    auditor = None
    m = re.search(r"(?:감사인|회계법인)[^:：]{0,20}[:： ]\s*([^,|]{2,80})", flat)
    if m:
        auditor = m.group(1).strip()
    opinion = None
    m = re.search(r"(적정의견|한정의견|의견거절|부적정의견)", flat)
    if m:
        opinion = m.group(1)
    return {"amount_krw": amount, "auditor_name": auditor, "audit_opinion": opinion,
            "source_excerpt": flat[:1000]}


def collect_from_disclosures(
    rows: Iterable[dict],
    document_fetcher: Callable[..., str] | None = None,
    quota_keys: list[str] | None = None,
    *,
    conn=None,
    dry_run: bool = False,
) -> dict:
    """후보 공시를 저장한다. 같은 rcept_no 재실행은 upsert로 멱등 처리한다."""
    own = conn is None
    # Dry-run is deliberately connection-free: it must be usable in offline
    # fixture tests and cannot accidentally create a write transaction.
    if dry_run and conn is None:
        conn = None
    else:
        conn = conn or connect_primary_db()
    if not dry_run:
        ensure_table(conn)
    planned = []
    for row in rows:
        rno = str(row.get("rcept_no") or "")
        if not rno:
            continue
        if document_fetcher:
            try:
                body = document_fetcher(rno, quota_keys=quota_keys)
            except TypeError as exc:
                if "quota_keys" not in str(exc):
                    raise
                body = document_fetcher(rno)
        else:
            body = ""
        kinds = classify_report(row.get("report_nm", ""), body)
        if not kinds:
            continue
        core = parse_core(body)
        for kind in kinds:
            item = {**row, **core, "risk_type": kind,
                    "status": "observed", "parser_version": PARSER_VERSION,
                    "source_text_hash": hashlib.sha256(body.encode()).hexdigest() if body else None}
            planned.append(item)
            if not dry_run:
                conn.execute("""INSERT INTO dart_risk_signals
                  (rcept_no,stock_code,corp_code,rcept_dt,report_nm,risk_type,status,
                   auditor_name,audit_opinion,amount_krw,source_text_hash,source_excerpt,
                   raw_json,parser_version)
                  VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                  ON CONFLICT (rcept_no, risk_type) DO UPDATE SET
                    status=EXCLUDED.status, auditor_name=EXCLUDED.auditor_name,
                    audit_opinion=EXCLUDED.audit_opinion, amount_krw=EXCLUDED.amount_krw,
                    source_text_hash=EXCLUDED.source_text_hash, source_excerpt=EXCLUDED.source_excerpt,
                    raw_json=EXCLUDED.raw_json, parser_version=EXCLUDED.parser_version""",
                    (rno, item.get("stock_code"), item.get("corp_code"), item.get("rcept_dt"),
                     item.get("report_nm"), kind, item["status"], item.get("auditor_name"),
                     item.get("audit_opinion"), item.get("amount_krw"), item.get("source_text_hash"),
                     item.get("source_excerpt"), json.dumps(row, ensure_ascii=False), PARSER_VERSION))
    if not dry_run:
        conn.commit()
    if own and conn is not None:
        conn.close()
    return {"planned": len(planned), "risk_types": sorted({x["risk_type"] for x in planned}),
            "dry_run": dry_run, "parser_version": PARSER_VERSION}

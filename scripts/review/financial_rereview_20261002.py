#!/usr/bin/env python3
"""독립 재검토(읽기 전용): financial_data / cash_flow_data 를 DART 원문(fnlttSinglAcntAll)과 직접 대조한다.

왜 새로 만드나(2026-10-02): 기존 감사(scripts/audit_db_vs_dart_multi_20260926.py)는
  - DB 값이 당기·전기·전전기 값 중 '아무거나'와 맞으면 OK로 셌고,
  - Q4(파생)와 현금흐름·감가상각은 대조하지 않았으며,
  - 그 DART 값으로 DB를 덮어쓴 뒤 같은 소스로 재감사해 자기 확인이 됐다.
이 스크립트는 층화 무작위 표본에 대해 그 회계기간 '당기' 값만 정답으로 쓰고, 모든 행(연간 중복 행 포함)을 판정한다.

정답 정의(DART, 원 단위):
  IS  : 연간=thstrm_amount, 분기/반기=thstrm_amount(3개월). 순이익은 전체(ProfitLoss)와 지배(…OwnersOfParent) 둘 다 기록.
  BS  : thstrm_amount. 자본은 전체(Equity)와 지배(…OwnersOfParent) 둘 다 기록.
  CF  : thstrm_amount = 연초부터 누적(YTD). 3개월 값은 직전 분기 누적과의 차.
  Q4  : IS 3개월 = 연간 − 3분기 보고서 누적(D-6, 2026-10-09 — 이전 '연간 − (Q1+Q2+Q3 3개월)' 폐기), CF 3개월 = 연간 − Q3 누적.
판정: |DB−DART| ≤ max(100만원, 0.5%) 이면 OK. 금융업(은행·보험·증권·지주)은 매출·영업이익 정의가 달라 별도 그룹.

사용: venv/bin/python scripts/review/financial_rereview_20261002.py [--n 120] [--seed 20261002]
산출: research_outputs/financial_rereview_20261002/{dart_raw.jsonl, results.json, mismatches.csv}
"""
from __future__ import annotations

import argparse
import collections
import csv
import io
import json
import math
import random
import re
import sys
import time
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from statement_account_labels import TAX_EXPENSE_LABELS  # noqa: E402
try:  # Pure row extraction must not require production API secrets.
    import config  # noqa: E402
except EnvironmentError:  # pragma: no cover - exercised only outside collection runs
    config = None

OUT = ROOT / "research_outputs" / "financial_rereview_20261002"
REPRT = {0: "11011", 1: "11013", 2: "11012", 3: "11014"}
ANNUAL_YEARS = (2019, 2021, 2023, 2024, 2025)
QUARTERLY = ((2025, 1), (2025, 2), (2025, 3), (2026, 1), (2026, 2))

IDS = {
    "revenue": ["ifrs-full_Revenue"],
    "operating_profit": ["dart_OperatingIncomeLoss"],
    "gross_profit": ["ifrs-full_GrossProfit", "ifrs_GrossProfit"],
    "cost_of_sales": ["ifrs-full_CostOfSales", "ifrs_CostOfSales"],
    "pretax_income": ["ifrs-full_ProfitLossBeforeTax", "ifrs_ProfitLossBeforeTax", "dart_ProfitLossBeforeTax"],
    "discontinued_ops_income": ["ifrs-full_ProfitLossFromDiscontinuedOperations",
                                "ifrs_ProfitLossFromDiscontinuedOperations",
                                "dart_ProfitLossFromDiscontinuedOperations"],
    "tax_expense": ["ifrs-full_IncomeTaxExpenseContinuingOperations", "ifrs-full_IncomeTaxExpenseBenefit",
                    "ifrs-full_IncomeTaxExpense", "dart_IncomeTaxExpense"],
    # Interest coverage must use an IS/CIS expense line.  Cash-flow interest
    # add-backs and the aggregate FinanceCosts line are intentionally excluded.
    "interest_expense": ["ifrs-full_InterestExpense", "dart_InterestExpenseFinanceExpense",
                          "dart_InterestExpense"],
    "ni_total": ["ifrs-full_ProfitLoss"],
    "ni_continuing": ["ifrs-full_ProfitLossFromContinuingOperations"],
    "ni_parent": ["ifrs-full_ProfitLossAttributableToOwnersOfParent"],
    "total_assets": ["ifrs-full_Assets"],
    "total_liabilities": ["ifrs-full_Liabilities"],
    "equity_total": ["ifrs-full_Equity"],
    "equity_parent": ["ifrs-full_EquityAttributableToOwnersOfParent"],
    "ocf": ["ifrs-full_CashFlowsFromUsedInOperatingActivities"],
    "icf": ["ifrs-full_CashFlowsFromUsedInInvestingActivities"],
    "fcf": ["ifrs-full_CashFlowsFromUsedInFinancingActivities"],
    "capex": ["ifrs-full_PurchaseOfPropertyPlantAndEquipment", "ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
              "dart_PurchaseOfPropertyPlantAndEquipment"],
    # 2026-10-04: 재고자산(재무상태표) — dart_cost_quarterly 본문 파싱값(FnGuide 대비 53% 일치)을 대체할 정본 후보
    "inventory": ["ifrs-full_Inventories", "ifrs-full_CurrentInventoriesHeldForSale", "dart_Inventories"],
    # 2026-10-04: CapEx 세부(건설중인자산 취득) — FnGuide '유형자산의증가'가 합산값인지 판정용
    "capex_cip": ["dart_PurchaseOfConstructionInProgress", "ifrs-full_PurchaseOfConstructionInProgress"],
    # 2026-10-03: 무형자산 취득(FnGuide '무형자산의증가') — 감가상각·CapEx 구성요소 분리 관리(사용자 승인)
    "capex_intangible": ["ifrs-full_PurchaseOfIntangibleAssets", "ifrs-full_PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities",
                         "dart_PurchaseOfIntangibleAssets"],
    "depreciation": ["ifrs-full_AdjustmentsForDepreciationExpense", "dart_AdjustmentsForDepreciationExpense",
                     "ifrs-full_DepreciationExpense"],
}
NAMES = {
    "revenue": {"매출액", "수익(매출액)", "영업수익", "매출", "영업수익(매출액)", "매출액(영업수익)"},  # 10-12: 085810 영업수익(매출액)
    "operating_profit": {"영업이익", "영업이익(손실)", "영업손실"},
    "gross_profit": {"매출총이익", "매출총이익(손실)", "매출총손익"},
    "cost_of_sales": {"매출원가", "매출원가(손실)"},
    "pretax_income": {"법인세비용차감전계속사업이익", "법인세비용차감전계속사업이익(손실)",
                      "법인세차감전순이익", "법인세차감전순이익(손실)",
                      "법인세비용차감전순이익", "법인세비용차감전순이익(손실)",
                      "법인세비용차감전이익", "법인세비용차감전이익(손실)", "세전이익", "세전손익"},
    "discontinued_ops_income": {"중단영업이익", "중단영업이익(손실)", "중단영업손익", "중단영업손실"},
    "tax_expense": TAX_EXPENSE_LABELS,
    "interest_expense": {"이자비용", "이자비용(금융비용)", "금융비용중이자비용"},
    "ni_total": {"당기순이익", "당기순이익(손실)", "분기순이익", "분기순이익(손실)", "반기순이익", "반기순이익(손실)"},
    "ni_continuing": {"계속영업이익", "계속영업이익(손실)", "계속영업손익", "계속영업손실"},
    "depreciation": {"감가상각비", "유형자산감가상각비"},
    # 2026-10-03: 2016~2018 공시는 재무상태표 총계에도 표준 ID가 없는 경우가 많다(정확 일치만 — '자본과부채총계' 등 배제).
    "total_assets": {"자산총계"},
    "total_liabilities": {"부채총계"},
    "equity_total": {"자본총계"},
    # 2026-10-02: 국내 공시는 CapEx에 표준 IFRS ID를 거의 안 써서(표본 0건 추출) 계정명으로도 찾는다.
    "capex": {"유형자산의취득", "유형자산취득", "유형자산의증가", "유형자산증가"},
    "capex_intangible": {"무형자산의취득", "무형자산취득", "무형자산의증가", "무형자산증가"},
    "inventory": {"재고자산"},
    "capex_cip": {"건설중인자산의취득", "건설중인자산의증가", "건설중인자산취득"},
    # 2026-10-12: 2021~22 원문 91개 파일은 현금흐름 합계에 표준 ID가 없다(예 065130 '영업활동으로 인한 현금흐름'). 합계 행 이름만(유입액·유출액·창출된 현금 제외).
    "ocf": {"영업활동현금흐름", "영업활동으로인한현금흐름", "영업활동으로인한순현금흐름", "영업활동으로인한순현금흐름액", "영업활동순현금흐름",
            "영업활동순현금흐름합계", "영업활동으로인한순현금흐름합계", "영업활동순현금흐름유입(유출)", "영업활동으로부터의순현금유입(유출)"},
    "icf": {"투자활동현금흐름", "투자활동으로인한현금흐름", "투자활동으로인한순현금흐름", "투자활동으로인한순현금흐름액", "투자활동순현금흐름",
            "투자활동순현금흐름합계", "투자활동으로인한순현금흐름합계", "투자활동순현금흐름유입(유출)", "투자활동으로부터의순현금유입(유출)"},
    "fcf": {"재무활동현금흐름", "재무활동으로인한현금흐름", "재무활동으로인한순현금흐름", "재무활동으로인한순현금흐름액", "재무활동순현금흐름",
            "재무활동순현금흐름합계", "재무활동으로인한순현금흐름합계", "재무활동순현금흐름유입(유출)", "재무활동으로부터의순현금유입(유출)"},
}
SJ = {"revenue": ("IS", "CIS"), "operating_profit": ("IS", "CIS"),
      "gross_profit": ("IS", "CIS"), "cost_of_sales": ("IS", "CIS"),
      "pretax_income": ("IS", "CIS"), "discontinued_ops_income": ("IS", "CIS"),
      "tax_expense": ("IS", "CIS"),
      "interest_expense": ("IS", "CIS"),
      "ni_total": ("IS", "CIS"), "ni_continuing": ("IS", "CIS"), "ni_parent": ("IS", "CIS"),
      "total_assets": ("BS",), "total_liabilities": ("BS",), "equity_total": ("BS",), "equity_parent": ("BS",),
      "ocf": ("CF",), "icf": ("CF",), "fcf": ("CF",), "capex": ("CF",), "capex_intangible": ("CF",), "capex_cip": ("CF",), "inventory": ("BS",), "depreciation": ("CF",)}


def num(s):
    # DART JSON is normally text, but some cached/envelope responses contain
    # numeric JSON values. Treat only scalar numbers/strings as amounts;
    # malformed containers fail closed instead of aborting a recollect chain.
    if isinstance(s, bool):
        return None
    # Raw files saved from pandas carry NaN for empty cells (2026 Q3 batch);
    # NaN must read as "no value", or callers treat it as a real amount and
    # NaN comparisons silently pass tolerance gates (cash_flow_data *_q NaN, 11-17).
    if isinstance(s, (int, float)):
        return float(s) if math.isfinite(s) else None
    if not isinstance(s, str):
        return None
    s = s.replace(",", "").strip()
    if not s or s == "-":
        return None
    try:
        v = float(s)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def is_loss_label(label: str) -> bool:
    """True only for standalone loss labels, not composite profit/loss labels."""
    lab = str(label or "")
    return bool(re.search(r"손실$", lab)) and "이익" not in lab and "손익" not in lab


class Dart:
    def __init__(self):
        if config is None:
            raise RuntimeError("DART configuration is required for network collection")
        self.keys = list(config.DART_API_KEYS)
        self.i = 0
        self.calls = 0

    def get(self, url, params):
        for _ in range(len(self.keys) * 2):
            p = dict(params, crtfc_key=self.keys[self.i % len(self.keys)])
            try:
                r = requests.get(url, params=p, timeout=20)
            except Exception:
                time.sleep(1)
                continue
            self.calls += 1
            time.sleep(0.08)
            if url.endswith(".json"):
                d = r.json()
                if d.get("status") == "020":  # 키 한도 초과 → 다음 키
                    self.i += 1
                    continue
                return d
            if r.content[:2] != b"PK" and (b'"020"' in r.content[:200] or b"<status>020<" in r.content[:200]):  # 바이너리(zip) 요청도 한도 초과면 다음 키(2026-10-03)
                self.i += 1
                continue
            return r.content
        raise RuntimeError("DART 전 키 한도 초과")

    def corp_codes(self):
        z = zipfile.ZipFile(io.BytesIO(self.get("https://opendart.fss.or.kr/api/corpCode.xml", {})))
        root = ET.fromstring(z.read(z.namelist()[0]))
        return {e.findtext("stock_code").strip(): e.findtext("corp_code") for e in root.iter("list")
                if (e.findtext("stock_code") or "").strip()}

    def statements(self, corp, year, q, fs):
        d = self.get("https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json",
                     {"corp_code": corp, "bsns_year": str(year), "reprt_code": REPRT[q], "fs_div": fs})
        return d.get("list") or [] if d.get("status") == "000" else []


def _parent_by_name(rows, kind, total, col="thstrm_amount"):
    """지배주주 귀속 값을 계정명으로 찾고 '지배 + 비지배 = 전체'로 검산한다(2026-10-03, 2026-10-09 개선).

    공시에 따라 비지배가 지배보다 먼저 나오거나, BS에서 자본금·기타자본 등으로 지배-비지배 간격이
    수 행 이상 떨어져 있을 수 있다. 같은 표(sj_div) 안의 지배·비지배 후보들 중
    '지배 + 비지배 = 전체'(허용오차 max(1e6, 0.5%))를 만족하는 지배주주 값을 채택한다.
    비지배가 없으면 지배 값이 전체와 같을 때만 채택."""
    if total is None:
        return None
    sjs = ("IS", "CIS") if kind == "ni" else ("BS",)
    tol = max(1e6, abs(total) * 0.005)
    for sj in sjs:
        seq = [r for r in rows if r.get("sj_div") == sj]
        parents, ncis = [], []
        for r in seq:
            nm = (r.get("account_nm") or "").replace(" ", "")
            amt = num(r.get(col))
            if amt is None:
                continue
            if "지배" in nm and "비지배" not in nm and "포괄" not in nm:
                parents.append(amt)
            elif "비지배" in nm and "포괄" not in nm:
                ncis.append(amt)
        for p in parents:
            for nci in ncis:
                if abs(p + nci - total) <= tol:
                    return p
        for p in parents:
            if abs(p - total) <= tol:
                return p
    return None


def _statement_candidates(rows, field, ids):
    """Pick statement rows with total-pretax precedence independent of row order."""
    def is_continuing(row):
        aid = str(row.get("account_id") or "").lower()
        label = (row.get("account_nm") or "").replace(" ", "")
        return "continuing" in aid or "계속영업" in label or "계속사업" in label

    exact = [r for r in rows if r.get("sj_div") in SJ[field] and r.get("account_id") in ids]
    if field == "equity_parent":
        # Some filings incorrectly tag a BS component (notably 납입자본) with
        # the parent-equity XBRL id.  Prefer an explicitly named subtotal;
        # otherwise the caller derives parent equity from BS total equity - NCI.
        named = [r for r in exact if any(k in (r.get("account_nm") or "")
                                         for k in ("지배", "소유주"))
                 and not any(k in (r.get("account_nm") or "")
                             for k in ("납입자본", "자본금"))]
        total = next((num(r.get("thstrm_amount")) for r in rows
                      if r.get("sj_div") == "BS" and
                      (r.get("account_id") == "ifrs-full_Equity" or
                       (r.get("account_nm") or "").replace(" ", "") == "자본총계")), None)
        nci = next((num(r.get("thstrm_amount")) for r in rows
                    if r.get("sj_div") == "BS" and r.get("account_id") == "ifrs-full_NoncontrollingInterests"), 0) or 0
        limit = abs(total or 0) + abs(nci)
        valid_named = sorted([r for r in named if not limit or abs(num(r.get("thstrm_amount")) or 0) <= limit],
                             key=lambda r: abs(num(r.get("thstrm_amount")) or 0), reverse=True)
        if valid_named:
            return valid_named
        # Preserve the legacy exact-ID value only when the BS identity cannot
        # establish a safer subtotal; this keeps the repair limited to the
        # mislabeled/component pattern.
        return [] if total is not None and any(num(r.get("thstrm_amount")) is not None
                                              for r in rows if r.get("sj_div") == "BS"
                                              and r.get("account_id") == "ifrs-full_NoncontrollingInterests") else exact
    if field == "pretax_income":
        total = [r for r in exact if not is_continuing(r)]
        if total:
            return total
        if exact:
            return exact
        named = [r for r in rows if r.get("sj_div") in SJ[field]
                 and (r.get("account_nm") or "").replace(" ", "") in NAMES[field]]
        total_named = [r for r in named if not is_continuing(r)]
        return total_named or named
    if exact:
        # Respect the declared account-id priority, not the filing's row order.
        return sorted(exact, key=lambda r: ids.index(r.get("account_id")))
    return [r for r in rows if r.get("sj_div") in SJ[field]
            and (r.get("account_nm") or "").replace(" ", "") in NAMES.get(field, set())]


def _normalize_tax_expense(raw_tax, tax_row, pretax, ni_total, ni_continuing, discontinued):
    """Return the canonical tax effect: expense positive, benefit negative.

    DART filings use both signed amounts and parenthesized expense/benefit labels.
    When the same-period continuing bridge is available, its sign is authoritative
    while the filing amount supplies the magnitude.  Otherwise use the label and
    retain the filing magnitude.
    """
    if raw_tax is None:
        return None
    raw_tax = float(raw_tax)
    continuing_ni = ni_total if ni_total is not None else ni_continuing
    continuing_ni = None if continuing_ni is None else float(continuing_ni)
    if continuing_ni is not None and discontinued is not None:
        continuing_ni -= float(discontinued)
    expected = None if pretax is None or continuing_ni is None else float(pretax) - continuing_ni
    if expected is not None and abs(abs(raw_tax) - abs(expected)) <= max(1_000_000.0, abs(expected) * 0.005):
        return abs(raw_tax) if expected >= 0 else -abs(raw_tax)
    label = (tax_row.get("account_nm") or "").replace(" ", "") if tax_row else ""
    if "수익" in label and "비용" not in label:
        return -abs(raw_tax)
    if "비용" in label and "수익" not in label:
        return abs(raw_tax)
    return raw_tax



def extract(rows, col="thstrm_amount"):
    # col="frmtrm_amount": 사업보고서 전기 칸 = 그 해 보고서 기준으로 재작성된 직전 연도 값(2026-10-03)
    # Raw DART files are mixed between the legacy bare-list cache and the
    # API envelope (status/message/list). Normalize once at the boundary.
    if isinstance(rows, dict):
        rows = rows.get("list") or []
    if not isinstance(rows, list):
        return {}
    rows = [r for r in rows if isinstance(r, dict)]
    out = {}
    tax_row = None
    selected = {}
    for f, ids in IDS.items():
        cand = _statement_candidates(rows, f, ids)
        for row in cand:
            v = num(row.get(col))
            if v is None:
                continue
            if f == "pretax_income" and v > 0 and is_loss_label(row.get("account_nm") or ""):
                v = -v
            if f == "discontinued_ops_income" and v > 0 and is_loss_label(row.get("account_nm") or ""):
                v = -v
            out[f] = abs(v) if f in ("capex", "capex_intangible", "capex_cip", "depreciation") else v
            selected[f] = row
            if f == "tax_expense":
                tax_row = row
            break
    for f in ("ni_total", "ni_parent"):
        row = selected.get(f)
        if row is not None and out.get(f) is not None and out[f] > 0 and is_loss_label(row.get("account_nm") or ""):
            out[f] = -out[f]
    if "tax_expense" in out:
        out["tax_expense"] = _normalize_tax_expense(
            out["tax_expense"], tax_row, out.get("pretax_income"),
            out.get("ni_total"), out.get("ni_continuing"), out.get("discontinued_ops_income"),
        )
    if not out.get("total_assets"):  # 10-12: 자산총계 칸이 비거나 0인 원문(238090 2021 반기, 008040 2026 반기 등) → 같은 원문의 자본과부채총계(회계 항등식)
        eal = [r for r in rows if r.get("sj_div") == "BS" and (r.get("account_id") == "ifrs-full_EquityAndLiabilities"
                                                               or (r.get("account_nm") or "").replace(" ", "") in ("부채와자본총계", "자본과부채총계", "부채및자본총계"))]
        v = num(eal[0].get(col)) if eal else None
        if v:
            out["total_assets"] = v
            if out.get("total_liabilities") == 0 and out.get("equity_total") is not None and v != out["equity_total"]:
                out["total_liabilities"] = v - out["equity_total"]  # 부채총계도 0으로 적힌 원문(008040) → 자본과부채총계 − 자본총계
    if "equity_total" not in out:
        equity_rows = [r for r in rows if r.get("sj_div") == "BS"
                       and (r.get("account_nm") or "").replace(" ", "") == "자본총계"]
        if equity_rows:
            v = num(equity_rows[0].get(col))
            if v is not None:
                out["equity_total"] = v
    if "ni_parent" not in out:
        v = _parent_by_name(rows, "ni", out.get("ni_total"), col)
        if v is not None:
            out["ni_parent"] = v
    if "equity_parent" not in out:
        v = _parent_by_name(rows, "eq", out.get("equity_total"), col)
        if v is not None:
            out["equity_parent"] = v
    if "equity_parent" not in out and out.get("equity_total") is not None:  # BS-only fallback: parent subtotal = total equity − NCI
        nci = [num(r.get(col)) for r in rows if r.get("sj_div") == "BS" and r.get("account_id") == "ifrs-full_NoncontrollingInterests"]
        if nci and nci[0] is not None:
            out["equity_parent"] = out["equity_total"] - nci[0]
    return out


def close(a, b):
    return a is not None and b is not None and abs(a - b) <= max(1e6, abs(b) * 0.005)


def main():
    from db_compat import connect_primary_db
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=120)
    ap.add_argument("--seed", type=int, default=20261002)
    ap.add_argument("--from-raw", action="store_true", help="DART 재호출 없이 dart_raw.jsonl로 비교만 다시 수행")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    conn = connect_primary_db(timeout=300, readonly=True)
    fin = {r[0] for r in conn.execute(
        "SELECT stock_code FROM stock_universe WHERE sector_large LIKE '%금융%' OR sector_large LIKE '%보험%' "
        "OR sector_large LIKE '%은행%' OR sector_large LIKE '%증권%'").fetchall()}
    universe = [r[0] for r in conn.execute(
        "SELECT DISTINCT stock_code FROM financial_data WHERE year=2025 AND stock_code ~ '^[0-9]{5}0$'").fetchall()]
    conn.close()  # DART 수집이 길어 유휴 트랜잭션 타임아웃으로 끊기므로 비교 단계에서 다시 연결한다
    rng = random.Random(a.seed)
    sample = sorted(rng.sample(universe, min(a.n, len(universe))))
    dart = Dart()
    truth = {}  # (code, year, q, fs) -> {field: value}
    if a.from_raw:
        for line in open(OUT / "dart_raw.jsonl"):
            d = json.loads(line)
            truth[(d["code"], d["year"], d["q"], d["fs"])] = d["vals"]
        sample = sorted({k[0] for k in truth})
    corp = {} if a.from_raw else dart.corp_codes()
    raw = open(OUT / ("dart_raw_unused.jsonl" if a.from_raw else "dart_raw.jsonl"), "w")
    for k, code in enumerate([] if a.from_raw else sample, 1):
        cc = corp.get(code)
        if not cc:
            continue
        for year, q in [(y, 0) for y in ANNUAL_YEARS] + list(QUARTERLY):
            for fs in ("CFS", "OFS"):
                rows = dart.statements(cc, year, q, fs)
                if rows:
                    t = extract(rows)
                    truth[(code, year, q, fs)] = t
                    raw.write(json.dumps({"code": code, "year": year, "q": q, "fs": fs, "vals": t}, ensure_ascii=False) + "\n")
        if k % 10 == 0:
            print(f"  {k}/{len(sample)} 종목, DART 호출 {dart.calls}", flush=True)
    raw.close()

    # 파생 정답: 분기 3개월 CF, Q4 IS/CF
    for (code, year, q, fs), t in list(truth.items()):
        if q in (2, 3):
            prev = truth.get((code, year, q - 1, fs), {})
            for f in ("ocf", "icf", "fcf", "capex", "depreciation"):
                if f in t and f in prev:
                    t[f + "_q"] = t[f] - prev[f]
        if q == 1:
            for f in ("ocf", "icf", "fcf", "capex", "depreciation"):
                if f in t:
                    t[f + "_q"] = t[f]
    for (code, year, q, fs), t in list(truth.items()):
        if q != 0:
            continue
        qs = [truth.get((code, year, i, fs)) for i in (1, 2, 3)]
        if all(qs):
            q4 = {}
            for f in ("revenue", "operating_profit", "ni_total", "ni_parent"):
                if f in t and all(f in x for x in qs):
                    q4[f] = t[f] - sum(x[f] for x in qs)
            for f in ("total_assets", "total_liabilities", "equity_total", "equity_parent"):
                if f in t:
                    q4[f] = t[f]
            for f in ("ocf", "icf", "fcf", "capex", "depreciation"):
                if f in t:
                    q4[f] = t[f]
                    if f in qs[2]:
                        q4[f + "_q"] = t[f] - qs[2][f]
            truth[(code, year, 4, fs)] = q4

    conn = connect_primary_db(timeout=300, readonly=True)
    ph = ",".join("?" * len(sample))
    fd = conn.execute(f"SELECT id,stock_code,year,quarter,is_annual,report_type,revenue,operating_profit,net_income,total_assets,"
                      f"total_liabilities,total_equity,data_source FROM financial_data WHERE stock_code IN ({ph})", sample).fetchall()
    cf = conn.execute(f"SELECT id,stock_code,year,quarter,is_annual,report_type,operating_cf,investing_cf,financing_cf,capex,depreciation,"
                      f"operating_cf_q,investing_cf_q,financing_cf_q,capex_q,depreciation_q,data_source FROM cash_flow_data "
                      f"WHERE stock_code IN ({ph})", sample).fetchall()
    conn.close()

    stats = collections.defaultdict(collections.Counter)
    mism = []

    def judge(table, r, period_q, fs, field, dbv, cands, grp, src):
        key = (table, field, "annual" if period_q == 0 else ("Q4" if period_q == 4 else "quarter"), grp)
        cands = {n: v for n, v in cands.items() if v is not None}
        if not cands:
            stats[key]["DART없음"] += 1
            return
        if dbv is None:
            stats[key]["DB_NULL"] += 1
            return
        hit = [n for n, v in cands.items() if close(dbv, v)]
        if hit:
            stats[key]["OK:" + "/".join(hit)] += 1
        else:
            stats[key]["MISMATCH"] += 1
            ref = next(iter(cands.values()))
            mism.append([table, r[0], r[1], r[2], period_q, fs, field, dbv, json.dumps(cands, ensure_ascii=False),
                         round((dbv / ref - 1) * 100, 2) if ref else None, src])

    for r in fd:
        code, year, quarter, is_ann, fs = r[1], r[2], r[3], r[4], r[5]
        pq = 0 if is_ann else quarter
        t = truth.get((code, year, pq, fs))
        if t is None:
            continue
        grp = "금융" if code in fin else "비금융"
        src = r[12]
        judge("financial_data", r, pq, fs, "revenue", r[6], {"dart": t.get("revenue")}, grp, src)
        judge("financial_data", r, pq, fs, "operating_profit", r[7], {"dart": t.get("operating_profit")}, grp, src)
        judge("financial_data", r, pq, fs, "net_income", r[8], {"전체": t.get("ni_total"), "지배": t.get("ni_parent")}, grp, src)
        judge("financial_data", r, pq, fs, "total_assets", r[9], {"dart": t.get("total_assets")}, grp, src)
        judge("financial_data", r, pq, fs, "total_liabilities", r[10], {"dart": t.get("total_liabilities")}, grp, src)
        judge("financial_data", r, pq, fs, "total_equity", r[11], {"전체": t.get("equity_total"), "지배": t.get("equity_parent")}, grp, src)
    for r in cf:
        code, year, quarter, is_ann, fs = r[1], r[2], r[3], r[4], r[5]
        pq = 0 if is_ann else quarter
        t = truth.get((code, year, pq, fs))
        if t is None:
            continue
        grp = "금융" if code in fin else "비금융"
        src = r[16]
        for i, f in enumerate(("ocf", "icf", "fcf", "capex", "depreciation")):
            judge("cash_flow_data", r, pq, fs, f + "(누적)", None if r[6 + i] is None else (abs(r[6 + i]) if f in ("capex", "depreciation") else r[6 + i]),
                  {"dart": t.get(f)}, grp, src)
            if pq != 0:
                v = r[11 + i]
                judge("cash_flow_data", r, pq, fs, f + "(3개월)", None if v is None else (abs(v) if f in ("capex", "depreciation") else v),
                      {"dart": t.get(f + "_q")}, grp, src)

    out = {" | ".join(k): dict(v) for k, v in sorted(stats.items())}
    json.dump({"sample": sample, "dart_calls": dart.calls, "stats": out}, open(OUT / "results.json", "w"), ensure_ascii=False, indent=1)
    with open(OUT / "mismatches.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["table", "row_id", "stock_code", "year", "period_q", "report_type", "field", "db_value", "dart_candidates", "diff_pct_vs_first", "data_source"])
        w.writerows(mism)
    for k, v in out.items():
        tot = sum(v.values())
        bad = v.get("MISMATCH", 0) + v.get("DB_NULL", 0)
        print(f"{k:60s} n={tot:5d} 불일치={v.get('MISMATCH',0):4d} DB_NULL={v.get('DB_NULL',0):4d}  {dict(v)}")
    print("DART 호출", dart.calls, "불일치 행", len(mism))


if __name__ == "__main__":
    main()

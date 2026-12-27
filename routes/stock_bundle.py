"""
routes/stock_bundle.py — 국내종목 상세 페이지 API 번들 엔드포인트

단일 요청으로 14개 개별 API를 병렬 호출해 응답을 묶어 반환.
기존 개별 API는 그대로 유지(제거하지 않음).
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter

router = APIRouter()


def _get_port() -> int:
    env_path = Path(__file__).resolve().parents[1] / ".env"
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            stripped = line.strip()
            if stripped.startswith("PORT=") or stripped.startswith("APP_PORT="):
                try:
                    return int(stripped.split("=", 1)[1].strip().strip('"').strip("'"))
                except ValueError:
                    pass
    return 8000


_BASE_URL = f"http://127.0.0.1:{_get_port()}"


async def _fetch(client: httpx.AsyncClient, url: str) -> Any:
    try:
        r = await client.get(url, timeout=15.0)
        if r.status_code == 200:
            return r.json()
    except Exception:
        pass
    return None


@router.get("/api/dashboard/stock-bundle/{code}")
async def get_stock_bundle(code: str):
    """국내종목 상세 analysis 탭 — 14개 보조 API를 병렬로 묶어 1회 응답."""
    base = _BASE_URL
    async with httpx.AsyncClient() as client:
        (
            corporate_actions,
            chart_signals,
            stock_quality_signals,
            stock_extra,
            ch_data,
            stock_insight,
            estimated_performance,
            kiwoom_summary,
            short_sell,
            disclosures,
            extra_signals,
            data_quality,
            notices,
            major_holders,
            company_intel,
            revenue_mix,
            consensus_forecast,
            parent_vs_consolidated,
            risk_signals,
        ) = await asyncio.gather(
            _fetch(client, f"{base}/api/dashboard/corporate-actions/{code}?days=730"),
            _fetch(client, f"{base}/api/extra-signals/chart/{code}"),
            _fetch(client, f"{base}/api/tenbagger/stock-quality-signals/{code}"),
            _fetch(client, f"{base}/api/tenbagger/stock-extra/{code}"),
            _fetch(client, f"{base}/api/dart-excel/ch-data/{code}"),
            _fetch(client, f"{base}/api/tenbagger/stock-insight/{code}"),
            _fetch(client, f"{base}/api/dashboard/estimated-performance/{code}"),
            _fetch(client, f"{base}/api/kiwoom/summary/{code}"),
            _fetch(client, f"{base}/api/buy-candidates/short-sell/{code}"),
            _fetch(client, f"{base}/api/dashboard/disclosures/{code}"),
            _fetch(client, f"{base}/api/extra-signals/extra-signals/{code}"),
            _fetch(client, f"{base}/api/dashboard/data-quality/{code}"),
            _fetch(client, f"{base}/api/notices/stock/{code}"),
            _fetch(client, f"{base}/api/insider/major/{code}?limit=50"),
            _fetch(client, f"{base}/api/company-intelligence/company/{code}"),
            _fetch(client, f"{base}/api/dashboard/revenue-mix/{code}"),
            _fetch(client, f"{base}/api/dashboard/consensus-forecast/{code}"),
            _fetch(client, f"{base}/api/dashboard/parent-vs-consolidated/{code}"),
            _fetch(client, f"{base}/api/dashboard/risk-signals/{code}"),
        )

    return {
        "corporate_actions":      corporate_actions,
        "chart_signals":          chart_signals,
        "stock_quality_signals":  stock_quality_signals,
        "stock_extra":            stock_extra,
        "ch_data":                ch_data,
        "stock_insight":          stock_insight,
        "estimated_performance":  estimated_performance,
        "kiwoom_summary":         kiwoom_summary,
        "short_sell":              short_sell,
        "disclosures":            disclosures,
        "extra_signals":          extra_signals,
        "data_quality":           data_quality,
        "notices":                notices,
        "major_holders":          major_holders,
        "company_intel":          company_intel,
        "revenue_mix":            revenue_mix,
        "consensus_forecast":     consensus_forecast,   # 예측치 전용 그룹 — 실제 재무표와 섞지 말 것(2026-10-10)
        "parent_vs_consolidated": parent_vs_consolidated,  # 연결 착시(본사 정체·자회사 성장) 구분(2026-10-11)
        "risk_signals": risk_signals,
    }


def parent_vs_consolidated_rows(conn, code):
    """연간 연결(CFS)·별도(OFS) 매출·영업이익과 자회사 기여(연결 − 별도). 정본 기준 원장 대표 행(연간, quarter 0 우선)."""
    rows = {}
    for y, fs, rev, op in conn.execute("""SELECT DISTINCT ON (year, report_type) year, report_type, revenue, operating_profit FROM financial_data
                                          WHERE stock_code=? AND is_annual AND year>=2019 ORDER BY year, report_type, quarter, id""", (code,)).fetchall():
        rows.setdefault(y, {})[fs] = (rev, op)
    import sys as _s
    from pathlib import Path as _P
    _s.path.insert(0, str(_P(__file__).resolve().parents[1]))
    import fin_norm as _fn
    src = {}
    for y in list(rows) + [yy for yy in range(2019, 2027) if yy not in rows]:
        for fs in ("CFS", "OFS"):
            if fs not in rows.get(y, {}) or rows[y][fs][0] is None:  # DB에 없으면 DART 원문(출처 표시)
                rv, op = _fn.raw(code, y, 0, fs, "revenue"), _fn.raw(code, y, 0, fs, "operating_profit")
                if rv is not None:
                    rows.setdefault(y, {})[fs] = (rv, op)
                    src[(y, fs)] = "DART 원문"
    out = []
    for y in sorted(rows):
        c, o = rows[y].get("CFS"), rows[y].get("OFS")
        out.append({"year": y, "cfs_revenue": c and c[0], "ofs_revenue": o and o[0], "cfs_op": c and c[1], "ofs_op": o and o[1],
                    "subsidiary_revenue": (c[0] - o[0]) if c and o and None not in (c[0], o[0]) else None,
                    "subsidiary_share": round((c[0] - o[0]) / c[0], 4) if c and o and c[0] and o[0] is not None else None,
                    "source": {fs: src.get((y, fs), "원장") for fs in ("CFS", "OFS")}})
    return out


def parent_illusion_flag(rows):
    """연결 착시 판정(2026-10-11): 성장이 본사가 아니라 자회사(인수·연결 범위 변화 포함)에서 나오는지.
    ① 1년: 연결 매출 +15%↑ & 본사(별도) +5%↓  ② 3년: 연결 +30%↑ & 본사 +10%↓  ③ 자회사 비중 3년 +15%p↑  — 하나라도 해당하면 표시."""
    r = {x["year"]: x for x in rows if x["cfs_revenue"] and x["ofs_revenue"]}
    if not r:
        return {"flag": None, "reason": "연결·별도 매출이 있어야 판정"}
    yl = max(r)
    out = {"latest_year": yl, "checks": []}
    def g(a, b):
        return None if not a else b / a - 1
    if yl - 1 in r:
        gc, go = g(r[yl - 1]["cfs_revenue"], r[yl]["cfs_revenue"]), g(r[yl - 1]["ofs_revenue"], r[yl]["ofs_revenue"])
        out["checks"].append({"window": "1년", "cfs_growth": round(gc, 4), "ofs_growth": round(go, 4), "hit": gc >= 0.15 and go < 0.05})
    if yl - 3 in r:
        gc, go = g(r[yl - 3]["cfs_revenue"], r[yl]["cfs_revenue"]), g(r[yl - 3]["ofs_revenue"], r[yl]["ofs_revenue"])
        ds = (r[yl]["subsidiary_share"] or 0) - (r[yl - 3]["subsidiary_share"] or 0)
        out["checks"].append({"window": "3년", "cfs_growth": round(gc, 4), "ofs_growth": round(go, 4), "hit": gc >= 0.30 and go < 0.10})
        out["checks"].append({"window": "자회사 비중 3년", "share_change_pp": round(100 * ds, 1), "hit": ds >= 0.15})
    out["flag"] = any(c["hit"] for c in out["checks"]) if out["checks"] else None
    hits = [c for c in out["checks"] if c["hit"]]
    out["reason"] = ("연결 착시 주의 — " + ", ".join(
        f"{c['window']}: 연결 {c['cfs_growth']:+.1%} vs 본사 {c['ofs_growth']:+.1%}" if "cfs_growth" in c else f"자회사 비중 {c['share_change_pp']:+.1f}%p" for c in hits)
        if hits else "해당 없음")
    return out


@router.get("/api/dashboard/parent-vs-consolidated/{code}")
def get_parent_vs_consolidated(code: str):
    """연결 착시 구분(2026-10-11 사용자 요청, 예 099430 바이오플러스: 본사 매출 정체·연결 자회사 매출 증가) — 국내종목 페이지용 데이터.
    프런트 표시는 OPEN_ITEMS(연결 착시 표시)로 별도 작업."""
    from db_compat import connect_primary_db
    conn = connect_primary_db(timeout=30, readonly=True)
    try:
        rows = parent_vs_consolidated_rows(conn, code)
        return {"ok": True, "rows": rows, "illusion": parent_illusion_flag(rows),
                "note": "자회사 기여 = 연결 − 별도(내부거래 제거 전후 차이 포함, 근사). 별도가 비어 있는 연도는 판정 제외."}
    finally:
        conn.close()


@router.get("/api/dashboard/consensus-forecast/{code}")
def get_consensus_forecast(code: str):
    """네이버(FnGuide 컨센서스) 예측치 — 2026-10-10 신규. **실적이 아니다**: 실제 재무표(financial_data)와 섞지 않고,
    검증률(build_field_verification은 NOT is_estimate만 사용)·백테스트 입력에서 제외한다. 화면은 기존 KIS 추정실적과 같은 '예측' 그룹에 출처를 붙여 표시.
    원천: naver_finance_api(is_estimate = 네이버 열 isConsensus='Y'), 단위 원. 해당 기간 실적이 나오면 수집기가 예측 행을 지운다."""
    from db_compat import connect_primary_db
    conn = connect_primary_db(timeout=30, readonly=True)
    try:
        try:
            rows = conn.execute("""SELECT fiscal_year, quarter, period_key, revenue, operating_profit, net_income, ni_parent, fetched_at
                                   FROM naver_finance_api WHERE stock_code=? AND is_estimate ORDER BY fiscal_year, quarter""", (code,)).fetchall()
        except Exception:
            rows = []
        items = [{"fiscal_year": r[0], "quarter": r[1], "period": r[2], "label": f"{r[0]}" + ("" if r[1] == 0 else f" {r[1]}Q") + "(E)",
                  "revenue": r[3], "operating_profit": r[4], "net_income": r[5], "ni_parent": r[6], "fetched_at": r[7]} for r in map(tuple, rows)]
        return {"ok": True, "is_forecast": True, "source": "네이버 증권 컨센서스(FnGuide 제공 추정치)", "unit": "원",
                "excluded_from": ["재무 검증률", "백테스트 입력", "실제 재무표"], "items": items,
                "note": "예측치(E)는 실적이 아닙니다. 기존 KIS 추정실적(estimated_performance)과 같은 예측 그룹으로만 표시하세요."}
    finally:
        conn.close()


@router.get("/api/dashboard/revenue-mix/{code}")
def get_revenue_mix(code: str):
    """국내/해외 매출(XBRL 지역 주석, 합계 항등식 확인분만 — revenue_geography) + 제품·부문별 매출 구성(사업보고서, company_product_mix).
    2026-10-05 신규. 항등식 불일치(mismatch) 행은 내보내지 않는다(fail-closed)."""
    import json as _json
    import re as _re
    from db_compat import connect_primary_db
    conn = connect_primary_db(timeout=30, readonly=True)
    try:
        geo = []
        for r in conn.execute(
            """SELECT fiscal_year, report_type, total_krw, domestic_krw, overseas_krw, overseas_pct, regions_json, identity_status, rcept_no
               FROM revenue_geography WHERE stock_code=? AND identity_status IN ('identity_ok','domestic_only')
               ORDER BY fiscal_year DESC, CASE report_type WHEN 'CFS' THEN 0 ELSE 1 END""", (code,)).fetchall():
            r = tuple(r)
            if any(g["year"] == r[0] for g in geo):
                continue  # 연도당 연결 우선 1건
            regions = {_re.sub(r"\s*\[구성요소\]$", "", k): v for k, v in _json.loads(r[6] or "{}").items()}
            geo.append({"year": r[0], "report_type": r[1], "total": r[2], "domestic": r[3], "overseas": r[4],
                        "overseas_pct": r[5], "regions": regions, "status": r[7], "rcept_no": r[8]})
            if len(geo) >= 3:
                break
        y = conn.execute("SELECT MAX(year) FROM company_product_mix WHERE stock_code=?", (code,)).fetchone()[0]
        products = []
        if y:
            products = [{"category": r[0], "product": r[1], "revenue": r[2], "pct": r[3]} for r in map(tuple, conn.execute(
                "SELECT category, product_name, revenue_krw, revenue_pct FROM company_product_mix WHERE stock_code=? AND year=? ORDER BY revenue_pct DESC NULLS LAST",
                (code, y)).fetchall())]
        # 2021~2022(또는 XBRL 지역 주석이 없는 연도): 사업보고서 표의 내수/수출(합계·매출 일치 확인분)
        have_y = {g["year"] for g in geo}
        for r in map(tuple, conn.execute(
                """SELECT fiscal_year, source, domestic_krw, export_krw, total_krw, export_pct, matched_basis FROM biz_sales_domestic_export
                   WHERE stock_code=? AND check_status='ok' ORDER BY fiscal_year DESC""", (code,)).fetchall()):
            if r[0] not in have_y and len(geo) < 5:
                geo.append({"year": r[0], "report_type": r[6], "total": r[4], "domestic": r[2], "overseas": r[3], "overseas_pct": r[5],
                            "regions": {"내수": r[2], "수출": r[3]}, "status": "doc_" + r[1]})
                have_y.add(r[0])
        geo.sort(key=lambda g: -g["year"])
        def q(sql, *a):
            try:
                return [tuple(r) for r in conn.execute(sql, a).fetchall()]
            except Exception:
                return []
        rd = [{"year": r[0], "rd_krw": r[1], "ratio_pct": r[2], "status": r[3]} for r in q(
            "SELECT fiscal_year, rd_total_krw, rd_ratio_pct, check_status FROM biz_rd_expense WHERE stock_code=? ORDER BY fiscal_year DESC LIMIT 5", code)]
        cap_y = q("SELECT MAX(fiscal_year) FROM biz_capacity WHERE stock_code=? AND utilization_pct IS NOT NULL", code)
        capacity = [{"item": r[0], "capacity": r[1], "production": r[2], "util_pct": r[3], "unit": r[4], "status": r[5]} for r in q(
            "SELECT item, capacity, production, utilization_pct, unit, check_status FROM biz_capacity WHERE stock_code=? AND fiscal_year=? AND utilization_pct IS NOT NULL ORDER BY item",
            code, cap_y[0][0])] if cap_y and cap_y[0][0] else []
        raw_y = q("SELECT MAX(fiscal_year) FROM biz_raw_material_price WHERE stock_code=?", code)
        raw = []
        if raw_y and raw_y[0][0]:
            prev = {r[0]: r[1] for r in q("SELECT item, price FROM biz_raw_material_price WHERE stock_code=? AND fiscal_year=?", code, raw_y[0][0] - 1)}
            raw = [{"item": r[0], "price": r[1], "prior": prev.get(r[0]), "unit": r[2]} for r in q(
                "SELECT item, price, unit FROM biz_raw_material_price WHERE stock_code=? AND fiscal_year=? ORDER BY item", code, raw_y[0][0])]
        cn_y = q("SELECT MAX(fiscal_year) FROM biz_cost_nature WHERE stock_code=? AND check_status IN ('ok','no_is')", code)
        cost = [{"category": r[0], "amount": r[1], "total": r[2], "status": r[3]} for r in q(
            "SELECT category, amount_krw, total_krw, check_status FROM biz_cost_nature WHERE stock_code=? AND fiscal_year=? AND check_status IN ('ok','no_is') ORDER BY amount_krw DESC",
            code, cn_y[0][0])] if cn_y and cn_y[0][0] else []
        extra = {}
        for r in q("""SELECT fiscal_year, report_type, field, value_krw, status FROM financial_extra_accounts WHERE stock_code=? AND status IN ('confirmed','dart_only','definition_fit')
                      ORDER BY fiscal_year DESC, CASE report_type WHEN 'CFS' THEN 0 ELSE 1 END""", code):
            extra.setdefault(r[0], {}).setdefault(r[2], {"value": r[3], "status": r[4], "report_type": r[1]})
        extra_list = [{"year": y_, **{k: v for k, v in d.items()}} for y_, d in sorted(extra.items(), reverse=True)[:3]]
        div = [{"year": r[0], "dps": r[1], "total_bn": r[2], "yield_pct": r[3], "payout_pct": r[4]} for r in q(
            "SELECT fiscal_year, dps_krw, total_cash_div_bn, div_yield_pct, div_payout_pct FROM dart_dividends WHERE stock_code=? AND reprt_code='11011' AND fiscal_year>=2021 ORDER BY fiscal_year DESC", code)]
        # 실 부문(非[조정]) 중 음수 revenue 없는 연도만 표시 (내부거래 제거 행 오파싱 방지)
        seg_y = q("""SELECT MAX(fiscal_year) FROM biz_segment
                     WHERE stock_code=? AND check_status IN ('ok','ok_gross','single_segment')
                       AND fiscal_year NOT IN (
                           SELECT DISTINCT fiscal_year FROM biz_segment
                           WHERE stock_code=? AND segment NOT LIKE '[조정]%%' AND revenue_krw < 0
                       )""", code, code)
        segments = []
        if seg_y and seg_y[0][0]:
            segments = [{"segment": r[0], "revenue": r[1], "op_profit": r[2], "pct": r[3], "status": r[4], "report_type": r[5]} for r in q(
                """SELECT segment, revenue_krw, op_profit_krw, revenue_pct, check_status, report_type FROM biz_segment
                   WHERE stock_code=? AND fiscal_year=? AND check_status IN ('ok','ok_gross','single_segment')
                   ORDER BY CASE WHEN segment LIKE '[조정]%%' THEN 1 ELSE 0 END, revenue_krw DESC""", code, seg_y[0][0])]
        # 결정 D11(2026-10-07): DART 원문 자체가 1,000배로 공시된 것으로 보이는 기간(외부 대조 불가) — 화면에 '단위 의심' 표시, 백테스트 입력에선 제외
        us = q("SELECT config_value FROM stock_collection_config WHERE stock_code=? AND config_key='fs_quirk:dart_unit_error'", code)
        unit_suspect = us[0][0] if us else None
        return {"ok": True, "unit_suspect": unit_suspect, "geography": geo, "product_mix_year": y, "product_mix": products,
                "segment_year": seg_y[0][0] if seg_y else None, "segments": segments,
                "rd": rd, "capacity_year": cap_y[0][0] if cap_y else None, "capacity": capacity,
                "raw_material_year": raw_y[0][0] if raw_y else None, "raw_material": raw,
                "cost_nature_year": cn_y[0][0] if cn_y else None, "cost_nature": cost, "extra_accounts": extra_list, "dividends": div,
                "note": "국내/해외 = XBRL '지역에 대한 정보'(2023~) 또는 사업보고서 매출실적·지역별 매출 표(2021~22), 합계 = 전체 매출 확인분만. 제품별 = 사업보고서 '매출 및 수주상황'. 연구개발비·가동률·원재료·원가 = 사업보고서 본문, 차입금 등 = DART 재무제표(확정 = FnGuide 일치)."}
    finally:
        conn.close()

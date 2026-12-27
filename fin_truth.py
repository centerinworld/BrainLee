"""재무 원문 계산·판정의 단일 정답 경계 (읽기 전용).

이 모듈은 DB를 쓰지 않으며, DART 원문과 기존 정규화/환율 함수를 재사용한다.
"""
from __future__ import annotations

import sys
from calendar import monthrange
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "review"))
import fin_norm
from convert_foreign_currency_20261003 import rates, end, avg

_BASE = {
    "operating_cf": "CashFlowsFromUsedInOperatingActivities",
    "investing_cf": "CashFlowsFromUsedInInvestingActivities",
    "financing_cf": "CashFlowsFromUsedInFinancingActivities",
    "capex": "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
}

def _lease_asset_acquisition(row):
    """Return True for separately disclosed lease/rental asset acquisitions."""
    label = (row.get("account_nm") or "").replace(" ", "")
    account_id = str(row.get("account_id") or "")
    # A combined PP&E+lease aggregate already contains the lease amount.
    # Adding it again would double-count the same acquisition.
    if any(token in label for token in ("유형자산", "유무형")):
        return False
    if "취득" not in label and "증가" not in label:
        return False
    if any(token in label for token in ("사용권", "권리", "임차보증금", "리스부채", "보증금")):
        return False
    if "ProceedsFrom" in account_id or "수익" in label:
        return False
    return any(token in label for token in ("금융리스자산", "렌탈자산", "리스자산", "임차자산", "임차개량", "임차시설")) or account_id == "dart_PurchaseOfFinanceLeaseAssets"

def _lease_addon(rows, amount_col):
    values = []
    for row in rows or []:
        if row.get("sj_div") not in (None, "CF") or not _lease_asset_acquisition(row):
            continue
        value = row.get(amount_col)
        if value not in (None, ""):
            values.append(abs(float(str(value).replace(",", ""))))
    return sum(values)


def select_cf_total(rows, field, amount_col="thstrm_amount", *, allow_combined_ppe_ip=False, allow_cip_addon=False, allow_component_id_reclassification=False, allow_capitalized_borrowing_cost=False, allow_lease_addon=True):
    """중간 줄을 배제하고 ContinuingOperations 합계 계정을 우선 선택한다."""
    base = _BASE[field]
    ids = ("ifrs-full_" + base + "ContinuingOperations", "ifrs-full_" + base)
    aggregate_seen = False
    aggregate_row = None
    for aid in ids:
        for row in rows:
            if row.get("account_id") == aid:
                aggregate_seen = True
                if row.get(amount_col) not in (None, ""):
                    if field != "capex":
                        return row
                    label = (row.get("account_nm") or "").replace(" ", "")
                    component_tokens = ("금형", "시설장치", "인터넷장비", "공구", "집기", "비품", "기계", "차량", "건물", "구축물", "토지", "건설중", "미착기계", "실험기구")
                    is_component_label = any(t in label for t in component_tokens) and "취득" in label
                    if allow_component_id_reclassification and is_component_label:
                        continue
                    normalized = dict(row)
                    normalized[amount_col] = abs(float(str(row[amount_col]).replace(",", "")))
                    if allow_capitalized_borrowing_cost:
                        extra = []
                        for extra_row in rows:
                            extra_label = (extra_row.get("account_nm") or "").replace(" ", "")
                            if extra_row.get("sj_div") in (None, "CF") and "자본화차입원가" in extra_label and "유형자산" in extra_label and extra_row.get(amount_col) not in (None, ""):
                                extra.append(abs(float(str(extra_row[amount_col]).replace(",", ""))))
                        if extra:
                            normalized[amount_col] += sum(extra)
                            normalized["capitalized_borrowing_cost_addon"] = sum(extra)
                    aggregate_row = normalized
                    break
        if aggregate_row is not None:
            break
    if field == "capex" and aggregate_row is not None and allow_lease_addon:
        addon = _lease_addon(rows, amount_col)
        if addon:
            aggregate_row = dict(aggregate_row)
            aggregate_row[amount_col] += addon
            aggregate_row["lease_asset_addon"] = addon
    if field == "capex" and allow_capitalized_borrowing_cost and aggregate_row is not None and "capitalized_borrowing_cost_addon" not in aggregate_row:
        extra = []
        for extra_row in rows:
            extra_label = (extra_row.get("account_nm") or "").replace(" ", "")
            if extra_row.get("sj_div") in (None, "CF") and "자본화차입원가" in extra_label and "유형자산" in extra_label and extra_row.get(amount_col) not in (None, ""):
                extra.append(abs(float(str(extra_row[amount_col]).replace(",", ""))))
        if extra:
            aggregate_row[amount_col] += sum(extra)
            aggregate_row["capitalized_borrowing_cost_addon"] = sum(extra)
    labels = {"operating_cf": "영업활동", "investing_cf": "투자활동", "financing_cf": "재무활동", "capex": "유형자산의취득"}
    for row in rows:
        label = (row.get("account_nm") or "").replace(" ", "")
        label_match = label == labels[field] if field == "capex" else labels[field] in label
        is_zero_capex = False
        if field == "capex" and row.get(amount_col) not in (None, ""):
            try:
                is_zero_capex = float(str(row.get(amount_col)).replace(",", "")) == 0
            except (TypeError, ValueError):
                pass
        if label_match and "전" not in label and "변동" not in label and row.get(amount_col) not in (None, "") and not is_zero_capex:
            if field != "capex":
                return row
            normalized = dict(row)
            normalized[amount_col] = abs(float(str(row[amount_col]).replace(",", "")))
            if field == "capex" and allow_capitalized_borrowing_cost:
                extra = []
                for extra_row in rows:
                    extra_label = (extra_row.get("account_nm") or "").replace(" ", "")
                    if extra_row.get("sj_div") in (None, "CF") and "자본화차입원가" in extra_label and "유형자산" in extra_label and extra_row.get(amount_col) not in (None, ""):
                        extra.append(abs(float(str(extra_row[amount_col]).replace(",", ""))))
                if extra:
                    normalized[amount_col] += sum(extra)
                    normalized["capitalized_borrowing_cost_addon"] = sum(extra)
            return normalized
    if field == "capex":
        # Some DART filings omit the PP&E total and expose only PP&E
        # components.  Sum PP&E acquisitions only; never mix intangible,
        # investment-property, financial-asset, right-of-use or lease rows.
        include = (
            "토지", "건물", "구축물", "기계", "차량", "차량운반구", "공구", "공기구", "비품",
            "집기", "시설장치", "인테리어", "금형", "시설공사", "건설중", "기타유형", "기타의유형자산",
            "임차자산개량", "임차개량자산", "임차시설물", "컴퓨터장비", "건물부속설비의취득",
            "건설중인유형자산의취득", "공구기구비품의취득", "방송기계의취득", "방송수신장치의취득",
            "사무용비품의취득", "투자활동으로분류된유형자산의취득", "유형자산",
        )
        exclude = ("무형", "투자부동산", "금융", "사용권", "리스", "권리")
        parts = []
        construction = []
        combined = []
        policy_exclude = ("유형자산선급금", "유형자산취득관련차입원가")
        for row in rows:
            if row.get("sj_div") not in (None, "CF"):
                continue
            label = (row.get("account_nm") or "").replace(" ", "")
            if "취득" not in label and "증가" not in label:
                continue
            if any(token in label for token in policy_exclude):
                continue
            if "유형자산" in label and "투자부동산" in label and row.get("sj_div") == "CF":
                value = row.get(amount_col)
                if value not in (None, ""):
                    combined.append(row)
                continue
            if any(token in label for token in exclude):
                continue
            if _lease_asset_acquisition(row):
                continue
            if "건설중인자산" in label and aggregate_row is not None:
                value = row.get(amount_col)
                if value not in (None, ""):
                    construction.append(row)
                continue
            if not any(token in label for token in include):
                continue
            value = row.get(amount_col)
            if value in (None, ""):
                continue
            parts.append(row)
        if aggregate_row is not None and construction and allow_cip_addon:
            # A filing may disclose a PP&E total plus a separate construction-
            # in-progress line. Preserve the reported total and add only that
            # explicit continuation line; other components may already be in it.
            total = dict(aggregate_row)
            total[amount_col] = aggregate_row[amount_col] + sum(abs(float(str(r[amount_col]).replace(",", ""))) for r in construction)
            total["component_rows"] = [aggregate_row, *construction]
            total["aggregate_plus_construction"] = True
            return total
        if aggregate_row is not None:
            return aggregate_row
        if parts:
            total = dict(parts[0])
            total["account_id"] = "component_sum:" + ",".join(str(r.get("account_id") or "") for r in parts)
            total["account_nm"] = "PP&E 구성항목 합계"
            total[amount_col] = sum(abs(float(str(r[amount_col]).replace(",", ""))) for r in parts)
            if amount_col != "thstrm_amount":
                total["thstrm_amount"] = total[amount_col]
            total["component_rows"] = parts
            if allow_lease_addon:
                addon = _lease_addon(rows, amount_col)
                if addon:
                    total[amount_col] += addon
                    total["lease_asset_addon"] = addon
            return total
        if allow_lease_addon:
            addon = _lease_addon(rows, amount_col)
            if addon:
                total = dict(next(row for row in rows if _lease_asset_acquisition(row)))
                total[amount_col] = addon
                total["account_id"] = "lease_asset_sum"
                total["account_nm"] = "lease/rental asset acquisitions"
                total["lease_asset_addon"] = addon
                return total
        if combined and allow_combined_ppe_ip:
            row = dict(combined[0])
            row[amount_col] = abs(float(str(row[amount_col]).replace(",", "")))
            row["combined_ppe_investment_property"] = True
            return row
    return None

def select_capex_with_cip_period(rows, prior_rows=None, *, quarter=1, amount_col="thstrm_amount", allow_component_id_reclassification=False, allow_cip_addon=True, allow_capitalized_borrowing_cost=True, allow_lease_addon=True):
    """Return CapEx in the requested reporting period.

    Q1 is the current YTD value. Q2/Q3 are always current-YTD minus prior-YTD,
    even when no construction-in-progress row exists. Q4 is annual minus Q3
    YTD (D-6). Missing prior rows are not treated as zero.
    """
    def pick(rs):
        hit = select_cf_total(rs, "capex", amount_col=amount_col,
            allow_cip_addon=allow_cip_addon,
            allow_component_id_reclassification=allow_component_id_reclassification,
            allow_capitalized_borrowing_cost=allow_capitalized_borrowing_cost,
            allow_lease_addon=allow_lease_addon)
        if hit is None or not allow_cip_addon:
            return hit
        selected = str(hit.get("account_id") or "") + " " + str(hit.get("account_nm") or "")
        component_tokens = ("금형", "시설장치", "인터넷장비", "공구", "집기", "비품", "기계", "차량", "건물", "구축물", "토지", "건설중", "실험기구")
        is_ppe_total = "PurchaseOfPropertyPlantAndEquipment" in selected and "유형자산" in selected and "취득" in selected and not any(t in selected for t in component_tokens)
        if "ConstructionInProgress" in selected or "건설중" in selected or is_ppe_total:
            return hit
        cip = 0.0
        for r in rs or []:
            nm = (r.get("account_nm") or "").replace(" ", "")
            aid = str(r.get("account_id") or "")
            v = r.get(amount_col)
            if r.get("sj_div") in (None, "CF") and "처분" not in nm and v not in (None, "") and ("ConstructionInProgress" in aid or "건설중인자산의취득" in nm or "건설중인자산의증가" in nm):
                cip += abs(float(str(v).replace(",", "")))
        if cip:
            hit = dict(hit)
            hit[amount_col] = abs(float(hit.get(amount_col) or 0)) + cip
            hit["aggregate_plus_construction"] = True
        return hit
    if not rows or (quarter in (2, 3, 4) and not prior_rows):
        return None
    current = pick(rows)
    if current is None:
        return None
    if quarter == 1:
        return current
    prior = pick(prior_rows)
    if prior is None:
        return None
    out = dict(current)
    out[amount_col] = abs(float(current.get(amount_col) or 0)) - abs(float(prior.get(amount_col) or 0))
    out["period_difference"] = "q4_d6" if quarter == 4 else "ytd_minus_prior_ytd"
    return out


@lru_cache(maxsize=1)
def _fx_rates():
    return rates()


@lru_cache(maxsize=200000)
def source_currency(code, y, q, fs):
    return fin_norm.raw_currency(str(code), int(y), int(q), fs)


def _period_bounds(code, y, q):
    """Return calendar start/end dates for a fiscal period, including non-December years."""
    q = 4 if q in (0, 4, None) else int(q)
    end_ym = fin_norm.fiscal_period.period_end(str(code), int(y), q)
    ey, em = map(int, end_ym.split('-'))
    end = date(ey, em, monthrange(ey, em)[1])
    if q == 1:
        # Q1 belongs to the fiscal year ending at period_end(y, 4), not
        # calendar year y.  Move that fiscal-year end back 12 months.
        fy_end_ym = fin_norm.fiscal_period.period_end(str(code), int(y), 4)
        fy_end_y, fy_end_m = map(int, fy_end_ym.split('-'))
        start = date(fy_end_y - 1, fy_end_m, monthrange(fy_end_y - 1, fy_end_m)[1]) + timedelta(days=1)
    else:
        prev_ym = fin_norm.fiscal_period.period_end(str(code), int(y), q - 1)
        py, pm = map(int, prev_ym.split('-'))
        start = date(py, pm, monthrange(py, pm)[1]) + timedelta(days=1)
    return start, end

def fx_end(ccy, y, q, code=None):
    if ccy is None:
        return None
    if ccy == "KRW":
        return 1.0
    key = "JPY100" if ccy == "JPY" else ccy
    series = _fx_rates().get(key)
    if series is None:
        return None
    if code is None or fin_norm.fiscal_period.fiscal_month(str(code)) == 12:
        value = end(series, int(y), int(q))
    else:
        _, period_end = _period_bounds(str(code), int(y), int(q))
        x = series[:period_end.isoformat()]
        value = float(x.iloc[-1]) if len(x) else None
    return None if value is None else value / 100.0 if ccy == "JPY" else value


def row_kind(row):
    q, annual, vt = row.get("quarter"), bool(row.get("is_annual")), row.get("value_type")
    if annual or q in (0, None):
        return "annual"
    if q == 4 or vt in ("derived_q4", "derived_q4_dep"):
        return "derived_q4"
    if vt in ("cumulative", "cumulative→derived", "cumulative_and_derived"):
        return "cumulative"
    if vt in ("q1_standalone", "q2_standalone", "q3_standalone", "q3m") or any(row.get(k) is not None for k in ("operating_cf_q", "investing_cf_q", "financing_cf_q")):
        return "q3m"
    return "unknown"


@lru_cache(maxsize=200000)
def _raw_cf(code, y, q, fs, field, *, with_meta=False):
    """Read one DART CF account with per-key gzip/path caching.

    ``with_meta`` is part of the cache key so audit callers can request the
    same source without re-opening the file.  This replaces the temporary
    monkeypatch previously used by internal_checks_v2.
    """
    import gzip, json
    by, bq = fin_norm.dart_key_for_fiscal(str(code), int(y), int(q))
    p = fin_norm.RAW_DART / str(code) / f"{by}_{bq}_{fs}.json.gz"
    if p.exists():
        hit = select_cf_total(json.loads(gzip.decompress(p.read_bytes())), field)
        if hit is not None:
            try:
                value = float(str(hit["thstrm_amount"]).replace(",", ""))
                return {"value": value, "source": "account_total"} if with_meta else value
            except (TypeError, ValueError):
                pass
    value = fin_norm.raw(str(code), int(y), int(q), fs, field)
    return {"value": value, "source": "fallback_fin_norm"} if with_meta else value


def expected_krw(code, y, q, fs, field, kind):
    ccy = source_currency(code, y, 0 if kind in ("annual", "derived_q4") else q, fs)
    if ccy is None:
        return None
    if kind == "annual":
        v = _raw_cf(code, y, 0, fs, field)
        fxv = fx_end(ccy, y, 0, code)
        return None if v is None or fxv is None else v * fxv
    if kind == "cumulative":
        v = _raw_cf(code, y, q, fs, field)
        fxv = fx_end(ccy, y, q, code)
        return None if v is None or fxv is None else v * fxv
    if kind == "q3m":
        cur = _raw_cf(code, y, q, fs, field)
        if cur is None:
            return None
        prev = cur if q == 1 else _raw_cf(code, y, q - 1, fs, field)
        cur_fx = fx_end(ccy, y, q, code)
        if cur_fx is None: return None
        cur_krw = cur * cur_fx
        prev_fx = None if q == 1 else fx_end(source_currency(code, y, q - 1, fs), y, q - 1, code)
        if q != 1 and (prev is None or prev_fx is None): return None
        prev_krw = 0 if q == 1 else prev * prev_fx
        return cur_krw - prev_krw
    if kind == "derived_q4":
        annual = expected_krw(code, y, 0, fs, field, "annual")
        q3 = expected_krw(code, y, 3, fs, field, "cumulative")
        return None if annual is None or q3 is None else annual - q3
    return None


_IS_FIELDS = {"revenue", "operating_profit", "net_income"}
_BS_FIELDS = {"total_assets", "total_liabilities", "total_equity"}


def _raw_financial(code, y, q, fs, field):
    """Shared fin_norm mapping with a fail-closed no-parent fallback.

    A few foreign issuers publish only ``ifrs-full_ProfitLoss`` in the
    consolidated statement.  In that case the fallback is allowed only when
    the parent-specific account is absent; it never substitutes an OFS file.
    """
    value = fin_norm.raw(str(code), int(y), int(q), fs, field)
    if value is not None or field != "net_income" or fs != "CFS":
        return value
    import gzip, json
    by, bq = fin_norm.dart_key_for_fiscal(str(code), int(y), int(q))
    p = fin_norm.RAW_DART / str(code) / f"{by}_{bq}_{fs}.json.gz"
    if not p.exists(): return None
    rows = json.loads(gzip.decompress(p.read_bytes()))
    parent = [r for r in rows if r.get("account_id") == "ifrs-full_ProfitLossAttributableToOwnersOfParent"]
    if parent: return None
    total = next((r for r in rows if r.get("account_id") == "ifrs-full_ProfitLoss" and r.get("sj_div") in ("IS", "CIS") and r.get("thstrm_amount") not in (None, "")), None)
    if total is None: return None
    v = float(str(total["thstrm_amount"]).replace(",", ""))
    return -v if v > 0 and fin_norm.is_loss_label(total.get("account_nm") or "") else v


def financial_column_kind(row, field):
    """Return the source-period rule for a financial_data cell.

    IS flow values use period-average FX; BS values use closing FX.  Q4 IS
    values are derived from annual minus Q1-Q3 and Q4 BS is the annual balance.
    The function is pure so the dry-run and future applier share the contract.
    """
    q = row.get("quarter")
    annual = bool(row.get("is_annual")) or q in (0, None)
    if field not in _IS_FIELDS | _BS_FIELDS:
        return None
    if field in _BS_FIELDS:
        return "bs_annual" if annual or q == 4 else "bs_quarter"
    if annual:
        return "is_annual"
    if q == 4 or row.get("value_type") == "derived_q4":
        return "is_derived_q4"
    if q in (1, 2, 3):
        return "is_quarter"
    return None


def financial_target_rows(conn_rows, code, y, q, fs):
    """Return every financial row in the requested period with its row role.

    Financial tables can contain an annual row and a derived-Q4 row at
    ``quarter=4``.  Callers must never collapse these rows into a single
    dict keyed by (code, year, quarter, fs): the annual copy carries the
    annual comparative while the non-annual row carries the standalone Q4.
    """
    out = []
    for raw in conn_rows:
        row = dict(raw)
        if str(row.get("stock_code")) != str(code) or int(row.get("year")) != int(y):
            continue
        if int(row.get("quarter") or 0) != int(q):
            continue
        if str(row.get("report_type") or "CFS") != str(fs):
            continue
        annual = bool(row.get("is_annual"))
        if q == 0:
            if annual:
                out.append((row, "is_annual"))
        elif q == 4:
            out.append((row, "is_annual_copy" if annual else "is_derived_q4"))
        elif q in (1, 2, 3):
            out.append((row, "is_quarter"))
    return out


def _raw_financial_asof(code, y, q, fs, field, asof):
    """Select the DART v1/v2 raw value available by ``asof``.

    This is intentionally read-only.  The DART receipt date is resolved from
    ``dart_disclosures``; if it cannot be resolved, the candidate is not
    promoted to a dated version and the legacy raw path is used only when
    ``asof`` is omitted.
    """
    import gzip, json
    from db_compat import connect_primary_db
    def file_value(yy, key, amount):
        by, bq = fin_norm.dart_key_for_fiscal(str(code), int(yy), int(q))
        p = fin_norm.RAW_DART / str(code) / f"{by}_{bq}_{fs}.json.gz"
        if not p.exists(): return None, None, None
        rows = json.loads(gzip.decompress(p.read_bytes()))
        ids = set(fin_norm.preferred_financial_account_ids(field, fs))
        row = next((r for r in rows if r.get("account_id") in ids and r.get(amount) not in (None, "")), None)
        if row is None: return None, None, None
        return float(str(row[amount]).replace(",", "")), row.get("rcept_no"), str(p)
    v1, n1, p1 = file_value(y, y, "thstrm_amount")
    # q=0 uses annual comparative; quarters use frmtrm_q_amount.
    by, bq = fin_norm.dart_key_for_fiscal(str(code), int(y)+1, int(q))
    p2 = fin_norm.RAW_DART / str(code) / f"{by}_{bq}_{fs}.json.gz"
    v2 = n2 = None
    if p2.exists():
        rows2 = json.loads(gzip.decompress(p2.read_bytes()))
        ids = set(fin_norm.preferred_financial_account_ids(field, fs))
        amount = "frmtrm_amount" if q == 0 else "frmtrm_q_amount"
        row2 = next((r for r in rows2 if r.get("account_id") in ids and r.get(amount) not in (None, "")), None)
        if row2 is not None:
            v2, n2 = float(str(row2[amount]).replace(",", "")), row2.get("rcept_no")
    if not n1: return v2
    conn = connect_primary_db(readonly=True)
    try:
        dates = {}
        for n in (n1, n2):
            if n:
                r = conn.execute("SELECT rcept_dt FROM dart_disclosures WHERE rcept_no=%s ORDER BY rcept_dt DESC LIMIT 1", (n,)).fetchone()
                dates[n] = str(r[0])[:10] if r and r[0] else None
    finally: conn.close()
    chosen = v1 if dates.get(n1) and dates[n1] <= str(asof)[:10] else None
    if n2 and dates.get(n2) and dates[n2] <= str(asof)[:10] and v2 is not None: chosen = v2
    return chosen


def expected_financial_krw(code, y, q, fs, field, kind=None, asof=None):
    """Calculate expected KRW for financial_data IS/BS cells.

    IS = average FX for the period, BS = period-end FX.  For derived Q4 IS,
    annual minus the three reported quarters is calculated after conversion.
    """
    kind = kind or financial_column_kind({"quarter": q, "is_annual": q in (0, None)}, field)
    ccy = source_currency(code, y, 0 if kind in ("is_annual", "bs_annual", "is_derived_q4") else q, fs)
    if ccy is None:
        return None
    if ccy == "KRW":
        fx = 1.0
    else:
        key = "JPY100" if ccy == "JPY" else ccy
        series = _fx_rates().get(key)
        if series is None:
            return None
        if fin_norm.fiscal_period.fiscal_month(str(code)) == 12:
            fx = end(series, int(y), int(q)) if kind.startswith("bs_") else avg(series, int(y), 0 if kind == "is_annual" else int(q))
        else:
            start, period_end = _period_bounds(str(code), int(y), 0 if kind in ("is_annual", "bs_annual") else int(q))
            x = series[start.isoformat():period_end.isoformat()]
            fx = float(x.iloc[-1]) if kind.startswith("bs_") and len(x) else (float(x.mean()) if len(x) else None)
        if fx is None:
            return None
        fx = fx / 100.0 if ccy == "JPY" else fx
    if kind == "is_derived_q4":
        annual = expected_financial_krw(code, y, 0, fs, field, "is_annual")
        qvals = [expected_financial_krw(code, y, x, fs, field, "is_quarter") for x in (1, 2, 3)]
        return None if annual is None or any(v is None for v in qvals) else annual - sum(qvals)
    raw_q = 0 if kind in ("is_annual", "bs_annual") else int(q)
    v = (_raw_financial_asof(str(code), int(y), raw_q, fs, field, asof)
         if asof is not None else _raw_financial(str(code), int(y), raw_q, fs, field))
    return None if v is None else float(v) * fx


def expected_financial_restated_krw(code, y, q, fs, field, kind=None, asof=None):
    """Expected financial value from next year's comparative (frmtrm) cells."""
    kind = kind or financial_column_kind({"quarter": q, "is_annual": q in (0, None)}, field)
    if kind is None:
        return None
    if kind == "is_derived_q4":
        annual = expected_financial_restated_krw(code, y, 0, fs, field, "is_annual")
        qs = [expected_financial_restated_krw(code, y, x, fs, field, "is_quarter") for x in (1, 2, 3)]
        return None if annual is None or any(v is None for v in qs) else annual - sum(qs)
    source_q = 0 if kind in ("is_annual", "bs_annual") else q
    ccy = source_currency(code, y, source_q, fs)
    if ccy is None:
        return None
    raw_col = "frmtrm_amount" if kind in ("is_annual", "bs_annual") else "frmtrm_q_amount"
    raw_value = fin_norm.raw(str(code), int(y) + 1, 0 if kind in ("is_annual", "bs_annual") else int(q), fs, field, raw_col)
    if raw_value is None:
        return None
    fx_kind = "bs_annual" if kind == "bs_annual" else ("is_annual" if kind == "is_annual" else ("bs_quarter" if kind == "bs_quarter" else "is_quarter"))
    # Reuse the established original-period FX rule while substituting only the
    # DART comparative amount.
    original = expected_financial_krw(code, y, q, fs, field, fx_kind)
    original_raw = fin_norm.raw(str(code), int(y), source_q, fs, field)
    if original is None or original_raw in (None, 0):
        return None
    return float(raw_value) * (float(original) / float(original_raw))


def policy_for_year(year):
    """Return the approved financial basis by fiscal year."""
    return "restated" if int(year) <= 2022 else "fnguide_basis"


def expected_financial_fnguide_basis(code, y, q, fs, field, kind=None, asof=None):
    """FnGuide convention: Q1-Q3 as-reported, annual comparable basis, Q4 residual."""
    kind = kind or financial_column_kind({"quarter": q, "is_annual": q in (0, None)}, field)
    if kind in ("is_annual", "bs_annual"):
        rest = expected_financial_restated_krw(code, y, q, fs, field, kind)
        return rest if rest is not None else expected_financial_krw(code, y, q, fs, field, kind)
    if kind == "is_annual_copy":
        return expected_financial_fnguide_basis(code, y, 0, fs, field, "is_annual")
    if kind == "is_derived_q4":
        # D-6 (approved 2026-10-09): FnGuide-style Q4 is annual minus the
        # third-quarter report's cumulative amount.  Do not replace this with
        # annual minus Q1+Q2+Q3: those quarters may be first-publication values
        # while the annual value is a restatement.  The ytd3 source uses the
        # same policy account/fs and is intentionally kept as reported.
        annual = expected_financial_fnguide_basis(code, y, 0, fs, field, "is_annual")
        ccy = source_currency(code, y, 3, fs)
        ytd3 = fin_norm.ytd3(str(code), int(y), fs, field)
        if annual is None or ccy is None or ytd3 is None:
            return None
        if ccy == "KRW":
            ytd3_krw = float(ytd3)
        else:
            # Foreign reporting issuers are handled by the FX tranche, but
            # preserve the same Q3-period FX conversion when this API is used.
            probe = expected_financial_krw(code, y, 3, fs, field, "is_quarter")
            raw_q3 = fin_norm.raw(str(code), int(y), 3, fs, field)
            if probe is None or raw_q3 in (None, 0):
                return None
            ytd3_krw = float(ytd3) * (float(probe) / float(raw_q3))
        return annual - ytd3_krw
    return expected_financial_krw(code, y, q, fs, field, "is_quarter")


def verdict(db, expected, fnguide, currency):
    if expected is None or db is None:
        return "UNRESOLVED"
    tol = 2_000_000 if currency in (None, "KRW") else max(abs(expected), 1) * 0.01
    db_ok = abs(float(db) - float(expected)) <= tol
    fg_ok = fnguide is not None and abs(float(expected) - float(fnguide)) <= tol
    if db_ok and fnguide is not None and not fg_ok:
        return "DB_OK_FNGUIDE_DIFF"
    if db_ok:
        return "MATCH"
    if fnguide is None:
        return "DB_ERROR_UNCONFIRMED"
    return "DB_ERROR" if fg_ok else "UNRESOLVED"


def column_kind(row, column):
    rk = row_kind(row)
    # Legacy rows often have NULL value_type.  Filing quarter still carries
    # the column semantics: Q1-Q3 base=cumulative and *_q=3-month; Q4
    # base=annual and *_q=derived Q4.
    if rk == "unknown":
        q = row.get("quarter")
        if q in (1, 2, 3):
            return "q3m" if column.endswith("_q") else "cumulative"
        if q == 4:
            return "derived_q4" if column.endswith("_q") else "annual"
    if rk == "annual":
        return None if column.endswith("_q") else "annual"
    if rk == "derived_q4":
        return "derived_q4" if column.endswith("_q") else "annual"
    if rk == "cumulative":
        return "q3m" if column.endswith("_q") else "cumulative"
    if rk == "q3m":
        return "q3m"
    return None

def resolve_db_value(row, field, q=None):
    """Resolve the verification column using the row's fiscal semantics."""
    q = row.get('quarter') if q is None else q
    q = q or 0
    base = field[:-2] if field.endswith('_q') else field
    if base not in {'operating_cf','investing_cf','financing_cf','capex','depreciation'}:
        return row.get(field)
    # base column: cumulative for Q1-Q3 and annual for Q0/Q4;
    # *_q column: standalone 3-month for Q1-Q3 and derived Q4 for Q4.
    return row.get(base + '_q' if field.endswith('_q') else base)


def guard_fx_write(code, year, quarter, fs, field, new_value, mode="strict", logger=None, kind_override=None):
    """Validate an FX write. ``raw_only`` protects the collector without rejecting
    legitimate FnGuide-vs-DART basis differences; strict is for repair scripts.
    """
    ccy = source_currency(code, year, 0 if quarter in (0, 4, None) else quarter, fs)
    if ccy is None:
        raise ValueError(f"unknown source currency: {code}/{year}Q{quarter}/{fs}")
    if ccy == "KRW":
        return True
    base = field.removesuffix("_q")
    if base in _IS_FIELDS | _BS_FIELDS:
        kind = kind_override or financial_column_kind({"quarter": quarter, "is_annual": quarter in (0, None), "value_type": "derived_q4" if quarter == 4 else None}, base)
        expected = expected_financial_krw(code, year, quarter or 0, fs, base, kind)
        raw = _raw_financial(str(code), int(year), 0 if kind in ("is_annual", "bs_annual") else int(quarter), fs, base)
        if expected is not None and abs(float(new_value) - expected) <= max(abs(expected) * 0.01, 2_000_000):
            return True
        if raw is not None and abs(float(new_value) - raw) <= max(1.0, abs(raw) * 0.01):
            raise ValueError(f"blocked raw-currency write: {code}/{year}Q{quarter}/{field}={new_value} {ccy}")
        if mode == "raw_only":
            if logger: logger.warning("FX raw_only allowed basis difference %s/%sQ%s/%s=%s expected=%s", code, year, quarter, field, new_value, expected)
            return True
        raise ValueError(f"blocked unverified FX write: {code}/{year}Q{quarter}/{field}={new_value}")
    row = {"quarter": quarter, "is_annual": quarter in (0, None), "value_type": "derived_q4" if quarter == 4 else ("cumulative→derived" if quarter not in (0, None) else None)}
    kind = kind_override or column_kind(row, field)
    if kind is None:
        raise ValueError(f"unsupported FX column kind: {code}/{year}Q{quarter}/{field}")
    expected = expected_krw(code, year, quarter or 0, fs, base, kind)
    raw = _raw_cf(code, year, 0 if kind == "annual" else quarter, fs, base)
    if expected is not None and abs(float(new_value) - expected) <= abs(expected) * 0.01:
        return True
    if raw is not None and abs(float(new_value) - raw) <= max(1.0, abs(raw) * 0.01):
        raise ValueError(f"blocked raw-currency write: {code}/{year}Q{quarter}/{field}={new_value} {ccy}")
    if mode == "raw_only":
        if logger:
            logger.warning("FX raw_only allowed basis difference %s/%sQ%s/%s=%s expected=%s", code, year, quarter, field, new_value, expected)
        return True
    if mode != "strict":
        raise ValueError(f"unknown guard mode: {mode}")
    raise ValueError(f"blocked unverified FX write: {code}/{year}Q{quarter}/{field}={new_value}")


def derived_q4(annual, q1, q2, q3):
    return None if None in (annual, q1, q2, q3) else annual - q1 - q2 - q3


def q4_recalc_targets(annual_changed, rows):
    return [r for r in rows if r.get("year") == annual_changed.get("year") and r.get("stock_code") == annual_changed.get("stock_code") and r.get("report_type") == annual_changed.get("report_type") and row_kind(r) == "derived_q4"]

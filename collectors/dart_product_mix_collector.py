"""
DART 사업보고서 '4. 매출 및 수주상황' > '가. 매출 실적' 표에서
품목(제품)별 매출액을 추출해 company_product_mix 테이블에 저장.

회사마다 표 형식이 다름(수출/내수 구분 있는 곳 vs 없는 곳, 단위 표기 위치 등)이라
표를 그리드로 완전 파싱한 뒤 규칙 기반으로 "품목 합계 행"만 골라낸다.

실행:
    python3 collectors/dart_product_mix_collector.py --codes 290550,094970,054040
    python3 collectors/dart_product_mix_collector.py --codes 290550 --year 2025
"""
from __future__ import annotations

import argparse
import io
import json
import logging
import collections
import re
import sqlite3
import sys
import time
import zipfile
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dart_key_manager import get_dart_api_keys
from db_utils import STOCK_DB_PATH

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

DART_BASE = "https://opendart.fss.or.kr/api"
CORP_XML_CACHE = Path(__file__).resolve().parents[1] / "data_cache" / "CORPCODE.xml"  # 2026-10-11: /tmp는 재부팅 시 삭제 → 점검 시간대 수집 전체 실패
PROG_PATH = Path("/tmp/dart_product_mix_progress.json")

KEYS = get_dart_api_keys()
_exhausted: set = set()
_ki = 0


def _next_key():
    global _ki
    for _ in range(len(KEYS)):
        k = KEYS[_ki % len(KEYS)]
        _ki += 1
        if k not in _exhausted:
            return k
    return KEYS[0] if KEYS else None


def _get_conn():
    conn = sqlite3.connect(str(STOCK_DB_PATH), timeout=60)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=60000")
    conn.row_factory = sqlite3.Row
    return conn


# ── corp_code 매핑 ──────────────────────────────────────────────
def _ensure_corp_code_xml() -> Path:
    import time as _t
    if CORP_XML_CACHE.exists() and CORP_XML_CACHE.stat().st_size > 1_000_000 and _t.time() - CORP_XML_CACHE.stat().st_mtime < 7 * 86400:
        return CORP_XML_CACHE
    for _ in range(len(KEYS)):
        key = _next_key()
        if key is None:
            break
        try:
            r = requests.get(f"{DART_BASE}/corpCode.xml", params={"crtfc_key": key}, timeout=60)
        except Exception:
            continue
        try:
            zf = zipfile.ZipFile(io.BytesIO(r.content))
        except zipfile.BadZipFile:
            body = r.content[:300].decode("utf-8", errors="ignore")
            if "020" in body or "한도" in body:
                _exhausted.add(key)
            continue
        data = zf.read(zf.namelist()[0])
        CORP_XML_CACHE.parent.mkdir(parents=True, exist_ok=True)
        CORP_XML_CACHE.write_bytes(data)
        return CORP_XML_CACHE
    # 2026-10-11: 다운로드 실패(점검 800 등)여도 기존 캐시가 있으면 그대로 사용(오래돼도 상장사 코드 대부분 유효)
    if CORP_XML_CACHE.exists() and CORP_XML_CACHE.stat().st_size > 1_000_000:
        print(f"corpCode.xml 다운로드 실패 → 기존 캐시 사용({CORP_XML_CACHE})", flush=True)
        return CORP_XML_CACHE
    raise RuntimeError("corpCode.xml 다운로드 실패(한도 소진 또는 DART 점검) — 캐시도 없음")


def load_corp_map(codes: list[str]) -> dict[str, str]:
    import xml.etree.ElementTree as ET
    path = _ensure_corp_code_xml()
    tree = ET.parse(str(path))
    wanted = set(codes)
    full_map: dict[str, str] = {}  # corpCode.xml 전체(보통주 fallback 조회용)
    out = {}
    for child in tree.getroot():
        sc = child.findtext("stock_code", "").strip()
        if not sc:
            continue
        cc = child.findtext("corp_code", "").strip()
        full_map[sc] = cc
        if sc in wanted:
            out[sc] = cc

    missing = [c for c in codes if c not in out]
    if missing:
        out.update(_resolve_preferred_corp_codes(missing, full_map))
    return out


# KRX 표시명 축약으로 인해 접미사(우/1우/2우B 등)를 떼도 보통주 종목명과 매칭되지 않는 예외.
# 우선주 → 보통주 stock_code 수동 매핑.
_PREFERRED_NAME_OVERRIDE = {
    "코리아써우": "코리아써키트",
    "남선알미우": "남선알미늄",
}


def _resolve_preferred_corp_codes(missing_codes: list[str], known_corp_map: dict[str, str]) -> dict[str, str]:
    """
    corpCode.xml에 없는 종목은 대부분 우선주(DART가 corp_code를 보통주 stock_code에만 부여).
    같은 회사의 사업보고서를 그대로 쓰면 되므로, 종목명에서 '우/1우/2우B' 등 접미사를 떼어
    보통주 stock_code를 찾고 그 corp_code를 빌려온다.
    """
    conn = _get_conn()
    rows = conn.execute("SELECT stock_code, stock_name FROM stock_universe").fetchall()
    conn.close()
    name_to_code = {r["stock_name"].strip(): r["stock_code"] for r in rows}
    code_to_name = {r["stock_code"]: r["stock_name"].strip() for r in rows}

    resolved: dict[str, str] = {}
    for code in missing_codes:
        name = code_to_name.get(code, "")
        base = _PREFERRED_NAME_OVERRIDE.get(name) or re.sub(r"\d*우B?$", "", name).strip()
        if not base or base == name:
            continue
        common_code = name_to_code.get(base)
        if not common_code:
            continue
        # 보통주 자신의 corp_code(이미 확보됐거나, 아직이면 별도 조회 필요)
        cc = known_corp_map.get(common_code)
        if not cc:
            continue
        resolved[code] = cc
    return resolved


# ── 사업보고서 원문 다운로드 ───────────────────────────────────
def find_latest_annual_rcept(corp_code: str) -> tuple[str, str] | None:
    for _ in range(len(KEYS)):
        key = _next_key()
        if key is None:
            break
        try:
            r = requests.get(f"{DART_BASE}/list.json", params={
                "crtfc_key": key, "corp_code": corp_code, "pblntf_ty": "A",
                "bgn_de": "20200101", "end_de": "20261231", "page_count": 30,
            }, timeout=30)
            j = r.json()
        except (requests.RequestException, ValueError):
            continue  # 네트워크/파싱 일시 오류 — 키는 그대로 두고 다음 키로 재시도
        if j.get("status") == "020":
            _exhausted.add(key)
            continue
        if j.get("status") != "000":
            log.warning("list.json error corp=%s: %s", corp_code, j.get("message"))
            return None
        for item in j.get("list", []):
            # "[기재정정]" "[첨부추가]" 등 정정본은 제외, 순수 "사업보고서"만
            if item["report_nm"].startswith("사업보고서"):
                return item["rcept_no"], item["report_nm"]
        return None
    return None


def download_document(rcept_no: str) -> str | None:
    # zip이 아닌 응답은 대부분 크지 않은 XML 에러 바디(예: {"status":"020",...})다.
    # 이 값이 진짜 "일일한도 초과"일 때만 해당 키를 소진 처리하고, 그 외 사유(일시적 오류,
    # 문서 없음 등)로 키를 영구 블랙리스트에 넣으면 대량 배치 중 몇 번의 우연한 실패만으로
    # 키 3개가 전부 소진 처리되어 이후 전종목이 연쇄 실패하는 사고로 이어진다.
    last_err = None
    for _ in range(len(KEYS)):
        key = _next_key()
        if key is None:
            break
        try:
            r = requests.get(f"{DART_BASE}/document.xml", params={
                "crtfc_key": key, "rcept_no": rcept_no,
            }, timeout=60)
        except requests.RequestException as e:
            last_err = str(e)
            continue  # 네트워크 일시 오류 — 키는 그대로 두고 다음 키로 재시도
        try:
            zf = zipfile.ZipFile(io.BytesIO(r.content))
        except zipfile.BadZipFile:
            body = r.content[:300].decode("utf-8", errors="ignore")
            if "020" in body or "한도" in body:
                _exhausted.add(key)
            else:
                last_err = body
            continue
        main_name = f"{rcept_no}.xml"
        names = [n for n in zf.namelist() if n == main_name] or [zf.namelist()[0]]
        return zf.read(names[0]).decode("utf-8", errors="ignore")
    if last_err:
        log.debug("document.xml 실패(rcept=%s): %s", rcept_no, last_err)
    return None


# ── HTML(XML) 표 → 그리드 파싱 (ROWSPAN/COLSPAN 처리) ─────────
def parse_html_table_grid(table_html: str) -> list[list[str]]:
    rows_raw = re.findall(r"<TR\b.*?</TR>", table_html, re.S | re.I)
    grid_rows: list[dict[int, str]] = []
    pending: dict[int, list] = {}  # col_idx -> [remaining_rows, text]
    max_cols = 0
    for row_html in rows_raw:
        # 2026-10-05: DART 원문은 <TE>(값)·<TU>(단위) 셀도 쓴다 — TD/TH만 읽어 2023년 이후 XBRL형 주석 표의 값이 전부 빠졌다
        cells = re.findall(r"<(T[DHEU])\b([^>]*)>(.*?)</\1>", row_html, re.S | re.I)
        cells = [(a, t) for _, a, t in cells]
        row: dict[int, str] = {}
        col = 0

        def _place_pending(c):
            while c in pending:
                span, text = pending[c]
                row[c] = text
                if span - 1 > 0:
                    pending[c] = [span - 1, text]
                else:
                    del pending[c]
                c += 1
            return c

        col = _place_pending(col)
        for attrs, raw_text in cells:
            cs_m = re.search(r'COLSPAN="(\d+)"', attrs, re.I)
            rs_m = re.search(r'ROWSPAN="(\d+)"', attrs, re.I)
            colspan = int(cs_m.group(1)) if cs_m else 1
            rowspan = int(rs_m.group(1)) if rs_m else 1
            text = re.sub(r"<[^>]+>", "", raw_text)
            text = re.sub(r"&[a-zA-Z#\d]+;", " ", text)
            text = re.sub(r"\s+", " ", text).strip()
            for _ in range(colspan):
                row[col] = text
                if rowspan > 1:
                    pending[col] = [rowspan - 1, text]
                col += 1
                col = _place_pending(col)
        max_cols = max(max_cols, col)
        grid_rows.append(row)
    return [[row.get(c, "") for c in range(max_cols)] for row in grid_rows]


_TOTAL_LABELS = {"합계", "합 계", "소계", "계"}
_UNIT_MULTIPLIER = {"억원": 1e8, "백만원": 1e6, "천원": 1e3, "원": 1.0}


def _detect_unit(section_text: str) -> float:
    m = re.search(r"단위\s*[:：]\s*([^)<]+)", section_text)
    label = (m.group(1) if m else "").strip()
    for key, mul in _UNIT_MULTIPLIER.items():
        if key in label:
            return mul
    return 1.0  # 기본값: 원 (또는 단위 미기재 시 하위 로직에서 규모로 판단)


def _to_number(text: str) -> float | None:
    t = text.replace(",", "").strip()
    if t in ("", "-", "―", "—"):
        return 0.0
    # "44,293,105(98.20%)"처럼 금액 뒤에 비중이 괄호로 붙는 표기 — 괄호 앞 금액만 사용
    m = re.match(r"^(-?\d+(?:\.\d+)?)\(.*\)$", t)
    if m:
        t = m.group(1)
    try:
        return float(t)
    except ValueError:
        return None


_NON_PRODUCT_LABELS = {
    "합계", "총계", "총합계",
}


def is_non_product_label(value: str) -> bool:
    """제품 매출 표에서 품목으로 저장하면 안 되는 집계/분류 라벨."""
    normalized = value.replace(" ", "")
    return normalized in _NON_PRODUCT_LABELS


_AGGREGATE_LABELS = {
    "계", "소계", "합계", "총계", "총매출액",
    # DART uses these as complete captions for a grand total.  They are
    # label-level variants, not substring matching, so product names such as
    # ``HELLOGENE TOTAL OMICS`` remain valid items.
    "총합계", "단순합계", "매출총계", "매출합계", "매출액계",
    "연결기준합계", "부문계", "총매출실적", "총매출합계", "매출총합계",
    "매출실적", "순매출액", "전체합계", "전체", "매출계", "매출총액",
    "부분합계", "전체매출", "합계금액",
    "total", "subtotal", "sub-total", "grandtotal",
}


def _is_aggregate_label(value: str) -> bool:
    """Return True only for a complete aggregate caption, not a product name."""
    raw = str(value or "").strip()
    # Parenthesized footnote text is an annotation on the caption, e.g.
    # ``합 계 (주1)``; remove it before exact label comparison.  Do not use
    # substring matching, which would incorrectly remove product names.
    caption = re.sub(r"\([^)]*\)", "", raw)
    caption = re.sub(r"\([^)]*$", "", caption)
    normalized = re.sub(r"[\s\W_]+", "", caption)
    if normalized in _AGGREGATE_LABELS or normalized.lower() in _AGGREGATE_LABELS:
        return True
    # ``소계(제품)`` / ``소계, 제품`` are captions; a product containing
    # ``합계`` or TOTAL is not an aggregate merely because the substring occurs.
    return bool(re.match(r"^소계(?:\(|$)", raw.replace(" ", "")))


def _is_adjustment_label(value: str) -> bool:
    """Rows for consolidation adjustments are not product mix items."""
    normalized = re.sub(r"\s+", "", str(value or ""))
    return "연결조정전" in normalized or "연결조정후" in normalized or "기타조정" in normalized


def is_non_product_category(value: str) -> bool:
    """매출유형(category)에서만 제외할 전체 합계 라벨.

    ``제품``·``상품``은 category로 정상적인 매출유형이므로 이 함수에
    포함하지 않는다.
    """
    return value.replace(" ", "") in _NON_PRODUCT_LABELS


def extract_product_mix(doc_text: str) -> tuple[list[dict], str, float]:
    """
    반환: (품목별 레코드 리스트, rcept 내 매출실적 섹션 발견 여부 문자열, 감지된 단위 배수)
    레코드: {"category": str, "product_name": str, "revenue": float(연도별 가장 최근 컬럼, 단위 반영 전 원문 숫자)}
    """
    idxs = [m.start() for m in re.finditer(r"매출\s*및\s*수주상황", doc_text)]
    if not idxs:
        return [], "section_not_found", 1.0

    # DART 원문은 각 최상위 항목을 <SECTION-2>...</SECTION-2>로 감싸므로 이걸 경계로 쓰면
    # "나." 같은 텍스트 패턴에 의존하지 않고 정확한 절 범위를 잡을 수 있다(번호 표기가
    # "나.)"/"나)"/생략 등으로 회사마다 달라 텍스트 매칭은 신뢰할 수 없음).
    # 실패 시(구조가 다른 문서) 예전 방식(고정폭 35000자)으로 폴백.
    for idx in reversed(idxs):
        sec_start = doc_text.rfind("<SECTION-2", 0, idx)
        sec_end = doc_text.find("<SECTION-2", idx + 10)
        if sec_start >= 0 and sec_end > idx:
            section = doc_text[idx:sec_end]
        else:
            section = doc_text[idx: idx + 35000]
        tables = re.findall(r"<TABLE\b.*?</TABLE>", section, re.S | re.I)
        if not tables:
            continue

        # "매출 실적" 표 선택: 1순위 "품목"/"매출유형"/"사업부문" 헤더, 2순위(없을 때만)
        # "구분"류 일반 라벨 — 단, 사업분야 무관 표(재무위험/통화/충당금 등)가 같은 절에
        # 섞여 있는 경우가 많아 알려진 잡음 헤더는 명시적으로 제외한다(세그먼트 노트 외
        # 표는 대부분 "구분" 하나만 헤더에 쓰고 실제 항목행에 숫자 다수 컬럼을 가짐).
        _NOISE_HEADER_WORDS = (
            "계정과목", "과목", "당기말", "전기말", "통화", "회사명", "매출처", "계약상대방",
            "변동일자", "평가일", "연구과제", "주권상장", "중소기업", "세후이익", "자본에대한영향",
            "기대손실률", "장부금액", "손실충당금", "연체", "위험",
        )
        target_grid = None
        target_idx = None
        fallback_grid = None
        fallback_idx = None
        for ti, t in enumerate(tables):
            grid = parse_html_table_grid(t)
            if len(grid) < 2:
                continue
            header_join = " ".join(grid[0])
            header_join_n = header_join.replace(" ", "")
            if (
                "품목" in header_join_n or "매출유형" in header_join_n
                or "사업부문" in header_join_n or "사업구분" in header_join_n or "사업부분" in header_join_n
                or "보고부문" in header_join_n or "재화및용역" in header_join_n
            ) and len(grid[0]) >= 2:
                target_grid = grid
                target_idx = ti
                break
            if (
                fallback_grid is None
                and grid[0]
                and grid[0][0].replace(" ", "") == "구분"
                and not any(w in header_join_n for w in _NOISE_HEADER_WORDS)
            ):
                fallback_grid = grid
                fallback_idx = ti
        if target_grid is None:
            target_grid, target_idx = fallback_grid, fallback_idx
        if target_grid is None:
            continue

        # 단위 표기는 ①대상 표 바로 앞의 별도 표(가장 흔한 패턴), ②대상 표 헤더 자체,
        # ③표 앞의 캡션 문단(예: "1) 매출 실적 (단위: 억원)" 처럼 표가 아니라 <P> 텍스트로만
        # 표시되는 경우) 순으로 찾는다. section 앞부분(다른 표의 단위)을 잘못 줍지 않도록
        # "대상 표 바로 앞"으로 범위를 한정한다.
        unit_mul = 1.0
        if target_idx is not None and target_idx > 0:
            prev_text = " ".join(cell for row in parse_html_table_grid(tables[target_idx - 1]) for cell in row)
            unit_mul = _detect_unit(prev_text)
        if unit_mul == 1.0:
            unit_mul = _detect_unit(" ".join(target_grid[0]))
        if unit_mul == 1.0:
            table_html = tables[target_idx]
            pos = section.find(table_html)
            if pos > 0:
                unit_mul = _detect_unit(section[max(0, pos - 500): pos])

        data_rows = target_grid[1:] if target_grid else []

        def _norm(s: str) -> str:
            return s.replace(" ", "")

        # "수출"/"내수"는 수출입 구분표에서만 등장하는 토큰이라 형식 판별에 안전하게 쓸 수 있음
        # ("소계"/"합계"는 단순 형식의 총계행에도 나타나므로 판별 기준에서 제외)
        has_type_col = any(
            any(_norm(cell) in ("수출", "내수") for cell in row) for row in data_rows
        )
        _TYPE_TOKENS = ("수출", "내수", "국내", "소계", "합계", "계", "총계")

        # 1차: 행을 (라벨컬럼들, 유형라벨 또는 None) → 값 으로 그룹화.
        # 같은 품목이 수출/내수/소계 3줄로 나뉘어 있으면 "소계"(또는 합계/계) 행을 우선 채택하고,
        # 수출만 있거나 내수만 있는 등 유형행이 단 하나뿐이면(예: 국내영업만 하는 회사) 그 값을 그대로 채택한다.
        groups: dict[tuple, dict] = {}
        group_order: list[tuple] = []
        for row in data_rows:
            vals = []
            ci = len(row) - 1
            while ci >= 0:
                cell = row[ci]
                if cell.rstrip().endswith("%"):
                    # 금액 옆에 나란히 붙는 "비중(%)" 컬럼 — 라벨은 아니지만 값으로도 쓰지 않고 건너뜀
                    ci -= 1
                    continue
                # 빈 문자열은 _to_number가 0으로 처리하므로 여기서 걸러지지 않음 —
                # 맨 끝 "비고" 등 항상 빈 컬럼이 있어도 실제 값 컬럼까지 스캔이 이어진다.
                if _to_number(cell) is None:
                    break
                vals.insert(0, cell)
                ci -= 1
            if not vals or ci < 0:
                continue
            val = _to_number(vals[0])  # 값 컬럼 중 첫번째 = 최신 연도
            if val is None:
                continue

            last_label_norm = _norm(row[ci])
            if has_type_col and last_label_norm in _TYPE_TOKENS:
                type_key = last_label_norm
                label_cols = tuple(c for c in row[:ci] if c)
            else:
                type_key = "_single"
                label_cols = tuple(c for c in row[: ci + 1] if c)
            if not label_cols:
                continue

            if label_cols not in groups:
                groups[label_cols] = {}
                group_order.append(label_cols)
            groups[label_cols][type_key] = val

        item_rows: list[dict] = []
        # 제품명이 아닌 집계·지역·판매방식 라벨은 동종기업 비교의 품목으로
        # 노출하면 안 된다. 표의 헤더/중간 합계가 품목 열로 반복되는 형식이
        # 있어 품목(product) 열에서 fail-closed로 제외한다. ``제품``·``상품``
        # 은 category(매출유형)로 정상적인 값이므로 category에는 별도 좁은
        # 합계 필터만 적용한다.
        cat_agg: dict[str, float] = {}
        for label_cols in group_order:
            type_map = groups[label_cols]
            category = label_cols[0]
            if _is_aggregate_label(category) or _is_adjustment_label(category):
                if _is_aggregate_label(category):
                    cat_agg[category] = sum(type_map.values())
                continue
            # DART frequently emits a multi-level label such as
            # ``지주사업 / 합계`` or ``제품 / 소계``.  The old code treated
            # the suffix as a product name, which made subtotal rows look like
            # products and could make a C6-balanced subtotal replace detail
            # rows.  Any aggregate token after the first label makes this a
            # category subtotal; keep it only as a fallback when no detail rows
            # exist for that category.
            if _is_adjustment_label(" ".join(label_cols)):
                continue
            if len(label_cols) > 1 and any(_is_aggregate_label(part) for part in label_cols[1:]):
                if len(type_map) == 1:
                    cat_agg[category] = next(iter(type_map.values()))
                elif "소계" in type_map or "합계" in type_map or "계" in type_map:
                    cat_agg[category] = type_map.get("소계", type_map.get("합계", type_map.get("계")))
                else:
                    cat_agg[category] = sum(type_map.values())
                continue
            if len(label_cols) >= 3:
                # 3단 이상 계층(예: 사업부문>매출유형>품목)은 품목명만 쓰면 서로 다른 매출유형의
                # 품목명이 같아 (category,product) 키가 충돌 → DB UNIQUE 제약에 의해 한쪽이
                # 덮어써져 사라지는 사고가 났음(예: 008350 "제품반제품/AL샷시외" vs
                # "상품/AL샷시외"). 중간 라벨을 품목명에 포함시켜 유일하게 만든다.
                product = " ".join(label_cols[1:])
            elif len(label_cols) == 2:
                product = label_cols[-1]
            else:
                product = label_cols[0]
            cat_n, prod_n = _norm(category), _norm(product)
            # A bare aggregate label is itself a total row, not a category
            # that can be emitted by the subtotal fallback.
            if _is_aggregate_label(category):
                continue
            if cat_n in ("합계", "총계") or prod_n in ("합계", "총계"):
                continue  # 전체 합계 그룹 제외

            if len(type_map) == 1:
                val = next(iter(type_map.values()))  # 유형행이 하나뿐이면 그대로 채택(예: 내수만 있는 회사)
            elif "소계" in type_map or "합계" in type_map or "계" in type_map:
                val = type_map.get("소계", type_map.get("합계", type_map.get("계")))
            else:
                # 수출/내수(/국내) 여러 유형만 있고 합산행이 없는 표가 흔함 — 직접 합산해서 사용
                val = sum(type_map.values())

            if val < 0:
                continue  # 내부거래 제거 등 조정행(음수)은 개별 품목이 아니므로 제외
            if prod_n in ("계", "소계") or prod_n == cat_n + "계":
                cat_agg[category] = val  # 사업부문(또는 유형) 소계 — 세부품목 있으면 버림
                continue
            item_rows.append({"category": category, "product_name": product, "revenue": val})

        # DART sometimes emits a regional/type subtotal beside its leaf rows,
        # e.g. ``내수`` together with ``내수 제품`` and ``내수 상품``.  Keep
        # the subtotal only when it cannot be reconstructed from those leaves;
        # otherwise it double-counts the same category.
        subtotal_prefixes = {"내수", "수출", "국내", "해외", "제품", "상품", "용역"}
        drop_subtotal_indexes: set[int] = set()
        for idx, candidate in enumerate(item_rows):
            prefix = _norm(candidate["product_name"])
            if prefix not in subtotal_prefixes:
                continue
            details = [
                row["revenue"] or 0
                for j, row in enumerate(item_rows)
                if j != idx
                and _norm(row["category"]) == _norm(candidate["category"])
                and _norm(row["product_name"]).startswith(prefix)
                and _norm(row["product_name"]) != prefix
            ]
            if details:
                detail_total = sum(details)
                subtotal = candidate["revenue"] or 0
                if abs(subtotal - detail_total) <= max(1.0, abs(detail_total) * 0.005):
                    drop_subtotal_indexes.add(idx)
        if drop_subtotal_indexes:
            item_rows = [
                row for idx, row in enumerate(item_rows)
                if idx not in drop_subtotal_indexes
            ]

        # Some tables encode the top-level subtotal as category == product
        # (for example ``영업수익`` or ``계속손익``) while also listing the
        # component categories.  Remove it only when its amount reconciles to
        # the sum of those other categories.
        drop_top_level_indexes: set[int] = set()
        top_level_total_labels = {"영업수익", "계속손익", "연결합계", "부문별합계", "총매출액", "중단영업사업"}
        for idx, candidate in enumerate(item_rows):
            if _norm(candidate["category"]) != _norm(candidate["product_name"]):
                continue
            if _norm(candidate["category"]) not in top_level_total_labels:
                continue
            other_values = [
                row["revenue"] or 0
                for j, row in enumerate(item_rows)
                if j != idx
                and _norm(row["category"]) != _norm(candidate["category"])
                and (row["revenue"] or 0) > 0
            ]
            if other_values:
                other_total = sum(other_values)
                if abs((candidate["revenue"] or 0) - other_total) <= max(1.0, abs(other_total) * 0.005):
                    drop_top_level_indexes.add(idx)
        if drop_top_level_indexes:
            item_rows = [
                row for idx, row in enumerate(item_rows)
                if idx not in drop_top_level_indexes
            ]

        # Per-category subtotal fallback: a category with no leaf item keeps
        # its subtotal even when other categories have details. A table-level
        # aggregate is omitted once any category/detail value exists.
        item_categories = {_norm(r["category"]) for r in item_rows}
        non_total_categories = {
            _norm(cat) for cat in cat_agg if not _is_aggregate_label(cat)
        } | item_categories
        for cat, val in cat_agg.items():
            if _norm(cat) in item_categories:
                continue
            if non_total_categories and _is_aggregate_label(cat):
                continue
            item_rows.append({"category": cat, "product_name": cat, "revenue": val})

        # If a category has only zero/empty leaf values, its useful amount can
        # live in the subtotal row.  Preserve that subtotal as a fallback.
        item_categories = {_norm(r["category"]) for r in item_rows}
        for cat, val in cat_agg.items():
            cat_rows = [r for r in item_rows if _norm(r["category"]) == _norm(cat)]
            if cat_rows and all(not (r.get("revenue") or 0) for r in cat_rows):
                if not any(_norm(r["product_name"]) == _norm(cat) for r in cat_rows):
                    item_rows.append({"category": cat, "product_name": cat, "revenue": val})

        # A type/region subtotal (내수·수출·국내·제품·상품 등) is valid in a
        # one-label table, but must not be added alongside its detailed rows.
        category_counts = collections.Counter(_norm(r["category"]) for r in item_rows)
        item_rows = [
            r for r in item_rows
            if not (
                category_counts[_norm(r["category"])] > 1
                and _norm(r["category"]) == _norm(r["product_name"])
                and (r.get("revenue") or 0) > 0
                and any(
                    _norm(other["category"]) == _norm(r["category"])
                    and _norm(other["product_name"]) != _norm(r["product_name"])
                    and (other.get("revenue") or 0) > 0
                    for other in item_rows
                )
            )
        ]

        # The fallback above can reintroduce a top-level subtotal after the
        # first reconciliation pass. Reconcile once more at the final row set.
        final_drop = set()
        for idx, candidate in enumerate(item_rows):
            if _norm(candidate["category"]) != _norm(candidate["product_name"]):
                continue
            if _norm(candidate["category"]) not in top_level_total_labels:
                continue
            other_total = sum(
                (row["revenue"] or 0) for j, row in enumerate(item_rows)
                if j != idx and _norm(row["category"]) != _norm(candidate["category"])
            )
            if other_total > 0 and abs((candidate["revenue"] or 0) - other_total) <= max(1.0, abs(other_total) * 0.005):
                final_drop.add(idx)
        if final_drop:
            item_rows = [row for idx, row in enumerate(item_rows) if idx not in final_drop]

        # Do not delete a parsed row based only on a numeric coincidence. A
        # row can be a legitimate category/type split (including financial
        # tables where two different views happen to sum to the same amount).
        # Stock-year C6 is the decision grain; the reparse audit reports a
        # possible double-total and holds that stock-year without mutating the
        # parsed rows.

        if item_rows:
            status = "ok_detailed" if has_type_col else "ok_simple"
            return item_rows, status, unit_mul
        # 이 섹션 후보에서 못 찾았으면 다음 후보(다른 idx)로 계속 탐색

    return [], "table_not_matched", 1.0


def extract_year_from_report_nm(report_nm: str) -> int | None:
    m = re.search(r"\((\d{4})\.\d{1,2}\)", report_nm)
    return int(m.group(1)) if m else None


def collect_one(stock_code: str, corp_code: str) -> bool:
    found = find_latest_annual_rcept(corp_code)
    if not found:
        log.warning("%s: 사업보고서 rcept_no 못 찾음", stock_code)
        return False
    rcept_no, report_nm = found
    year = extract_year_from_report_nm(report_nm)
    if not year:
        log.warning("%s: 연도 파싱 실패 (%s)", stock_code, report_nm)
        return False

    doc = download_document(rcept_no)
    if not doc:
        log.warning("%s: 문서 다운로드 실패 (rcept=%s)", stock_code, rcept_no)
        return False

    records, status, unit_mul = extract_product_mix(doc)
    if not records:
        log.warning("%s: 매출구성 표 파싱 실패 (%s)", stock_code, status)
        return False

    for r in records:
        r["revenue_krw"] = r["revenue"] * unit_mul

    total_krw = sum(r["revenue_krw"] for r in records) or 0.0
    if total_krw <= 0:
        log.warning("%s: 합계 0원, 저장 스킵", stock_code)
        return False

    conn = _get_conn()
    with conn:
        conn.execute(
            "DELETE FROM company_product_mix WHERE stock_code=? AND year=?",
            (stock_code, year),
        )
        for r in records:
            pct = round(r["revenue_krw"] / total_krw * 100, 2)
            conn.execute(
                """INSERT OR REPLACE INTO company_product_mix
                   (stock_code, year, category, product_name, revenue_krw, revenue_pct, rcept_no, source)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (stock_code, year, r["category"], r["product_name"], r["revenue_krw"], pct, rcept_no, "dart_report_text"),
            )
    conn.close()
    log.info("%s: %d개 품목 저장 (연도=%d, 합계=%.0f원, %s)", stock_code, len(records), year, total_krw, status)
    return True


def _load_universe_codes() -> list[str]:
    """KOSPI/KOSDAQ 6자리 종목코드 전체 (시가총액 큰 순 — 대형주부터 확인 가능하도록)"""
    conn = _get_conn()
    rows = conn.execute("""
        SELECT stock_code FROM stock_universe
        WHERE market IN ('유가증권','코스닥','KOSPI','KOSDAQ')
          AND LENGTH(stock_code)=6
        ORDER BY market_cap DESC
    """).fetchall()
    conn.close()
    return [str(r[0]).upper() for r in rows
            if r and re.fullmatch(r"[0-9A-Z]{6}", str(r[0] or "").upper())]


def _load_progress() -> dict:
    if PROG_PATH.exists():
        try:
            return json.loads(PROG_PATH.read_text())
        except Exception:
            pass
    return {"done": [], "failed": {}}


def _save_progress(prog: dict) -> None:
    PROG_PATH.write_text(json.dumps(prog, ensure_ascii=False, indent=2))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--audit-input", help="읽기 전용 제품매출 구성 JSON fixture를 감사하고 JSONL로 출력")
    ap.add_argument("--codes", help="쉼표구분 종목코드 (지정 시 --all 무시)")
    ap.add_argument("--all", action="store_true", help="KOSPI/KOSDAQ 전종목 배치 수집")
    ap.add_argument("--resume", action="store_true", help="체크포인트(%s) 기준 이미 완료/이미 DB에 있는 종목 건너뜀" % PROG_PATH)
    ap.add_argument("--force", action="store_true", help="이미 company_product_mix에 있어도 재수집")
    ap.add_argument("--limit", type=int, default=0, help="샘플 검증용 상한 개수")
    ap.add_argument("--sleep", type=float, default=0.4, help="종목 간 딜레이(초), DART 부하 방지")
    args = ap.parse_args()

    if args.audit_input:
        from product_mix_audit import audit
        payload = json.loads(Path(args.audit_input).read_text(encoding="utf-8"))
        for result in audit(payload):
            print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return

    if args.codes:
        codes = [c.strip() for c in args.codes.split(",") if c.strip()]
    elif args.all:
        codes = _load_universe_codes()
    else:
        ap.error("--codes 또는 --all 중 하나는 지정해야 합니다")
        return

    if args.limit:
        codes = codes[: args.limit]

    already_in_db: set[str] = set()
    if not args.force:
        conn = _get_conn()
        already_in_db = {r[0] for r in conn.execute("SELECT DISTINCT stock_code FROM company_product_mix").fetchall()}
        conn.close()

    prog = _load_progress() if args.resume else {"done": [], "failed": {}}
    done_set = set(prog.get("done", []))
    failed_map: dict = prog.get("failed", {})

    corp_map = load_corp_map(codes)
    log.info("대상 %d종목, corp_code 매핑 %d건", len(codes), len(corp_map))

    stats = {"ok": 0, "skip": 0, "fail": 0, "no_corp": 0}
    for idx, code in enumerate(codes):
        if code in done_set or (not args.force and code in already_in_db):
            stats["skip"] += 1
            continue
        cc = corp_map.get(code)
        if not cc:
            stats["no_corp"] += 1
            failed_map[code] = "corp_code 매핑 없음"
            continue
        try:
            ok = collect_one(code, cc)
            if ok:
                stats["ok"] += 1
                done_set.add(code)
                failed_map.pop(code, None)
            else:
                stats["fail"] += 1
                failed_map[code] = "파싱/다운로드 실패 (로그 참조)"
        except Exception as e:
            log.exception("%s: 수집 실패 - %s", code, e)
            stats["fail"] += 1
            failed_map[code] = str(e)

        if (idx + 1) % 25 == 0:
            log.info("진행 %d/%d — ok=%d skip=%d fail=%d no_corp=%d",
                      idx + 1, len(codes), stats["ok"], stats["skip"], stats["fail"], stats["no_corp"])
            prog["done"] = sorted(done_set)
            prog["failed"] = failed_map
            _save_progress(prog)

        if len(_exhausted) >= len(KEYS) and KEYS:
            log.error("DART API 키 전체 소진 — 중단 (진행상황 저장됨, 나중에 --resume 으로 재개)")
            break

        time.sleep(args.sleep)

    prog["done"] = sorted(done_set)
    prog["failed"] = failed_map
    _save_progress(prog)
    log.info("완료: ok=%d skip=%d fail=%d no_corp=%d (체크포인트: %s) — 키 소진 %d/%d",
              stats["ok"], stats["skip"], stats["fail"], stats["no_corp"], PROG_PATH,
              len(_exhausted), len(KEYS))


if __name__ == "__main__":
    main()

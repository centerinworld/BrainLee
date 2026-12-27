"""C14 감가상각 계정 판정 규칙의 단일 구현.

현금흐름 조정 행에서 유형·사용권·투자부동산·운휴자산 상각을 포함하고,
무형·대손·상각후원가 등은 제외한다. 적용기와 검증기가 서로 다른 계정
집합을 사용해 정확도 지표가 왜곡되지 않도록 이 모듈만 사용한다.
"""
from __future__ import annotations

import re

DEP_ASSET_KEYWORDS = ("사용권", "투자부동산", "유형자산", "운휴자산")
DEP_EXCLUDE_RE = re.compile(r"무형|대손|상각후원가|계약원가|이연|선급")


def is_depreciation_account(name: object) -> bool:
    label = re.sub(r"\s", "", str(name or ""))
    if not label or DEP_EXCLUDE_RE.search(label):
        return False
    return "감가상각" in label or (
        "상각" in label and any(key in label for key in DEP_ASSET_KEYWORDS)
    )


def depreciation_values(rows, value_getter):
    """Return absolute numeric values for C14-qualified rows.

    ``value_getter`` may raise (e.g. ``float("-")`` on an empty/placeholder cell) —
    such rows are skipped rather than propagating, matching every caller's prior
    per-row try/except (2026-10-22: a caller without its own guard crashed main()
    on a blank column value, so the tolerance now lives here once)."""
    values = []
    for row in rows or []:
        if not is_depreciation_account(row.get("account_nm")):
            continue
        try:
            value = value_getter(row)
        except (TypeError, ValueError):
            continue
        if value is not None:
            values.append(abs(float(value)))
    return values

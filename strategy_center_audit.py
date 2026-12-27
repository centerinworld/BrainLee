"""Pure classification for Strategy Center revalidation audits.

The audit deliberately separates a weak strategy from a result that cannot be
used yet because its data or execution method is not comparable.  This keeps
historical experiments visible without silently promoting invalid returns.
"""
from __future__ import annotations


# These strategies had a documented engine/data repair after an earlier result
# was produced.  They deserve a fresh run, but the old number is not restored
# until the repaired run passes the same gates as the selected matrix.
ENGINE_REVALIDATION_CANDIDATES = {
    "deep_recovery": "position-capacity missing-price guard was repaired",
    "low_base_breakout": "tradable-interval gate was repaired",
    "v12": "selection-order/corporate-action handling was revised",
    "se_momentum": "CFS/OFS ordering and duplicate-row handling was repaired",
}


def _has_current_universe(row: dict) -> bool:
    cap = str(row.get("market_cap_mode") or "").lower()
    universe = str(row.get("universe_version") or "").lower()
    return cap in {"current", "not_applicable"} or "current" in universe


def classify_audit_row(row: dict) -> dict:
    """Return a fail-closed, user-facing audit classification for one strategy."""
    avg = row.get("average_return_pct")
    positive = int(row.get("positive_periods") or 0)
    if avg is not None and float(avg) >= 15 and positive >= 4:
        performance = {"status": "promising", "label": "성과 유망", "reason": f"6구간 평균 {float(avg):.2f}% / 양수 구간 {positive}/6"}
    elif avg is not None and (float(avg) < 0 or positive < 3):
        performance = {"status": "weak", "label": "성과 약세", "reason": f"6구간 평균 {float(avg):.2f}% / 양수 구간 {positive}/6"}
    else:
        performance = {"status": "mixed", "label": "성과 혼합", "reason": f"6구간 평균 {float(avg):.2f}% / 양수 구간 {positive}/6" if avg is not None else "성과 자료 부족"}

    failed_artifacts = set(row.get("failed_artifacts") or [])
    pit_issue = _has_current_universe(row) or bool(
        failed_artifacts.intersection({"point_in_time_coverage", "universe_integrity"})
    )
    data_issue = pit_issue or bool(
        failed_artifacts.intersection({
            "price_integrity", "survivorship_integrity", "data_availability",
            "execution_contract", "forward_validation",
        })
    )
    reproducibility = str(row.get("reproducibility_status") or "not_checked")
    if reproducibility != "passed":
        data_issue = True

    key = str(row.get("strategy") or "")
    if key in ENGINE_REVALIDATION_CANDIDATES:
        return {
            "status": "revalidate_after_repair",
            "label": "수정 후 재검증 후보",
            "performance": performance,
            "reason": ENGINE_REVALIDATION_CANDIDATES[key],
            "action": "조정가격·PIT 유니버스·동일 체결규칙으로 6구간 재실행 후 교체",
        }
    if data_issue:
        reasons = []
        if pit_issue:
            reasons.append("PIT 유니버스 미충족")
        if failed_artifacts:
            reasons.append("검증 아티팩트 실패: " + ", ".join(sorted(failed_artifacts)))
        if reproducibility != "passed":
            reasons.append("동일 지문 재현성 미확인")
        return {
            "status": "blocked_by_methodology",
            "label": "방법론 재검증 필요",
            "performance": performance,
            "reason": "; ".join(reasons) or "실행 명세와 데이터 시점 검증 필요",
            "action": "과거 수익률을 채택 근거로 사용하지 말고 표준 재검증 큐로 이동",
        }

    if avg is not None and (float(avg) < 0 or positive < 3):
        return {
            "status": "strategy_weak",
            "label": "전략 자체 약세",
            "performance": performance,
            "reason": f"6구간 평균 {float(avg):.2f}% / 양수 구간 {positive}/6",
            "action": "재검증보다 규칙 개선 실험 대상으로 유지",
        }
    return {
        "status": "no_revalidation_blocker",
        "label": "현재 감사상 차단 없음",
        "performance": performance,
        "reason": "방법론·재현성 감사에서 별도 차단 사유 없음",
        "action": "전방검증과 실행 어댑터 검증을 계속 진행",
    }


def summarize_audit(rows: list[dict]) -> dict:
    """Add classifications and aggregate counts without mutating the input."""
    items = []
    counts = {}
    for row in rows:
        item = dict(row)
        audit = classify_audit_row(item)
        item["audit"] = audit
        counts[audit["status"]] = counts.get(audit["status"], 0) + 1
        items.append(item)
    return {
        "strategy_count": len(items),
        "counts": counts,
        "promising_but_blocked": [
            item["strategy"] for item in items
            if item["audit"]["status"] == "blocked_by_methodology"
            and item["audit"]["performance"]["status"] == "promising"
        ],
        "items": items,
        "policy": "데이터·방법론 차단 전략의 과거 수익률은 자동 복권하지 않음",
    }

# 외화 FnGuide 판정 규칙 제안 — 2026-10-28

승인 참조: `user_policy_20261028_fx_fnguide_match`
상태: 검토 전, 활성 반영 금지

## 현재 동작

`scripts/review/build_field_verification_20261003.py:65-68`의 `close_fg()`는 모든 종목에 절대 200만원 기준을 적용한다. 외화 종목은 별도 `close_fx()`로 최대 1%를 적용하지만 FnGuide 일치 판정과 분리되어 있다.

## 제안 동작

외화 종목의 각 칸에 대해 다음 순서로 계산한다.

```python
def close_fx_fnguide(db, fg, expected):
    if db is None or fg is None:
        return False
    if abs(db - fg) <= max(2_000_000, abs(fg) * 0.005):
        return True                 # FnGuide 일치: 확정
    return abs(db - expected) <= max(2_000_000, abs(expected) * 0.01)
```

재측정 결과에는 다음을 함께 기록한다.

- `confirm_rate_before`: 기존 절대 200만원 판정
- `confirm_rate_after`: 외화 FnGuide 200만원/0.5% 우선 후 FX 1% 판정
- 외화 칸 수, 전후 확정 변화 칸 수

기본 실행 경로와 현재 `close_fg()` 동작은 변경하지 않았다. Claude 검토와 별도 승인 후 선택 플래그 또는 새 측정 run으로 연결한다.

# 작업 트리 정리 계획 — 인벤토리 완성

- 현재 항목: 121개
- 커밋·삭제·ignore·DB·launchctl 변경: 없음
- 상세: `research_outputs/worktree_inventory_20261025.json`

## 자체 검사

- 텍스트 파일을 바이너리로 표시: 0건
- 자리채움 summary 문구: 0건
- owner_guess가 묶음명만인 항목: 0건
- 핵심 5개 파일 hunks 필드: 기록
- unknown 항목별 사유: 기록

## 묶음 상태

| 묶음 | 파일 수 | 담당 추정 | 상태 |
|---|---:|---|---|
| A | 19 | 에너지·체리·트릴리온 리서치 세션 | owner_unknown |
| B | 10 | 가격/KRX 검증 세션 | owner_unknown |
| C | 15 | 전략 재현성·가상매매 세션 | owner_unknown |
| D | 6 | ROE 수리 배치 | owner_unknown |
| E | 12 | 재무 기준·데이터 계약 세션 | owner_unknown |
| F | 7 | 백테스트·전략센터 세션 | owner_unknown |
| G | 17 | 운영·스케줄러 세션 | owner_unknown |
| H | 2 | launchd 운영 세션 | owner_unknown |
| I | 7 | 미확정 담당 | owner_unknown |
| J | 2 | 제품 파서·A6 검증 세션 | ready |
| P12_SAFETY | 4 | P12 안전 스크립트 정리 | ready |
| GITIGNORE | 5 | 미확정 담당 | ready |
| TEST | 4 | 미확정 담당 | owner_unknown |
| unknown | 11 | 미확정 담당 | owner_unknown |

## unknown 목록 및 사유

- `frontend/src/App.jsx`: 파일 경로·내용만으로 A~J 확정 불가
- `frontend/src/apiToken.js`: 파일 경로·내용만으로 A~J 확정 불가
- `frontend/src/hub/modules.js`: 파일 경로·내용만으로 A~J 확정 불가
- `main.py`: 파일 경로·내용만으로 A~J 확정 불가
- `scripts/forensics_ops_failures_20261011.py`: 파일 경로·내용만으로 A~J 확정 불가
- `scripts/review/audit_backlog_v4_confidence_zero_20261020.py`: 파일 경로·내용만으로 A~J 확정 불가
- `scripts/review/parse_business_docs_20261005.py`: 파일 경로·내용만으로 A~J 확정 불가
- `scripts/review/parse_cf_adj_dep_from_doc_20261013.py`: 파일 경로·내용만으로 A~J 확정 불가
- `scripts/ops/audit_revalidation_integrity.py`: 파일 경로·내용만으로 A~J 확정 불가
- `scripts/ops/repair_sourcebook_sector_metadata_20261024.py`: 파일 경로·내용만으로 A~J 확정 불가
- `scripts/ops/verify_sourcebook_sector_metadata_20261024.py`: 파일 경로·내용만으로 A~J 확정 불가

## 동결 요청 대상

- 가상매매/paper_engine 세션
- C15·재무 검증 세션
- 제품 파서·A6 세션
- 에너지·체리·트릴리온 수집 세션
- cherry, theme/gems, ROE, FnGuide, ETF 관련 launchd 작업

## 첫 커밋 계획

1. `.gitignore` 후보와 P12 안전 스크립트 검토
2. 승인된 ready 묶음별 커밋
3. owner_unknown/test_fail 묶음은 사용자 결정 후 처리

## 테스트 실행 결과

- 전체 pytest: test collection 실패 4건. 공통 원인은 PostgreSQL 127.0.0.1 접속 권한/환경 오류입니다.
- npm run build: `runtime/package.json` 부재로 실행 불가.
- 제품 파서: 28 passed.
- 이 결과는 인벤토리 JSON의 bundle_test_status에 기록했습니다.

## 첫 세 커밋 실행안

1. `.gitignore`: `run/*.lock`, `logs_*.png` 추가. 명령: `git add .gitignore && git commit -m "ignore runtime locks and debug captures"`; 검증: `git status --short`.
2. P12 안전 스크립트 4개: 각 파일의 `--apply` 거부 코드 확인 후 `git add scripts/fix/... && git commit`; 검증: `venv/bin/python -m py_compile` 및 관련 pytest.
3. 독립 ready 묶음: 제품 파서·A6(J) 후보를 사용자 승인 후 `git add <정확한 파일 목록> && git commit`; 검증: `venv/bin/python -m pytest -q tests/test_product_mix_parser_labels.py`.

커밋은 동결과 사용자 승인이 끝난 뒤 실행합니다.

## 실행 결과 정정

- `cd frontend && npm run build`: 통과. 이전 `runtime/` 실행 실패는 위치 오류였다.
- PostgreSQL 읽기 전용 `SELECT 1`: 권한 상승 환경에서 통과.
- 첫 커밋: `.gitignore` 변경 `d015d05`.
- 두 번째 커밋: 실제 `--apply` 거부형 P12 스크립트 2개 `a5ebdaf`.
- 나머지 116개 변경은 보류한다.
- `fix_biz_segment_adj_label_20261017.py`와 `fix_s_oil_fy2025_segment_20261017.py`는 현재 DB 쓰기 경로가 있어 안전 스크립트 4개로 함께 커밋하지 않았다.

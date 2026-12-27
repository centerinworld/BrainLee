# AGI 상태 점검 — 2026-11-15

| 분류 | 개수 | 대상 |
|---|---:|---|
| done | 3 | AGI-00, D01, D03 |
| in-progress | 3 | AGI-02, AGI-03, AGI-06 |
| blocked-by-decision | 8 | AGI-01, AGI-09, D02, D04, D05, D06, D07, D08 |
| not-started | 4 | AGI-04, AGI-05, AGI-07, AGI-08 |

## 읽기 전용 확인

`routes/`, `agi/`, `collectors/`, `scripts/`, `tests/`를 grep으로 확인하고 `venv/bin/python`의 `connect_primary_db(readonly=True)`로 PostgreSQL을 SELECT했다. 코드 수정·DB 쓰기·수집·서비스 재시작·git commit은 하지 않았다.

- `agi_schema_migrations`: 0001~0005 적용
- `research_sources`: 14행, 모두 `scope=public_channel`, `store_original=metadata_only`
- `research_documents`: 11,546행
- `research_document_revisions`: 11,546행, `body_text` 비NULL 0행
- `ingestion_runs`: 29행, 모두 `success`
- `company_reports`: 47행
- `company_report_sections`: 1,857행

## 항목별 판정

| 항목 | 상태 | 확인된 근거 | 남은 일 / 결정 |
|---|---|---|---|
| AGI-00 | done | `docs/AGI_00_SYSTEM_BASELINE_20261010.md`; `routes/agi.py:155-210` | 기준선 변경 시 재검증 |
| AGI-01 | blocked-by-decision | 계약 문서; `agi/migrations/runner.py`; DB migration ledger | 계약 review·후속 DDL/운영 승인 |
| AGI-02 | in-progress | `agi/service.py:135-228`; `routes/agi.py:86-152`; 연구 수집 계약 테스트; DB 14/11,546/29 success | D07 전 본문·첨부 저장 전환 불가 |
| AGI-03 | in-progress | blog adapter/fetcher/listing 및 `tests/test_agi_blog_*.py` | 실제 블로그 대상·원천 응답 검증; D02 결정 |
| AGI-04 | not-started | `agi/service.py:94-100`에 첨부 바이트 해시/OCR이 범위 밖 | PDF/OCR·식별·근거·검색; D07 |
| AGI-05 | not-started | 관심도 전용 구현/테스트/DB 근거 없음 | 고정 분모·독립출처·서사변화 |
| AGI-06 | in-progress | `agi/company_report.py`; `routes/agi.py:214-265`; `CompanyReportsView.jsx`; refresh script; 관련 테스트; DB 47/1,857 | 투자포인트·리스크, 관리 화면 범위 |
| AGI-07 | not-started | 전용 4분면·통계 원장 근거 없음 | PIT·가격 품질·CFS/OFS·단위 처리; D03 재확인 |
| AGI-08 | not-started | 초안·검토·게시 이력 근거 없음 | 초안·출처·차트·게시 이력; D06 |
| AGI-09 | blocked-by-decision | `docs/AGI_09_OWNER_POLICY_LEDGER_CONTRACT_20261011.md`; 계약만 확인 | 계약 review·owner/Planner 2인 승인 |
| D01 | done | 2026-10-10 사용자 결정 및 설계 반영 | 없음 |
| D02 | blocked-by-decision | `agi/service.py:135-187` fail-closed; public_channel 14개 | 블로그 URL·과거 범위·개인 대화 정책 |
| D03 | done | refresh script가 `company_reports ∪ portfolio ∪ buy_candidates` 사용; DB reports 47 | 해외 비교·잠정 peer 재확인 |
| D04 | blocked-by-decision | 운용 제약 구현 근거 없음 | 운영 제약 수치 승인 |
| D05 | blocked-by-decision | AGI-17 전환 근거 없음 | L3/L4·중단/복구·자동재개 승인 |
| D06 | blocked-by-decision | 게시/알림 구현 근거 없음 | 게시·검토·알림 방식 승인 |
| D07 | blocked-by-decision | `metadata_only` 14개, body 0/11,546 | 저장·전송·보관·백업 예산 승인 |
| D08 | blocked-by-decision | AGI-11 연결 근거 없음 | 기관·서비스·저장·전송·공개 범위 |

## 후보·검증 판정

정정/승격 후보는 만들지 않았다. 허용된 테이블·필드에 대해 행별 `before/after`, 출처, `as_of`, `rcept_no` 또는 `krx_as_of`를 갖춘 검증 가능한 후보가 없으므로 `scripts/review/apply_cell_fixes.py`의 `candidate_hash()`/`validate_row()` 호출 대상이 없다. 부분합 맞추기, 외부 단일 출처 결정, 검증 불가 등록은 하지 않았다.

DONE: docs/Open_Items_AGI.md docs/OPEN_ITEMS.md docs/AGI_STATUS_20261115.md

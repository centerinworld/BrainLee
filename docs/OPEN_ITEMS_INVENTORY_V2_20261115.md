# Open Item 인벤토리 V2 (2026-11-15)

> 규칙: 날짜별 세션/변경 이력 줄은 OPEN에서 제외한다. 취소선·✅·‘종료/해결/완료’는 해결·종료, ‘철회/폐기/취소’는 폐기·철회로 분류한다. 같은 항목 ID·종목코드 또는 식별자 없는 핵심어 2개 이상이 겹치면 병합하며 원 출처 줄을 모두 보존한다. 승인·산출물·커밋은 제목/본문의 항목 ID·종목코드·핵심어가 실제 매칭될 때만 검토 근거로 연결한다. 자동 의미판정의 한계와 DB 접근 상태는 JSON에 기록한다.

생성기: `scripts/review/sessionAuto_inv2_20261115.py` · 병합 후 항목: **72**

## 최종 집계

|영역|상태|개수|
|---|---|---:|
|AGI|OPEN|3|
|AGI|해결·종료|2|
|가격·기업행위|OPEN|3|
|가격·기업행위|폐기·철회|1|
|가격·기업행위|해결·종료|5|
|문서|OPEN|12|
|문서|보류(사람 결정)|2|
|문서|보류(증거 부족)|2|
|문서|해결·종료|8|
|오케스트레이터·운영|OPEN|3|
|재무제표|OPEN|14|
|재무제표|보류(증거 부족)|5|
|재무제표|폐기·철회|1|
|재무제표|해결·종료|2|
|전략·백테스트|OPEN|5|
|전략·백테스트|보류(증거 부족)|1|
|전략·백테스트|해결·종료|3|

|검토 판정|개수|
|---|---:|
|not_reviewed_this_round|23|
|reviewed|49|

|영역|상태|검토 판정|개수|
|---|---|---|---:|
|AGI|OPEN|reviewed|3|
|AGI|해결·종료|reviewed|2|
|가격·기업행위|OPEN|not_reviewed_this_round|2|
|가격·기업행위|OPEN|reviewed|1|
|가격·기업행위|폐기·철회|not_reviewed_this_round|1|
|가격·기업행위|해결·종료|not_reviewed_this_round|2|
|가격·기업행위|해결·종료|reviewed|3|
|문서|OPEN|not_reviewed_this_round|7|
|문서|OPEN|reviewed|5|
|문서|보류(사람 결정)|not_reviewed_this_round|1|
|문서|보류(사람 결정)|reviewed|1|
|문서|보류(증거 부족)|reviewed|2|
|문서|해결·종료|not_reviewed_this_round|3|
|문서|해결·종료|reviewed|5|
|오케스트레이터·운영|OPEN|not_reviewed_this_round|1|
|오케스트레이터·운영|OPEN|reviewed|2|
|재무제표|OPEN|not_reviewed_this_round|3|
|재무제표|OPEN|reviewed|11|
|재무제표|보류(증거 부족)|not_reviewed_this_round|1|
|재무제표|보류(증거 부족)|reviewed|4|
|재무제표|폐기·철회|reviewed|1|
|재무제표|해결·종료|reviewed|2|
|전략·백테스트|OPEN|reviewed|5|
|전략·백테스트|보류(증거 부족)|reviewed|1|
|전략·백테스트|해결·종료|not_reviewed_this_round|2|
|전략·백테스트|해결·종료|reviewed|1|

## 이번 라운드 미검토 OPEN 우선순위 상위 30개

|순위|ID|영역|제목|원 출처|
|---:|---|---|---|---|
|1|INV2-0040|가격·기업행위|매일 수집 오염 점검|docs/OPEN_ITEMS.md:160|
|2|INV2-0056|가격·기업행위|C8 ① 원인 분리|docs/OPEN_ITEMS.md:318|
|3|INV2-0006|문서|다른 AI 재검토 절차|docs/OPEN_ITEMS.md:17|
|4|INV2-0007|문서|남은 미결 — 자동 라운드 담당 및 다음 행동|docs/OPEN_ITEMS.md:65|
|5|INV2-0016|문서|기타 열린 항목|docs/OPEN_ITEMS.md:85|
|6|INV2-0026|문서|무효 replay 정리|docs/OPEN_ITEMS.md:122|
|7|INV2-0044|문서|D5 메뉴 통합|docs/OPEN_ITEMS.md:250|
|8|INV2-0060|문서|대만·중국 수급·PMI|docs/OPEN_ITEMS.md:337|
|9|INV2-0070|문서|기존 항목|docs/Open_Items_AGI.md:97|
|10|INV2-0062|오케스트레이터·운영|hermes.md 09-25|docs/OPEN_ITEMS.md:348|
|11|INV2-0002|재무제표|B 원문 부족|docs/OPEN_ITEMS.md:8|
|12|INV2-0023|재무제표|D&A 보호표식 원천 추적 (2026-11-07)|docs/OPEN_ITEMS.md:110, docs/OPEN_ITEMS.md:111|
|13|INV2-0035|재무제표|D&A 04:00 적용 전환(C)|docs/OPEN_ITEMS.md:140, docs/OPEN_ITEMS.md:163|

## 병합 결과 및 근거 상태

- 병합 전 추출 행: **130**, 병합 후: **72**
- 승인 DB: `/Volumes/Realtek_NVME/stock_dashboard/agent_orchestrator/agent_bus.db` (읽기 전용), 상태: **접근 실패 — 근거 없음**
- 세션 산출물: **187개**, git 커밋: **53개**

DONE: docs/OPEN_ITEMS_INVENTORY_V2_20261115.md, research_outputs/sessionAuto_inv2_items_20261115.json, scripts/review/sessionAuto_inv2_20261115.py

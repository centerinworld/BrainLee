# ROE 정정 작업 독립 검토 기록

작성일: 2026-10-18

## 범위

연간 연결재무제표(CFS)의 ROE를 `순이익 / 평균(전기·당기 총자본) * 100`으로 계산하고, FnGuide Snapshot의 ROE와 일치하는 행만 정정 후보로 분리했다. FnGuide 값을 그대로 복사하지 않았으며, 계산 근거는 원장 및 canonical CFS 행에서 가져왔다.

이 문서는 **전체 ROE 완료 보고서가 아니다.** 원 계획의 `candidate_external_verification_required` 12,558건 중 최초 배치(20개 종목, 154행)를 대조해 52건만 적용한 1차 작업 기록이다. 나머지는 FnGuide 배치를 offset/limit으로 이어서 검증해야 한다.

## 검증 산출물

- 원 계산 계획: `research_outputs/valuation_reconciliation_20261018/roe_repair_plan_20261018_133008.csv`
- FnGuide 대조 결과: `research_outputs/valuation_reconciliation_20261018/roe_repair_plan_fnguide_20261018_133250.csv`
- 적용 후보: `research_outputs/valuation_reconciliation_20261018/roe_repair_candidates_20261018_133513.csv`
- 후보: 52건
- FnGuide 계산식 일치: 53건 중 52건 실제 정정, 1건은 이미 동일해 제외
- 후보별 canonical readback: 52/52
- 후보별 원장 `financial_data` readback: 52/52
- 전부 `CFS`, 연간, `quarter=0`

## 적용 결과

- 적용 스크립트: `scripts/review/apply_roe_repair_candidates_20261018.py`
- 적용 run_id: `roe_repair_20261018_6ce9c1c45eb0`
- 원장 갱신: 52건
- canonical 갱신: 52건
- 백업: `financial_roe_repair_backup_20261018`, 104행
- 감사 로그: `data_fix_log` 1행
- 사후 readback: 52/52 일치, mismatch 0

## 멱등성

적용 후 동일 후보 파일로 재실행했다.

- run_id: `roe_repair_20261018_ec540d11707b`
- canonical/원장 행 확인: 52/52
- drift: 0
- noop: 52
- 추가 수정: 0
- 결과: `pass=true`

## 독립 리뷰 반영

후속 리뷰에서 확인된 결함을 다음 커밋에서 보완했다.

- `58a76a8`: 적용 직전 PostgreSQL 원장값으로 평균자본 ROE를 재계산하고 CSV `repair_value_roe`와 비교한다.
- `58a76a8`: 승인 문자열을 결과 JSON, 백업 행, `data_fix_log.source`에 기록한다.
- `58a76a8`: 사후 readback에서 원장·canonical의 stock/year/quarter/report_type/is_annual/source_row_id와 값을 함께 확인한다.
- `58a76a8`: 후보 CSV 변조·수식·승인 누락 회귀 테스트를 추가했다. 현재 전용 회귀 테스트는 6건이다.
- `58a76a8`: FnGuide 대조기에 `--offset` 재개 옵션과 종목별 fetch 오류 기록을 추가했다.

적용기는 재실행 시 이미 새 값인 행을 noop으로 처리하며, 적용 후 재검증에서 52건 noop·추가 수정 0건·drift 0건을 확인했다.

## 재검토 명령

```bash
cd /Volumes/Realtek_NVME/stock_dashboard/runtime
CAND=research_outputs/valuation_reconciliation_20261018/roe_repair_candidates_20261018_133513.csv
PYTHONPATH=. venv/bin/python3 scripts/review/apply_roe_repair_candidates_20261018.py --input "$CAND"
```

기대 결과는 `candidate_rows=52`, `noop_rows=52`, `planned_updates=0`, `issues=[]`, `pass=true`이다. `--apply`는 재검토자가 별도로 승인하지 않는 한 실행하지 않는다.

## 관련 커밋

- `54a5247`: FnGuide ROE 대조 보강
- `1fefe29`: FnGuide 네트워크 오류 시 배치 지속
- `bc9992a`: 근거 기반 ROE 후보 생성
- `ae24ba6`: 백업·감사 로그·readback 포함 적용 워크플로
- `43dad54`: 적용 후 재실행 멱등성 보완

## 주의

이번 정정은 FnGuide의 수치를 원장에 복사한 것이 아니라, 원장 CFS의 평균자본 ROE 계산값이 FnGuide와 일치하는 후보만 기존 ROE를 계산값으로 정정한 것이다. 별도재무(OFS), 분기 ROE, EPS/BPS 정정은 이 기록의 범위에 포함하지 않는다.

## 후속 FnGuide 배치 점검

- 원본 계획 파일 `roe_repair_plan_20261018_133008.csv`의 `candidate_external_verification_required` 12,558행을 기준으로 offset/limit 배치를 사용한다.
- offset 20, limit 20: 146행, FnGuide 일치 53, 불일치 5, 외부값 없음 88. 적용기 dry-run은 후보 52건 중 noop 43, 신규 예정 9, drift 0.
- offset 40, limit 20: 143행, FnGuide 일치 54, 불일치 4, 외부값 없음 85. 적용기 dry-run은 후보 53건 중 noop 32, 신규 예정 21, drift 0.
- offset 60, limit 20: 135행, FnGuide 일치 54, 불일치 4, 외부값 없음 77. 적용기 dry-run은 후보 54건 중 noop 24, 신규 예정 30, drift 0.
- offset 80, limit 20: 139행, FnGuide 일치 54, 불일치 4, 외부값 없음 81. `000660/2023`의 원장 quarter=4와 canonical quarter=0 연결 drift가 발견되어 해당 배치는 전체 적용을 차단했다. 값이 FnGuide와 일치해도 키 불일치 상태에서는 수정하지 않는다.
- offset 100, limit 100: 677행, FnGuide 일치 273, 불일치 20, 외부값 없음 384. 후보 262건 중 수식·mapping hold 14건, noop 6건, 정상 적용 242건이었다. `001420/2024`·`002150/2023`은 CSV 계산값과 현재 원장 재계산값이 달라 hold했으며, quarter-key drift 12건도 hold했다.
- offset 100 배치의 정상 242건은 run `roe_repair_20261018_079b367f5747`로 원장·canonical 각 242건을 갱신했고 readback 값은 일치했다. 후속 boolean readback 검사 버그는 `7707dcc`에서 수정했고 재검증 결과 noop 248건, hold 14건, mapping/value 오류 0건이다.
- offset 20/40/60 결과 후보는 offset 100 배치와 일부 행이 겹쳐 실제 적용 시 모두 noop으로 확인됐다. 중복 적용은 발생하지 않았다.
- 위 신규 예정 30건(9+21)은 기존 52건 승인 범위 밖이므로 아직 적용하지 않았다.
- 배치 실행 시 FnGuide 결과 파일을 다음 입력으로 재사용하면 분모가 축소된다. 반드시 원본 계획 파일을 `--plan`에 직접 지정한다.

## 2026-10-20 재검토 및 보완

- 적용기는 이제 `issues`가 하나라도 있으면 `--apply`를 실행하지 않고 `pass=false`로 종료한다. dry-run도 hold/mapping/formula 오류가 있으면 성공으로 표시하지 않는다.
- 적용 직전 수식은 계획과 동일한 canonical 대표 행(`quarter=0` 우선, `updated_at DESC`, `id DESC`)으로 재계산한다. 원장 중복 행을 `id DESC`로 임의 선택하던 경로를 제거했다.
- FnGuide `--offset`은 후보 행이 아니라 고유 종목코드 순서를 기준으로 동작하도록 수정했다. 결과 JSON에 전체 후보 종목 수와 배치 범위를 기록한다.
- 공백 승인 문자열을 거부하고, 회귀 테스트를 6건으로 확장했다.
- 기존 `roe_repair_20261018_079b367f5747`은 당시 readback boolean 판정 버그로 `pass=false`였고 hold 14건이 있었다. 해당 산출물을 성공으로 재분류하지 않으며, 후속 no-op 재검증 결과만 이미 적용된 행의 값 일치 증거로 사용한다.
- 전체 `candidate_external_verification_required` 12,558행에 대한 FnGuide 대조는 아직 완료 보고하지 않는다. 배치별 검증·승인·적용을 계속하고, 남은 종목 수를 별도 집계해야 한다.

## 2026-10-20 FnGuide 재검증 진행상태

- 수정된 고유 종목 offset 기준으로 원본 계획에서 다시 시작했다. 전체 후보는 12,558행·2,582종목이다.
- offset 0, limit 20: 154행, 일치 53, 불일치 5, 외부값 없음 96. 후보 52건 생성 후 PostgreSQL read-only dry-run `roe_repair_20261018_3c3b5a577936`: `issues=0`, `blocked_rows=0`, `noop_rows=52`, `planned_updates=0`, `pass=true`.
- offset 20, limit 20: 130행, 일치 59, 불일치 1, 외부값 없음 70. 산출물 `roe_repair_plan_fnguide_20261020_113039.csv`.
- offset 40, limit 20: 136행, 일치 52, 불일치 7, 외부값 없음 77. 산출물 `roe_repair_plan_fnguide_20261020_113159.csv`.
- offset 60, limit 20: 139행, 일치 54, 불일치 4, 외부값 없음 81. 산출물 `roe_repair_plan_fnguide_20261020_113319.csv`.
- offset 80, limit 20: 135행, 일치 55, 불일치 2, 외부값 없음 78. 산출물 `roe_repair_plan_fnguide_20261020_133601.csv`.
- offset 100, limit 20: 145행, 일치 53, 불일치 4, 외부값 없음 88. 산출물 `roe_repair_plan_fnguide_20261020_133721.csv`.
- offset 120, limit 20: 150행, 일치 57, 불일치 3, 외부값 없음 90. 산출물 `roe_repair_plan_fnguide_20261020_133835.csv`.
- 현재 새 기준 검증 완료는 140/2,582종목(5.42%), 989행이며, 일치 383·불일치 26·외부값 없음 580이다. 신규 후보의 DB 적용은 별도 승인 전에는 실행하지 않는다.
- 7개 배치 후보 생성 결과는 모두 마이크로초 포함 고유 파일명으로 재생성했다. 각 후보 행은 52·58·51·50·52·51·54건이며, offset 40 배치와 offset 80 배치에서 각각 invalid 1건이 확인되어 자동 적용 대상에서 제외됐다. 배치 산출물 덮어쓰기는 수정된 `build_roe_repair_candidates_20261018.py`로 방지한다.

## 2026-10-21 재검증 및 문서 정합성 보완

- 다른 세션이 고유 종목 offset 200~299(100종목, 757행)를 FnGuide로 대조한 산출물(`roe_repair_plan_fnguide_20261020_113912.csv`)을 확인했다. 결과는 일치 284·불일치 7·외부값 없음 466이며, 저장값이 이미 같은 6건을 제외한 신규 후보는 278건이다.
- 보완된 적용기를 사용해 PostgreSQL 읽기 전용 재검증을 다시 실행했다. run `roe_repair_20261018_fe20c56a031c`: 후보 278건, canonical 278건, 원장 278건, `issues=0`, `blocked_rows=0`, `noop_rows=0`, `planned_updates=278`, `pass=true`. DB 쓰기는 0건이다.
- 이 278건은 검증·적용 준비만 완료된 상태이며, 별도 승인 전에는 적용하지 않는다. 전체 원계획 12,558행·2,582종목의 완료로 해석하지 않는다.
- 새 기준으로 현재 확인된 고유 종목 범위는 offset 0~139 및 200~299로 총 240종목이며, 140~199와 300 이후는 아직 공백이다. 따라서 ROE 전체 완료 조건은 여전히 `2,582/2,582` 종목 FnGuide 대조와 후보별 적용 승인·readback이다.
- 이 문서 앞부분의 2026-10-18 `offset 20/40/60/80/100` 기록은 당시 행 offset 방식의 역사 기록이다. 전체 커버리지 산정과 후속 배치 실행에는 2026-10-20 이후의 고유 종목 offset 결과만 사용한다.
- offset 300~399(100종목, 741행) 산출물도 후보화했다. FnGuide 일치 273건을 후보로 만들었고, 보완된 적용기 read-only 검증 결과 271건 planned, `issues=2`, `pass=false`였다(run `roe_repair_20261018_c4e3370ed075`). `008500/2025`는 canonical `source_row_id=34305`가 현재 원장에 없어 `missing_row`, `009190/2023`은 원장 -39.55와 canonical -39.51이 달라 `value_drift`다. 두 행은 자동 적용에서 제외하고 원장·canonical 재정합성 확인 큐로 남긴다.
- offset 140~159(20종목, 150행)는 FnGuide 일치 58·불일치 2·외부값 없음 90, 후보 57건이며 PG read-only 검증 `roe_repair_20261018_45769f2c6260`에서 57/57 planned, issue 0, pass=true였다.
- offset 160~179(20종목, 128행)는 FnGuide 일치 58·불일치 1·외부값 없음 69, 후보 57건이며 PG read-only 검증 `roe_repair_20261018_4c51f16fde06`에서 57/57 planned, issue 0, pass=true였다.
- 누적 검증 범위는 고유 종목 380/2,582(14.72%), 2,765행이다. FnGuide 일치 1,056·불일치 54·외부값 없음 1,655이며, 이 수치는 외부 대조 완료분의 누적치다. `140~199` 중 180~199와 400 이후는 아직 남아 있다.
- offset 180~199(20종목, 153행)는 FnGuide 일치 57·불일치 1·외부값 없음 95, 후보 55건이며 PG read-only 검증 `roe_repair_20261018_10c2001dfa79`에서 55/55 planned, issue 0, pass=true였다.
- 누적 검증 범위는 고유 종목 400/2,582(15.49%), 2,918행이다. FnGuide 일치 1,113·불일치 55·외부값 없음 1,750이다. offset 400 이후와 보류 2건의 정합성 복구가 남아 있다.

## 2026-10-21 사용자 승인 적용 및 다중소스 보완

- 사용자 지시에 따라 FnGuide 일치 후보 중 최신 PostgreSQL 재검증을 통과한 묶음만 `approval=owner_direct_20261021_roe_fnguide_match`로 적용했다. 신규 적용은 517개 canonical·원장 쌍(각 517행, 총 1,034 물리행)이며, 각 run은 백업·guarded update·readback을 통과했다. 이미 반영된 52건은 52건 noop으로 확인했다.
- `001420/2024`가 포함된 한 묶음은 원장 ROE 2.65와 canonical ROE 38.63의 drift 때문에 전체 묶음 `pass=false`로 중단했다. 해당 묶음에는 DB 쓰기가 없었다. `008500/2025`, `009190/2023`과 함께 자동 적용 금지 큐다.
- FnGuide ROE가 없는 행은 이제 Naver companyinfo 연간 ROE를 보조 확인한다. 그러나 Naver 단독 일치는 정책 승인 전에는 후보로 승격하지 않으며, FnGuide 불일치 행을 Naver 값으로 덮어쓰지 않는다. Daum·Seibro는 현재 연간 ROE를 안정적으로 제공하는 공개 API 경로가 확인되지 않아 `source_unavailable`로 기록한다.
- 남은 종목은 `scripts/review/run_roe_multisource_batches_20261021.py`로 100종목씩 checkpoint 재개 검증하도록 구성했지만, 문제를 확인한 launchd는 중지했고 plist도 `RunAtLoad=false`로 잠갔다. 기본 러너는 검증 전용이며, FnGuide 단독 승인 적용은 별도 명령과 명시적 승인으로만 가능하다.
- 사용자 사후 승인에 따라 기존 FnGuide 일치·readback 통과 ROE 1,034행은 유지하고 롤백하지 않는다. 승인 원문과 향후 사전 승인 의무는 `OPEN_ITEMS.md` 및 `FINANCIAL_STATEMENTS.md §7`에 기록했다.

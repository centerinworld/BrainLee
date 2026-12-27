#!/bin/zsh
# 숫자 데이터 원문 재수집 — 매일 한도 안에서 이어 받기(2026-10-03, docs/FINANCIAL_STATEMENTS.md §9)
# launchd com.stock-dashboard.numeric-recollect 가 호출한다(재부팅에도 유지).
#   dart    (00:20) : DART 키1→키3→키4→키2 순차 사용(KEY2는 일괄 상한으로 공시 몫 보호). 각 단계는 한도 소진 시 스스로 종료 → 다음 날 이어서.
#   fnguide (04:00) : FnGuide wcomp 원문 저장(연결·별도·연간·분기). 일 1,500 공유 한도 중 기존 스윕(03:15) 이후 잔여 사용.
# 수집·대조가 기본. 예외(사용자 승인 2026-10-05): ETF 원주가 반영·신규 상장 편입은 안전장치 포함 자동 적용.
cd /Volumes/Realtek_NVME/stock_dashboard/runtime || exit 1
export PYTHONPATH=runtime_pg_bootstrap:.
# Approved fail-closed guard for every FnGuide caller in this job.
export FNGUIDE_WRITE_GATE=1
LOG=research_outputs/financial_rereview_20261002/daily_numeric_recollect.log
PY=venv/bin/python
R=scripts/review
step() {
  echo "$(date '+%F %T') ▶ $*" >> $LOG
  "$@" >> $LOG 2>&1
  local rc=$?
  echo "$(date '+%F %T') ◀ rc=$rc" >> $LOG
  return $rc
}

# 2026-10-11: 같은 모드 동시 실행 방지(수동 백필과 정기 실행이 겹치면 DART 요청·jsonl 중복) — 실행 중이면 이번 실행은 건너뜀
LOCKD=research_outputs/financial_rereview_20261002/.numeric_recollect_$1.lock
if ! mkdir "$LOCKD" 2>/dev/null; then
  if [ -f "$LOCKD/pid" ] && kill -0 "$(cat $LOCKD/pid)" 2>/dev/null; then
    echo "$(date '+%F %T') ⏭ $1 이미 실행 중(pid $(cat $LOCKD/pid)) — 건너뜀" >> $LOG; exit 0
  fi
  rm -rf "$LOCKD"; mkdir "$LOCKD"
fi
echo $$ > "$LOCKD/pid"
trap 'rm -rf "$LOCKD"' EXIT

# 원문 백업·무결성 검사: DART 작업보다 먼저 실행. 이상 시 후보만 기록하고 자동 복구하지 않음.
step $PY scripts/ops/backup_and_verify_dart_raw_daily.py

case "$1" in
  dart)
    # 2026-11-07: priority raw-only queue must run before the broad DART sweep.
    # It writes data_raw only; the existing collectors remain responsible for
    # their resumable derived-data paths.
    step $PY $R/fetch_dart_priority_queue_20261107.py
    step $PY $R/fetch_dart_business_docs_20261005.py --years 2021,2022 --exit-on-quota   # 사업보고서 본문 원문 — XBRL 주석 없는 2021~22 우선(사용자 지시 2026-10-05)
    step $PY $R/fetch_dart_cashflow_20261002.py --years 2021-2022 --prev-only   # 2021~22 연간 전체 계정 원문(매출채권·차입금·이자·매출원가 대조용)
    step $PY scripts/collect_dart_dividends.py --year 2021 --year 2022 --year 2023 --year 2024 --year 2025   # 배당 2021~(이미 받은 종목·연도 건너뜀)
    step $PY $R/test_quarterly_xbrl_20261003.py                              # 1회: 대형사 분기 주석 XBRL 시험(결과 있으면 건너뜀)
    step $PY $R/fetch_dart_cashflow_20261002.py --repair-parent              # 2023+ 지배주주 보완
    step $PY $R/fetch_dart_cashflow_20261002.py --prev-only                  # 2023+ 재작성값(전기 칸)
    step $PY $R/fetch_dart_cashflow_20261002.py --ofs-extra                  # 연결 회사의 별도(OFS) 2025~26 분기·연간 원문(2026-10-09: 현행 검증 '미확인(DB 없음)' 25,071칸 중 ~21,000칸이 별도 — 기본 모드는 CFS 있으면 OFS 미요청)
    step $PY $R/fetch_xbrl_depreciation_20261003.py --exit-on-quota          # 감가상각 XBRL
    step $PY $R/fetch_xbrl_depreciation_20261003.py --exit-on-quota --redo-missing-adj   # 조정 감가상각 누락분 재수집(원문 zip 저장)
    step $PY $R/fetch_quarterly_xbrl_depreciation_20261003.py --exit-on-quota # 자산 2조↑ 분기·반기 XBRL 감가상각 구성요소(YTD, 테이블에서 3개월 차분)
    step $PY $R/fetch_quarterly_xbrl_depreciation_20261003.py --years 2025-2026 --min-assets 0 --need-only --exit-on-quota   # PLAN P2(10-09): 감가상각 미확정 종목 전체 분기 XBRL — 수집만, 적용은 dry-run·FnGuide 일치 칸만(별도 판단)
    step $PY $R/fetch_dart_cashflow_20261002.py --years 2016-2022            # 2016~2022 본 수집
    step $PY $R/fetch_dart_cashflow_20261002.py --years 2016-2022 --repair-parent
    step $PY $R/fetch_dart_cashflow_20261002.py --years 2016-2022 --prev-only
    step $PY $R/fetch_dart_cashflow_20261002.py --refetch-raw                # 2023+ 원문 계정 행 보충(재고자산·CapEx 세부 재파싱용, 낮은 우선순위)
    step $PY $R/build_geo_revenue_xbrl_20261005.py                          # 국내/해외 매출(XBRL 지역 주석, 합계 항등식 확인) → revenue_geography
    step $PY $R/fetch_dart_business_docs_20261005.py --exit-on-quota         # 사업보고서 본문 원문 2023~(남은 한도)
    step $PY $R/parse_business_docs_20261005.py                               # 연구개발비·가동률·원재료 가격·내수/수출·원가 성격·제품별 매출(2021~22)
    step $PY $R/build_extra_accounts_20261005.py                              # 매출채권·차입금·사채·금융원가·이자(FnGuide 대조)
    step $PY $R/build_dep_capex_components_20261003.py                       # 감가상각·CapEx 구성요소 테이블
    step $PY $R/build_financial_pit_20261003.py                              # 시점(PIT) 사실 테이블: 최초 공시값·재작성값 이력
    ;;
  fnguide)
    # 2026-10-22: quarterly snapshot backfill is resumable and must run before
    # the general sweep so the shared FnGuide quota advances the missing data.
    # 2026-11-22: the target quarter was hard-coded to 2026 Q2, so Q3 (filed 11/13-16) was never
    # collected. Target = latest quarter whose statutory deadline (5/15, 8/14, 11/14) has passed;
    # until the next deadline that quarter stays the target (Jan to May 15 -> prior-year Q3).
    read FG_Y FG_Q <<< "$($PY -c '
from datetime import date
d = date.today()
if d >= date(d.year, 11, 15): print(d.year, 3)
elif d >= date(d.year, 8, 15): print(d.year, 2)
elif d >= date(d.year, 5, 16): print(d.year, 1)
else: print(d.year - 1, 3)
')"
    step $PY scripts/collect_fnguide_quarterly_snapshot_20260926.py $FG_Y $FG_Q
    QSNAP_REMAINING="$(FG_Y=$FG_Y FG_Q=$FG_Q $PY - <<'PY' 2>/dev/null
import importlib.util
import os
from db_compat import connect_primary_db
spec = importlib.util.spec_from_file_location(
    "fnguide_q2_collector", "scripts/collect_fnguide_quarterly_snapshot_20260926.py"
)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
conn = connect_primary_db(timeout=60)
mod.ensure_attempt_table(conn)
conn.commit()
try:
    print(len(mod.pending_codes(conn, int(os.environ['FG_Y']), int(os.environ['FG_Q']))))
finally:
    conn.close()
PY
    )"
    if [[ "$QSNAP_REMAINING" =~ '^[0-9]+$' && "$QSNAP_REMAINING" -gt 0 ]]; then
      echo "$(date '+%F %T') ⏭ ${FG_Y}Q${FG_Q} remaining=$QSNAP_REMAINING; skip general FnGuide sweep to reserve the shared 1,500-call quota" >> $LOG
      echo "$(date '+%F %T')    empirical throughput=~300-320 targets/day; days left ≈ remaining / 300" >> $LOG
    else
      step $PY $R/fetch_fnguide_raw_20261003.py --max-calls 1000 --stale-days 30   # 분기 스냅샷 완료 후에만 일반 스윕 실행
    fi
    step $PY $R/compare_db_vs_fnguide_raw_20261003.py                        # 원문 ↔ DB 대조(읽기 전용) → fnguide_raw_compare_*.json/csv
    step $PY $R/fetch_naver_finance_api_20261010.py                          # 네이버 실적·추정치(모바일 API, 2026-10-10 — 옛 화면은 개편으로 수집 불가). 네이버 = FnGuide 100% 원칙 대조용
    step $PY $R/fetch_krx_openapi_20261005.py --kind all --max-calls 8000      # KRX Open API: 공식 주가 빈 날짜(2010~) + 파생지수·선물 이어 받기(2026-10-05)
    step $PY scripts/ops/check_stockeasy_mirror.py                           # 스탁이지 3전략 가상매매 일치도(읽기 전용, Stock_Strategy S29·§11 추적)
    step $PY scripts/ops/check_price_vs_krx_daily.py                          # 원주가 종가 = KRX 공식 종가 확인(보고·알림만, 평소 0건 — §5 실패 27)
    step env P3_KRX_LIVE_APPROVED=1 "$PY" scripts/ops/check_price_vs_krx_daily.py \
      --record-run --approval-ref ai_gate_p3krx_rvp3d_pass_20261115 --backfill-from 2026-10-29
    step $PY scripts/ops/sync_new_listings.py --apply                         # 신규 상장 매일 편입(마스터) + 상장일~가격 첫 날 KIS 원주가 채움(2026-10-05, 예전엔 월 1회 편입)
    step $PY $R/fetch_kis_raw_daily_20261004.py --etf-all --max-codes 60       # ETF·ETN 원주가(KIS) 원문 — 하루 60종목(~1시간), 가격 대조 근거
    step $PY $R/price_raw_basis_audit_20261004.py --phase pre_apply          # 가격 원주가 3소스 전수 감사 — ETF 반영 입력용(공식 기록 아님, REVIEW_PLAN §23-2 ①)
    step $PY $R/apply_price_kis_tiebreak_20261004.py --etf-adjusted --daily --apply   # ETF 배당 조정값 → KIS 원주가(조정 비율 0.75~1.0·OHLC 정합·감사 6시간 이내만, 2026-10-05 매일 자동 승인)
    step $PY $R/price_raw_basis_audit_20261004.py --phase post_apply         # 반영 후 재감사 = 그날 공식 가격 일치율(summary_post_apply.json·history.jsonl)
    step $PY $R/verify_backlog_identity_20261004.py                          # 수주잔고 원문 항등식 측정(읽기 전용)
    step $PY $R/apply_restated_annual_20261004.py --apply                     # 재작성값 중 외부(FnGuide·네이버)가 확인한 칸만 반영(2026-10-06 — FnGuide 원문이 매일 늘어남)
    step $PY $R/apply_restated_quarterly_20261010.py --seibro --apply          # 분기 재작성값(다음 해 같은 분기 보고서 전년 칸) — FnGuide(빈 분기는 SEIBro 대리) 일치분만(2026-10-10, 매년 11월 3분기분 자동)
    step $PY scripts/ops/check_financial_anomalies_daily.py                   # 재무 이상값 감시(보고만): 단위 300배·미래 기간·연결/별도 1,000배 → data_anomaly_daily
    step $PY $R/build_field_verification_20261003.py                         # 현행 기준 필드 확정 상태(financial_field_verification) — 화면 품질 등급 근거
    step $R/daily_da_candidates_wrapper_20261030.sh                          # D&A 후보·분기 적용기 dry-run만(승인 후 별도 apply 전환)
    ;;
  *) echo "usage: $0 dart|fnguide"; exit 2 ;;
esac

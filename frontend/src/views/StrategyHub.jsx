/* light-theme-codemod-2026-09-27 */
/* light-theme-codemod-pass2-2026-09-27 */
/* light-theme-codemod-pass3-2026-09-27 */
/* light-theme-codemod-pass4-2026-09-27 */
/* light-theme-codemod-pass5-2026-09-27 */
/* light-theme-codemod-pass6-2026-09-27 */
/* light-theme-codemod-pass7-2026-09-27 */
/**
 * StrategyHub.jsx  (nav label: "전략 센터")
 * 전략센터 — AI 종목 발굴 + 백테스트 통합 뷰. App.jsx에서 분리 (2026-09-03, 토큰 최적화)
 * 원본은 App.jsx에 인라인으로 정의되어 있던 컴포넌트를 그대로 이관. 로직/JSX 변경 없음.
 * ExperimentLedgerPanel("🧪 검증 이력" 탭)은 이 파일에서만 쓰이므로 별도 파일로 분리하지 않고
 * 그대로 함께 옮겼다.
 */
import React from 'react';
import { API } from '../utils';
import {
  anyResearchSectionVisible,
  formatCount,
  formatPercent,
  formatSignedPercent,
  strategyResearchGate,
  visibleResearchSections,
} from './strategyResearchGate';
import BacktestView from './BacktestView';
import FactorValidationPanel, { QuantStatsPanel } from './FactorValidationPanel';
import { EvidenceBadge, MetricValue } from './EvidenceBadge';
import PriceIntegrityCard from './PriceIntegrityCard';
import Screener from './Screener';

const STRATEGY_HUB_STRATEGIES = [
  { key:'v_trend', label:'V1 MA추세', screenTab:'trend', comboLogic:null, color:'#b45309' },
  { key:'v1_value', label:'V2 가치매수', screenTab:'value', comboLogic:null, color:'#047857' },
  { key:'v2', label:'V3 재무우량', screenTab:'ai', comboLogic:null, color:'#2563eb' },
  { key:'v5', label:'V4 수급모멘텀', screenTab:'combo', comboLogic:'v2', color:'#7c3aed' },
  { key:'v4', label:'V5 복합콤보', screenTab:'combo', comboLogic:'v1', color:'#8b5cf6' },
  { key:'v10', label:'V6 이익폭발', screenTab:'ai', comboLogic:null, color:'#b45309' },
  { key:'v11', label:'V7 이익가속', screenTab:'trigger', comboLogic:null, color:'#047857' },
  { key:'vbr', label:'V8 52W돌파', screenTab:'trend', comboLogic:null, color:'#c2410c' },
  { key:'v8', label:'V9 수출선행', screenTab:'trend', comboLogic:null, color:'#334155' },
  { key:'v12', label:'V10 섹터대세', screenTab:'combo', comboLogic:'v1', color:'#1e293b' },
  { key:'regime_adaptive', label:'Meta-V 레짐 적응형', screenTab:'combo', comboLogic:'v1', color:'#4f46e5' },
  { key:'composite', label:'V11 복합스코어링', screenTab:'combo', comboLogic:'v1', color:'#0891b2' },
  { key:'golden_cross', label:'V12 골든크로스', screenTab:'trend', comboLogic:null, color:'#c2410c' },
  { key:'high_profit_compound', label:'V13 고수익집중', screenTab:'high_profit', comboLogic:null, color:'#15803d' },
  { key:'sector_focus', label:'V-SECTOR 주도섹터', screenTab:'combo', comboLogic:null, color:'#9333ea' },
  { key:'recovery', label:'V-RECOVERY 낙폭반등', screenTab:'trend', comboLogic:null, color:'#e11d48' },
  { key:'deep_recovery', label:'V-DEEP 깊은낙폭집중', screenTab:'trend', comboLogic:null, color:'#a21caf' },
  { key:'low_base_breakout', label:'V-LOWBASE 저점기반돌파', screenTab:'trend', comboLogic:null, color:'#0284c7' },
  { key:'turnaround', label:'V-TURNAROUND 흑자전환', screenTab:'trend', comboLogic:null, color:'#7c3aed' },
  { key:'extreme_dd_volume', label:'V-EXTREME 초낙폭거래량', screenTab:'trend', comboLogic:null, color:'#f43f5e' },
  { key:'se_momentum', label:'V-SE 주도섹터(스탁이지)', screenTab:'combo', comboLogic:null, color:'#15803d' },
  { key:'megatrend', label:'V-MEGATREND 구조테마추종', screenTab:'trend', comboLogic:null, color:'#db2777' },
  { key:'earnings_conviction', label:'V-EARNINGS 실적가속집중배분', screenTab:'combo', comboLogic:null, color:'#a16207' },
  { key:'moonshot_turnaround', label:'V-MOONSHOT 턴어라운드발굴', screenTab:'combo', comboLogic:null, color:'#c026d3' },
  { key:'contract_momentum', label:'V-CONTRACT 해외수주', screenTab:'combo', comboLogic:null, color:'#2563eb' },
  { key:'rank_accumulation', label:'V-ACCUM 상대순위 매집(보조)', screenTab:'trend', comboLogic:null, color:'#0f766e' },
];
const STRATEGY_HUB_PERIOD_LABELS = ['20.3~21.11\n상승장','21.12~22.10\n하락장','22.11~23.10\n회복장','23.11~24.12\nAI랠리','24.6~25.5\n최근','25.6~26.3\n최신'];
const STRATEGY_HUB_PERIOD_COLORS = ['#dc2626','#2563eb','#b45309','#dc2626','#334155','#0891b2'];
// 2026-07-17 실측: 2020-03-01~2026-03-31 단일계좌 연속운용(독립구간 복리곱 아님, 진짜 연속 백테스트).
// 검증 상태: 스냅샷 격리 실행, run_registry 미등록(참고용) — 정식 selected run 등록 전까지 '실측 참고'로 표기.
// 2026-07-18 전수 실측 완료: 기존 6전략 + 미실측이던 13전략 + 신규 2전략(격리 스냅샷, 동일 조건).
// v2는 chart_confluence=True 채택 후 값(170.3, 구 158.5). v4(V5복합콤보)가 전체 1위.
// 2026-07-27/28: v4/megatrend/earnings_conviction/moonshot_turnaround as-of 시총 리트로핏 후
// 연속운용 재실측(security_master_history 기반, 룩어헤드 제거) — v4/megatrend는 기존값 대비 하락,
// earnings_conviction/moonshot_turnaround는 신규 실측치 반영(이전엔 이 표에 없었음).
const STRATEGY_HUB_CONTINUOUS_RETURNS = {};

// 2026-10-17: 독립 전략 슬리브 최적 후보. 실거래 수치가 아니라 고정 run 원장으로
// 재현한 연구 스냅샷이며, 통합 MDD·90일 모의체결 게이트 전에는 자동주문에 쓰지 않는다.
const ISOLATED_SLEEVE_CANDIDATE = {
  label: '독립 슬리브 후보 · sector_focus 70% + v2 30%',
  ticketPct: '6%',
  median: 524.52,
  minimum: 484.79,
  maximum: 545.14,
  cv: 3.06,
  recent: 16.69,
  integratedMdd: -36.86,
  costStress3x: 482.29,
  status: '연구 후보 · 자동주문 차단',
};


// ── StrategyHub (module-level: App 재렌더와 무관하게 안정적인 컴포넌트 identity 유지) ──
  // 모듈 레벨 캐시: StrategyHub가 예기치 않게 반복 마운트/언마운트되어도(예: 부모 재렌더에 의한
  // remount storm) fetch가 매번 취소되어 데이터가 영원히 null로 굳는 문제를 방지한다.
  // 2026-07-17: 성과 매트릭스가 계속 비어 보이는 버그의 근본 원인 — 캐시로 재요청 없이 즉시 표시.
  let _strategyHubMatrixCache = null;
  // 2026-09-27(사용자 지시): 전략 센터 내부 탭(성과 매트릭스/1억원 연속운용/전략 설명/검증 이력/팩터 검증/데이터 라우팅)을
  // Stock Info처럼 왼쪽 메뉴(+ 섹션)에서 바로 열 수 있게 initialHubTab을 받는다. MarketRadarView의 initialSector와 같은 패턴.
  const StrategyHub = ({ changeStock, changeTab, initialHubTab = 'matrix' }) => {
    const [hubTab]             = React.useState(initialHubTab);
    const [selectedStrat, setSelectedStrat] = React.useState('high_profit_compound');
    // 전략을 고르면 성과 매트릭스는 그대로 두고 그 아래/옆에 추천 종목 패널만 연다(2026-10-05)
    const [picked, setPicked] = React.useState(false);
    const pickRef = React.useRef(null);
    const pickStrategy = () => {
      setPicked(true);
      setTimeout(() => pickRef.current?.scrollIntoView({ behavior:'smooth', block:'start' }), 80);
    };
    const [strategySignals, setStrategySignals] = React.useState({});
    const [strategySignalsLoading, setStrategySignalsLoading] = React.useState(false);
    const [stratSort, setStratSort] = React.useState({ key: null, dir: 'desc' });  // 매트릭스 정렬 (avg|cum)
    // 2026-10-08 W6(REVIEW_PLAN §34-3·§35): 퇴역 기본 숨김(D2) · '정정 전' 값 보기(D9)
    const [showRetired, setShowRetired] = React.useState(false);
    const [showPreCorrection, setShowPreCorrection] = React.useState(false);
    const [marketRegime, setMarketRegime] = React.useState(null);
    const [strategyResearch, setStrategyResearch] = React.useState(null);
    const [usMinervini, setUsMinervini] = React.useState(null);
    const [strategyDataLab, setStrategyDataLab] = React.useState(null);
    const [backtestMatrix, setBacktestMatrix] = React.useState(() => _strategyHubMatrixCache);
    const [backtestMatrixError, setBacktestMatrixError] = React.useState('');
    const [strategyCenterAudit, setStrategyCenterAudit] = React.useState(null);
    const [forwardValidation, setForwardValidation] = React.useState(null);
    // QuantStats 요약(연구 산출물): 전략별 Sharpe·MDD·CAGR와 곡선 출처(engine=실측, 근사=거래로그+가격 MTM)
    const [qsMap, setQsMap] = React.useState({});
    React.useEffect(() => {
      fetch(API('/api/research/quantstats'))
        .then(r => r.ok ? r.json() : null)
        .then(d => setQsMap(Object.fromEntries((d?.items || []).map(x => [x.strategy, x]))))
        .catch(() => setQsMap({}));
    }, []);
    // 병합계좌 실측 run 목록 (2026-07-18 — 가중평균 목업 대체)
    const [comboRuns, setComboRuns] = React.useState([]);
    const [comboRunMeta, setComboRunMeta] = React.useState({revalidation_required:false, performance_notice:''});
    React.useEffect(() => {
      fetch(API('/api/backtest/combinations/list'))
        .then(r => r.ok ? r.json() : null)
        .then(d => {
          setComboRuns(Array.isArray(d?.combinations) ? d.combinations : []);
          setComboRunMeta({
            revalidation_required: Boolean(d?.revalidation_required),
            performance_notice: d?.performance_notice || '',
          });
        })
        .catch(() => setComboRuns([]));
    }, []);
    // 복합전략 현재 활성 포지션
    const [comboPositions, setComboPositions] = React.useState([]);
    React.useEffect(() => {
      fetch(API('/api/trend/combo-positions'))
        .then(r => r.ok ? r.json() : [])
        .then(d => setComboPositions(Array.isArray(d) ? d : []))
        .catch(() => setComboPositions([]));
    }, []);
    // Quality 팩터 현황
    const [qualityOverview, setQualityOverview] = React.useState(null);
    React.useEffect(() => {
      fetch(API('/api/trend/quality-overview'))
        .then(r => r.ok ? r.json() : null)
        .then(d => setQualityOverview(d))
        .catch(() => {});
    }, []);
    // Risk Parity 분석
    const [rpAnalysis, setRpAnalysis] = React.useState(null);
    React.useEffect(() => {
      fetch(API('/api/trend/risk-parity-analysis'))
        .then(r => r.ok ? r.json() : null)
        .then(d => setRpAnalysis(d))
        .catch(() => {});
    }, []);
    // 연속운용 실측 결과 (2026-08-30 — 사용자 지시 "백테스트가 돌고나면 자동으로
    // 프론트엔드가 수정되도록해": 하드코딩 STRATEGY_HUB_CONTINUOUS_RETURNS를 폴백으로
    // 두고, /api/backtest/continuous-returns가 반환하는 최신 실측값으로 덮어씀 — 이제
    // 정기 재검증(전략센터주간재검증, 매주 일요일 01:30)이나 수동 실험이 새 연속운용
    // run을 저장하면 App.jsx를 손으로 고치지 않아도 다음 새로고침에 자동 반영된다.
    // 2026-09-27: 하드코딩 폴백 수익률은 제거했다. API가 선택 registry와 감사 게이트를
    // 통과한 값을 주지 못하면 연속운용 숫자는 "미실측"으로 숨긴다.
    const [contReturns, setContReturns] = React.useState(STRATEGY_HUB_CONTINUOUS_RETURNS);
    const [historyAuditNotice, setHistoryAuditNotice] = React.useState('');
    React.useEffect(() => {
      fetch(API('/api/backtest/continuous-returns'))
        .then(r => r.ok ? r.json() : null)
        .then(d => {
          if (d && d.strategies) {
            setContReturns(d.strategies);
          }
          if (d?.history_audit_required) setHistoryAuditNotice(d.history_audit_notice || '과거 성과 재검증이 필요합니다.');
        })
        .catch(() => {});
    }, []);

    React.useEffect(() => {
      fetch(API('/api/market-regime'))
        .then(r => r.json())
        .then(d => setMarketRegime(d))
        .catch(() => {});
    }, []);

    React.useEffect(() => {
      fetch(API('/api/backtest/strategy-research/summary'))
        .then(r => r.json())
        .then(d => setStrategyResearch(d))
        .catch(() => {});
    }, []);

    React.useEffect(() => {
      fetch(API('/api/backtest/strategy-center-audit'))
        .then(r => r.ok ? r.json() : null)
        .then(d => setStrategyCenterAudit(d))
        .catch(() => setStrategyCenterAudit(null));
    }, []);

    React.useEffect(() => {
      fetch(API('/api/backtest/forward-validation'))
        .then(r => r.ok ? r.json() : null)
        .then(d => setForwardValidation(d))
        .catch(() => setForwardValidation(null));
    }, []);

    React.useEffect(() => {
      fetch(API('/api/research/us-minervini'))
        .then(r => r.ok ? r.json() : null)
        .then(d => setUsMinervini(d))
        .catch(() => setUsMinervini(null));
    }, []);

    React.useEffect(() => {
      fetch(API('/api/strategy-data-lab/overview'))
        .then(r => r.ok ? r.json() : null)
        .then(d => setStrategyDataLab(d))
        .catch(() => setStrategyDataLab(null));
    }, []);

    React.useEffect(() => {
      // 캐시가 있으면(예: remount) 재요청 없이 즉시 사용 — 아래에서 백그라운드로 최신화만 시도.
      // 백테스트 동시 실행(다른 세션/스크립트)으로 인한 DB 일시 잠금·빈 응답 대비 재시도.
      // strategies가 비어 있으면 응답이 완전하지 않은 것으로 보고 짧은 지연 후 재조회한다.
      const load = (attempt = 0) => {
        fetch(API('/api/backtest/matrix?include_legacy=true'))
          .then(r => {
            if (!r.ok) throw new Error(`HTTP ${r.status}`);
            return r.json();
          })
          .then(d => {
            if ((!d?.strategies || d.strategies.length === 0) && attempt < 3) {
              setTimeout(() => load(attempt + 1), 1500 * (attempt + 1));
              return;
            }
            _strategyHubMatrixCache = d;
            setBacktestMatrix(d);
            setBacktestMatrixError('');
          })
          .catch(e => {
            if (attempt < 3) {
              setTimeout(() => load(attempt + 1), 1500 * (attempt + 1));
              return;
            }
            if (!_strategyHubMatrixCache) {
              setBacktestMatrix(null);
              setBacktestMatrixError(e.message || '백테스트 결과를 불러오지 못했습니다.');
            }
          });
      };
      load();
    }, []);

    // STRATEGY_HUB_STRATEGIES/PERIOD_LABELS/PERIOD_COLORS/CONTINUOUS_RETURNS는
    // module-level로 이동됨 (2026-07-17, 매 렌더 재생성 방지)
    // 화면 성과는 선택 registry의 run_hash가 지정된 API 매트릭스만 사용한다.
    const matrixPeriodOrder = backtestMatrix?.period_order || [];
    const PERIOD_RETURNS = Object.fromEntries(
      (backtestMatrix?.strategies || []).map(item => [
        item.strategy,
        matrixPeriodOrder.map(period => {
          const row = item.periods?.[period];
          if (!row) return null;
          // W5 분포가 적용된 매트릭스는 total_return_pct = 무작위 12회 중앙값, 이전 선택 run 값은 pre_correction_return_pct
          return showPreCorrection && row.pre_correction_return_pct !== undefined
            ? (row.pre_correction_return_pct ?? null) : (row.total_return_pct ?? null);
        }),
      ]),
    );
    const matrixResults = (backtestMatrix?.strategies || []).flatMap(item => Object.values(item.periods || {}));
    const matrixVerified = matrixResults.length > 0 && matrixResults.every(item =>
      item.methodology_status === 'verified' && item.methodology?.run_hash
    );
    const strategyMethodology = Object.fromEntries(
      (backtestMatrix?.strategies || []).map(item => {
        const results = Object.values(item.periods || {});
        const verified = results.length > 0 && results.every(result =>
          result.methodology_status === 'verified' && result.methodology?.run_hash
        );
        const statuses = [...new Set(results.map(result => result.verification_status || 'legacy'))];
        const status = statuses.length === 1 ? statuses[0] : 'mixed';
        const labels = {
          forward_validated:'전방 검증', point_in_time_verified:'PIT 검증',
          point_in_time_approx:'PIT 근사', execution_strict:'체결 검증',
          legacy:'레거시', mixed:'혼합 차단',
        };
        return [item.strategy, { verified, results, status, label: labels[status] || '미검증' }];
      }),
    );
    const strategyGovernance = Object.fromEntries(
      (backtestMatrix?.strategies || []).map(item => [item.strategy, item.governance || {}]),
    );
    const TIER_KO = { live_eligible:'실전 승인', paper_core:'종이운용 핵심', offensive_satellite:'공격 위성', validation_queue:'검증 대기', retired:'퇴역' };
    const READINESS_KO = { research:'연구 전용', validated:'검증 완료', paper:'종이운용 가능', limited_live:'제한 운용 승인', operational:'운영 후보' };
    const readinessColor = { research:'#b45309', validated:'#2563eb', paper:'#047857', limited_live:'#7c3aed', operational:'#0f766e' };
    const governanceBadges = (g) => {
      const b = [];
      if (g?.decision_flag === 'forward_validation_pending_60d') b.push({ text:'전진 검증 중', color:'#7c3aed', title:'60거래일 전진 검증 조건부 승격(W6 결정, REVIEW_PLAN §34-3)' });
      if (g?.decision_note) b.push({ text:'⚠ 생존 편향', color:'#b45309', title:g.decision_note });
      if (g?.machine_tier && g.machine_tier !== g.tier) b.push({ text:'결정 유지', color:'#0f766e', title:`기계 산정 등급: ${TIER_KO[g.machine_tier] || g.machine_tier} — ${g.machine_reason || ''} / 적용: ${g.reason || ''}` });
      return b;
    };
    const matrixStrategyByKey = Object.fromEntries((backtestMatrix?.strategies || []).map(item => [item.strategy, item]));
    const availableStrategies = STRATEGY_HUB_STRATEGIES.filter(strategy =>
      (strategyMethodology[strategy.key]?.results || []).length > 0
    );
    const selectedMatrixStrategy = matrixStrategyByKey[selectedStrat] || null;
    const selectedPeriods = matrixPeriodOrder.map(period => ({
      period,
      row: selectedMatrixStrategy?.periods?.[period] || null,
    }));
    const selectedGovernance = strategyGovernance[selectedStrat] || {};
    React.useEffect(() => {
      if (availableStrategies.length > 0 && !availableStrategies.some(strategy => strategy.key === selectedStrat)) {
        setSelectedStrat(availableStrategies[0].key);
      }
    }, [availableStrategies, selectedStrat]);
    React.useEffect(() => {
      if (!selectedStrat) return;
      let cancelled = false;
      setStrategySignalsLoading(true);
      fetch(API(`/api/trend/strategy-center/signals/${encodeURIComponent(selectedStrat)}?limit=20`))
        .then(r => r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`)))
        .then(d => {
          if (!cancelled) setStrategySignals(prev => ({ ...prev, [selectedStrat]: d }));
        })
        .catch(e => {
          if (!cancelled) setStrategySignals(prev => ({
            ...prev,
            [selectedStrat]: { ok:false, source_strategy:selectedStrat, message:e.message || '현재 후보를 불러오지 못했습니다.', buy_candidates:[], sell_candidates:[] },
          }));
        })
        .finally(() => {
          if (!cancelled) setStrategySignalsLoading(false);
        });
      return () => { cancelled = true; };
    }, [selectedStrat]);
    const strategySummary = (strategy) => {
      const values = (PERIOD_RETURNS[strategy.key] || []).filter(v => v != null);
      if (!values.length) return 'API 백테스트 결과 없음';
      const best = Math.max(...values);
      const worst = Math.min(...values);
      const avg = values.reduce((sum, value) => sum + value, 0) / values.length;
      return `API 기준 평균 ${avg >= 0 ? '+' : ''}${avg.toFixed(1)}% · 최고 ${best >= 0 ? '+' : ''}${best.toFixed(1)}% · 최저 ${worst >= 0 ? '+' : ''}${worst.toFixed(1)}%`;
    };
    const sel = availableStrategies.find(s => s.key === selectedStrat) || availableStrategies[0] || STRATEGY_HUB_STRATEGIES[4];
    const selectedSignalPayload = strategySignals[selectedStrat] || null;
    const selectedBuyCandidates = Array.isArray(selectedSignalPayload?.buy_candidates) ? selectedSignalPayload.buy_candidates : [];
    const selectedSellCandidates = Array.isArray(selectedSignalPayload?.sell_candidates) ? selectedSignalPayload.sell_candidates : [];
    const clrRet = v => v > 0 ? '#dc2626' : v < 0 ? '#2563eb' : 'rgba(15,23,42,0.4)';
    const fmtRet = v => v === 0.0 ? '0%' : (v > 0 ? '+' : '') + v.toFixed(1) + '%';

    const regime = marketRegime?.regime || null;
    const currentMlTop = Array.isArray(strategyResearch?.current_rankings?.ml_top20)
      ? strategyResearch.current_rankings.ml_top20.slice(0, 5)
      : [];
    const currentHeuristicTop = Array.isArray(strategyResearch?.current_rankings?.heuristic_top20)
      ? strategyResearch.current_rankings.heuristic_top20.slice(0, 5)
      : [];
    const currentStrategyRanks = Array.isArray(strategyResearch?.strategy_rankings?.top)
      ? strategyResearch.strategy_rankings.top.slice(0, 5)
      : [];
    const researchEval = strategyResearch?.evaluation || {};
    // ── 전략 연구 정적 요약 fail-closed 게이트 (2026-10-11) ──────────────────
    // API가 검증 불통과 시 evaluation/current_rankings 를 null 로 보낸다. 종전 화면은
    // `(x || 0) * 100` 으로 null 을 0.0% 로 위장했다 → 값이 없으면 패널 자체를 숨긴다.
    const researchGate = strategyResearchGate(strategyResearch);
    const researchSections = visibleResearchSections(researchGate);
    const usMinerviniVariants = Array.isArray(usMinervini?.variants) ? usMinervini.variants : [];
    const usMinerviniBest = usMinerviniVariants
      .slice()
      .sort((a, b) => Number(b.cagr_pct ?? -999999) - Number(a.cagr_pct ?? -999999))[0] || {};
    const qualityValidationRows = Array.isArray(strategyResearch?.quality_factor_validation?.rows)
      ? strategyResearch.quality_factor_validation.rows
      : [];
    const qualityRankingRows = Array.isArray(strategyResearch?.quality_factor_validation?.ranking_rows)
      ? strategyResearch.quality_factor_validation.ranking_rows
      : [];
    const qualityOverlaySweepRuns = Array.isArray(strategyResearch?.quality_overlay_sweep?.runs)
      ? strategyResearch.quality_overlay_sweep.runs
      : [];
    const qualityOverlayBtSummaries = Array.isArray(strategyResearch?.quality_overlay_monthly_backtest?.summaries)
      ? strategyResearch.quality_overlay_monthly_backtest.summaries
      : [];
    const qualityOverlayTop10 = Array.isArray(strategyResearch?.current_rankings?.quality_overlay_top10)
      ? strategyResearch.current_rankings.quality_overlay_top10.slice(0, 5)
      : [];
    const qualityMetric = (name) => qualityValidationRows.find(r => r.name === name) || {};
    const qualityRankMetric = (name) => qualityRankingRows.find(r => r.name === name) || {};
    const qualitySweepRun = (topN) => qualityOverlaySweepRuns.find(r => Number(r.top_n) === topN) || {};
    const qualityBtMetric = (name) => qualityOverlayBtSummaries.find(r => r.name === name) || {};
    const qBaseTop20 = qualityRankMetric('monthly_top20_model');
    const qSweepTop10Base = qualitySweepRun(10).baseline_test || {};
    const qSweepTop10Best = (qualitySweepRun(10).robust_candidates || [])[0] || {};
    const qBtModelTop10 = qualityBtMetric('test_2024h2_2026_model_top10');
    const qBtOverlayTop10 = qualityBtMetric('test_2024h2_2026_overlay_top10');
    const qAdvance = qualityMetric('advance_good');
    const qOrder = qualityMetric('order_recent');
    const sectorFocusUpdates = [
      {
        title: '수급 데이터 보정',
        body: 'research/전략 데이터셋에서 inst_net_buy_amt·frn_net_buy_amt가 비어 있으면 수량 순매수 × 종가로 금액을 환산합니다. 2020~2022 수량 보강분이 전략/섹터 수급에 반영됩니다.',
      },
      {
        title: '월간 후보 로직 개선',
        body: '기본축+저변동성 RS에서 수주잔고/수주 트리거 + 시장 또는 강한 섹터 + RS/저변동 조합으로 변경했습니다. KOSPI 절대 레벨이 높다는 이유만으로 매수 신호를 끄지 않습니다.',
      },
      {
        title: '주도섹터 매매 로직',
        body: '섹터 점수 55점 이상이면 BUY 후보로 보고, 섹터 내 3개월 RS 리더와 기관집중도 우수 종목 TOP3를 매수합니다. 섹터 점수 30점 미만은 최소 44일 보유 후 EXIT합니다.',
      },
      {
        title: '매핑/데이터 정합성',
        body: 'StockEasy 2026-06-28 스냅샷으로 전수 대조했습니다. 두산에너빌리티는 원자력으로 분리, 솔브레인홀딩스→솔브레인, 인터플렉스→이수페타시스, 펄어비스/091990 바이오 오염 제거, 현대건설→HD현대중공업 교정을 반영했습니다.',
      },
    ];

    return (
      <div className="fade-in" style={{display:'flex',flexDirection:'column',gap:'0.75rem'}}>

        {/* ── 헤더 (제목만) ── */}
        <div style={{display:'flex',alignItems:'center',gap:'0.5rem'}}>
          <span style={{fontSize:'0.95rem',fontWeight:800,color:'var(--accent-mint)'}}>⚗️ 전략 센터</span>
          <span style={{fontSize:'0.72rem',color:'var(--text-secondary)'}}>실시간 추천 종목 + 과거 백테스트 성과</span>
        </div>

        {hubTab==='matrix' && historyAuditNotice && <div style={{padding:'0.55rem 0.7rem',border:'1px solid rgba(217,119,6,0.45)',borderRadius:8,background:'rgba(120,83,12,0.14)',color:'#b45309',fontSize:'0.75rem',lineHeight:1.45}}>
          {historyAuditNotice}
        </div>}

        {/* ── 현재 시장 국면 ── */}
	        {hubTab==='matrix' && marketRegime && (() => {
          const diff = marketRegime.diff_pct || 0;
          const regimeColor = regime==='BULL' ? '#dc2626' : regime==='BEAR' ? '#2563eb' : '#9333ea';
          const regimeBg    = regime==='BULL' ? 'rgba(220,38,38,0.06)' : regime==='BEAR' ? 'rgba(37,99,235,0.06)' : 'rgba(168,85,247,0.06)';
          const regimeBorder= regime==='BULL' ? 'rgba(220,38,38,0.25)' : regime==='BEAR' ? 'rgba(37,99,235,0.25)' : 'rgba(168,85,247,0.25)';
          const regimeEmoji = regime==='BULL' ? '📈' : regime==='BEAR' ? '📉' : '↔️';
          const regimeName  = regime==='BULL' ? '상승장 (BULL)' : regime==='BEAR' ? '하락장 (BEAR)' : '횡보장 (NEUTRAL)';

          // 장세별 PERIOD_RETURNS 인덱스 (순서: 상승장/하락장/회복장/AI랠리/최근/최신)
          const periodIdx = regime==='BULL' ? 0 : regime==='BEAR' ? 1 : null;

          // 동적 장세 이유 (KOSPI vs MA120 데이터 기반)
          const absD = Math.abs(diff).toFixed(1);
          const signD = diff >= 0 ? `+${diff.toFixed(1)}` : diff.toFixed(1);
          const regimeReason = regime==='BULL'
            ? diff > 25
              ? `KOSPI가 MA120 대비 +${absD}% 위 — 강한 상승 추세. 모멘텀·추세추종 전략이 역사적으로 최고 수익을 냈습니다.`
              : diff > 10
                ? `KOSPI가 MA120 대비 +${absD}% 위 — 상승 추세 진행 중. 추세추종·이익가속 전략이 유리합니다.`
                : `KOSPI가 MA120 대비 +${absD}% 위 — 상승 초입 구간. 재무우량·추세 전략을 주목하세요.`
            : regime==='BEAR'
              ? diff < -15
                ? `KOSPI가 MA120 대비 ${absD}% 아래 — 강한 하락 추세. 진입 자동차단 전략과 방어적 접근이 필요합니다.`
                : `KOSPI가 MA120 대비 ${absD}% 아래 — 하락 추세. 하락장 진입 자동차단 전략이 손실을 최소화합니다.`
              : `KOSPI가 MA120 대비 ${signD}% — 방향성 불분명한 횡보 구간. 평균 수익률이 높은 전략을 우선하세요.`;

          // 현재 장세 상위 3 전략 (PERIOD_RETURNS 동적 계산, 하드코딩 없음)
          const top3 = matrixVerified ? [...STRATEGY_HUB_STRATEGIES]
            .filter(s => PERIOD_RETURNS[s.key] !== undefined)
            .sort((a, b) => {
              if (periodIdx !== null) return (PERIOD_RETURNS[b.key][periodIdx] ?? -999) - (PERIOD_RETURNS[a.key][periodIdx] ?? -999);
              const avg = (key) => {
                const values = (PERIOD_RETURNS[key] || []).filter(v => v != null);
                return values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : -999;
              };
              return avg(b.key) - avg(a.key);
            })
            .slice(0, 3) : [];

          return (
            <div className="glass-panel" style={{
              padding:'0.75rem 1.1rem',background:regimeBg,border:`1px solid ${regimeBorder}`,
              display:'flex',flexDirection:'column',gap:'0.45rem',
            }}>
              {/* 행 1: 현재 국면 + KOSPI 수치 */}
              <div style={{display:'flex',alignItems:'center',gap:'0.6rem',flexWrap:'wrap'}}>
                <span style={{fontSize:'1.05rem'}}>{regimeEmoji}</span>
                <span style={{fontWeight:800,fontSize:'0.9rem',color:regimeColor}}>현재: {regimeName}</span>
                <span style={{fontSize:'0.68rem',color:'var(--text-secondary)'}}>
                  KOSPI {marketRegime.kospi?.toLocaleString()} / MA120 {marketRegime.ma120?.toFixed(0)} ({signD}%) · {marketRegime.today}
                </span>
              </div>
              {/* 행 2: 추천 전략 */}
              <div style={{display:'flex',alignItems:'center',gap:'0.4rem',flexWrap:'wrap'}}>
                <span style={{fontSize:'0.7rem',color:'var(--text-secondary)',fontWeight:600,whiteSpace:'nowrap'}}>
                  {matrixVerified ? '추천 전략' : '추천 보류'}
                </span>
                {top3.map((s, i) => {
                  const values = (PERIOD_RETURNS[s.key] || []).filter(v => v != null);
                  const ret = periodIdx !== null
                    ? PERIOD_RETURNS[s.key][periodIdx]
                    : values.reduce((sum, value) => sum + value, 0) / Math.max(1, values.length);
                  return (
                    <button key={s.key}
                      onClick={() => setSelectedStrat(s.key)}
                      style={{
                        padding:'0.22rem 0.65rem',borderRadius:'6px',cursor:'pointer',fontSize:'0.75rem',fontWeight:700,
                        border:`1px solid ${regimeColor}${i===0 ? '88' : '44'}`,
                        background: i===0 ? `${regimeColor}28` : 'rgba(15,23,42,0.04)',
                        color: i===0 ? regimeColor : 'rgba(15,23,42,0.88)',
                      }}>
                      {i+1}. {s.label} ({ret >= 0 ? '+' : ''}{ret?.toFixed(1)}%)
                    </button>
                  );
                })}
                {!matrixVerified && (
                  <span style={{fontSize:'0.7rem',color:'#b45309'}}>
                    실행 명세와 run hash가 검증된 결과가 없어 자동 추천을 표시하지 않습니다.
                  </span>
                )}
              </div>
              {/* 행 3: 이유 설명 */}
              <div style={{fontSize:'0.71rem',color:'rgba(15,23,42,0.88)',lineHeight:1.6}}>
                {regimeReason}
              </div>
            </div>
          );
	        })()}

        {hubTab==='research' && researchGate.blocked && (
          <div data-testid="strategy-research-blocked-banner"
            style={{padding:'0.7rem 0.95rem',border:'1px solid rgba(217,119,6,0.45)',borderRadius:8,
              background:'rgba(120,83,12,0.14)',color:'#b45309',fontSize:'0.74rem',lineHeight:1.55}}>
            <strong style={{fontWeight:800}}>⚠️ 전략 연구 요약 차단 — 성과·추천 미표시</strong>
            <div style={{marginTop:3}}>{researchGate.notice}</div>
          </div>
        )}

        {hubTab==='research' && strategyResearch && anyResearchSectionVisible(researchSections) && (
          <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(320px,1fr))',gap:'0.75rem'}}>
            {researchSections.datasetStats && (
            <div className="glass-panel" style={{padding:'0.85rem 1rem',display:'flex',flexDirection:'column',gap:'0.55rem'}}>
              <div style={{display:'flex',alignItems:'center',justifyContent:'space-between',gap:'0.6rem',flexWrap:'wrap'}}>
                <strong style={{fontSize:'0.84rem',color:'#2563eb'}}>3배 라벨 연구 요약</strong>
                <span style={{fontSize:'0.66rem',color:'var(--text-secondary)'}}>
                  최신 스냅샷 {strategyResearch.latest_snapshot_date || '-'}
                </span>
              </div>
              <div style={{display:'grid',gridTemplateColumns:'repeat(2,minmax(0,1fr))',gap:'0.45rem'}}>
                {[
                  { label:'스냅샷 행수', value: formatCount(strategyResearch?.dataset?.snapshot_rows, 0) },
                  { label:'커버 종목', value: formatCount(strategyResearch?.dataset?.stocks_covered, 0) },
                  { label:'12개월 라벨', value: formatCount(strategyResearch?.dataset?.label_3x_12m_rows, 0) },
                  { label:'월 스냅샷 수', value: formatCount(strategyResearch?.dataset?.snapshot_months, 0) },
                ].map(item => (
                  <div key={item.label} style={{padding:'0.5rem 0.6rem',borderRadius:8,background:'rgba(15,23,42,0.03)',border:'1px solid rgba(15,23,42,0.2)'}}>
                    <div style={{fontSize:'0.64rem',color:'var(--text-secondary)',marginBottom:3}}>{item.label}</div>
                    <div style={{fontSize:'0.92rem',fontWeight:900,color:'#1e293b'}}>{item.value}</div>
                  </div>
                ))}
              </div>
              <div style={{fontSize:'0.69rem',lineHeight:1.6,color:'rgba(15,23,42,0.88)'}}>
                월말 기준 snapshot에서 6개월/12개월 최대 상승률 라벨을 다시 만들고, 휴리스틱 점수와 ML 확률을 함께 비교합니다.
              </div>
            </div>
            )}

            {researchSections.evaluation && (
            <div className="glass-panel" style={{padding:'0.85rem 1rem',display:'flex',flexDirection:'column',gap:'0.55rem'}}>
              <strong style={{fontSize:'0.84rem',color:'#b45309'}}>휴리스틱 vs ML 상위 추천 품질</strong>
              <div style={{display:'grid',gridTemplateColumns:'repeat(2,minmax(0,1fr))',gap:'0.45rem'}}>
                {[
                  { label:'휴리스틱 Top10 정밀도', value: formatPercent(researchEval?.heuristic_top10?.precision), tone:'#b45309' },
                  { label:'ML Top10 정밀도', value: formatPercent(researchEval?.ml_top10?.precision), tone:'#047857' },
                  { label:'휴리스틱 Top20 평균수익', value: formatPercent(researchEval?.heuristic_top20?.avg_forward_ret_12m), tone:'#b45309' },
                  { label:'ML Top20 평균수익', value: formatPercent(researchEval?.ml_top20?.avg_forward_ret_12m), tone:'#047857' },
                ].map(item => (
                  <div key={item.label} style={{padding:'0.5rem 0.6rem',borderRadius:8,background:'rgba(15,23,42,0.03)',border:'1px solid rgba(15,23,42,0.2)'}}>
                    <div style={{fontSize:'0.64rem',color:'var(--text-secondary)',marginBottom:3}}>{item.label}</div>
                    <div style={{fontSize:'0.9rem',fontWeight:900,color:item.tone}}>{item.value}</div>
                  </div>
                ))}
              </div>
              <div style={{fontSize:'0.69rem',lineHeight:1.6,color:'rgba(15,23,42,0.88)'}}>
                목표는 평균 수익률보다 월별 상위 추천의 적중률을 높이는 것입니다. 이 패널은 12개월 내 3배 달성 라벨 기준으로 상위 추천 품질을 비교합니다.
              </div>
            </div>
            )}

            {usMinervini && (
              <div className="glass-panel" style={{padding:'0.85rem 1rem',display:'flex',flexDirection:'column',gap:'0.55rem'}}>
                <div style={{display:'flex',alignItems:'center',justifyContent:'space-between',gap:'0.6rem',flexWrap:'wrap'}}>
                  <strong style={{fontSize:'0.84rem',color:'#0f766e'}}>미국 Minervini 연구</strong>
                  <span style={{fontSize:'0.66rem',color:'var(--text-secondary)'}}>
                    {usMinervini.index || 'NASDAQ100'} · {usMinervini.benchmark || 'QQQ'}
                  </span>
                </div>
                {usMinervini.available ? <>
                  <div style={{display:'grid',gridTemplateColumns:'repeat(2,minmax(0,1fr))',gap:'0.45rem'}}>
                    {[
                      {
                        label:'검증 등급',
                        value:usMinervini.research_grade ? '연구 통과' : usMinervini.pit_reference_complete ? 'PIT 차단' : '민감도',
                        tone:usMinervini.research_grade ? '#047857' : '#b45309',
                      },
                      { label:'전방검증', value:usMinervini.forward_validated ? '통과' : '대기', tone:usMinervini.forward_validated ? '#047857' : '#b45309' },
                      { label:'최상위 CAGR', value:usMinerviniBest.cagr_pct != null ? `${Number(usMinerviniBest.cagr_pct).toFixed(1)}%` : '-', tone:'#0f766e' },
                      { label:'PIT 가격커버', value:usMinerviniBest.pit_price_coverage_min != null ? `${(Number(usMinerviniBest.pit_price_coverage_min) * 100).toFixed(1)}%` : '-', tone:'#1e293b' },
                    ].map(item => (
                      <div key={item.label} style={{padding:'0.5rem 0.6rem',borderRadius:8,background:'rgba(15,23,42,0.03)',border:'1px solid rgba(15,23,42,0.2)'}}>
                        <div style={{fontSize:'0.64rem',color:'var(--text-secondary)',marginBottom:3}}>{item.label}</div>
                        <div style={{fontSize:'0.9rem',fontWeight:900,color:item.tone}}>{item.value}</div>
                      </div>
                    ))}
                  </div>
                  <div style={{fontSize:'0.69rem',lineHeight:1.6,color:'rgba(15,23,42,0.88)'}}>
                    기본 유니버스는 Nasdaq-100 PIT(2007+)이고 벤치마크는 QQQ입니다. 가격 커버리지 99%와 점프 검토를 통과하기 전까지는 연구 통과로 표시하지 않고, 전방 60일과 완결거래 20건 전까지는 `forward_validated`로 승격하지 않습니다.
                  </div>
                  <div style={{fontSize:'0.64rem',color:'var(--text-secondary)',lineHeight:1.5}}>
                    명세 해시 {String(usMinervini.strategy_spec_hash || '-').slice(0, 16)} · 산출 {usMinervini.generated_at ? String(usMinervini.generated_at).slice(0, 19) : '-'}
                  </div>
                </> : (
                  <div style={{fontSize:'0.72rem',color:'#b45309',lineHeight:1.6}}>
                    미국 Minervini PIT 산출물이 아직 없습니다. Nasdaq-100 PIT/QQQ 기준 백테스트를 먼저 실행해야 합니다.
                  </div>
                )}
              </div>
            )}

            {researchSections.qualityValidation && strategyResearch?.quality_factor_validation && (
              <div className="glass-panel" style={{padding:'0.85rem 1rem',display:'flex',flexDirection:'column',gap:'0.55rem'}}>
                <div style={{display:'flex',alignItems:'center',justifyContent:'space-between',gap:'0.6rem',flexWrap:'wrap'}}>
                  <strong style={{fontSize:'0.84rem',color:'#0284c7'}}>수주·품질 지표 검증</strong>
                  <span style={{fontSize:'0.66rem',color:'var(--text-secondary)'}}>
                    PIT 검증 · {strategyResearch.quality_factor_validation.as_of_cutoff || '-'} 컷오프
                  </span>
                </div>
                <div style={{display:'grid',gridTemplateColumns:'repeat(2,minmax(0,1fr))',gap:'0.45rem'}}>
                  {[
                    { label:'선수금/계약부채', value: formatSignedPercent(qAdvance.avg_12m), sub:`3배 ${formatPercent(qAdvance.triple_12m, 1)}`, tone:'#047857' },
                    { label:'최근 수주계약', value: formatSignedPercent(qOrder.avg_12m), sub:`3배 ${formatPercent(qOrder.triple_12m, 1)}`, tone:'#047857' },
                    { label:'Top20 기본', value: formatSignedPercent(qBaseTop20.avg_12m), sub:`3배 ${formatPercent(qBaseTop20.triple_12m, 1)}`, tone:'#1e293b' },
                    { label:'라벨 Top10 보조', value: formatSignedPercent(qSweepTop10Best.test_avg12), sub:`기본 ${formatSignedPercent(qSweepTop10Base.avg_12m)}`, tone:(qSweepTop10Best.test_avg12 || 0) >= (qSweepTop10Base.avg_12m || 0) ? '#047857' : '#dc2626' },
                    { label:'실행 Top10 보조', value: formatPercent(qBtOverlayTop10.total_return_pct, 1, { raw: true }), sub:`기본 ${formatPercent(qBtModelTop10.total_return_pct, 1, { raw: true })}`, tone:(qBtOverlayTop10.total_return_pct || 0) >= (qBtModelTop10.total_return_pct || 0) ? '#047857' : '#dc2626' },
                  ].map(item => (
                    <div key={item.label} style={{padding:'0.5rem 0.6rem',borderRadius:8,background:'rgba(15,23,42,0.03)',border:'1px solid rgba(15,23,42,0.2)'}}>
                      <div style={{fontSize:'0.64rem',color:'var(--text-secondary)',marginBottom:3}}>{item.label}</div>
                      <div style={{fontSize:'0.9rem',fontWeight:900,color:item.tone}}>{item.value}</div>
                      <div style={{fontSize:'0.62rem',color:'rgba(15,23,42,0.88)',marginTop:2}}>{item.sub}</div>
                    </div>
                  ))}
                </div>
                <div style={{fontSize:'0.69rem',lineHeight:1.6,color:'rgba(15,23,42,0.88)'}}>
                  결론: 라벨 검증에서는 Top10 보조조합이 좋아 보였지만, 다음 거래일 시가 진입·월별 리밸런싱 실행 백테스트에서는 기본 ML Top10보다 크게 낮았습니다. 이 지표들은 매수 랭킹으로 채택하지 않고, 후보 설명용 촉매/주의 근거로만 봅니다.
                </div>
                {qualityOverlayTop10.length > 0 && (
                  <div style={{display:'flex',flexDirection:'column',gap:'0.32rem'}}>
                    <div style={{fontSize:'0.68rem',fontWeight:800,color:'#dc2626'}}>현재 보조랭킹 Top5 · 실행검증 실패로 매수랭킹 미채택</div>
                    {qualityOverlayTop10.map(item => (
                      <button key={`qov-${item.stock_code}`}
                        onClick={() => { changeStock(item.stock_code); changeTab('analysis'); }}
                        style={{display:'flex',alignItems:'center',justifyContent:'space-between',gap:'0.55rem',padding:'0.45rem 0.55rem',borderRadius:8,cursor:'pointer',background:'rgba(15,23,42,0.03)',border:'1px solid rgba(15,23,42,0.2)',color:'rgba(15,23,42,0.88)'}}>
                        <span style={{fontSize:'0.7rem',fontWeight:800}}>{item.stock_name} <span style={{fontSize:'0.62rem',color:'var(--text-secondary)'}}>{item.stock_code}</span></span>
                        <span style={{fontSize:'0.65rem',color:'#334155'}}>
                          보조 {(Number(item.quality_overlay_score || 0) * 100).toFixed(1)} · 수주{item.order_recent ? '✓' : '-'} · 현금{item.cash_good ? '✓' : '-'} · 재고{item.inventory_good ? '감점' : '-'}
                        </span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}

            {researchSections.rankings && (
            <div className="glass-panel" style={{padding:'0.85rem 1rem',display:'flex',flexDirection:'column',gap:'0.55rem'}}>
              <strong style={{fontSize:'0.84rem',color:'#15803d'}}>현재 국면 전략 우선순위</strong>
              {matrixVerified ? <div style={{display:'flex',flexDirection:'column',gap:'0.42rem'}}>
                {currentStrategyRanks.map((item, idx) => (
                  <button key={item.strategy}
                    onClick={() => { setSelectedStrat(item.strategy); pickStrategy(); }}
                    style={{display:'flex',alignItems:'center',justifyContent:'space-between',gap:'0.65rem',padding:'0.5rem 0.65rem',borderRadius:8,cursor:'pointer',background:idx===0?'rgba(22,163,74,0.12)':'rgba(15,23,42,0.03)',border:`1px solid ${idx===0?'rgba(22,163,74,0.28)':'rgba(15,23,42,0.06)'}`,color:'rgba(15,23,42,0.88)'}}>
                    <span style={{fontSize:'0.74rem',fontWeight:700}}>{idx + 1}. {item.label}</span>
                    <span style={{fontSize:'0.8rem',fontWeight:900,color:(item.avg_ret ?? 0) >= 0 ? '#047857' : '#2563eb'}}>{formatSignedPercent(item.avg_ret, 1, { raw: true })}</span>
                  </button>
                ))}
              </div> : (
                <div style={{fontSize:'0.72rem',color:'#b45309',lineHeight:1.6}}>
                  실행 명세가 검증되지 않아 국면별 전략 순위를 표시하지 않습니다.
                </div>
              )}
              <div style={{fontSize:'0.69rem',lineHeight:1.6,color:'rgba(15,23,42,0.88)'}}>
                {matrixVerified
                  ? `현재 장세는 ${strategyResearch?.strategy_rankings?.regime?.regime || '-'}로 판정되었고, 같은 계열 기간의 검증 수익률 평균으로 우선순위를 계산합니다.`
                  : '시장 국면은 표시하되 백테스트 검증이 끝날 때까지 전략 추천에는 연결하지 않습니다.'}
              </div>
            </div>
            )}

            {researchSections.rankings && (
            <div className="glass-panel" style={{padding:'0.85rem 1rem',display:'flex',flexDirection:'column',gap:'0.55rem'}}>
              <strong style={{fontSize:'0.84rem',color:'#6d28d9'}}>현재 3배 후보 비교</strong>
              <div style={{display:'grid',gridTemplateColumns:'repeat(2,minmax(0,1fr))',gap:'0.6rem'}}>
                <div>
                  <div style={{fontSize:'0.68rem',fontWeight:800,color:'#047857',marginBottom:'0.35rem'}}>ML 상위 5</div>
                  <div style={{display:'flex',flexDirection:'column',gap:'0.32rem'}}>
                    {currentMlTop.map(item => (
                      <div key={`ml-${item.stock_code}`} style={{padding:'0.42rem 0.5rem',borderRadius:8,background:'rgba(15,23,42,0.03)',border:'1px solid rgba(15,23,42,0.2)'}}>
                        <div style={{fontSize:'0.72rem',fontWeight:800,color:'#1e293b'}}>{item.stock_name} <span style={{fontSize:'0.64rem',color:'var(--text-secondary)'}}>{item.stock_code}</span></div>
                        <div style={{fontSize:'0.64rem',color:'rgba(15,23,42,0.88)',marginTop:2}}>
                          {item.sector_large || '-'} · ML {(Number(item.model_score_12m || 0) * 100).toFixed(1)}% · PBR {item.pbr ? Number(item.pbr).toFixed(2) : '-'}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
                <div>
                  <div style={{fontSize:'0.68rem',fontWeight:800,color:'#b45309',marginBottom:'0.35rem'}}>휴리스틱 상위 5</div>
                  <div style={{display:'flex',flexDirection:'column',gap:'0.32rem'}}>
                    {currentHeuristicTop.map(item => (
                      <div key={`heur-${item.stock_code}`} style={{padding:'0.42rem 0.5rem',borderRadius:8,background:'rgba(15,23,42,0.03)',border:'1px solid rgba(15,23,42,0.2)'}}>
                        <div style={{fontSize:'0.72rem',fontWeight:800,color:'#1e293b'}}>{item.stock_name} <span style={{fontSize:'0.64rem',color:'var(--text-secondary)'}}>{item.stock_code}</span></div>
                        <div style={{fontSize:'0.64rem',color:'rgba(15,23,42,0.88)',marginTop:2}}>
                          {item.sector_large || '-'} · 점수 {Number(item.heuristic_score || 0).toFixed(1)} · 60일수익 {item.ret_60d != null ? `${(Number(item.ret_60d) * 100).toFixed(1)}%` : '-'}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>
            )}
          </div>
        )}

        {hubTab==='matrix' && (backtestMatrixError || (backtestMatrix && !matrixVerified)) && (
          <div style={{padding:'0.65rem 0.9rem',borderRadius:6,
            background:'rgba(234,88,12,0.08)',border:'1px solid rgba(234,88,12,0.3)',
            color:'#c2410c',fontSize:'0.72rem',lineHeight:1.55}}>
            {backtestMatrixError
              ? `백테스트 API 오류: ${backtestMatrixError}`
              : backtestMatrix?.selection_required
                ? '선택 run registry가 비어 있어 성과와 추천을 표시하지 않습니다. 실행 명세와 검증 artifact가 연결된 run hash를 먼저 선택해야 합니다.'
                : `선택된 백테스트 ${matrixResults.length}건이 검증 게이트를 통과하지 못했습니다. 성과와 추천은 자동 차단됩니다.`}
          </div>
        )}

        {hubTab==='matrix' && backtestMatrix?.governance && (
          <div style={{padding:'0.7rem 0.9rem',borderRadius:8,
            background:'rgba(15,118,110,0.08)',border:'1px solid rgba(37,99,235,0.25)',
            color:'#0f766e',fontSize:'0.72rem',lineHeight:1.6}}>
            실전 승인 {backtestMatrix.governance.counts?.live_eligible || 0}개 · 종이운용 핵심 {backtestMatrix.governance.counts?.paper_core || 0}개 · 공격 위성 {backtestMatrix.governance.counts?.offensive_satellite || 0}개 · 검증 대기 {backtestMatrix.governance.counts?.validation_queue || 0}개 · 퇴역 {backtestMatrix.governance.counts?.retired || 0}개. 자동매매는 비활성화 상태입니다.
            {backtestMatrix.w5_distribution_label && (
              <div style={{marginTop:4,color:'#334155'}}>
                구간 수익률 기준: <b>무작위 선택 순서 12회 중앙값</b>(W5 {backtestMatrix.w5_distribution_label}, 같은 데이터 지문) — 순서가 고정된 전략은 1회 값.
                이전(10-04 선택 run) 값은 매트릭스의 '정정 전 값 보기'로 볼 수 있습니다. 등급은 W6 결정(2026-10-08) 반영.
              </div>
            )}
          </div>
        )}

        {hubTab==='matrix' && strategyCenterAudit && (
          <div style={{padding:'0.7rem 0.9rem',borderRadius:8,
            background:'rgba(180,83,9,0.07)',border:'1px solid rgba(180,83,9,0.28)',
            color:'#92400e',fontSize:'0.72rem',lineHeight:1.6}}>
            <div style={{fontWeight:800,marginBottom:3}}>재검증 감사 · {strategyCenterAudit.selected_suite_count || 0}개 전략 / {strategyCenterAudit.period_cell_count || 0}개 구간</div>
            <div>
              수정 후 재검증 후보 <b>{strategyCenterAudit.counts?.revalidate_after_repair || 0}</b>개 · 방법론 재검증 필요 <b>{strategyCenterAudit.counts?.blocked_by_methodology || 0}</b>개 · 그중 성과 유망 <b>{strategyCenterAudit.promising_but_blocked_count || 0}</b>개
            </div>
            <div style={{marginTop:3,color:'#78350f'}}>
              최신 선택 구간 종료일: <b>{strategyCenterAudit.latest_selected_end_date || '-'}</b>. 데이터·방법론 차단 전략의 과거 수익률은 매수 근거로 자동 승격하지 않습니다.
            </div>
            {(strategyCenterAudit.repair_candidates || []).length > 0 && (
              <div style={{marginTop:3,color:'#9a3412'}}>수정 후 재실행 대상: {strategyCenterAudit.repair_candidates.join(', ')}</div>
            )}
            {strategyCenterAudit.latest_revalidation?.strategies && (
              <div style={{marginTop:3,color:'#7c2d12'}}>
                최근 재검증 결과:{' '}
                {Object.entries(strategyCenterAudit.latest_revalidation.strategies).map(([key, value]) =>
                  `${key} ${value.average_return_pct == null ? '-' : `${value.average_return_pct >= 0 ? '+' : ''}${value.average_return_pct}%`}`
                ).join(' · ')} · 선택 반영 안 함
              </div>
            )}
            {strategyCenterAudit.latest_integrity_audit?.strategies && (
              <div style={{marginTop:5,color:'#1f2937'}}>
                무결성 감사: 스위트 {strategyCenterAudit.latest_integrity_audit.suite_count || 0}/10개 등록 · 생존편향/가격무결성 통과{' '}
                <b>{strategyCenterAudit.latest_integrity_audit.strategies.filter(x => x.price_integrity_passed).length}</b>개 · 재현성 통과{' '}
                <b>{strategyCenterAudit.latest_integrity_audit.strategies.filter(x => x.reproducibility_status === 'passed').length}</b>개 · 승격 준비{' '}
                <b>{strategyCenterAudit.latest_integrity_audit.promotion_count || 0}</b>개
                <div style={{marginTop:3,color:'#4b5563'}}>
                  {strategyCenterAudit.latest_integrity_audit.strategies.map(x =>
                    `${x.strategy}: ${x.promotion_status === 'ready' ? '통과' : `보류(${(x.blockers || []).join(', ')})`}`
                  ).join(' · ')}
                </div>
              </div>
            )}
          </div>
        )}

        {hubTab==='matrix' && forwardValidation && (
          <div data-testid="forward-validation-status" style={{padding:'0.7rem 0.9rem',borderRadius:8,
            background:'rgba(30,64,175,0.06)',border:'1px solid rgba(37,99,235,0.28)',
            color:'#1e3a8a',fontSize:'0.72rem',lineHeight:1.6}}>
            {(() => {
              const policy = forwardValidation.policy || {};
              const statusLabel = {
                passed: '통과',
                early_fail: '조기 실패',
                collecting: '전진검증 진행 중',
                not_started: '미시작',
                unreadable: '결과 읽기 실패',
              }[forwardValidation.status] || '확인 필요';
              const statusColor = forwardValidation.status === 'passed' ? '#047857'
                : forwardValidation.status === 'early_fail' || forwardValidation.status === 'unreadable' ? '#b91c1c'
                : '#1d4ed8';
              return <>
                <div style={{display:'flex',justifyContent:'space-between',alignItems:'center',gap:'0.5rem',flexWrap:'wrap'}}>
                  <div style={{fontWeight:800}}>전진검증 실측 · {forwardValidation.checked_at || '아직 실행 전'}</div>
                  <span style={{fontWeight:800,color:statusColor}}>{statusLabel}</span>
                </div>
                <div style={{marginTop:3,color:'#334155'}}>
                  정책: {policy.horizon_days || 20}거래일 성과 · 전략별 최소 {policy.min_signals || 30}개 신호 · 최소 {policy.min_calendar_days || 90}일 경과
                  {policy.no_automatic_live_approval ? ' · 표본 충족 전 자동 승격 차단' : ''}
                </div>
                {forwardValidation.status === 'collecting' && (
                  <div style={{marginTop:3,color:'#1d4ed8',fontWeight:700}}>
                    현재 상태: 전진검증 진행 중 · 신규 신호를 거래일별로 등록하고 20거래일 경과 후 성과를 자동 계산합니다.
                  </div>
                )}
                {(forwardValidation.strategies || []).length > 0 ? (
                  <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(210px,1fr))',gap:'0.45rem',marginTop:'0.5rem'}}>
                    {forwardValidation.strategies.map((item) => {
                      const itemStatus = item.status === 'passed' ? '통과' : item.status === 'early_fail' ? '조기 실패' : '표본 수집 중';
                      const itemColor = item.status === 'passed' ? '#047857' : item.status === 'early_fail' ? '#b91c1c' : '#1d4ed8';
                      const completed = Number(item.completed || 0);
                      const pending = Number(item.pending || 0);
                      return <div key={`${item.strategy}-${item.strategy_version || ''}`} style={{padding:'0.45rem 0.55rem',border:'1px solid rgba(30,64,175,0.16)',borderRadius:6,background:'rgba(255,255,255,0.52)'}}>
                        <div style={{display:'flex',justifyContent:'space-between',gap:'0.4rem'}}>
                          <b>{item.strategy}</b><b style={{color:itemColor}}>{itemStatus}</b>
                        </div>
                        <div style={{marginTop:2,color:'#334155'}}>
                          완료 <MetricValue row={item} metric="completed" value={completed} digits={0} denominator={item.signal_denominator ?? policy.min_signals} /> · 대기 <MetricValue row={item} metric="pending" value={pending} digits={0} denominator={item.signal_denominator ?? policy.min_signals} /> · 경과 <MetricValue row={item} metric="elapsed_calendar_days" value={item.elapsed_calendar_days} digits={0} denominator={item.calendar_denominator} />
                        </div>
                        <div style={{color:'#475569'}}>
                          평균 <MetricValue row={item} metric="mean_return_pct" value={item.mean_return_pct} digits={2} denominator={item.completed ?? completed} /> · 승률 <MetricValue row={item} metric="win_rate_pct" value={item.win_rate_pct} digits={2} denominator={item.completed ?? completed} />
                        </div>
                      </div>;
                    })}
                  </div>
                ) : (
                  <div style={{marginTop:4,color:'#475569'}}>전진검증 신호가 아직 등록되지 않았습니다. 다음 거래일 수집 체인에서 등록합니다.</div>
                )}
              </>;
            })()}
          </div>
        )}

        {hubTab === 'matrix' && (
          <div data-testid="isolated-sleeve-candidate" className="glass-panel" style={{
            padding:'0.8rem 0.95rem', border:'1px solid rgba(5,150,105,0.35)',
            background:'rgba(5,150,105,0.06)', color:'#065f46',
          }}>
            <div style={{display:'flex',justifyContent:'space-between',alignItems:'center',gap:'0.7rem',flexWrap:'wrap'}}>
              <div>
                <div style={{fontWeight:900,fontSize:'0.84rem'}}>🏅 현재 최선 연구 후보</div>
                <div style={{fontSize:'0.72rem',marginTop:3}}>{ISOLATED_SLEEVE_CANDIDATE.label} · 슬리브 티켓 {ISOLATED_SLEEVE_CANDIDATE.ticketPct}<EvidenceBadge row={{}} metric="ticketPct" denominator={1} status="미분류" /></div>
              </div>
              <span style={{padding:'0.2rem 0.5rem',borderRadius:6,fontSize:'0.64rem',fontWeight:800,border:'1px solid rgba(180,83,9,0.35)',color:'#b45309'}}>
                <EvidenceBadge row={{}} metric="candidate" denominator={12} status="미분류" />
              </span>
            </div>
            <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(105px,1fr))',gap:'0.4rem',marginTop:'0.65rem'}}>
              {[
                ['중앙값', ISOLATED_SLEEVE_CANDIDATE.median],
                ['12회 최저', ISOLATED_SLEEVE_CANDIDATE.minimum],
                ['12회 최고', ISOLATED_SLEEVE_CANDIDATE.maximum],
                ['CV', ISOLATED_SLEEVE_CANDIDATE.cv],
                ['최근 1년', ISOLATED_SLEEVE_CANDIDATE.recent],
                ['통합 MDD', ISOLATED_SLEEVE_CANDIDATE.integratedMdd],
                ['비용 3배', ISOLATED_SLEEVE_CANDIDATE.costStress3x],
              ].map(([label,value]) => (
                <div key={label} style={{padding:'0.42rem 0.5rem',borderRadius:6,background:'rgba(255,255,255,0.7)',border:'1px solid rgba(5,150,105,0.16)'}}>
                  <div style={{fontSize:'0.6rem',color:'#475569'}}>{label}</div>
                  <div style={{fontSize:'0.82rem',fontWeight:900,color:'#047857',marginTop:2}}><MetricValue row={{}} metric={label} value={value} digits={2} denominator={12} status="미분류" />%</div>
                </div>
              ))}
            </div>
            <div style={{fontSize:'0.66rem',lineHeight:1.5,color:'#334155',marginTop:'0.55rem'}}>
              독립 현금·포지션 슬리브 기준 연구 스냅샷입니다. 통합 MDD와 비용 스트레스는 계산됐지만 PIT·90일 모의체결·실행 체결 검증이 끝나기 전에는 실거래 추천·자동주문에 사용하지 않습니다.
            </div>
          </div>
        )}

	        {/* ── 3. 전략 선택 (탭 버튼은 왼쪽 메뉴와 중복이라 제거, 2026-10-05) ── */}
		        {hubTab === 'matrix' && (
		        <div style={{display:'flex',gap:'0.5rem',alignItems:'center',flexWrap:'wrap'}}>
		          <span style={{fontSize:'0.74rem',color:'var(--text-secondary)'}}>전략 선택 → 현재 추천 종목</span>
		          <select
		            value={selectedStrat}
		            onChange={e => { setSelectedStrat(e.target.value); pickStrategy(); }}
		            style={{padding:'0.28rem 0.65rem',borderRadius:'8px',fontSize:'0.8rem',
		              background:'rgba(217,119,6,0.1)',color:'rgba(15,23,42,0.88)',
		              border:'1px solid rgba(217,119,6,0.35)',cursor:'pointer',outline:'none',minWidth:'195px'}}
		          >
		            {availableStrategies.map(s => (
		              <option key={s.key} value={s.key}>{s.label}</option>
		            ))}
		          </select>
		        </div>
		        )}

        {hubTab === 'matrix' && picked && selectedMatrixStrategy && (
          <div ref={pickRef} className="glass-panel" style={{padding:'0.85rem 1rem',display:'flex',flexDirection:'column',gap:'0.75rem',border:'1px solid rgba(37,99,235,0.22)'}}>
            <div style={{display:'flex',justifyContent:'space-between',alignItems:'flex-start',gap:'0.8rem',flexWrap:'wrap'}}>
              <div>
                <div style={{fontSize:'0.9rem',fontWeight:900,color:sel.color || '#1e293b'}}>{selectedMatrixStrategy.label || sel.label}</div>
                <div style={{fontSize:'0.68rem',lineHeight:1.55,color:'var(--text-secondary)',marginTop:3}}>
                  {selectedMatrixStrategy.desc || '선택된 전략의 검증 기록과 현재 조건 충족 종목을 함께 표시합니다.'}
                </div>
              </div>
              <div style={{display:'flex',gap:'0.35rem',flexWrap:'wrap',justifyContent:'flex-end'}}>
                <span style={{fontSize:'0.64rem',fontWeight:800,padding:'0.18rem 0.45rem',borderRadius:5,border:'1px solid rgba(15,23,42,0.2)',color:'#334155'}}>
                  {TIER_KO[selectedGovernance.tier] || selectedGovernance.tier || 'unknown'}
                </span>
                <span
                  title={(selectedGovernance.promotion_blockers || []).length ? `승격 차단: ${selectedGovernance.promotion_blockers.join(', ')}` : '현재 검증 계약 기준의 다음 실행 단계'}
                  style={{fontSize:'0.64rem',fontWeight:800,padding:'0.18rem 0.45rem',borderRadius:5,border:`1px solid ${(readinessColor[selectedGovernance.readiness_state] || '#64748b')}55`,color:readinessColor[selectedGovernance.readiness_state] || '#64748b'}}
                >
                  {READINESS_KO[selectedGovernance.readiness_state] || '상태 미정'}
                </span>
                {governanceBadges(selectedGovernance).map(b => (
                  <span key={b.text} title={b.title} style={{fontSize:'0.64rem',fontWeight:800,padding:'0.18rem 0.45rem',borderRadius:5,border:`1px solid ${b.color}55`,color:b.color}}>{b.text}</span>
                ))}
                <span style={{fontSize:'0.64rem',fontWeight:800,padding:'0.18rem 0.45rem',borderRadius:5,border:'1px solid rgba(217,119,6,0.35)',color:'#b45309'}}>
                  {selectedGovernance.verification_status || strategyMethodology[selectedStrat]?.label || '검증 상태 없음'}
                </span>
                <span style={{fontSize:'0.64rem',fontWeight:800,padding:'0.18rem 0.45rem',borderRadius:5,border:'1px solid rgba(37,99,235,0.28)',color:'#2563eb'}}>
                  avg {selectedGovernance.metrics?.average_return_pct != null ? `${selectedGovernance.metrics.average_return_pct}%` : '-'}
                </span>
                <span style={{fontSize:'0.64rem',fontWeight:800,padding:'0.18rem 0.45rem',borderRadius:5,border:'1px solid rgba(220,38,38,0.22)',color:'#dc2626'}}>
                  최악 {selectedGovernance.metrics?.worst_period_return_pct != null ? `${selectedGovernance.metrics.worst_period_return_pct}%` : '-'}
                </span>
              </div>
            </div>

            <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(118px,1fr))',gap:'0.45rem'}}>
              {selectedPeriods.map(({period,row}) => (
                <div key={period} style={{padding:'0.5rem 0.55rem',borderRadius:8,background:'rgba(15,23,42,0.025)',border:'1px solid rgba(15,23,42,0.16)'}}>
                  <div style={{fontSize:'0.62rem',whiteSpace:'pre-line',lineHeight:1.25,color:'var(--text-secondary)'}}>{period}</div>
                  <div style={{fontSize:'0.94rem',fontWeight:900,marginTop:4,color:row?.total_return_pct > 0 ? '#dc2626' : row?.total_return_pct < 0 ? '#2563eb' : '#334155'}}>
                    {row?.total_return_pct == null ? '-' : `${row.total_return_pct >= 0 ? '+' : ''}${Number(row.total_return_pct).toFixed(1)}%`}
                  </div>
                  <div style={{fontSize:'0.58rem',lineHeight:1.35,color:'rgba(15,23,42,0.68)',marginTop:3}}>
                    MDD {row?.mdd != null ? `${Number(row.mdd).toFixed(1)}%` : '-'} · 거래 {row?.trade_count ?? '-'}
                  </div>
                  {row?.w5 && (
                    <div style={{fontSize:'0.56rem',lineHeight:1.35,color:'#475569',marginTop:2}}
                      title={row.w5.n_random ? `무작위 ${row.w5.n_random}회 · 하위25% ${row.w5.q25_return_pct != null ? Number(row.w5.q25_return_pct).toFixed(1) + '%' : '-'} · 점수 순 ${row.w5.score_return_pct != null ? Number(row.w5.score_return_pct).toFixed(1) + '%' : '-'}` : '선택 순서 고정 전략(1회 값)'}>
                      {row.w5.n_random ? `범위 ${Number(row.w5.min_return_pct).toFixed(0)}~${Number(row.w5.max_return_pct).toFixed(0)}%` : '순서 고정'}
                      {row.pre_correction_return_pct != null && ` · 정정 전 ${row.pre_correction_return_pct >= 0 ? '+' : ''}${Number(row.pre_correction_return_pct).toFixed(1)}%`}
                    </div>
                  )}
                  <div style={{fontSize:'0.56rem',color:row?.methodology?.run_hash ? '#047857' : '#b45309',marginTop:3}}>
                    {row?.methodology?.run_hash ? `run ${String(row.methodology.run_hash).slice(0, 8)}` : 'run 기록 없음'}
                  </div>
                </div>
              ))}
            </div>

            <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(280px,1fr))',gap:'0.65rem'}}>
              <div style={{padding:'0.65rem 0.75rem',borderRadius:8,background:'rgba(5,150,105,0.06)',border:'1px solid rgba(5,150,105,0.22)'}}>
                <div style={{display:'flex',justifyContent:'space-between',alignItems:'center',gap:'0.5rem',marginBottom:'0.45rem'}}>
                  <strong style={{fontSize:'0.76rem',color:'#047857'}}>현재 조건 충족 매수 후보</strong>
                  <span style={{fontSize:'0.62rem',color:'var(--text-secondary)'}}>
                    {strategySignalsLoading ? '계산 중' : `${selectedBuyCandidates.length}개`}
                  </span>
                </div>
                {selectedBuyCandidates.length ? (
                  <div style={{display:'flex',flexDirection:'column',gap:'0.35rem'}}>
                    {selectedBuyCandidates.slice(0, 8).map((item, idx) => (
                      <button key={`${item.stock_code}-${idx}`} onClick={() => { changeStock(item.stock_code); changeTab('analysis'); }}
                        style={{display:'grid',gridTemplateColumns:'minmax(0,1fr) auto',gap:'0.45rem',alignItems:'center',textAlign:'left',padding:'0.45rem 0.5rem',borderRadius:7,cursor:'pointer',background:'rgba(255,255,255,0.55)',border:'1px solid rgba(15,23,42,0.16)',color:'inherit'}}>
                        <span>
                          <span style={{fontSize:'0.72rem',fontWeight:850,color:'#1e293b'}}>{item.stock_name}</span>
                          <span style={{fontSize:'0.62rem',color:'var(--text-secondary)',marginLeft:5}}>{item.stock_code}</span>
                          {item.reason && <div style={{fontSize:'0.6rem',color:'rgba(15,23,42,0.68)',marginTop:2,whiteSpace:'nowrap',overflow:'hidden',textOverflow:'ellipsis'}}>{item.reason}</div>}
                        </span>
                        <span style={{fontSize:'0.68rem',fontWeight:800,color:'#047857'}}>
                          {item.score != null ? String(item.score) : item.price != null ? Number(item.price).toLocaleString() : '-'}
                        </span>
                      </button>
                    ))}
                  </div>
                ) : (
                  <div style={{fontSize:'0.7rem',lineHeight:1.55,color:'#0f766e'}}>
                    {selectedSignalPayload?.message || (strategySignalsLoading ? '현재 조건 충족 종목을 계산하고 있습니다.' : '현재 기준으로 신규 매수 후보가 없습니다.')}
                  </div>
                )}
              </div>

              <div style={{padding:'0.65rem 0.75rem',borderRadius:8,background:'rgba(220,38,38,0.045)',border:'1px solid rgba(220,38,38,0.18)'}}>
                <div style={{display:'flex',justifyContent:'space-between',alignItems:'center',gap:'0.5rem',marginBottom:'0.45rem'}}>
                  <strong style={{fontSize:'0.76rem',color:'#dc2626'}}>현재 매도/리스크 후보</strong>
                  <span style={{fontSize:'0.62rem',color:'var(--text-secondary)'}}>{selectedSellCandidates.length}개</span>
                </div>
                {selectedSellCandidates.length ? (
                  <div style={{display:'flex',flexDirection:'column',gap:'0.35rem'}}>
                    {selectedSellCandidates.slice(0, 8).map((item, idx) => (
                      <button key={`${item.stock_code}-${idx}`} onClick={() => { changeStock(item.stock_code); changeTab('analysis'); }}
                        style={{display:'grid',gridTemplateColumns:'minmax(0,1fr) auto',gap:'0.45rem',alignItems:'center',textAlign:'left',padding:'0.45rem 0.5rem',borderRadius:7,cursor:'pointer',background:'rgba(255,255,255,0.55)',border:'1px solid rgba(15,23,42,0.16)',color:'inherit'}}>
                        <span>
                          <span style={{fontSize:'0.72rem',fontWeight:850,color:'#1e293b'}}>{item.stock_name}</span>
                          <span style={{fontSize:'0.62rem',color:'var(--text-secondary)',marginLeft:5}}>{item.stock_code}</span>
                          {item.reason && <div style={{fontSize:'0.6rem',color:'rgba(15,23,42,0.68)',marginTop:2,whiteSpace:'nowrap',overflow:'hidden',textOverflow:'ellipsis'}}>{item.reason}</div>}
                        </span>
                        <span style={{fontSize:'0.68rem',fontWeight:800,color:'#dc2626'}}>
                          {item.score != null ? String(item.score) : item.price != null ? Number(item.price).toLocaleString() : '-'}
                        </span>
                      </button>
                    ))}
                  </div>
                ) : (
                  <div style={{fontSize:'0.7rem',lineHeight:1.55,color:'#b91c1c'}}>
                    현재 기준 매도 후보가 없습니다.
                  </div>
                )}
              </div>
            </div>

            <div style={{fontSize:'0.64rem',lineHeight:1.5,color:'var(--text-secondary)'}}>
              후보 산출 방식: {selectedSignalPayload?.mode || '로딩 중'} · 갱신 {selectedSignalPayload?.updated_at || '-'}.
              백테스트 기록은 선택 registry의 run hash 기준이며, 최근 재무/현금흐름 개선 후에는 재검증이 필요할 수 있습니다.
            </div>
          </div>
        )}

        {hubTab === 'desc' && selectedStrat === 'sector_focus' && (
          <div className="glass-panel" style={{
            padding:'0.85rem 1rem',
            border:'1px solid rgba(192,132,252,0.28)',
            background:'rgba(192,132,252,0.06)',
          }}>
            <div style={{display:'flex',alignItems:'center',justifyContent:'space-between',gap:'0.8rem',flexWrap:'wrap',marginBottom:'0.6rem'}}>
              <strong style={{fontSize:'0.86rem',color:'#7e22ce'}}>V-SECTOR 주도섹터 전략</strong>
              <span style={{fontSize:'0.72rem',color:'var(--text-secondary)'}}>
                run {strategyMethodology.sector_focus?.results?.[0]?.methodology?.run_hash || '선택 필요'}
              </span>
            </div>
            <div style={{display:'grid',gridTemplateColumns:'repeat(6,minmax(78px,1fr))',gap:'0.35rem',marginBottom:'0.75rem'}}>
              {STRATEGY_HUB_PERIOD_LABELS.map((label, i) => {
                const v = PERIOD_RETURNS.sector_focus?.[i] ?? null;
                return (
                  <div key={label} style={{padding:'0.45rem 0.5rem',borderRadius:6,background:'rgba(0,0,0,0.18)',border:'1px solid rgba(15,23,42,0.2)'}}>
                    <div style={{whiteSpace:'pre-line',fontSize:'0.62rem',color:'var(--text-secondary)',lineHeight:1.25}}>{label}</div>
                    <div style={{fontSize:'0.9rem',fontWeight:900,color:clrRet(v),marginTop:3}}>{v == null ? '-' : fmtRet(v)}</div>
                  </div>
                );
              })}
            </div>
            <div style={{display:'grid',gridTemplateColumns:'repeat(2,minmax(0,1fr))',gap:'0.45rem'}}>
              {sectorFocusUpdates.map(item => (
                <div key={item.title} style={{padding:'0.55rem 0.65rem',borderRadius:6,background:'rgba(255,255,255,0.45)',border:'1px solid rgba(15,23,42,0.2)'}}>
                  <div style={{fontSize:'0.74rem',fontWeight:800,color:'#7e22ce',marginBottom:3}}>{item.title}</div>
                  <div style={{fontSize:'0.7rem',color:'rgba(15,23,42,0.88)',lineHeight:1.55}}>{item.body}</div>
                </div>
              ))}
            </div>
          </div>
        )}

	        {hubTab === 'matrix' && (() => {
	          const thSt = {padding:'0.45rem 0.6rem',background:'rgba(30,58,138,0.4)',
	            borderBottom:'2px solid rgba(37,99,235,0.35)',position:'sticky',top:0,zIndex:5,
	            color:'rgba(15,23,42,0.88)',fontWeight:600};
          return (
            <React.Fragment>
            <div className="glass-panel" style={{overflow:'clip'}}>
              <div style={{padding:'0.65rem 1rem',borderBottom:'1px solid var(--glass-border)',
                display:'flex',alignItems:'center',gap:'1rem',flexWrap:'wrap'}}>
                <span style={{fontWeight:700,fontSize:'0.88rem'}}>전략 × 기간 성과 매트릭스</span>
                <span style={{fontSize:'0.7rem',color:'var(--text-secondary)'}}>
                  백테스트 API 수익률(%) · 클릭 → 추천종목
                </span>
                <span style={{fontSize:'0.66rem',color:'#b45309',fontWeight:600}}>
                  실행 명세·run hash가 없는 결과는 레거시 참고값이며 전략 추천과 순위 산정에 사용하지 않습니다.
                </span>
                <span style={{fontSize:'0.66rem',color:'var(--text-secondary)'}}>
                  구간 수익률은 6개 구간 백테스트 결과입니다. PIT 검증·PIT 근사·레거시는 실행 완료 여부가 아니라 데이터 검증 수준이며,
                  연속운용 실측은 별도 단일계좌 실행이 있는 전략만 표시합니다.
                </span>
                <label style={{fontSize:'0.68rem',display:'flex',alignItems:'center',gap:4,cursor:'pointer'}}>
                  <input type="checkbox" checked={showRetired} onChange={e => setShowRetired(e.target.checked)} />
                  퇴역 포함 보기 ({availableStrategies.filter(s => (strategyGovernance[s.key] || {}).tier === 'retired').length})
                </label>
                {backtestMatrix?.w5_distribution_label && (
                  <label style={{fontSize:'0.68rem',display:'flex',alignItems:'center',gap:4,cursor:'pointer'}}
                    title="정정 전 = 10-04 선택 run(종목코드 순 선착순·현재 종목 목록·기업행위 미보정 등이 섞인 값). 최악 구간·낙폭 열과 등급은 항상 현재(W5) 기준">
                    <input type="checkbox" checked={showPreCorrection} onChange={e => setShowPreCorrection(e.target.checked)} />
                    정정 전 값 보기
                  </label>
                )}
                {showPreCorrection && (
                  <span style={{fontSize:'0.64rem',fontWeight:800,color:'#b91c1c'}}>정정 전(10-04) 값 표시 중 — 비교 참고용</span>
                )}
              </div>
              <div style={{overflowX:'auto'}}>
                <table style={{width:'100%',borderCollapse:'collapse',fontSize:'0.78rem'}}>
                  <thead>
                    <tr>
                      <th style={{...thSt,minWidth:'140px',textAlign:'left'}}>전략</th>
                      {STRATEGY_HUB_PERIOD_LABELS.map((p,i) => (
                        <th key={i} style={{...thSt,minWidth:'82px',whiteSpace:'pre-line',textAlign:'center',fontSize:'0.66rem',lineHeight:1.3}}>
                          {p}
                        </th>
                      ))}
	                      <th style={{...thSt,minWidth:'64px',textAlign:'center',fontSize:'0.66rem',cursor:'pointer',userSelect:'none'}}
	                        title="클릭: 평균수익 정렬 (오름/내림 토글)"
	                        onClick={() => setStratSort(p => ({ key:'avg', dir: p.key==='avg' && p.dir==='desc' ? 'asc' : 'desc' }))}
	                      >avg {stratSort.key==='avg' ? (stratSort.dir==='desc' ? '▼' : '▲') : '↕'}<br/><span style={{fontSize:'0.58rem',opacity:0.6}}>(전기간 평균)</span></th>
	                      <th style={{...thSt,minWidth:'64px',textAlign:'center',fontSize:'0.66rem'}}>양수 구간</th>
	                      <th style={{...thSt,minWidth:'58px',textAlign:'center',fontSize:'0.66rem'}} title="6개 구간 중 가장 나쁜 구간 수익률 (결정 D3, 2026-10-07)">최악 구간</th>
	                      <th style={{...thSt,minWidth:'58px',textAlign:'center',fontSize:'0.66rem'}} title="구간별 최대 낙폭 중 가장 나쁜 값. 한 구간이라도 기록이 없으면 '위험 지표 없음'">최대 낙폭</th>
	                      <th style={{...thSt,minWidth:'58px',textAlign:'center',fontSize:'0.66rem'}} title="평균 수익률 ÷ |최대 낙폭| — W4·W5 뒤 1순위 정렬 기준 예정(결정 D3)">평균÷낙폭</th>
                      <th style={{...thSt,minWidth:'76px',textAlign:'center',fontSize:'0.66rem',background:'rgba(5,150,105,0.18)',borderLeft:'2px solid rgba(5,150,105,0.4)',cursor:'pointer',userSelect:'none'}}
	                        title="클릭: 누적수익 정렬 (오름/내림 토글)"
	                        onClick={() => setStratSort(p => ({ key:'cum', dir: p.key==='cum' && p.dir==='desc' ? 'asc' : 'desc' }))}
                      >연속운용 실측 {stratSort.key==='cum' ? (stratSort.dir==='desc' ? '▼' : '▲') : '↕'}<br/><span style={{fontSize:'0.55rem',opacity:0.7}}>2020.03~2026.03 단일계좌, 참고용(미등록)</span></th>
                      <th style={{...thSt,minWidth:'96px',textAlign:'center',fontSize:'0.66rem'}} title="QuantStats 일간 곡선 기준. 근사=거래로그+가격 MTM 재구성(엔진 MDD와 일치 확인된 전략만 신뢰)">QuantStats<br/><span style={{fontSize:'0.55rem',opacity:0.6}}>Sharpe · MDD</span></th>
                      <th style={{...thSt,minWidth:'130px',textAlign:'left',fontSize:'0.66rem'}}>강점 요약</th>
                    </tr>
                  </thead>
                  <tbody>
                    {availableStrategies.filter(s => showRetired || (strategyGovernance[s.key] || {}).tier !== 'retired' || s.key === selectedStrat).map(s => {
                        // 평균/누적을 PERIOD_RETURNS에서 직접 계산 (하드코딩 avgRet 불일치 방지, 2026-07-11 재검증)
                        const rets0 = PERIOD_RETURNS[s.key] || [];
                        const valid0 = rets0.filter(v => v != null);
                        const dynAvg = valid0.length ? Math.round(valid0.reduce((a,b)=>a+b,0)/valid0.length*10)/10 : 0;
                        // 2026-07-17: 독립구간 복리곱(가짜 연속운용) 폐기 → 진짜 단일계좌 연속백테스트 실측치로 교체.
                        const dynCum = contReturns[s.key]?.ret ?? null;
                        return { ...s, dynAvg, dynCum };
                      })
                      .sort((a,b) => {
                        if (!stratSort.key) return 0;
                        const va = stratSort.key==='avg' ? a.dynAvg : a.dynCum;
                        const vb = stratSort.key==='avg' ? b.dynAvg : b.dynCum;
                        return stratSort.dir==='desc' ? vb-va : va-vb;
                      })
                      .map((s, si) => {
                      const rets = PERIOD_RETURNS[s.key] || [];
                      const validRets = rets.filter(v => v != null);
                      const maxRet = validRets.length ? Math.max(...validRets) : null;
                      const isSelected = selectedStrat === s.key;
                      return (
                        <tr key={s.key}
                          style={{background: isSelected ? 'rgba(217,119,6,0.07)' : si%2===0 ? 'transparent' : 'rgba(15,23,42,0.013)', cursor:'pointer'}}
                          onMouseOver={e => e.currentTarget.style.background='rgba(15,23,42,0.045)'}
                          onMouseOut={e => e.currentTarget.style.background= isSelected ? 'rgba(217,119,6,0.07)' : si%2===0 ? 'transparent' : 'rgba(15,23,42,0.013)'}
                          onClick={() => { setSelectedStrat(s.key); pickStrategy(); }}
                        >
                          <td style={{padding:'0.42rem 0.75rem',fontWeight:isSelected?900:700,
	                            borderBottom:'1px solid rgba(15,23,42,0.2)',
	                            color: isSelected ? s.color : '#1e293b',whiteSpace:'nowrap',
	                            borderLeft: isSelected ? `3px solid ${s.color}` : '3px solid transparent'}}>
	                            <span style={{opacity: (strategyGovernance[s.key] || {}).tier === 'retired' ? 0.5 : 1}}>{s.label}</span>
	                            {(strategyGovernance[s.key] || {}).tier === 'retired' && (
	                              <span title="거버넌스 등급 퇴역(retired) — W6 재판정(2026-10-08) 뒤 기본 숨김, '퇴역 포함 보기'로 표시" style={{display:'inline-block',marginLeft:'0.35rem',padding:'0.06rem 0.34rem',borderRadius:'999px',border:'1px solid rgba(100,116,139,0.5)',background:'rgba(100,116,139,0.12)',color:'#475569',fontSize:'0.56rem',fontWeight:800,verticalAlign:'middle'}}>퇴역</span>
	                            )}
	                            {governanceBadges(strategyGovernance[s.key]).map(b => (
	                              <span key={b.text} title={b.title} style={{display:'inline-block',marginLeft:'0.35rem',padding:'0.06rem 0.34rem',borderRadius:'999px',border:`1px solid ${b.color}66`,background:`${b.color}14`,color:b.color,fontSize:'0.56rem',fontWeight:800,verticalAlign:'middle'}}>{b.text}</span>
	                            ))}
	                            {strategyMethodology[s.key] && (
	                              <span style={{
	                                display:'inline-block',
	                                marginLeft:'0.45rem',
	                                padding:'0.08rem 0.38rem',
	                                borderRadius:'999px',
	                                border:`1px solid ${strategyMethodology[s.key].verified ? '#22c55e55' : '#f59e0b55'}`,
	                                background:strategyMethodology[s.key].verified ? '#22c55e18' : '#f59e0b18',
	                                color:strategyMethodology[s.key].verified ? '#15803d' : '#b45309',
	                                fontSize:'0.58rem',
	                                fontWeight:800,
	                                verticalAlign:'middle',
	                              }}>
		                                {strategyMethodology[s.key].label}
	                              </span>
	                            )}
	                          </td>
                          {rets.map((v, i) => {
                            const isBest = v != null && v === maxRet && v > 0;
                            return (
                              <td key={i} style={{
                                padding:'0.35rem 0.4rem',textAlign:'center',
                                borderBottom:'1px solid rgba(15,23,42,0.2)',
                                background: isBest ? 'rgba(220,38,38,0.25)' : v > 0 ? 'rgba(220,38,38,0.07)' : v < 0 ? 'rgba(37,99,235,0.09)' : 'transparent',
                                color: v > 0 ? '#dc2626' : v < 0 ? '#2563eb' : 'rgba(15,23,42,0.88)',
                                fontWeight: isBest ? 900 : 400,
                              }}>
                                {v == null ? '-' : (v >= 0 ? '+' : '') + v.toFixed(1) + '%'}
                              </td>
                            );
                          })}
                          <td style={{padding:'0.35rem 0.4rem',textAlign:'center',
                            borderBottom:'1px solid rgba(15,23,42,0.2)',
                            color: s.dynAvg >= 20 ? '#dc2626' : s.dynAvg >= 10 ? '#b45309' : s.dynAvg >= 0 ? 'rgba(15,23,42,0.88)' : '#2563eb',
                            fontWeight: s.dynAvg >= 20 ? 800 : 600}}>
                            {s.dynAvg >= 0 ? '+' : ''}{s.dynAvg}%
                          </td>
                          {(() => {
                            const total = rets.filter(v => v != null).length;
                            const wins = rets.filter(v => v != null && v > 0).length;
                            const winRate = total > 0 ? wins / total : 0;
                            // 2026-07-17: '연속운용 실측' = 2020.03~2026.03 단일계좌 진짜 연속 백테스트(스냅샷 격리 실행).
                            // 기존 '구간곱 참고'(6개 독립리셋 구간을 곱셈으로 이어붙인 근사치)는 오해 소지가 커 폐기.
                            const cumRet = s.dynCum;
                            const cumTrades = contReturns[s.key]?.trades;
                            return (
                              <React.Fragment>
                                <td style={{padding:'0.35rem 0.4rem',textAlign:'center',
                                  borderBottom:'1px solid rgba(15,23,42,0.2)',
                                  color: winRate >= 0.8 ? '#dc2626' : winRate >= 0.6 ? '#b45309' : winRate >= 0.4 ? 'rgba(15,23,42,0.88)' : '#2563eb',
                                  fontWeight: winRate >= 0.8 ? 800 : 600,
                                  fontSize:'0.75rem'}}>
                                  {wins}/{total}
                                </td>
                                {(() => {
                                  const gm = (strategyGovernance[s.key] || {}).metrics || {};
                                  const cell = {padding:'0.35rem 0.4rem',textAlign:'center',borderBottom:'1px solid rgba(15,23,42,0.2)',fontSize:'0.72rem'};
                                  const none = <span style={{fontSize:'0.58rem',color:'#b45309'}}>위험 지표 없음</span>;
                                  return (
                                    <React.Fragment>
                                      <td style={{...cell,color:(gm.worst_period_return_pct ?? 0) < 0 ? '#2563eb' : 'rgba(15,23,42,0.88)'}}>{gm.worst_period_return_pct != null ? `${gm.worst_period_return_pct}%` : '-'}</td>
                                      <td style={cell}>{gm.max_drawdown_pct != null ? `${gm.max_drawdown_pct}%` : none}</td>
                                      <td style={cell}>{gm.return_to_mdd != null ? gm.return_to_mdd.toFixed(2) : none}</td>
                                    </React.Fragment>
                                  );
                                })()}
                                <td style={{padding:'0.35rem 0.4rem',textAlign:'center',
                                  borderBottom:'1px solid rgba(15,23,42,0.2)',
                                  borderLeft:'2px solid rgba(5,150,105,0.25)',
                                  background: cumRet == null ? 'transparent' : cumRet > 200 ? 'rgba(5,150,105,0.15)' : cumRet > 50 ? 'rgba(5,150,105,0.07)' : cumRet < 0 ? 'rgba(37,99,235,0.08)' : 'transparent',
                                  color: cumRet == null ? 'rgba(15,23,42,0.88)' : cumRet > 200 ? '#047857' : cumRet > 50 ? '#047857' : cumRet >= 0 ? 'rgba(15,23,42,0.6)' : '#2563eb',
                                  fontWeight: cumRet != null && cumRet > 100 ? 800 : 600,
                                  fontSize:'0.8rem'}}
                                  title={cumTrades
                                    ? `연속운용 실측: 거래 ${cumTrades}건, 승률 ${contReturns[s.key]?.win}%`
                                    : (validRets.length
                                      ? `연속운용 실측 결과 없음. 6개 구간 백테스트 평균은 ${s.dynAvg >= 0 ? '+' : ''}${s.dynAvg}%이며, 두 값은 서로 다른 실행입니다.`
                                      : '구간 백테스트 결과 없음')}>
                                  {cumRet == null ? (
                                    validRets.length ? <><span style={{fontSize:'0.62rem',color:'#b45309'}}>연속운용 없음</span><br/><span style={{fontSize:'0.68rem'}}>구간 평균 {s.dynAvg >= 0 ? '+' : ''}{s.dynAvg}%</span></> : '구간 결과 없음'
                                  ) : (cumRet >= 0 ? '+' : '') + cumRet + '%'}
                                </td>
                              </React.Fragment>
                            );
                          })()}
                          {(() => {
                            const q = qsMap[s.key];
                            const approx = q && q.reconstructed_periods > 0;
                            return (
                              <td style={{padding:'0.35rem 0.4rem',textAlign:'center',fontSize:'0.72rem',whiteSpace:'nowrap',
                                borderBottom:'1px solid rgba(15,23,42,0.2)',color: q ? 'rgba(15,23,42,0.88)' : 'rgba(15,23,42,0.25)'}}
                                title={q ? `CAGR ${q.cagr_pct.toFixed(1)}% · KOSPI ${q.kospi_cagr_pct.toFixed(1)}% · 알파 ${q.alpha_annual_pct.toFixed(1)}% · ${q.start}~${q.end}${approx ? ' · 거래로그 재구성 근사 곡선' : ' · 엔진 실측 곡선'}` : 'QuantStats 산출물 없음'}>
                                {q ? `${q.sharpe.toFixed(2)} · ${q.max_drawdown_pct.toFixed(0)}%` : '-'}
                                {q && approx && <span style={{marginLeft:'0.25rem',fontSize:'0.55rem',color:'#b45309'}}>근사</span>}
                              </td>
                            );
                          })()}
                          <td style={{padding:'0.35rem 0.6rem',fontSize:'0.67rem',
                            color:'rgba(15,23,42,0.88)',lineHeight:1.4,
                            borderBottom:'1px solid rgba(15,23,42,0.2)',maxWidth:'180px',overflow:'hidden',
                            whiteSpace:'nowrap',textOverflow:'ellipsis'}}>
                            {strategySummary(s)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <div style={{padding:'0.45rem 0.9rem',fontSize:'0.67rem',color:'rgba(15,23,42,0.88)',borderTop:'1px solid var(--glass-border)'}}>
                API에서 불러온 독립 구간 백테스트 참고값입니다. 실행 명세가 검증되기 전에는 실제 연속운용 수익이나 전략 순위로 해석하지 않습니다.
              </div>
            </div>

            {/* ── 전략 조합 — 병합계좌 실측 결과 (2026-07-18 실데이터 전환) ── */}
            {(() => {
              // 가중평균은 계좌 백테스트가 아니므로 사용하지 않는다.
              // /api/backtest/combinations/list — persist_merged_run으로 등록된
              // 검증 게이트(구성 run 전부 execution 아티팩트 보유) 통과 run만 표시.
              // 2026-07-23: 여러 차례 조합 실험(437%→510%→539%→605%)이 전부 개별 run으로 남아
              // API가 다 반환하므로, 총수익률 내림차순 정렬 + 최고기록만 강조 배지를 달아
              // "현재 채택된 최고 조합"과 "지나간 실험 기록"을 구분되게 표시.
              const rows = [...(comboRuns || [])].sort((a, b) => (b.total_return_pct ?? 0) - (a.total_return_pct ?? 0));
              return (
                <div className="glass-panel" style={{marginTop:'1rem', overflow:'hidden'}}>
                  <div style={{padding:'0.65rem 1rem', borderBottom:'1px solid var(--glass-border)', display:'flex', alignItems:'center', gap:'0.75rem', flexWrap:'wrap'}}>
                    <span style={{fontWeight:700, fontSize:'0.88rem'}}>전략 조합 — 병합계좌 실측</span>
                    <span style={{fontSize:'0.7rem', color:'var(--text-secondary)'}}>
                      여러 전략의 주문을 하나의 1억원 계좌에서 실제 병합 체결 (가중평균 아님 · 구성 run 검증 게이트 통과분만)
                    </span>
                  </div>
                  {comboRunMeta.revalidation_required && (
                    <div style={{padding:'0.65rem 1rem', background:'rgba(217,119,6,0.1)', borderBottom:'1px solid rgba(217,119,6,0.3)', color:'#b45309', fontSize:'0.72rem'}}>
                      ⚠️ {comboRunMeta.performance_notice}
                    </div>
                  )}
                  {rows.length === 0 ? (
                    <div style={{padding:'1rem', fontSize:'0.75rem', color:'var(--text-secondary)'}}>
                      등록된 병합 run이 없습니다.
                    </div>
                  ) : (
                    <div style={{overflowX:'auto'}}>
                      <table style={{width:'100%', borderCollapse:'collapse', fontSize:'0.76rem'}}>
                        <thead>
                          <tr style={{color:'var(--text-secondary)', textAlign:'left'}}>
                            <th style={{padding:'0.45rem 1rem'}}>구성 전략</th>
                            <th style={{padding:'0.45rem 0.6rem'}}>기간</th>
                            <th style={{padding:'0.45rem 0.6rem', textAlign:'right'}}>총수익률</th>
                            <th style={{padding:'0.45rem 0.6rem', textAlign:'right'}}>승률</th>
                            <th style={{padding:'0.45rem 0.6rem', textAlign:'right'}}>최대낙폭(MDD)</th>
                            <th style={{padding:'0.45rem 0.6rem', textAlign:'right'}}>거래</th>
                            <th style={{padding:'0.45rem 0.6rem'}}>검증</th>
                          </tr>
                        </thead>
                        <tbody>
                          {rows.map((run, idx) => (
                            <tr key={run.run_id} style={{borderTop:'1px solid rgba(15,23,42,0.2)',
                              opacity: idx === 0 ? 1 : 0.55}}>
                              <td style={{padding:'0.45rem 1rem'}}>
                                {idx === 0 && !comboRunMeta.revalidation_required && (
                                  <span style={{display:'inline-block', margin:'0.1rem 0.4rem 0.1rem 0',
                                    padding:'0.1rem 0.5rem', borderRadius:'999px', fontSize:'0.66rem', fontWeight:700,
                                    background:'rgba(217,119,6,0.18)', border:'1px solid rgba(217,119,6,0.5)', color:'#b45309'}}>
                                    ★ 현재 최고
                                  </span>
                                )}
                                {(run.components || []).map((c, i) => (
                                  <span key={i} style={{display:'inline-block', margin:'0.1rem 0.25rem 0.1rem 0',
                                    padding:'0.1rem 0.5rem', borderRadius:'999px', fontSize:'0.68rem',
                                    background:'rgba(79,70,229,0.15)', border:'1px solid rgba(79,70,229,0.4)', color:'#4f46e5'}}>
                                    {c.label || c.strategy}
                                  </span>
                                ))}
                              </td>
                              <td style={{padding:'0.45rem 0.6rem', whiteSpace:'nowrap', color:'var(--text-secondary)', fontSize:'0.7rem'}}>
                                {run.start_date?.slice(0,7)} ~ {run.end_date?.slice(0,7)}
                              </td>
                              <td style={{padding:'0.45rem 0.6rem', textAlign:'right', fontWeight:800,
                                color: (run.total_return_pct ?? 0) > 0 ? '#dc2626' : '#2563eb', fontSize:'0.85rem'}}>
                                {run.validation_status === 'revalidation_required'
                                  ? '재검증 대기'
                                  : `${(run.total_return_pct ?? 0) >= 0 ? '+' : ''}${(run.total_return_pct ?? 0).toFixed(1)}%`}
                                {/* 2026-09-11: 헤드라인 수익률만 보면 "폭넓은 전략 우위"처럼 보이지만
                                    실제로는 단일 종목 손익이 대부분을 차지할 수 있다(사용자 제보 계기,
                                    merged_simulator.pnl_concentration() 참조) — 상위1종목 기여도를 함께 노출 */}
                                {run.pnl_concentration?.top1_pct_of_pnl != null && (
                                  <div style={{fontWeight:500, fontSize:'0.62rem', marginTop:'0.15rem',
                                    color: run.pnl_concentration.top1_pct_of_pnl >= 25 ? '#b45309' : 'var(--text-secondary)'}}>
                                    상위1종목({run.pnl_concentration.top1_code}) {run.pnl_concentration.top1_pct_of_pnl.toFixed(0)}% 기여
                                  </div>
                                )}
                              </td>
                              <td style={{padding:'0.45rem 0.6rem', textAlign:'right', color:'rgba(15,23,42,0.88)'}}>
                                {run.win_rate != null ? run.win_rate.toFixed(1) + '%' : '-'}
                              </td>
                              <td style={{padding:'0.45rem 0.6rem', textAlign:'right', color:'#b91c1c'}}>
                                {run.max_drawdown_pct != null ? run.max_drawdown_pct.toFixed(1) + '%' : '-'}
                              </td>
                              <td style={{padding:'0.45rem 0.6rem', textAlign:'right', color:'rgba(15,23,42,0.88)'}}>
                                {run.total_trades?.toLocaleString() ?? '-'}건
                              </td>
                              <td style={{padding:'0.45rem 0.6rem', whiteSpace:'nowrap'}}>
                                {run.validation_status === 'revalidation_required' ? (
                                  <span title={(run.revalidation_reasons || []).join('\n')} style={{padding:'0.1rem 0.45rem', borderRadius:'4px', fontSize:'0.64rem',
                                    background:'rgba(217,119,6,0.14)', border:'1px solid rgba(217,119,6,0.4)', color:'#b45309'}}>
                                    입력데이터 변경
                                  </span>
                                ) : idx === 0 ? (
                                  <span style={{padding:'0.1rem 0.45rem', borderRadius:'4px', fontSize:'0.64rem',
                                    background:'rgba(5,150,105,0.14)', border:'1px solid rgba(5,150,105,0.4)', color:'#047857'}}>
                                    병합체결 검증
                                  </span>
                                ) : (
                                  <span style={{padding:'0.1rem 0.45rem', borderRadius:'4px', fontSize:'0.64rem',
                                    background:'rgba(15,23,42,0.06)', border:'1px solid rgba(15,23,42,0.2)', color:'rgba(15,23,42,0.88)'}}>
                                    이전 실험(참고용)
                                  </span>
                                )}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                      <div style={{padding:'0.5rem 1rem', fontSize:'0.66rem', color:'var(--text-secondary)', borderTop:'1px solid rgba(15,23,42,0.2)'}}>
                        원리: 전략별 신호 공백기의 유휴자본을 다른 전략이 재활용합니다. 저장 수익률은 실행 당시 데이터 스냅샷에만 해당합니다. 이후 가격·재무 데이터가 바뀌면 현재 성과로 표시하지 않고 재검증 대기로 전환합니다. 구성 전략의 신호는 각 전략 단독 계좌에서 생성된 1차 근사이므로 공유자본 완전 결합 시뮬레이션과 구분해 해석해야 합니다.
                      </div>
                    </div>
                  )}
                </div>
              );
            })()}
            {/* ── 복합전략 현재 포지션 ── */}
            {(() => {
              const active = comboPositions.filter(p => p.is_active);
              const recent = comboPositions.filter(p => !p.is_active).slice(0, 15);
              if (comboPositions.length === 0) return null;
              const fmtPct = v => `${v >= 0 ? '+' : ''}${(+v).toFixed(1)}%`;
              const pctColor = v => +v >= 0 ? '#dc2626' : '#2563eb';
              const stratLabel = s => s.replace('combo_', '조합 ').replace('ai_combo', 'AI콤보').replace('combined', '병합');
              return (
                <div className="glass-panel" style={{marginTop:'1rem', overflow:'hidden'}}>
                  <div style={{padding:'0.65rem 1rem', borderBottom:'1px solid var(--glass-border)', display:'flex', alignItems:'center', gap:'0.6rem', flexWrap:'wrap'}}>
                    <span style={{fontWeight:700, fontSize:'0.88rem'}}>복합전략 현재 포지션</span>
                    <span style={{padding:'0.1rem 0.55rem', borderRadius:'999px', fontSize:'0.66rem', fontWeight:700,
                      background:'rgba(5,150,105,0.15)', border:'1px solid rgba(5,150,105,0.4)', color:'#047857'}}>
                      활성 {active.length}종목
                    </span>
                    <span style={{fontSize:'0.7rem', color:'var(--text-secondary)'}}>
                      combo·ai_combo·combined 전략의 peak_holding 기준
                    </span>
                  </div>
                  {active.length > 0 && (
                    <div style={{overflowX:'auto'}}>
                      <table style={{width:'100%', borderCollapse:'collapse', fontSize:'0.76rem'}}>
                        <thead>
                          <tr style={{color:'var(--text-secondary)', textAlign:'left', borderBottom:'1px solid var(--glass-border)'}}>
                            <th style={{padding:'0.4rem 1rem'}}>종목</th>
                            <th style={{padding:'0.4rem 0.6rem'}}>전략</th>
                            <th style={{padding:'0.4rem 0.6rem', textAlign:'right'}}>매수가</th>
                            <th style={{padding:'0.4rem 0.6rem', textAlign:'right'}}>현재가</th>
                            <th style={{padding:'0.4rem 0.6rem', textAlign:'right'}}>수익률</th>
                            <th style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>품질등급</th>
                            <th style={{padding:'0.4rem 0.6rem'}}>진입일</th>
                          </tr>
                        </thead>
                        <tbody>
                          {[...active].sort((a, b) => b.profit_pct - a.profit_pct).map(p => {
                            const gradeColors = {A:'#047857',B:'#0369a1',C:'#92400e',D:'#b45309',F:'#b91c1c'};
                            const gradeColor = gradeColors[p.quality_grade] || '#64748b';
                            return (
                            <tr key={`${p.strategy}-${p.stock_code}-${p.id}`}
                              style={{borderTop:'1px solid rgba(15,23,42,0.08)'}}>
                              <td style={{padding:'0.4rem 1rem'}}>
                                <span style={{fontWeight:700}}>{p.stock_name}</span>
                                <span style={{marginLeft:'0.35rem', fontSize:'0.68rem', color:'var(--text-secondary)'}}>{p.stock_code}</span>
                              </td>
                              <td style={{padding:'0.4rem 0.6rem'}}>
                                <span style={{padding:'0.1rem 0.4rem', borderRadius:'4px', fontSize:'0.65rem',
                                  background:'rgba(79,70,229,0.12)', color:'#4f46e5', border:'1px solid rgba(79,70,229,0.3)'}}>
                                  {stratLabel(p.strategy)}
                                </span>
                              </td>
                              <td style={{padding:'0.4rem 0.6rem', textAlign:'right', color:'var(--text-secondary)', fontVariantNumeric:'tabular-nums'}}>
                                {(+p.buy_price).toLocaleString()}
                              </td>
                              <td style={{padding:'0.4rem 0.6rem', textAlign:'right', fontWeight:600, fontVariantNumeric:'tabular-nums'}}>
                                {(+p.current_price).toLocaleString()}
                              </td>
                              <td style={{padding:'0.4rem 0.6rem', textAlign:'right', fontWeight:800,
                                color: pctColor(p.profit_pct), fontSize:'0.82rem'}}>
                                {fmtPct(p.profit_pct)}
                              </td>
                              <td style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>
                                {p.quality_grade
                                  ? <span style={{padding:'0.1rem 0.45rem', borderRadius:'4px', fontSize:'0.68rem', fontWeight:800,
                                      color: gradeColor, background:`${gradeColor}18`, border:`1px solid ${gradeColor}40`}}>
                                      {p.quality_grade}
                                    </span>
                                  : <span style={{color:'var(--text-secondary)', fontSize:'0.65rem'}}>-</span>}
                              </td>
                              <td style={{padding:'0.4rem 0.6rem', color:'var(--text-secondary)', fontSize:'0.7rem'}}>
                                {p.entry_date}
                              </td>
                            </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  )}
                  {recent.length > 0 && (
                    <details style={{borderTop:'1px solid var(--glass-border)'}}>
                      <summary style={{padding:'0.5rem 1rem', fontSize:'0.72rem', color:'var(--text-secondary)', cursor:'pointer'}}>
                        최근 매도 이력 ({recent.length}건)
                      </summary>
                      <div style={{overflowX:'auto'}}>
                        <table style={{width:'100%', borderCollapse:'collapse', fontSize:'0.72rem'}}>
                          <thead>
                            <tr style={{color:'var(--text-secondary)', borderBottom:'1px solid var(--glass-border)'}}>
                              <th style={{padding:'0.35rem 1rem', textAlign:'left'}}>종목</th>
                              <th style={{padding:'0.35rem 0.6rem', textAlign:'left'}}>전략</th>
                              <th style={{padding:'0.35rem 0.6rem', textAlign:'right'}}>매수가</th>
                              <th style={{padding:'0.35rem 0.6rem', textAlign:'right'}}>매도가</th>
                              <th style={{padding:'0.35rem 0.6rem', textAlign:'right'}}>수익률</th>
                              <th style={{padding:'0.35rem 0.6rem'}}>매도일</th>
                            </tr>
                          </thead>
                          <tbody>
                            {recent.map(p => (
                              <tr key={`sold-${p.strategy}-${p.stock_code}-${p.id}`}
                                style={{borderTop:'1px solid rgba(15,23,42,0.06)', opacity:0.75}}>
                                <td style={{padding:'0.35rem 1rem'}}>
                                  {p.stock_name}
                                  <span style={{marginLeft:'0.35rem', fontSize:'0.65rem', color:'var(--text-secondary)'}}>{p.stock_code}</span>
                                </td>
                                <td style={{padding:'0.35rem 0.6rem', fontSize:'0.65rem', color:'#4f46e5'}}>{stratLabel(p.strategy)}</td>
                                <td style={{padding:'0.35rem 0.6rem', textAlign:'right', fontVariantNumeric:'tabular-nums'}}>{(+p.buy_price).toLocaleString()}</td>
                                <td style={{padding:'0.35rem 0.6rem', textAlign:'right', fontVariantNumeric:'tabular-nums'}}>{(+(p.sold_price || p.sell_price || 0)).toLocaleString()}</td>
                                <td style={{padding:'0.35rem 0.6rem', textAlign:'right', fontWeight:700, color: pctColor(p.profit_pct)}}>{fmtPct(p.profit_pct)}</td>
                                <td style={{padding:'0.35rem 0.6rem', color:'var(--text-secondary)', fontSize:'0.68rem'}}>{(p.sold_at||'').slice(0,10)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </details>
                  )}
                </div>
              );
            })()}

            {/* ── Quality 팩터 현황 ── */}
            {qualityOverview && qualityOverview.total_active > 0 && (() => {
              const gd = qualityOverview.grade_distribution || {};
              const total = qualityOverview.total_active;
              const gradeColors = {A:'#047857',B:'#0369a1',C:'#92400e',D:'#b45309',F:'#b91c1c','N/A':'#64748b'};
              const grades = ['A','B','C','D','F'];
              return (
                <div className="glass-panel" style={{marginTop:'1rem', overflow:'hidden'}}>
                  <div style={{padding:'0.65rem 1rem', borderBottom:'1px solid var(--glass-border)', display:'flex', alignItems:'center', gap:'0.6rem', flexWrap:'wrap'}}>
                    <span style={{fontWeight:700, fontSize:'0.88rem'}}>활성 포지션 Quality 분포</span>
                    <span style={{fontSize:'0.7rem', color:'var(--text-secondary)'}}>전체 {total}종목 · ROE·영업이익률·FCF·부채비율·발생액 5팩터 복합 등급</span>
                  </div>
                  <div style={{padding:'0.75rem 1rem', display:'flex', gap:'0.6rem', flexWrap:'wrap', alignItems:'center'}}>
                    {grades.map(g => gd[g] > 0 && (
                      <div key={g} style={{display:'flex', alignItems:'center', gap:'0.3rem'}}>
                        <span style={{padding:'0.15rem 0.5rem', borderRadius:'4px', fontSize:'0.72rem', fontWeight:800,
                          color: gradeColors[g], background:`${gradeColors[g]}18`, border:`1px solid ${gradeColors[g]}40`}}>
                          {g}
                        </span>
                        <span style={{fontSize:'0.72rem', fontVariantNumeric:'tabular-nums'}}>{gd[g]}종목</span>
                        <span style={{fontSize:'0.66rem', color:'var(--text-secondary)'}}>({Math.round(gd[g]/total*100)}%)</span>
                      </div>
                    ))}
                  </div>
                  {qualityOverview.low_quality_positions?.length > 0 && (
                    <details style={{borderTop:'1px solid var(--glass-border)'}}>
                      <summary style={{padding:'0.5rem 1rem', fontSize:'0.72rem', color:'#b45309', cursor:'pointer', fontWeight:600}}>
                        ⚠ Quality D/F 포지션 ({qualityOverview.low_quality_positions.length}건) — 리밸런싱 검토 필요
                      </summary>
                      <div style={{overflowX:'auto'}}>
                        <table style={{width:'100%', borderCollapse:'collapse', fontSize:'0.72rem'}}>
                          <thead>
                            <tr style={{color:'var(--text-secondary)', borderBottom:'1px solid var(--glass-border)'}}>
                              <th style={{padding:'0.35rem 1rem', textAlign:'left'}}>종목</th>
                              <th style={{padding:'0.35rem 0.6rem', textAlign:'left'}}>전략</th>
                              <th style={{padding:'0.35rem 0.6rem', textAlign:'center'}}>등급</th>
                              <th style={{padding:'0.35rem 0.6rem', textAlign:'right'}}>Quality점수</th>
                              <th style={{padding:'0.35rem 0.6rem', textAlign:'right'}}>수익률</th>
                            </tr>
                          </thead>
                          <tbody>
                            {qualityOverview.low_quality_positions.map(p => (
                              <tr key={`lq-${p.stock_code}`} style={{borderTop:'1px solid rgba(15,23,42,0.06)'}}>
                                <td style={{padding:'0.35rem 1rem'}}>
                                  {p.stock_name}
                                  <span style={{marginLeft:'0.3rem', fontSize:'0.65rem', color:'var(--text-secondary)'}}>{p.stock_code}</span>
                                </td>
                                <td style={{padding:'0.35rem 0.6rem', fontSize:'0.68rem', color:'#4f46e5'}}>{p.strategy}</td>
                                <td style={{padding:'0.35rem 0.6rem', textAlign:'center'}}>
                                  <span style={{padding:'0.1rem 0.4rem', borderRadius:'4px', fontSize:'0.68rem', fontWeight:800,
                                    color: gradeColors[p.quality_grade] || '#64748b',
                                    background:`${gradeColors[p.quality_grade] || '#64748b'}18`}}>
                                    {p.quality_grade}
                                  </span>
                                </td>
                                <td style={{padding:'0.35rem 0.6rem', textAlign:'right', fontVariantNumeric:'tabular-nums'}}>
                                  {p.quality_score != null ? (p.quality_score*100).toFixed(1) : '-'}
                                </td>
                                <td style={{padding:'0.35rem 0.6rem', textAlign:'right', fontWeight:700,
                                  color: +p.profit_pct >= 0 ? '#dc2626' : '#2563eb'}}>
                                  {+p.profit_pct >= 0 ? '+' : ''}{(+p.profit_pct).toFixed(1)}%
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </details>
                  )}
                </div>
              );
            })()}

            {/* ── Risk Parity 포지션 사이즈 분석 ── */}
            {rpAnalysis && rpAnalysis.positions?.length > 0 && (() => {
              const oversize = rpAnalysis.positions.filter(p => p.sizing_status === 'OVERSIZE');
              const portRisk = rpAnalysis.portfolio_daily_risk_pct;
              const rp = rpAnalysis.rp_params;
              return (
                <div className="glass-panel" style={{marginTop:'1rem', overflow:'hidden'}}>
                  <div style={{padding:'0.65rem 1rem', borderBottom:'1px solid var(--glass-border)', display:'flex', alignItems:'center', gap:'0.8rem', flexWrap:'wrap'}}>
                    <span style={{fontWeight:700, fontSize:'0.88rem'}}>Risk Parity 포지션 사이즈 분석</span>
                    <span style={{fontSize:'0.7rem', padding:'0.1rem 0.55rem', borderRadius:'999px',
                      background:'rgba(124,58,237,0.1)', border:'1px solid rgba(124,58,237,0.3)', color:'#6d28d9'}}>
                      목표리스크 {rp.target_risk_pct}% · 최대 {rp.max_position_pct}% · 최소 {(rp.min_ticket_krw/10000).toFixed(0)}만원
                    </span>
                    <span style={{fontSize:'0.72rem', color: portRisk > 15 ? '#b91c1c' : '#047857', fontWeight:700}}>
                      포트폴리오 일일 리스크: {portRisk}%
                    </span>
                    {oversize.length > 0 && (
                      <span style={{fontSize:'0.7rem', color:'#b45309', fontWeight:600}}>
                        ⚠ 과대 포지션 {oversize.length}건 (감소 권장)
                      </span>
                    )}
                  </div>
                  <details style={{borderTop:'1px solid var(--glass-border)'}}>
                    <summary style={{padding:'0.5rem 1rem', fontSize:'0.72rem', color:'var(--text-secondary)', cursor:'pointer'}}>
                      전체 포지션 RP 분석 ({rpAnalysis.positions.length}건) — 변동성 높은 순
                    </summary>
                    <div style={{overflowX:'auto'}}>
                      <table style={{width:'100%', borderCollapse:'collapse', fontSize:'0.72rem'}}>
                        <thead>
                          <tr style={{color:'var(--text-secondary)', borderBottom:'1px solid var(--glass-border)'}}>
                            <th style={{padding:'0.35rem 1rem', textAlign:'left'}}>종목</th>
                            <th style={{padding:'0.35rem 0.6rem', textAlign:'left'}}>전략</th>
                            <th style={{padding:'0.35rem 0.6rem', textAlign:'right'}}>연간변동성</th>
                            <th style={{padding:'0.35rem 0.6rem', textAlign:'right'}}>현재금액</th>
                            <th style={{padding:'0.35rem 0.6rem', textAlign:'right'}}>RP권장</th>
                            <th style={{padding:'0.35rem 0.6rem', textAlign:'center'}}>상태</th>
                            <th style={{padding:'0.35rem 0.6rem', textAlign:'right'}}>수익률</th>
                          </tr>
                        </thead>
                        <tbody>
                          {rpAnalysis.positions.map(p => {
                            const statusColors = {OVERSIZE:'#b45309', UNDERSIZE:'#0369a1', OK:'#047857'};
                            const statusColor = statusColors[p.sizing_status] || '#64748b';
                            return (
                              <tr key={`rp-${p.stock_code}-${p.strategy}`}
                                style={{borderTop:'1px solid rgba(15,23,42,0.06)',
                                  background: p.sizing_status === 'OVERSIZE' ? 'rgba(180,83,9,0.04)' : 'transparent'}}>
                                <td style={{padding:'0.35rem 1rem'}}>
                                  {p.stock_name}
                                  <span style={{marginLeft:'0.3rem', fontSize:'0.65rem', color:'var(--text-secondary)'}}>{p.stock_code}</span>
                                </td>
                                <td style={{padding:'0.35rem 0.6rem', fontSize:'0.68rem', color:'#4f46e5'}}>{p.strategy}</td>
                                <td style={{padding:'0.35rem 0.6rem', textAlign:'right', fontVariantNumeric:'tabular-nums',
                                  color: p.annual_vol_pct > 80 ? '#b91c1c' : p.annual_vol_pct > 50 ? '#b45309' : 'inherit'}}>
                                  {p.annual_vol_pct != null ? `${p.annual_vol_pct}%` : '-'}
                                </td>
                                <td style={{padding:'0.35rem 0.6rem', textAlign:'right', fontVariantNumeric:'tabular-nums'}}>
                                  {(p.current_value/10000).toFixed(0)}만원
                                </td>
                                <td style={{padding:'0.35rem 0.6rem', textAlign:'right', fontVariantNumeric:'tabular-nums', color:'#4f46e5', fontWeight:600}}>
                                  {(p.recommended_ticket/10000).toFixed(0)}만원
                                </td>
                                <td style={{padding:'0.35rem 0.6rem', textAlign:'center'}}>
                                  <span style={{padding:'0.1rem 0.4rem', borderRadius:'4px', fontSize:'0.65rem', fontWeight:700,
                                    color: statusColor, background:`${statusColor}18`, border:`1px solid ${statusColor}40`}}>
                                    {p.sizing_status === 'OVERSIZE' ? '과대' : p.sizing_status === 'UNDERSIZE' ? '과소' : '적정'}
                                  </span>
                                </td>
                                <td style={{padding:'0.35rem 0.6rem', textAlign:'right', fontWeight:700,
                                  color: +p.profit_pct >= 0 ? '#dc2626' : '#2563eb'}}>
                                  {+p.profit_pct >= 0 ? '+' : ''}{(+p.profit_pct).toFixed(1)}%
                                </td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  </details>
                </div>
              );
            })()}
            </React.Fragment>
          );
        })()}

		        {hubTab === 'continuous' && (
	          <div className="glass-panel" style={{padding:'1.25rem',border:'1px solid rgba(234,88,12,0.3)',color:'#c2410c',fontSize:'0.78rem',lineHeight:1.65}}>
		            선택 registry에 연속운용 run hash가 등록되지 않아 표시를 중단했습니다. 동일한 1억원 현금원장, 동적 슬롯, 체결 시점과 비용이 포함된 API 결과만 표시합니다.
	          </div>
	        )}

	        {hubTab === '__disabled_continuous_legacy__' && (() => {
	          const rows = [...STRATEGY_HUB_STRATEGIES]
	            .filter(s => contReturns[s.key])
	            .map(s => {
	              const c = contReturns[s.key];
	              // 시작자본 1억원(=1억 단위) 기준. final/profit은 저장값이 아니라 ret(%)에서 직접 계산한다.
	              return { ...s, ...c, final: 1 + c.ret / 100, profit: c.ret / 100 };
	            })
	            .sort((a, b) => b.ret - a.ret);
	          const avgRet = rows.reduce((sum, r) => sum + r.ret, 0) / Math.max(1, rows.length);
	          const medianRet = rows.length ? [...rows].sort((a, b) => a.ret - b.ret)[Math.floor(rows.length / 2)].ret : 0;
	          const top = rows[0];
	          const thSt = {
	            padding:'0.45rem 0.6rem',
	            background:'rgba(20,83,45,0.36)',
	            borderBottom:'2px solid rgba(22,163,74,0.32)',
	            color:'rgba(15,23,42,0.88)',
	            fontWeight:700,
	            position:'sticky',
	            top:0,
	            zIndex:5,
	          };
	          return (
	            <div className="glass-panel" style={{overflow:'clip'}}>
	              <div style={{padding:'0.8rem 1rem',borderBottom:'1px solid var(--glass-border)',display:'flex',alignItems:'center',justifyContent:'space-between',gap:'0.8rem',flexWrap:'wrap'}}>
	                <div>
	                  <div style={{fontWeight:800,fontSize:'0.9rem',color:'#15803d'}}>1억원 고정 10슬롯 연속운용 백테스트</div>
	                  <div style={{fontSize:'0.7rem',color:'var(--text-secondary)',marginTop:3}}>
	                    2020-03-01~2026-07-03 · 시작자본 1억원 · 1천만원 단위 최대 10종목 · 동적 슬롯 확장 미반영
	                  </div>
	                </div>
	                <div style={{display:'flex',gap:'0.45rem',flexWrap:'wrap'}}>
	                  {[
	                    {label:'예산 방식', value:'고정 10슬롯', tone:'#b45309'},
	                    {label:'최고 전략', value:`${top?.label} ${top?.ret >= 0 ? '+' : ''}${top?.ret.toFixed(1)}%`, tone:'#047857'},
	                    {label:'전체 평균', value:`${avgRet >= 0 ? '+' : ''}${avgRet.toFixed(1)}%`, tone:'#b45309'},
	                    {label:'중앙값', value:`${medianRet >= 0 ? '+' : ''}${medianRet.toFixed(1)}%`, tone:'#0284c7'},
	                  ].map(item => (
	                    <div key={item.label} style={{padding:'0.45rem 0.65rem',borderRadius:6,background:'rgba(0,0,0,0.18)',border:'1px solid rgba(15,23,42,0.2)',minWidth:120}}>
	                      <div style={{fontSize:'0.62rem',color:'var(--text-secondary)',marginBottom:2}}>{item.label}</div>
	                      <div style={{fontSize:'0.84rem',fontWeight:900,color:item.tone}}>{item.value}</div>
	                    </div>
	                  ))}
	                </div>
	              </div>
	              <div style={{overflowX:'auto'}}>
	                <table style={{width:'100%',borderCollapse:'collapse',fontSize:'0.78rem'}}>
	                  <thead>
	                    <tr>
	                      <th style={{...thSt,minWidth:44,textAlign:'center'}}>순위</th>
	                      <th style={{...thSt,minWidth:165,textAlign:'left'}}>전략</th>
	                      <th style={{...thSt,minWidth:82,textAlign:'right'}}>총수익률</th>
	                      <th style={{...thSt,minWidth:90,textAlign:'right'}}>최종금액</th>
	                      <th style={{...thSt,minWidth:90,textAlign:'right'}}>수익금</th>
	                      <th style={{...thSt,minWidth:70,textAlign:'right'}}>거래수</th>
	                      <th style={{...thSt,minWidth:64,textAlign:'right'}}>승률</th>
	                      <th style={{...thSt,minWidth:170,textAlign:'left'}}>판단</th>
	                    </tr>
	                  </thead>
	                  <tbody>
	                    {rows.map((r, i) => {
	                      const isSelected = selectedStrat === r.key;
	                      return (
	                        <tr key={r.key}
	                          onClick={() => { setSelectedStrat(r.key); pickStrategy(); }}
	                          style={{cursor:'pointer',background:isSelected ? 'rgba(22,163,74,0.08)' : i%2 ? 'rgba(15,23,42,0.012)' : 'transparent'}}
	                        >
	                          <td style={{padding:'0.42rem 0.55rem',textAlign:'center',borderBottom:'1px solid rgba(15,23,42,0.2)',color:i<3 ? '#15803d' : 'rgba(15,23,42,0.88)',fontWeight:800}}>{i+1}</td>
	                          <td style={{padding:'0.42rem 0.65rem',borderBottom:'1px solid rgba(15,23,42,0.2)',color:isSelected ? r.color : '#1e293b',fontWeight:800,borderLeft:isSelected ? `3px solid ${r.color}` : '3px solid transparent',whiteSpace:'nowrap'}}>{r.label}</td>
	                          <td style={{padding:'0.42rem 0.6rem',textAlign:'right',borderBottom:'1px solid rgba(15,23,42,0.2)',color:clrRet(r.ret),fontWeight:900}}>{fmtRet(r.ret)}</td>
	                          <td style={{padding:'0.42rem 0.6rem',textAlign:'right',borderBottom:'1px solid rgba(15,23,42,0.2)',color:'rgba(15,23,42,0.88)',fontWeight:700}}>{r.final.toFixed(2)}억</td>
	                          <td style={{padding:'0.42rem 0.6rem',textAlign:'right',borderBottom:'1px solid rgba(15,23,42,0.2)',color:clrRet(r.profit),fontWeight:700}}>{r.profit >= 0 ? '+' : ''}{r.profit.toFixed(2)}억</td>
	                          <td style={{padding:'0.42rem 0.6rem',textAlign:'right',borderBottom:'1px solid rgba(15,23,42,0.2)',color:'rgba(15,23,42,0.88)'}}>{r.trades}</td>
	                          <td style={{padding:'0.42rem 0.6rem',textAlign:'right',borderBottom:'1px solid rgba(15,23,42,0.2)',color:'rgba(15,23,42,0.88)'}}>{r.win == null ? '-' : r.win.toFixed(1)+'%'}</td>
	                          <td style={{padding:'0.42rem 0.7rem',borderBottom:'1px solid rgba(15,23,42,0.2)',fontSize:'0.68rem',color:'rgba(15,23,42,0.88)',lineHeight:1.4}}>{r.note}</td>
	                        </tr>
	                      );
	                    })}
	                  </tbody>
	                </table>
	              </div>
	              <div style={{padding:'0.55rem 0.9rem',fontSize:'0.68rem',color:'rgba(15,23,42,0.88)',borderTop:'1px solid var(--glass-border)',lineHeight:1.55}}>
	                이 표는 종목당 1억원을 투입한 결과는 아니지만, 자산 증가에 따라 11번째·12번째 종목으로 확장되는 복리형 계좌 결과도 아닙니다. 현재 값은 시작자본 1억원을 1천만원 단위 최대 10종목으로 고정한 비교표입니다. 동적 슬롯 확장형 결과는 재백테스트 후 교체해야 합니다.
	              </div>
	            </div>
	          );
	        })()}

	        {hubTab === 'desc' && (
	          <BacktestView externalViewMode='desc' />
	        )}

	        {hubTab === 'ledger' && <ExperimentLedgerPanel />}
        {hubTab === 'factor' && <><FactorValidationPanel /><QuantStatsPanel /></>}

        {hubTab === 'data-lab' && (
          <div style={{display:'flex',flexDirection:'column',gap:'0.75rem'}}>
            <PriceIntegrityCard />
            <div className="glass-panel" style={{padding:'0.85rem 1rem',border:'1px solid rgba(37,99,235,0.28)'}}>
              <div style={{display:'flex',justifyContent:'space-between',gap:'0.75rem',alignItems:'center',flexWrap:'wrap'}}>
                <div>
                  <div style={{fontSize:'0.9rem',fontWeight:800,color:'#0f766e'}}>데이터 역할 기반 전략 설계</div>
                  <div style={{fontSize:'0.7rem',lineHeight:1.55,color:'var(--text-secondary)',marginTop:3}}>
                    같은 데이터를 점수에 한 번 더 얹는 대신, 진입·확인·촉매·위험제거 역할로 나눠 조합합니다.
                  </div>
                </div>
                <span style={{fontSize:'0.68rem',color:'#b45309',padding:'0.25rem 0.5rem',borderRadius:5,border:'1px solid rgba(217,119,6,0.3)'}}>연구 후보: 자동매매 차단</span>
              </div>
              {strategyDataLab?.disclaimer && <div style={{fontSize:'0.66rem',lineHeight:1.5,color:'rgba(15,23,42,0.88)',marginTop:'0.65rem'}}>{strategyDataLab.disclaimer}</div>}
            </div>

            <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(220px,1fr))',gap:'0.6rem'}}>
              {(strategyDataLab?.sources || []).map(source => {
                const tones = { fresh:'#047857', periodic:'#2563eb', stale:'#b45309', unavailable:'#dc2626' };
                const color = tones[source.freshness] || '#334155';
                const freshnessLabel = { fresh:'최신', periodic:'분기 기준', stale:'갱신 필요', unavailable:'사용 불가' }[source.freshness] || source.freshness;
                return (
                  <div key={source.key} className="glass-panel" style={{padding:'0.7rem 0.75rem',border:`1px solid ${color}35`}}>
                    <div style={{display:'flex',justifyContent:'space-between',gap:'0.5rem',alignItems:'center'}}>
                      <strong style={{fontSize:'0.78rem',color:'#1e293b'}}>{source.label}</strong>
                      <span style={{fontSize:'0.62rem',color,padding:'0.13rem 0.36rem',border:`1px solid ${color}55`,borderRadius:4}}>{freshnessLabel}</span>
                    </div>
                    <div style={{fontSize:'0.68rem',color:'#0f766e',marginTop:5}}>{source.role === 'entry' ? '진입 신호' : source.role === 'confirmation' ? '확인 신호' : source.role === 'risk_gate' ? '위험 제거' : '촉매'}</div>
                    <div style={{fontSize:'0.65rem',lineHeight:1.48,color:'var(--text-secondary)',marginTop:4}}>{source.description}</div>
                    <div style={{fontSize:'0.62rem',color:'rgba(15,23,42,0.88)',marginTop:6}}>종목 {Number(source.stocks || 0).toLocaleString()} · 기준 {source.as_of || '-'}</div>
                  </div>
                );
              })}
              {!strategyDataLab && <div className="glass-panel" style={{padding:'0.8rem',fontSize:'0.72rem',color:'var(--text-secondary)'}}>데이터 역할 정보를 불러오는 중입니다.</div>}
            </div>

            <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(260px,1fr))',gap:'0.6rem'}}>
              {(strategyDataLab?.strategies || []).map(strategy => (
                <div key={strategy.key} className="glass-panel" style={{padding:'0.8rem 0.9rem',border:'1px solid rgba(129,140,248,0.28)'}}>
                  <div style={{fontSize:'0.8rem',fontWeight:800,color:'#6366f1'}}>{strategy.label}</div>
                  <div style={{fontSize:'0.68rem',lineHeight:1.5,color:'rgba(15,23,42,0.88)',marginTop:6}}>진입: {strategy.entry}</div>
                  <div style={{fontSize:'0.68rem',lineHeight:1.5,color:'#b45309',marginTop:3}}>차단: {strategy.risk_gate}</div>
                  <div style={{fontSize:'0.63rem',lineHeight:1.45,color:'var(--text-secondary)',marginTop:6}}>{strategy.note}</div>
                </div>
              ))}
            </div>

            <div className="glass-panel" style={{padding:'0.85rem 0.95rem'}}>
              <div style={{fontSize:'0.82rem',fontWeight:800,color:'#047857',marginBottom:'0.6rem'}}>V-CATALYST 다중확인 후보</div>
              {(strategyDataLab?.candidates?.catalyst || []).length ? (
                <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(210px,1fr))',gap:'0.45rem'}}>
                  {strategyDataLab.candidates.catalyst.map(row => (
                    <button key={row.stock_code} onClick={() => changeStock(row.stock_code)} style={{textAlign:'left',padding:'0.55rem 0.65rem',borderRadius:6,cursor:'pointer',background:'rgba(15,23,42,0.025)',border:'1px solid rgba(15,23,42,0.2)',color:'inherit'}}>
                      <div style={{display:'flex',justifyContent:'space-between',gap:6}}><strong style={{fontSize:'0.73rem'}}>{row.stock_name}</strong><span style={{fontSize:'0.65rem',color:'#15803d'}}>점수 {row.score}</span></div>
                      <div style={{fontSize:'0.62rem',lineHeight:1.5,color:'var(--text-secondary)',marginTop:3}}>{(row.signals || []).join(' · ')}</div>
                    </button>
                  ))}
                </div>
              ) : <div style={{fontSize:'0.7rem',color:'var(--text-secondary)'}}>현재 다중확인 조건을 충족한 후보가 없습니다. 데이터가 부족한 경우에는 억지로 후보를 만들지 않습니다.</div>}
            </div>
          </div>
        )}

        {hubTab === 'matrix' && picked && ['v4','v5'].includes(selectedStrat) && (
          <Screener
            key={sel.key}
            defaultTab={sel.screenTab || 'combo'}
            defaultComboLogic={sel.comboLogic || 'v1'}
            hideTabBar={true}
            changeStock={changeStock}
            changeTab={changeTab}
          />
        )}
      </div>
    );
  };

// 2026-07-28 신규: 전략센터 "🧪 검증 이력" 탭 — 사용자 지시("수익률 개선을 위해 검증했던
// 내용을 기록해달라, 오늘 시험한 건 효과 없다 등등, 각 로직의 의미와 효과를 표시할 것")에
// 따라 signal_experiment_ledger(가설검증 원장, /api/backtest/experiment-ledger)를 그대로
// 노출. module-level 컴포넌트(외부 state 의존 없음, closure 문제 방지).
const ExperimentLedgerPanel = () => {
  const [items, setItems] = React.useState([]);
  const [strategyKeys, setStrategyKeys] = React.useState([]);
  const [filterKey, setFilterKey] = React.useState('');
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState('');
  const [expanded, setExpanded] = React.useState(null);

  const load = React.useCallback((key) => {
    setLoading(true);
    setError('');
    const qs = key ? `?strategy_key=${encodeURIComponent(key)}` : '';
    fetch(API(`/api/backtest/experiment-ledger${qs}`))
      .then(r => {
        if (!r.ok) throw new Error(`API ${r.status}`);
        return r.json();
      })
      .then(d => {
        setItems(d.items || []);
        setStrategyKeys(d.strategy_keys || []);
      })
      .catch(e => setError(String(e)))
      .finally(() => setLoading(false));
  }, []);

  React.useEffect(() => { load(filterKey); }, [filterKey, load]);

  return (
    <div className="glass-panel" style={{padding:'1rem'}}>
      <div style={{marginBottom:'0.9rem'}}>
        <div style={{fontWeight:800,fontSize:'0.92rem',color:'#1e293b',marginBottom:'0.3rem'}}>
          🧪 수익률 개선 검증 이력
        </div>
        <div style={{fontSize:'0.75rem',color:'rgba(15,23,42,0.88)',lineHeight:1.6}}>
          전략센터에서 시도한 모든 가설·실험을 기록한 원장입니다. 채택된 것보다 <b>기각된 것이 훨씬 많습니다</b> —
          이는 정상입니다(대부분의 아이디어는 실전 검증을 통과하지 못합니다). "라벨정정(로직불변)"은 수치 표기 오류만
          바로잡은 것으로 실제 로직·수익률과는 무관합니다.
        </div>
      </div>
      <div style={{display:'flex',gap:'0.4rem',flexWrap:'wrap',marginBottom:'0.9rem'}}>
        <button onClick={() => setFilterKey('')}
          style={{padding:'0.3rem 0.7rem',borderRadius:'7px',fontSize:'0.72rem',cursor:'pointer',
            border: filterKey==='' ? '1px solid #b45309' : '1px solid var(--glass-border)',
            background: filterKey==='' ? 'rgba(217,119,6,0.15)' : 'transparent',
            color: filterKey==='' ? '#b45309' : 'rgba(15,23,42,0.88)'}}>
          전체
        </button>
        {strategyKeys.map(k => (
          <button key={k} onClick={() => setFilterKey(k)}
            style={{padding:'0.3rem 0.7rem',borderRadius:'7px',fontSize:'0.72rem',cursor:'pointer',
              border: filterKey===k ? '1px solid #b45309' : '1px solid var(--glass-border)',
              background: filterKey===k ? 'rgba(217,119,6,0.15)' : 'transparent',
              color: filterKey===k ? '#b45309' : 'rgba(15,23,42,0.88)'}}>
            {k}
          </button>
        ))}
      </div>
      {loading && <div style={{fontSize:'0.8rem',color:'rgba(15,23,42,0.88)'}}>불러오는 중...</div>}
      {error && <div style={{fontSize:'0.8rem',color:'#dc2626'}}>오류: {error}</div>}
      {!loading && !error && items.length === 0 && (
        <div style={{fontSize:'0.8rem',color:'rgba(15,23,42,0.88)'}}>기록된 검증 이력이 없습니다.</div>
      )}
      <div style={{display:'flex',flexDirection:'column',gap:'0.5rem'}}>
        {items.map(it => {
          const isOpen = expanded === it.id;
          return (
            <div key={it.id} style={{
              border:'1px solid var(--glass-border)', borderRadius:'10px',
              padding:'0.7rem 0.85rem', cursor:'pointer',
              background: isOpen ? 'rgba(15,23,42,0.03)' : 'transparent',
            }} onClick={() => setExpanded(isOpen ? null : it.id)}>
              <div style={{display:'flex',alignItems:'center',gap:'0.55rem',flexWrap:'wrap'}}>
                <span style={{fontSize:'0.68rem',padding:'0.15rem 0.5rem',borderRadius:'999px',
                  background:`${it.color}22`, color:it.color, fontWeight:700, whiteSpace:'nowrap'}}>
                  {it.badge}
                </span>
                <span style={{fontSize:'0.72rem',color:'#334155',fontWeight:600}}>{it.strategy_key}</span>
                <span style={{fontSize:'0.8rem',color:'#1e293b',fontWeight:600}}>{it.experiment_name}</span>
                {(it.baseline_avg6 != null || it.treatment_avg6 != null) && (
                  <span style={{fontSize:'0.72rem',color:'rgba(15,23,42,0.88)',marginLeft:'auto'}}>
                    {it.baseline_avg6 != null ? `${it.baseline_avg6}%(${it.baseline_pos ?? '?'}/6)` : '—'}
                    {' → '}
                    {it.treatment_avg6 != null ? `${it.treatment_avg6}%(${it.treatment_pos ?? '?'}/6)` : '—'}
                  </span>
                )}
                <span style={{fontSize:'0.7rem',color:'rgba(15,23,42,0.88)'}}>
                  {(it.tested_at || '').slice(0, 10)}
                </span>
                <span style={{fontSize:'0.7rem',color:'rgba(15,23,42,0.88)'}}>{isOpen ? '▲' : '▼'}</span>
              </div>
              {isOpen && (
                <div style={{marginTop:'0.55rem',fontSize:'0.78rem',lineHeight:1.65,color:'rgba(15,23,42,0.88)'}}>
                  <div style={{marginBottom:'0.4rem'}}>
                    <b style={{color:'#a16207'}}>검증한 내용(가설): </b>{it.hypothesis || '(기록 없음)'}
                  </div>
                  <div>
                    <b style={{color:'#047857'}}>결과·효과: </b>{it.detail || '(기록 없음)'}
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
};

export default StrategyHub;

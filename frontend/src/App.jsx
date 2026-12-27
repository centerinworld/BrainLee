/* light-theme-codemod-2026-09-27 */
/* light-theme-codemod-pass2-2026-09-27 */
/* light-theme-codemod-pass3-2026-09-27 */
/* light-theme-codemod-pass4-2026-09-27 */
/* light-theme-codemod-pass5-2026-09-27 */
/* light-theme-codemod-pass6-2026-09-27 */
/* light-theme-codemod-pass7-2026-09-27 */
// Sector Follow-up Integration Test
import React, { useState, useEffect, useCallback, useMemo } from 'react';
import {
  AreaChart, Area, ComposedChart, Bar, Cell, LineChart, Line,
  XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer as RechartsResponsiveContainer, Legend, ReferenceLine, ReferenceArea
} from 'recharts';
import {
  TrendingUp, Search, Cpu, Activity,
  LayoutDashboard, Database, Globe, BarChart3,
  Star, StarOff, Trash2, Plus, Minus, Eye, FileText, Target,
  Newspaper, Send, FlaskConical, Ship, Wallet, Settings, Server, Users
} from 'lucide-react';

const EmploymentYearlyView = React.lazy(() => import('./EmploymentYearlyView'));
const NpsTrendView = React.lazy(() => import('./NpsTrendView'));
import StockDecisionEvidencePanel from './views/StockDecisionEvidencePanel';
import InvestmentDecisionTaskPanel from './views/InvestmentDecisionTaskPanel';
import SectorSignalSummary from './views/SectorSignalSummary';
import AppBar from './hub/AppBar.jsx';
import { LOCKED_TABS, MODULES, moduleOfTab, tabPath } from './hub/modules';
import { navigate } from './hub/router';
import './hub/hub.css';
import { cellStatusKey, findCellStatus } from './cellStatus.js';
import usePageVisiblePolling from './hooks/usePageVisiblePolling.js';

const ResponsiveContainer = (props) => (
  <RechartsResponsiveContainer
    minWidth={0}
    minHeight={1}
    initialDimension={{ width: 1, height: 1 }}
    {...props}
  />
);

// 2026-07-29: 탭 전환 시에만 조건부 마운트되는(항상 마운트 유지가 아닌) 대형 뷰들은
// React.lazy로 전환 — 초기 번들 파싱/로드 비용을 줄여 "무겁다"는 체감을 개선.
// StockDecisionEvidencePanel은 분석 메인 내부에 붙어 있어 즉시 로드 유지.
// MarketIndicatorsView는 탭 진입 시에만 필요하므로 lazy + 조건부 마운트로 전환.
const EtfCheckView = React.lazy(() => import('./EtfCheckView'));
const StockAnalysisRsView = React.lazy(() => import('./views/StockAnalysisRsView'));
const SemiconductorView = React.lazy(() => import('./views/SemiconductorView'));
const SectorFollowupView = React.lazy(() => import('./views/SectorFollowupView'));
const MarketRadarView = React.lazy(() => import('./views/MarketRadarView'));
const MarketIndicatorsView = React.lazy(() => import('./views/MarketIndicatorsView'));
const TenbaggerProjectView = React.lazy(() => import('./views/TenbaggerProjectView'));
// 2026-09-03: 전략센터/가상매매(PeakView)를 App.jsx(24K줄)에서 분리 — 토큰 최적화.
const PeakView = React.lazy(() => import('./views/StrategyCenterView'));
const BacktestView = React.lazy(() => import('./views/BacktestView'));
const Screener = React.lazy(() => import('./views/Screener'));
const StrategyHub = React.lazy(() => import('./views/StrategyHub'));
// 2026-09-25: 종목 분석 가격 차트를 Lightweight Charts로 교체(HANDOFF §7-6). localStorage chart_engine='svg'면 기존 SVG 차트로 되돌림.
const PriceChart = React.lazy(() => import('./views/PriceChart'));
const AdminHome = React.lazy(() => import('./hub/AdminHome.jsx'));
const AdminSystemMap = React.lazy(() => import('./hub/AdminSystemMap.jsx'));
const AdminKeyIndicator = React.lazy(() => import('./hub/AdminKeyIndicator.jsx'));
const AdminTelegram = React.lazy(() => import('./hub/AdminTelegram.jsx'));
const StockLlmView = React.lazy(() => import('./hub/StockLlmView.jsx'));
const SectorRotationView = React.lazy(() => import('./views/SectorRotationView'));
const PeerCompareView = React.lazy(() => import('./views/PeerCompareView'));
const FeedbackBoardView = React.lazy(() => import('./views/FeedbackBoardView'));
const SurgeDropView = React.lazy(() => import('./views/SurgeDropView'));
const SectorTaxonomyView = React.lazy(() => import('./views/SectorTaxonomyView'));
const GlobalForeignFlowView = React.lazy(() => import('./views/GlobalForeignFlowView'));
const QuantMajorIndicatorsView = React.lazy(() => import('./views/QuantMajorIndicatorsView'));
const DartExcelView = React.lazy(() => import('./views/DartExcelView'));
const SignalImpactView = React.lazy(() => import('./views/SignalImpactView'));
const RiskGateMonitorView = React.lazy(() => import('./views/RiskGateMonitorView'));
const CompanyReportsView = React.lazy(() => import('./views/CompanyReportsView'));
const EnergyOutlookView = React.lazy(() => import('./views/EnergyOutlookView'));
const CherryNotesView = React.lazy(() => import('./views/CherryNotesView'));
const GemsDailyView = React.lazy(() => import('./views/GemsDailyView'));
const LeadStockScreenerView = React.lazy(() => import('./views/LeadStockScreenerView'));

// ──────────────────────────────────────────────────────────────
// [버그 ① 수정] API_BASE를 절대경로(포트 하드코딩)에서 상대경로로 변경.
// vite.config.js의 proxy 설정이 /api/* 요청을 백엔드로 전달하므로
// 직접 :8000 포트를 지정하면 proxy를 우회하고 CORS 오류가 발생.
// ──────────────────────────────────────────────────────────────
// Legacy tab views are split from the shell so the initial App chunk only carries routing and shared state.
const lazyLegacy = (name) => React.lazy(() => import('./views/LegacyTabViews').then((m) => ({ default: m[name] })));
const SettingsView = lazyLegacy('SettingsView');
const EmploymentView = lazyLegacy('EmploymentView');
const TradeAnalysis2 = lazyLegacy('TradeAnalysis2');
const DartContractView = lazyLegacy('DartContractView');
const DetailedAnalysisView = lazyLegacy('DetailedAnalysisView');
const USStocksView = lazyLegacy('USStocksView');
const BuyCandidateView = lazyLegacy('BuyCandidateView');
const PortfolioView = lazyLegacy('PortfolioView');
const SectorReports = lazyLegacy('SectorReports');
const TenbaggerView = lazyLegacy('TenbaggerView');
const MegatrendView = lazyLegacy('MegatrendView');
const TelegramMentions = lazyLegacy('TelegramMentions');
const ExportHealthView = lazyLegacy('ExportHealthView');
const ExperimentRoadmapView = lazyLegacy('ExperimentRoadmapView');
const API = (path) => path;

const isKRMarketOpen = () => {
  const now = new Date();
  const day = now.getDay();
  if (day===0||day===6) return false;
  const kst = new Date(now.toLocaleString('en-US',{timeZone:'Asia/Seoul'}));
  const t = kst.getHours()*100+kst.getMinutes();
  return t>=900 && t<=1535;
};
const isUSMarketOpen = () => {
  const now = new Date();
  const est = new Date(now.toLocaleString('en-US',{timeZone:'America/New_York'}));
  const day = est.getDay();
  if (day===0||day===6) return false;
  const t = est.getHours()*100+est.getMinutes();
  return t>=930 && t<=1600;
};
const anyMarketOpen = () => isKRMarketOpen()||isUSMarketOpen();

// 국내 종목코드 판정: 숫자 6자리 + KRX 신규 영숫자 6자리 코드(예: 액스비스=0011A0)
// 기존 /^\d{6}$/ 숫자 전용 판정은 신규 코드 종목의 TTM·공시·심층인사이트 등
// 하위 데이터 fetch를 전부 건너뛰게 만드는 원인이었음 — 전 구간 이 헬퍼로 통일.
const isKrStockCode = (s) => /^[0-9A-Za-z]{6}$/.test(s || '');

// 공시 조회 가능 시간: 평일 08:00~20:00 KST (장 마감 후 공시 포함)
const isDisclosureTime = () => {
  const now = new Date();
  const kst = new Date(now.toLocaleString('en-US', { timeZone: 'Asia/Seoul' }));
  const day  = kst.getDay();
  if (day === 0 || day === 6) return false;
  const t = kst.getHours() * 100 + kst.getMinutes();
  return t >= 800 && t <= 2000;
};

const useIsMobile = () => {
  const [isMobile, setIsMobile] = useState(window.innerWidth < 768);
  useEffect(() => {
    const fn = () => setIsMobile(window.innerWidth < 768);
    window.addEventListener('resize', fn);
    return () => window.removeEventListener('resize', fn);
  }, []);
  return isMobile;
};

// ── localStorage 헬퍼 (새로고침 후 상태 복원) ──────────────────────────
const _lsGet = (key, fallback) => { try { const v = localStorage.getItem(key); return v !== null ? JSON.parse(v) : fallback; } catch { return fallback; } };
const _lsSet = (key, val) => { try { localStorage.setItem(key, JSON.stringify(val)); } catch { /* 의도적으로 무시 */ } };


// ── 프론트엔드 시그널 캐시 (컴포넌트 재마운트와 무관하게 유지) ────
const _signalFrontCache = {};

// ── 시그널 보드 (module-level: App 재렌더와 무관하게 안정적인 컴포넌트 identity 유지) ──
  const SignalBoard = ({ scope, stockCode = '' }) => {
    const [signals,  setSignals]  = React.useState([]);
    const [loading,  setLoading]  = React.useState(false);
    const [expanded, setExpanded] = React.useState(false);
    const [showGuide, setShowGuide] = React.useState(false); // 로직 가이드 토글
    const [regime, setRegime] = React.useState(null);

    React.useEffect(() => {
      if (!stockCode && scope !== 'market') return;
      const cacheKey = scope === 'market' ? 'market' : stockCode;
      const cached = _signalFrontCache[cacheKey];
      const now = Date.now();
      // 장중 1시간 / 장외 4시간 캐시 — 백엔드와 동일
      // 시장 국면/시장 시그널은 체감 지연을 줄이기 위해 더 짧은 TTL 사용
      const frontTtl = scope === 'market'
        ? (isKRMarketOpen() ? 60000 : 300000)  // 장중 1분 / 장외 5분
        : (isKRMarketOpen() ? 60000 : 300000); // 종목 시그널도 동일하게 단축하여 캐시 고착화 버그 예방
      if (cached && (now - cached.at) < frontTtl) {
        setSignals(cached.data);
        setLoading(false);
        return;
      }
      // 기존 데이터가 있을 때는 스피너 전환을 생략해 화면 깜빡임을 줄인다.
      if (!cached?.data?.length) setLoading(true);
      const url = scope === 'market'
        ? API('/api/signals/market')
        : API(`/api/signals/stock/${stockCode}`);
      fetch(url)
        .then(r => r.ok ? r.json() : [])
        .then(d => {
          const sigs = Array.isArray(d) ? d : (d?.signals || []);
          _signalFrontCache[cacheKey] = { data: sigs, at: Date.now() };
          setSignals(sigs);
          setLoading(false);
        })
        .catch(() => setLoading(false));
    }, [scope, stockCode]);

    React.useEffect(() => {
      if (scope !== 'market') return;
      let alive = true;
      fetch(API('/api/signals/market-regime'))
        .then(r => r.ok ? r.json() : null)
        .then(d => { if (alive) setRegime(d); })
        .catch(() => {});
      return () => { alive = false; };
    }, [scope]);

    const C = {
      green:  { bg:'rgba(22,163,74,0.12)',  border:'rgba(22,163,74,0.4)',   text:'#15803d', dot:'#15803d',  light:'rgba(22,163,74,0.06)' },
      yellow: { bg:'rgba(217,119,6,0.12)', border:'rgba(217,119,6,0.4)',  text:'#b45309', dot:'#b45309',  light:'rgba(217,119,6,0.06)' },
      red:    { bg:'rgba(220,38,38,0.12)',  border:'rgba(220,38,38,0.4)',   text:'#dc2626', dot:'#dc2626',  light:'rgba(220,38,38,0.06)' },
      gray:   { bg:'rgba(15,23,42,0.04)',border:'var(--glass-border)',   text:'#1e293b', dot:'#1e293b',  light:'rgba(15,23,42,0.02)' },
    };

    // ── 시그널별 상세 로직 설명 ──────────────────────────────────
    const SIGNAL_GUIDE = {
      // 시장 시그널(신규 5단계 로직 기준)
      market_regime_5stage: {
        basis: '6개 그룹 점수 합산(추세/미국금리/밸류/수급/리스크/시장폭) → 0~100점',
        criteria: '80~100:1단계, 65~79:2단계, 45~64:3단계, 25~44:4단계, 0~24:5단계',
        action: '1~2단계만 신규매수 검토. 4~5단계는 신규매수 제한/금지 및 방어 우선',
        note: 'MA200 위는 매수 허가가 아니라 최소 조건'
      },
      market_forced_downgrade: {
        basis: '강제 하향 조건 카운트',
        criteria: '4단계 트리거 2개↑면 최소 4단계, 5단계 트리거 2개↑면 즉시 5단계',
        action: '점수가 높아도 강제 하향 조건 충족 시 공격적 매수 차단',
        note: '금리·환율·변동성·시장폭 악화 시 우선적으로 리스크 관리'
      },
      trend_follow: {
        basis: '추세 그룹 점수(지수 MA200 상단/기울기/괴리/MA50)',
        criteria: 'KOSPI/KOSDAQ 추세 점수 합산 비율로 green/yellow/red 판정',
        action: '신규 매수 검토의 최소 조건(충분조건 아님)'
      },
      us10y_rate: {
        basis: '미국 10년물 금리 레벨 + 20일 변화폭',
        criteria: '금리 그룹 점수 높을수록 완화, 낮을수록 부담',
        action: '4.7% 상회·상승 추세면 매수 제한 강화'
      },
      us30y_rate: {
        basis: '미국 30년물 금리 레벨',
        criteria: '5.0% 상회 시 위험 신호 가중',
        action: '장기 금리 부담 확대로 밸류에이션 리레이팅 점검'
      },
      valuation_forward: {
        basis: '미국/국내 Forward PER·PBR 상대 밸류',
        criteria: '과열 구간일수록 감점',
        action: '추세가 좋아도 고평가 과열이면 신규 매수 속도 조절'
      },
      foreign_flow: {
        basis: '외국인 20·60일 누적 순매수/순매도',
        criteria: '순매수 우위면 가점, 연속 순매도면 감점',
        action: '외국인 중기 수급이 약하면 신규 매수 제한'
      },
      inst_flow: {
        basis: '기관 20일 누적 수급 + 외국인/기관 동조',
        criteria: '동시 순매도는 위험 신호',
        action: '동시 대규모 순매도 시 방어 단계 강화'
      },
      vix_risk: {
        basis: 'VIX 중심 변동성 위험 점수',
        criteria: 'VIX 상승/고점 구간일수록 감점',
        action: 'VIX 급등 구간은 포지션 축소·현금 비중 확대'
      },
      fx_trend: {
        basis: '원/달러 MA200 위치 + 상승 추세',
        criteria: 'MA200 상단 상승 추세면 위험',
        action: '환율 리스크가 커지면 공격적 매수 차단'
      },
      market_breadth: {
        basis: '상승종목 비율 + 신고가/신저가 + 확산도',
        criteria: '지수 상승 대비 시장 폭 약화면 감점',
        action: '지수만 오르고 폭이 약하면 추격매수 지양'
      },
      // 종목 시그널
      frn_supply:     { basis:'외국인 5일 순매수 누적금액', criteria:'양수=빨강 매수 / 음수=녹색 매도', action:'Step3 진입 트리거 — 외국인 유입 시 매수 고려' },
      inst_supply:    { basis:'기관 5일 순매수 누적금액', criteria:'양수=빨강 매수 / 음수=녹색 매도', action:'Step3 진입 트리거 — 기관+외국인 동반 유입이 가장 강한 신호' },
      financials:     { basis:'분기 영업이익 흑자 + YoY 매출 성장률', criteria:'흑자+성장 5%+=🟢 / 적자=🔴', action:'Step2 종목 필터 — 재무 미통과 시 매수 보류' },
      value:          { basis:'MA60 대비 현재가 + 52주 모멘텀 AND 조건', criteria:'MA60 위+고점-20%이내=🟢 / MA60 아래=🔴', action:'가치함정 방지 — 가치만 좋고 추세 없으면 Value Trap', note:'★ 핵심: 가치지표 단독 사용 금지 — 반드시 추세와 AND 조건' },
      rs_score:       { basis:'3개월 주가상승률 - KOSPI 상승률 = RS 초과수익률', criteria:'>+5%=🟢 주도주 / <-5%=🔴 약세주', action:'Step2 종목 필터 — 시장보다 강한 주도주만 매수 대상', note:'★ 추세추종 핵심 — 하락장에서 덜 빠지거나 오르는 종목' },
      ma_align:       { basis:'현재가 > MA5 > MA20 > MA60 정배열', criteria:'완전 정배열=🟢 / 역배열=🔴', action:'Step2 종목 필터 + MACD/RSI 필터의 기준선', note:'역배열에서의 매수 신호는 신뢰도 낮음 — 무시' },
      macd_signal:    { basis:'MACD 골든크로스 + 이평선 정배열 필터', criteria:'정배열+골든크로스+0선위=🟢 강함 / 역배열+골든크로스=🟡 노이즈', action:'Step3 진입 트리거 — 정배열 상태에서만 유효 매수신호', note:'★ 박스권/역배열에서의 MACD 골든크로스는 무시' },
      rsi_signal:     { basis:'RSI + 이평선 정배열 필터', criteria:'정배열+RSI 50 돌파=🟢 / 역배열+RSI 30=🟡 추가하락 위험', action:'Step3 진입 트리거 — 정배열 상태 RSI 50 돌파만 유효', note:'강세장에서 RSI 70+ 과매수도 계속 오름 — 추세 먼저 확인' },
      trend52w:       { basis:'52주 고점 -15% 이내 + 최근 1개월 거래량 증가율', criteria:'고점근접+거래량급증=🟢 / 고점-30%+=🔴', action:'Step3 진입 트리거 — 신고가 돌파 직전 거래량 급증이 핵심', note:'윌리엄 오닐 CAN SLIM — 신고가에 가까울수록 강한 종목' },
      atr_stop:       { basis:'ATR(14일) × 2 = 기계적 손절 범위', criteria:'ATR 낮음=🟢 리스크 작음 / ATR 높음=🔴 변동성 큼', action:'Step4 청산 트리거 — 매수가 - 2×ATR 이탈 시 무조건 손절', note:'★ 감정 배제의 핵심 — 손절가 미리 계산해 기계적 실행' },
      vol_price:      { basis:'당일 거래량 vs 20일 평균 거래량 비율', criteria:'상승+2배이상=🟢 / 하락+2배이상=🔴', action:'거래량 없는 상승은 가짜 — 신뢰도 낮음' },
      short_sell:     { basis:'대차잔고비율 + 증가 추세 여부', criteria:'2%이하=🟢 / 5%이상 or 증가추세=🔴', action:'대차 급증 = 공매도 세력 유입 — 주가 하락 압력' },
      system_judgment: { basis:'추세(MA정배열+트리거) + 가치(Graham할인) + 섹터회복 3-트랙 독립 판정', criteria:'추세 OR 가치 통과=🟢 / 트리거 대기=🟡 / 모두 미충족=🔴', action:'시장이 나빠도 Graham 30%+ 할인+흑자 재무면 가치 매수 green 가능', note:'★ 가치 트랙은 시장 하락과 독립 — 시장 위험은 경고 문구만 추가(차단 안 함)' },
      // Graham 가치투자 트랙
      graham_value:    { basis:'Graham 내재가치 = sqrt(22.5 × EPS × BPS)', criteria:'30%+ 할인=🟢 강력저평가 / 15%+ 할인=🟢 저평가 / 고평가=🔴', action:'안전마진 30% 이상일 때 가치 매수 검토', note:'★ 벤저민 그레이엄 공식 — EPS+BPS 모두 양수일 때만 유효' },
      macd_divergence: { basis:'MACD 강세 다이버전스 (0선 아래)', criteria:'가격 신저점 + MACD 저점 상승=🟢 반전신호', action:'바닥 형성 감지 — 가치 종목과 결합 시 강력한 진입 신호', note:'0선 아래에서의 다이버전스가 핵심 — 추세 반전 조짐' },
      smart_money:     { basis:'최근 5거래일 중 기관+외국인 동반 순매수 일수', criteria:'3일 이상=🟢 유입 / 2일=🟡 / 1일 이하=🔴 부재', action:'저평가 구간에서 스마트머니 진입 = 반등 신호', note:'가격이 바닥권일 때만 의미 있음 — 고점에서의 수급은 별도 판단' },
      ma20_slope:      { basis:'MA20 최근 5봉 대비 현재 기울기 (%)', criteria:'기울기 -0.5%~+0.5%=🟢 완만 / 가파른 하락=🔴', action:'MA20 기울기 완만화 = 하락 모멘텀 소진 신호', note:'완전 반전 전에 먼저 기울기가 완만해지는 선행 신호' },
      value_turnaround:{ basis:'Graham + PBR/PER + MACD다이버전스 + MA20기울기 + 스마트머니 종합점수 (9점)', criteria:'6+점=🟢 강력 / 4+점=🟢 / 2+점=🟡 관심 / 미달=🔴', action:'가치 + 반전 조건 종합 점수 — 높을수록 매수 우선순위', note:'★ 가치 트랙 최종 판정 — 이 신호가 🟢(4점+)면 가치 매수 검토' },
    };

    // ── 그룹 구성 (새 시그널 포함) ──────────────────────────────
    const MARKET_GROUPS = [
      { key:'regime',  label:'🏛 Market Regime (시장 환경 필터)', names:['trend_follow','us10y_rate','us30y_rate','valuation_forward'] },
      { key:'risk',    label:'⚠ 위험 지표',                      names:['vix_risk','fx_trend','market_breadth'] },
      { key:'supply',  label:'📊 시장 수급',                     names:['foreign_flow','inst_flow'] },
    ];

    const STOCK_GROUPS = [
      { key:'judgment', label:'🎯 종합 판정 (추세 + 가치 병렬)',                       names:['system_judgment'] },
      { key:'step2',    label:'📈 [추세] Step2 — 종목 필터',                          names:['ma_align','rs_score','financials','value'] },
      { key:'step3',    label:'🚀 [추세] Step3 — 진입 트리거',                         names:['frn_supply','inst_supply','macd_signal','rsi_signal','trend52w'] },
      { key:'step4',    label:'🛡 [추세] Step4 — 리스크 관리',                         names:['atr_stop','vol_price','short_sell'] },
      { key:'value',    label:'💎 [가치] Graham 가치투자 트랙',                         names:['graham_value','macd_divergence','smart_money','ma20_slope','value_turnaround'] },
    ];

    const GROUPS = scope === 'market' ? MARKET_GROUPS : STOCK_GROUPS;
    const stageMeta = (stage) => {
      const n = Number(stage || 3);
      if (n <= 1) return { label: '1단계 (강한 매수 가능)', tone: 'green', score: 1 };
      if (n === 2) return { label: '2단계 (선택적 매수)', tone: 'green', score: 2 };
      if (n === 3) return { label: '3단계 (중립/주의)', tone: 'yellow', score: 3 };
      if (n === 4) return { label: '4단계 (신규매수 금지, 방어 준비)', tone: 'red', score: 4 };
      return { label: '5단계 (시장진입 신중, 방어 필요)', tone: 'red', score: 5 };
    };

    if (loading) return (
      <div style={{padding:'0.6rem 1rem',display:'flex',alignItems:'center',gap:'0.5rem',
        fontSize:'0.78rem',color:'var(--text-secondary)',background:'rgba(15,23,42,0.02)',
        borderRadius:'8px',border:'1px solid var(--glass-border)'}}>
        <div style={{width:'10px',height:'10px',borderRadius:'50%',border:'2px solid var(--accent-mint)',
          borderTopColor:'transparent',animation:'spin 0.8s linear infinite'}}/>
        시그널 계산 중...
      </div>
    );
    if (!signals.length && !(scope === 'market' && regime?.markets?.length)) return null;

    const getGroupByMarket = (marketName) => {
      const target = (regime?.markets || []).find((m) => String(m.market || '').toUpperCase() === marketName);
      return target?.groups || {};
    };

    const marketSignalsFromRegime = scope === 'market' && regime?.markets?.length > 0 ? (() => {
      const kospiGroups = getGroupByMarket('KOSPI');
      const kosdaqGroups = getGroupByMarket('KOSDAQ');
      const trendK = kospiGroups.trend || {};
      const trendQ = kosdaqGroups.trend || {};
      const rates = kospiGroups.rates || kosdaqGroups.rates || {};
      const valuation = kospiGroups.valuation || kosdaqGroups.valuation || {};
      const flowK = kospiGroups.flow || {};
      const flowQ = kosdaqGroups.flow || {};
      const flowKDetail = flowK.detail || {};
      const flowQDetail = flowQ.detail || {};
      const risk = kospiGroups.risk || kosdaqGroups.risk || {};
      const breadthK = kospiGroups.breadth || {};
      const breadthQ = kosdaqGroups.breadth || {};
      const valToSig = (v) => (v >= 0.7 ? 'green' : (v >= 0.4 ? 'yellow' : 'red'));
      const sum = (v) => `${v?.score ?? 0}/${v?.max ?? 0}`;
      const frnWeightedAmt = ((Number(flowKDetail['frn_5d_억'] || 0) + Number(flowQDetail['frn_5d_억'] || 0)) * 0.2)
        + ((Number(flowKDetail['frn_20d_억'] || 0) + Number(flowQDetail['frn_20d_억'] || 0)) * 0.35)
        + ((Number(flowKDetail['frn_60d_억'] || 0) + Number(flowQDetail['frn_60d_억'] || 0)) * 0.45);
      const foreignFlowSignal =
        frnWeightedAmt <= -20000 ? 'red' :
        frnWeightedAmt <= -3000 ? 'yellow' :
        valToSig(((flowK.score || 0) + (flowQ.score || 0)) / ((flowK.max || 1) + (flowQ.max || 1)));
      const foreignFlowDetail = `금액가중(5일20%·20일35%·60일45%): ${frnWeightedAmt.toLocaleString('ko-KR', { maximumFractionDigits: 1 })}억`;
      const inst20dAmt = Number(flowKDetail['inst_20d_억'] || 0) + Number(flowQDetail['inst_20d_억'] || 0);
      const instSignal = inst20dAmt <= -30000 ? 'red' : (inst20dAmt < 0 ? 'yellow' : 'green');
      return [
        { name:'trend_follow', label:'추세추종 시그널(지수 MA200 상단)', signal: valToSig(((trendK.score || 0) + (trendQ.score || 0)) / ((trendK.max || 1) + (trendQ.max || 1))), detail:`기준: MA200 상단·기울기·MA50·괴리 | KOSPI ${sum(trendK)} · KOSDAQ ${sum(trendQ)}` },
        { name:'us10y_rate', label:'금리 시그널(미국 10년물)', signal: valToSig((rates.score || 0) / (rates.max || 1)), detail:`기준: 10Y 레벨 + 20일 변화폭 | 점수 ${sum(rates)}` },
        { name:'us30y_rate', label:'금리 시그널(미국 30년물)', signal: valToSig((rates.score || 0) / (rates.max || 1)), detail:`기준: 30Y 레벨(5.0% 상회 위험) | 점수 ${sum(rates)}` },
        { name:'valuation_forward', label:'밸류 시그널(Forward PER/PBR)', signal: valToSig((valuation.score || 0) / (valuation.max || 1)), detail:`기준: 미국·국내 상대 밸류 | 점수 ${sum(valuation)}` },
        { name:'foreign_flow', label:'수급 시그널(외국인 금액가중)', signal: foreignFlowSignal, detail:`기준: 일수보다 금액 우선 | ${foreignFlowDetail}` },
        { name:'inst_flow', label:'수급 시그널(기관 20일)', signal: instSignal, detail:`기준: 기관 20일 누적 순매수/순매도 | 합계 ${inst20dAmt.toLocaleString('ko-KR', { maximumFractionDigits: 1 })}억` },
        { name:'vix_risk', label:'리스크 시그널(VIX)', signal: valToSig((risk.score || 0) / (risk.max || 1)), detail:`기준: VIX·공포탐욕·리스크 선호 | 점수 ${sum(risk)}` },
        { name:'fx_trend', label:'환율 시그널(원/달러 추세)', signal: valToSig((risk.score || 0) / (risk.max || 1)), detail:`기준: MA200 위치 + 20일 상승률 | 점수 ${sum(risk)}` },
        { name:'market_breadth', label:'시장폭 시그널(상승비율/신고가·신저가)', signal: valToSig(((breadthK.score || 0) + (breadthQ.score || 0)) / ((breadthK.max || 1) + (breadthQ.max || 1))), detail:`기준: 상승종목비율 + NH/NL + 확산도 | KOSPI ${sum(breadthK)} · KOSDAQ ${sum(breadthQ)}` },
      ];
    })() : null;
    const displaySignals = marketSignalsFromRegime || signals;

    // 4단계 판정 시그널 분리
    const judgmentSig = displaySignals.find(s => s.name === 'system_judgment');
    const normalSigs  = displaySignals.filter(s => s.name !== 'system_judgment');

    const active  = normalSigs.filter(s => s.signal !== 'gray');
    const greens  = active.filter(s => s.signal === 'green').length;
    const reds    = active.filter(s => s.signal === 'red').length;
    const yellows = active.filter(s => s.signal === 'yellow').length;
    const total   = active.length;  // 전체 active(green+red+yellow)

    // 종합 신호: 백엔드 system_judgment 신뢰 (3-트랙 독립 판정)
    // 가치 트랙은 추세 적신호와 무관하게 green 가능 → 프론트 강제 보정 최소화
    const rawJudgment = judgmentSig?.signal;
    let overall;
    if (total === 0) {
      overall = 'gray';
    } else {
      const redRatio   = reds / total;
      const greenRatio = greens / total;
      if (rawJudgment) {
        // 추세 Track: 적신호 70%+ (대부분 추세 시그널이 나쁨) + 가치 판정도 green이면 → yellow 보정
        // → 단, 가치 트랙 green은 추세 적신호와 독립이므로 완화된 기준 적용
        if (rawJudgment === 'green' && redRatio >= 0.6) {
          overall = 'yellow';  // 압도적 적신호 시에만 보정 (35% → 60%로 완화)
        } else {
          overall = rawJudgment;
        }
      } else {
        overall = greenRatio >= 0.6 ? 'green' : redRatio >= 0.6 ? 'red' : 'yellow';
      }
    }
    const oc = C[overall];

    // 레이블: system_judgment detail에서 핵심 문구 추출
    const judgeDetail = judgmentSig?.detail || '';
    const getStockLabel = () => {
      if (overall === 'green') {
        if (judgeDetail.includes('추세+가치')) return '추세+가치 최강 매수';
        if (judgeDetail.includes('[가치]') || judgeDetail.includes('가치]')) return '가치 분할매수 검토';
        return '추세 매수 가능';
      }
      if (overall === 'yellow') {
        if (judgeDetail.includes('시장 약세') || judgeDetail.includes('극위험')) return '가치우수 — 시장위험 소량';
        if (judgeDetail.includes('가치 우수')) return '가치우수 — 시장위험 소량';
        if (judgeDetail.includes('트리거')) return '진입 트리거 대기 중';
        if (judgeDetail.includes('가치 관심')) return '가치 관심 구간';
        return '조건 준비 중';
      }
      return '매수 보류';
    };
    const marketWorstStage = scope === 'market' && regime?.markets?.length ? Math.max(...regime.markets.map((m) => Number(m.stage || 3))) : null;
    const marketStageView = marketWorstStage ? stageMeta(marketWorstStage) : null;
    const OVERALL_LABEL = {
      green:  { emoji:'🟢', label: scope==='stock' ? getStockLabel() : (marketStageView?.label || '시장 우호적') },
      yellow: { emoji:'🟡', label: scope==='stock' ? getStockLabel() : (marketStageView?.label || '시장 혼조') },
      red:    { emoji:'🔴', label: scope==='stock' ? '매수 보류' : (marketStageView?.label || '시장 위험') },
      gray:   { emoji:'⚪', label:'데이터 부족' },
    };
    const ovl = OVERALL_LABEL[overall];
    const stageIcon = (stage) => {
      if (stage <= 1) return '🟢';
      if (stage === 2) return '🟩';
      if (stage === 3) return '🟨';
      if (stage === 4) return '🟧';
      return '🔴';
    };

    const renderSignalCard = (s) => {
      const c    = C[s.signal] || C.gray;
      const EMOJI= { green:'🟢', yellow:'🟡', red:'🔴', gray:'⚪' };
      const guide= SIGNAL_GUIDE[s.name];
      const isJudgment = s.name === 'system_judgment';

      return (
        <div key={s.id || s.name} style={{
          padding: isJudgment ? '0.7rem 1rem' : '0.5rem 0.75rem',
          borderRadius:'8px',
          background: isJudgment ? oc.bg : c.light,
          border:`${isJudgment?'2px':'1px'} solid ${isJudgment?oc.border:c.border}`,
        }}>
          {/* 시그널 헤더 */}
          <div style={{display:'flex',alignItems:'flex-start',justifyContent:'space-between',marginBottom:'0.25rem'}}>
            <div style={{display:'flex',alignItems:'center',gap:'0.4rem'}}>
              <span style={{fontSize:'0.8rem'}}>{EMOJI[s.signal]}</span>
              <span style={{fontSize: isJudgment?'0.85rem':'0.78rem', fontWeight:700, color:c.text}}>
                {s.label}
              </span>
            </div>
          </div>

          {/* 현재 계산값 + 상세 */}
          <p style={{fontSize:'0.7rem',color:'var(--text-primary)',lineHeight:1.5,marginBottom:'0.2rem',fontWeight:500}}>
            {s.detail || '-'}
          </p>

          {/* 로직 가이드 (showGuide 활성화 시) */}
          {showGuide && guide && (
            <div style={{marginTop:'0.4rem',paddingTop:'0.4rem',
              borderTop:'1px solid rgba(15,23,42,0.2)',
              display:'flex',flexDirection:'column',gap:'0.2rem'}}>
              <div style={{display:'flex',gap:'0.3rem',flexWrap:'wrap'}}>
                <span style={{fontSize:'0.62rem',padding:'0.1rem 0.4rem',borderRadius:'4px',
                  background:'rgba(2,132,199,0.12)',color:'#0284c7',whiteSpace:'nowrap'}}>
                  📐 {guide.basis}
                </span>
              </div>
              <p style={{fontSize:'0.65rem',color:'rgba(15,23,42,0.88)',lineHeight:1.4}}>
                <span style={{color:'rgba(15,23,42,0.88)'}}>기준: </span>{guide.criteria}
              </p>
              <p style={{fontSize:'0.65rem',color:'rgba(15,23,42,0.88)',lineHeight:1.4}}>
                <span style={{color:'rgba(15,23,42,0.88)'}}>활용: </span>{guide.action}
              </p>
              {guide.note && (
                <p style={{fontSize:'0.63rem',color:'#b45309',lineHeight:1.4,
                  padding:'0.15rem 0.4rem',background:'rgba(217,119,6,0.08)',borderRadius:'4px'}}>
                  ⚡ {guide.note}
                </p>
              )}
            </div>
          )}
        </div>
      );
    };

    return (
      <div style={{borderRadius:'10px',border:`1px solid ${oc.border}`,
        background:'rgba(15,23,42,0.02)',marginBottom:'0.75rem',overflow:'hidden'}}>

        {scope === 'market' && regime?.markets?.length > 0 && (
          <div style={{padding:'0.8rem 1rem',borderBottom:'1px solid var(--glass-border)',background:'rgba(255,255,255,0.45)'}}>
            <div style={{display:'flex',justifyContent:'space-between',alignItems:'center',marginBottom:'0.45rem',gap:'0.6rem',flexWrap:'wrap'}}>
              <div style={{fontSize:'0.82rem',fontWeight:700,color:'#2563eb'}}>🧭 5단계 시장 국면 보드</div>
              <span style={{fontSize:'0.68rem',color:'var(--text-secondary)'}}>기준: {regime.generated_at || '-'}</span>
            </div>
            <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(260px,1fr))',gap:'0.55rem',marginBottom:'0.55rem'}}>
              {regime.markets.map((m)=>{
                const meta = stageMeta(m.stage);
                const toneBg = meta.tone === 'green' ? 'rgba(22,163,74,0.14)' : (meta.tone === 'yellow' ? 'rgba(217,119,6,0.16)' : 'rgba(220,38,38,0.14)');
                const toneBorder = meta.tone === 'green' ? 'rgba(22,163,74,0.45)' : (meta.tone === 'yellow' ? 'rgba(217,119,6,0.45)' : 'rgba(220,38,38,0.45)');
                const toneText = meta.tone === 'green' ? '#15803d' : (meta.tone === 'yellow' ? '#a16207' : '#b91c1c');
                return (
                  <div key={`${m.market}-hero`} style={{padding:'0.65rem 0.75rem',borderRadius:'10px',background:toneBg,border:`1px solid ${toneBorder}`}}>
                    <div style={{fontSize:'0.72rem',color:'rgba(15,23,42,0.88)',marginBottom:'0.15rem'}}>{m.market} 현재 국면</div>
                    <div style={{fontSize:'1.02rem',fontWeight:900,color:toneText}}>
                      {stageIcon(m.stage)} {meta.label}
                    </div>
                  </div>
                );
              })}
            </div>
            <div style={{overflowX:'auto'}}>
              <table style={{width:'100%',borderCollapse:'collapse',fontSize:'0.74rem'}}>
                <thead>
                  <tr style={{borderBottom:'1px solid rgba(15,23,42,0.2)'}}>
                    {['시장','최종단계','총점','신규매수','방어필요','긍정요인','부정요인','강제하향 사유'].map(h=>(
                      <th key={h} style={{textAlign:h==='시장'?'left':'center',padding:'0.35rem 0.4rem',color:'var(--text-secondary)',fontWeight:600,whiteSpace:'nowrap'}}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {regime.markets.map((m)=>(
                    (() => {
                      const b = (((m || {}).groups || {}).breadth || {}).detail || {};
                      const upCnt = Number(b.up_count || 0);
                      const downCnt = Number(b.down_count || 0);
                      const hasBreadthCount = (upCnt + downCnt) > 0;
                      return (
                    <tr key={m.market} style={{borderBottom:'1px solid rgba(15,23,42,0.2)'}}>
                      <td style={{padding:'0.35rem 0.4rem',fontWeight:700}}>{m.market}</td>
                      <td style={{padding:'0.35rem 0.4rem',textAlign:'center',fontWeight:800,color:m.stage<=2?'#15803d':m.stage===3?'#b45309':'#dc2626',
                        background:m.stage>=4?'rgba(220,38,38,0.14)':m.stage===3?'rgba(217,119,6,0.14)':'rgba(22,163,74,0.12)',
                        borderRadius:'6px'}}>
                        {stageIcon(m.stage)} {m.stage}단계
                      </td>
                      <td style={{padding:'0.35rem 0.4rem',textAlign:'center'}}>{m.score}</td>
                      <td style={{padding:'0.35rem 0.4rem',textAlign:'center',color:m.buy_allowed?'#15803d':'#dc2626',fontWeight:800,
                        background:m.buy_allowed?'rgba(22,163,74,0.12)':'rgba(220,38,38,0.16)',borderRadius:'6px'}}>
                        {m.buy_allowed ? '가능' : '제한'}
                      </td>
                      <td style={{padding:'0.35rem 0.4rem',textAlign:'center',color:m.sell_defense?'#dc2626':'#334155',fontWeight:m.sell_defense?800:500,
                        background:m.sell_defense?'rgba(220,38,38,0.16)':'transparent',borderRadius:'6px'}}>
                        {m.sell_defense ? '필요' : '보통'}
                      </td>
                      <td style={{padding:'0.35rem 0.4rem',textAlign:'center',maxWidth:'220px',overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap',color:'#15803d',
                        borderLeft:'1px solid rgba(22,163,74,0.35)',borderRight:'1px solid rgba(22,163,74,0.35)'}}>
                        {(m.positive_factors||[]).slice(0,2).join(', ') || '-'}
                      </td>
                      <td style={{padding:'0.35rem 0.4rem',textAlign:'center',maxWidth:'220px',overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap',color:'#b91c1c',
                        borderLeft:'1px solid rgba(220,38,38,0.35)',borderRight:'1px solid rgba(220,38,38,0.35)'}}>
                        {(m.negative_factors||[]).slice(0,2).join(', ') || '-'}
                      </td>
                      <td style={{padding:'0.35rem 0.4rem',textAlign:'left',color:m.forced_level==='none'?'#334155':'#b45309',maxWidth:'260px'}}>
                        {m.forced_level === 'none' ? (
                          hasBreadthCount ? (
                            <div style={{display:'flex',flexDirection:'column',gap:'0.2rem'}}>
                              <span style={{fontSize:'0.64rem',fontWeight:700,color:'rgba(15,23,42,0.88)'}}>
                                시장폭: 상승 {upCnt.toLocaleString('ko-KR')} / 하락 {downCnt.toLocaleString('ko-KR')}
                              </span>
                            </div>
                          ) : '-'
                        ) : (
                          <div style={{display:'flex',flexDirection:'column',gap:'0.2rem'}}>
                            <span style={{fontSize:'0.66rem',fontWeight:800,color:'#b45309'}}>{m.forced_level.toUpperCase()}</span>
                            <span style={{fontSize:'0.66rem',lineHeight:1.35,color:'#c2410c'}}>
                              {(m.forced_reasons || []).slice(0,2).join(', ') || '-'}
                            </span>
                            {hasBreadthCount && (
                              <span style={{fontSize:'0.64rem',lineHeight:1.3,color:'rgba(15,23,42,0.88)'}}>
                                시장폭: 상승 {upCnt.toLocaleString('ko-KR')} / 하락 {downCnt.toLocaleString('ko-KR')}
                              </span>
                            )}
                          </div>
                        )}
                      </td>
                    </tr>
                      );
                    })()
                  ))}
                </tbody>
              </table>
            </div>
            <div style={{marginTop:'0.45rem',fontSize:'0.68rem',color:'rgba(15,23,42,0.88)'}}>
              {regime.principle}
            </div>
            <div style={{marginTop:'0.5rem',padding:'0.45rem 0.55rem',borderRadius:'8px',background:'rgba(15,23,42,0.03)',border:'1px solid rgba(15,23,42,0.2)'}}>
              <div style={{fontSize:'0.68rem',color:'rgba(15,23,42,0.88)',marginBottom:'0.3rem'}}>단계 스케일 (긍정 → 부정)</div>
              <div style={{display:'grid',gridTemplateColumns:'repeat(5,minmax(56px,1fr))',gap:'0.3rem'}}>
                {[1,2,3,4,5].map((s)=>{
                  const meta = stageMeta(s);
                  const active = marketWorstStage === s;
                  const color = meta.tone === 'green' ? '#15803d' : (meta.tone === 'yellow' ? '#b45309' : '#dc2626');
                  return (
                    <div key={`stage-${s}`} style={{padding:'0.28rem 0.25rem',borderRadius:'6px',textAlign:'center',
                      border:`1px solid ${active ? color : 'rgba(15,23,42,0.88)'}`,
                      background:active ? (meta.tone === 'green' ? 'rgba(22,163,74,0.15)' : meta.tone === 'yellow' ? 'rgba(217,119,6,0.15)' : 'rgba(220,38,38,0.14)') : 'rgba(15,23,42,0.02)'}}>
                      <div style={{fontSize:'0.66rem',fontWeight:700,color:active ? color : 'rgba(15,23,42,0.88)'}}>{stageIcon(s)} {s}단계</div>
                      <div style={{fontSize:'0.6rem',marginTop:'0.08rem',color:active ? color : 'rgba(15,23,42,0.88)'}}>{meta.label.replace(`${s}단계 `,'').replace(`${s}단계`,'').trim()}</div>
                    </div>
                  );
                })}
              </div>
            </div>
            {(regime.briefings || []).length > 0 && (
              <div style={{marginTop:'0.55rem',display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(280px,1fr))',gap:'0.5rem'}}>
                {regime.briefings.map((b, i)=>(
                  <div key={`${b.market}-${i}`} style={{padding:'0.55rem 0.65rem',borderRadius:'8px',background:'rgba(15,23,42,0.03)',border:'1px solid rgba(15,23,42,0.2)'}}>
                    <div style={{fontSize:'0.7rem',fontWeight:700,color:'#2563eb',marginBottom:'0.25rem'}}>🗞 {b.market} 아침 브리핑 ({b.briefing_date})</div>
                    <pre style={{margin:0,whiteSpace:'pre-wrap',fontFamily:'inherit',fontSize:'0.69rem',lineHeight:1.45,color:'rgba(15,23,42,0.88)'}}>
                      {String(b.summary || '').split('\n').slice(0,5).join('\n')}
                    </pre>
                  </div>
                ))}
              </div>
            )}
            <div style={{marginTop:'0.55rem',padding:'0.55rem 0.65rem',borderRadius:'8px',background:'rgba(2,132,199,0.07)',border:'1px solid rgba(2,132,199,0.2)'}}>
              <div style={{fontSize:'0.72rem',fontWeight:700,color:'#0284c7',marginBottom:'0.22rem'}}>📘 5단계 로직 설명</div>
              <div style={{fontSize:'0.68rem',color:'rgba(15,23,42,0.88)',lineHeight:1.45}}>
                • 점수 구간: 1단계(80~100) / 2단계(65~79) / 3단계(45~64) / 4단계(25~44) / 5단계(0~24)<br/>
                • 신규 매수 허용: 단계 1~2 + 추세추종(지수 MA200 상단) + 외국인 20일 비순매도 + 미국10년물 4.7% 이하 또는 하락추세<br/>
                • 강제 하향: 위험 조건 다중 충족 시 점수와 무관하게 4~5단계로 하향
              </div>
            </div>
            <div style={{marginTop:'0.55rem',display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(280px,1fr))',gap:'0.45rem'}}>
              {(regime.markets || []).map((m)=>(
                <div key={`${m.market}-groups`} style={{padding:'0.5rem 0.6rem',borderRadius:'8px',background:'rgba(15,23,42,0.02)',border:'1px solid rgba(15,23,42,0.2)'}}>
                  <div style={{fontSize:'0.7rem',fontWeight:700,color:'#6d28d9',marginBottom:'0.25rem'}}>{m.market} 세부 점수</div>
                  <div style={{display:'flex',gap:'0.25rem',flexWrap:'wrap'}}>
                    {Object.entries(m.groups || {}).map(([k,v])=>(
                      <span key={k} style={{fontSize:'0.66rem',padding:'0.1rem 0.35rem',borderRadius:'999px',background:'rgba(79,70,229,0.18)',color:'#4f46e5'}}>
                        {k}:{v?.score ?? 0}/{v?.max ?? '-'}
                      </span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* 헤더 */}
        <div style={{padding:'0.6rem 1.1rem',background:oc.bg,
          display:'flex',alignItems:'center',justifyContent:'space-between',
          cursor:'pointer'}} onClick={()=>setExpanded(v=>!v)}>
          <div style={{display:'flex',alignItems:'center',gap:'0.6rem',flexWrap:'wrap'}}>
            {/* 신호등 1개 */}
            <span style={{fontSize:'1.3rem'}}>{ovl.emoji}</span>
            {/* 1줄 요약 */}
            <div style={{display:'flex',alignItems:'center',gap:'0.5rem',flexWrap:'wrap'}}>
              <span style={{fontSize:'0.88rem',fontWeight:800,color:oc.text}}>
                {ovl.label}
              </span>
              {judgmentSig && (
                <span style={{fontSize:'0.72rem',color:'rgba(15,23,42,0.88)',
                  borderLeft:'1px solid rgba(15,23,42,0.2)',paddingLeft:'0.5rem'}}>
                  {judgmentSig.detail.replace(/(?:✅|🟡|🔴)\s*/g,'').split('—')[1]?.trim() || judgmentSig.detail.split('—')[0]?.trim()}
                </span>
              )}
            </div>
            {/* 시그널 카운트: 🟢green / 🔴red / 🟡yellow / 전체 */}
            <div style={{display:'flex',gap:'0.25rem',marginLeft:'0.3rem',alignItems:'center'}}>
              <span style={{padding:'0.12rem 0.45rem',borderRadius:'20px',fontSize:'0.7rem',fontWeight:700,
                background:'rgba(22,163,74,0.2)',color:'#15803d',border:'1px solid rgba(22,163,74,0.4)',
                display:'flex',alignItems:'center',gap:'0.2rem'}}>
                <span style={{width:'7px',height:'7px',borderRadius:'50%',background:'#15803d',display:'inline-block'}}/>
                {greens}
              </span>
              <span style={{padding:'0.12rem 0.45rem',borderRadius:'20px',fontSize:'0.7rem',fontWeight:700,
                background:'rgba(220,38,38,0.2)',color:'#dc2626',border:'1px solid rgba(220,38,38,0.4)',
                display:'flex',alignItems:'center',gap:'0.2rem'}}>
                <span style={{width:'7px',height:'7px',borderRadius:'50%',background:'#dc2626',display:'inline-block'}}/>
                {reds}
              </span>
              {yellows > 0 && (
                <span style={{padding:'0.12rem 0.45rem',borderRadius:'20px',fontSize:'0.7rem',fontWeight:700,
                  background:'rgba(217,119,6,0.15)',color:'#b45309',border:'1px solid rgba(217,119,6,0.35)',
                  display:'flex',alignItems:'center',gap:'0.2rem'}}>
                  <span style={{width:'7px',height:'7px',borderRadius:'50%',background:'#b45309',display:'inline-block'}}/>
                  {yellows}
                </span>
              )}
              <span style={{padding:'0.12rem 0.45rem',borderRadius:'20px',fontSize:'0.68rem',
                background:'rgba(15,23,42,0.06)',color:'#334155',border:'1px solid rgba(15,23,42,0.2)'}}>
                /{total}
              </span>
            </div>
          </div>
          <div style={{display:'flex',alignItems:'center',gap:'0.5rem'}}>
            {/* 로직 설명 토글 버튼 */}
            <button onClick={(e)=>{e.stopPropagation();setShowGuide(v=>!v);setExpanded(true);}}
              style={{padding:'0.2rem 0.55rem',borderRadius:'6px',fontSize:'0.68rem',fontWeight:600,
                border:`1px solid ${showGuide?'#0284c7':'rgba(15,23,42,0.2)'}`,
                background: showGuide?'rgba(2,132,199,0.15)':'transparent',
                color: showGuide?'#0284c7':'rgba(15,23,42,0.88)',cursor:'pointer',
                whiteSpace:'nowrap'}}>
              {showGuide ? '📖 설명 ON' : '📖 설명'}
            </button>
            <span style={{fontSize:'0.7rem',color:'rgba(15,23,42,0.88)'}}>
              {scope==='market'?'📊 시장':'🔍 종목'} {expanded?'▲':'▼'}
            </span>
          </div>
        </div>

        {/* 4단계 시스템 흐름도 (시장 시그널일 때는 숨김) */}
        {expanded && scope === 'stock' && (
          <div style={{padding:'0.6rem 1rem',background:'rgba(0,0,0,0.2)',
            borderBottom:'1px solid var(--glass-border)',
            display:'flex',flexDirection:'column',gap:'0.5rem'}}>
            {/* Track A: 추세 */}
            <div style={{display:'flex',alignItems:'center',gap:'0.3rem',overflowX:'auto',flexWrap:'wrap'}}>
              <span style={{fontSize:'0.62rem',color:'#0284c7',fontWeight:700,minWidth:'52px',flexShrink:0}}>
                📈 추세
              </span>
              {[
                {step:'Step1',label:'마켓 필터',desc:'200일선+VIX',color:'#0284c7'},
                {step:'→'},
                {step:'Step2',label:'MA 정배열',desc:'5>20>60 정배열',color:'#7c3aed'},
                {step:'→'},
                {step:'Step3',label:'진입 트리거',desc:'수급+MACD/RSI',color:'#15803d'},
                {step:'→'},
                {step:'Step4',label:'ATR 리스크',desc:'2×ATR 손절선',color:'#b45309'},
              ].map((item, i) => item.step === '→' ? (
                <span key={i} style={{color:'rgba(15,23,42,0.88)',fontSize:'0.9rem'}}>→</span>
              ) : (
                <div key={i} style={{padding:'0.25rem 0.6rem',borderRadius:'6px',
                  background:'rgba(15,23,42,0.04)',border:`1px solid ${item.color}33`,
                  textAlign:'center',minWidth:'75px'}}>
                  <div style={{fontSize:'0.62rem',color:item.color,fontWeight:700}}>{item.step}</div>
                  <div style={{fontSize:'0.72rem',color:'var(--text-primary)',fontWeight:600}}>{item.label}</div>
                  <div style={{fontSize:'0.6rem',color:'var(--text-secondary)'}}>{item.desc}</div>
                </div>
              ))}
            </div>
            {/* Track B: 가치 (독립) */}
            <div style={{display:'flex',alignItems:'center',gap:'0.3rem',overflowX:'auto',flexWrap:'wrap'}}>
              <span style={{fontSize:'0.62rem',color:'#b45309',fontWeight:700,minWidth:'52px',flexShrink:0}}>
                💎 가치
              </span>
              {[
                {step:'Graham',label:'내재가치 할인',desc:'≥30% 할인 필수',color:'#b45309'},
                {step:'+'},
                {step:'재무',label:'영업흑자',desc:'적자 시 제외',color:'#b45309'},
                {step:'+'},
                {step:'반전신호',label:'MACD 다이버전스',desc:'바닥 반전 감지',color:'#b45309'},
                {step:'→'},
                {step:'시장위험',label:'시장 위험도',desc:'경고 추가(차단 안 함)',color:'#334155'},
              ].map((item, i) => item.step === '+' || item.step === '→' ? (
                <span key={i} style={{color:'rgba(15,23,42,0.88)',fontSize:'0.9rem'}}>{item.step}</span>
              ) : (
                <div key={i} style={{padding:'0.25rem 0.6rem',borderRadius:'6px',
                  background: item.color==='#334155' ? 'rgba(100,116,139,0.06)' : 'rgba(217,119,6,0.06)',
                  border:`1px solid ${item.color}33`,
                  textAlign:'center',minWidth:'75px'}}>
                  <div style={{fontSize:'0.62rem',color:item.color,fontWeight:700}}>{item.step}</div>
                  <div style={{fontSize:'0.72rem',color:'var(--text-primary)',fontWeight:600}}>{item.label}</div>
                  <div style={{fontSize:'0.6rem',color:'var(--text-secondary)'}}>{item.desc}</div>
                </div>
              ))}
            </div>
            {/* Track C: 섹터 회복 */}
            <div style={{display:'flex',alignItems:'center',gap:'0.3rem',flexWrap:'wrap'}}>
              <span style={{fontSize:'0.62rem',color:'#047857',fontWeight:700,minWidth:'52px',flexShrink:0}}>
                🏭 섹터
              </span>
              <div style={{padding:'0.2rem 0.6rem',borderRadius:'6px',
                background:'rgba(5,150,105,0.06)',border:'1px solid rgba(5,150,105,0.2)'}}>
                <span style={{fontSize:'0.68rem',color:'#047857'}}>
                  섹터 주도주 50%+ 52주선 상회 시 가치 신호 강화 (탑다운 보너스)
                </span>
              </div>
            </div>
            <div style={{fontSize:'0.65rem',color:'rgba(15,23,42,0.88)',paddingTop:'0.2rem',borderTop:'1px solid rgba(15,23,42,0.2)'}}>
              💡 추세·가치 트랙은 독립 판정 — 가치 매수는 MA 역배열·시장 하락과 무관하게 green 가능
            </div>
          </div>
        )}

        {/* 시그널 상세 */}
        {expanded && (
          <div style={{padding:'0.8rem 1rem'}}>
            {scope === 'market' && regime?.markets?.length > 0 && (
              <div style={{marginBottom:'0.9rem',padding:'0.65rem 0.75rem',borderRadius:'8px',background:'rgba(15,23,42,0.03)',border:'1px solid rgba(15,23,42,0.2)'}}>
                <div style={{fontSize:'0.73rem',fontWeight:700,color:'#6d28d9',marginBottom:'0.3rem'}}>시장 단계별 상세 근거</div>
                {regime.markets.map((m)=>(
                  <div key={`${m.market}-detail`} style={{fontSize:'0.68rem',lineHeight:1.45,color:'rgba(15,23,42,0.88)',marginBottom:'0.35rem'}}>
                    • <strong>{m.market}</strong>: {stageMeta(m.stage).label} / 총점 {m.score} /
                    매수 {m.buy_allowed ? '가능' : '제한'} / 방어 {m.sell_defense ? '필요' : '보통'} /
                    강제하향 {m.forced_level === 'none' ? '-' : `${m.forced_level} (${(m.forced_reasons || []).join(', ') || '-'})`}
                  </div>
                ))}
              </div>
            )}
            {GROUPS.map(g => {
              const grpSigs = displaySignals.filter(s => g.names.includes(s.name));
              if (!grpSigs.length) return null;
              return (
                <div key={g.key} style={{marginBottom:'1rem'}}>
                  <p style={{fontSize:'0.72rem',fontWeight:700,color:'var(--text-secondary)',
                    marginBottom:'0.4rem',letterSpacing:'0.04em',
                    borderLeft:'3px solid rgba(15,23,42,0.2)',paddingLeft:'0.5rem'}}>
                    {g.label}
                  </p>
                  <div style={{display:'grid',
                    gridTemplateColumns: g.key==='judgment' ? '1fr' : 'repeat(auto-fill,minmax(220px,1fr))',
                    gap:'0.4rem'}}>
                    {grpSigs.map(renderSignalCard)}
                  </div>
                </div>
              );
            })}

            {/* 설명 꺼져있을 때 안내 */}
            {!showGuide && (
              <div style={{marginTop:'0.5rem',padding:'0.4rem 0.7rem',borderRadius:'6px',
                background:'rgba(2,132,199,0.06)',border:'1px solid rgba(2,132,199,0.15)',
                display:'flex',alignItems:'center',gap:'0.4rem'}}>
                <span style={{fontSize:'0.68rem',color:'rgba(2,132,199,0.9)'}}>
                  📖 각 시그널의 계산 기준과 활용법을 보려면 우측 상단 <b>설명</b> 버튼을 클릭하세요
                </span>
              </div>
            )}
          </div>
        )}
      </div>
    );
  };


// ── 순수 포맷팅 함수 (module-level, App 재렌더와 무관) ──
  const fmtPct = (v, showSign = false) => {
    if (v == null) return '-';
    const n = Number(v); if (isNaN(n)) return '-';
    const sign = showSign ? (n >= 0 ? '+' : '') : '';
    return sign + n.toFixed(1) + '%';
  };
  // fmtUkWon: 억원 단위 입력값 → 조원/억원 표시 (재무제표용)
  const fmtUkWon = (v) => {
    if (v == null) return '-';
    const n = Number(v); if (isNaN(n)) return '-';
    const abs = Math.abs(n), sign = n < 0 ? '-' : '';
    if (abs >= 10000) {
      const rounded = Math.round(abs);
      const trillion = Math.floor(rounded / 10000);
      const uk = rounded % 10000;
      return sign + trillion.toLocaleString('ko-KR') + '조' + (uk ? ` ${uk.toLocaleString('ko-KR')}억원` : '원');
    }
    return sign + Math.round(abs).toLocaleString('ko-KR') + '억원';
  };
  // fmtNum: 정수 콤마 표시 (소수점 없음)
  const fmtNum = (v) => {
    if (v == null) return '-';
    const n = Number(v); if (isNaN(n)) return '-';
    return Math.round(n).toLocaleString('ko-KR');
  };
  // fmtKrw: 원화 가격 표시는 소수점 없이 정수 원 단위로 표시
  const fmtKrw = (v) => {
    if (v == null || v === '' || Number.isNaN(Number(v))) return '-';
    return `${Math.round(Number(v)).toLocaleString('ko-KR')}원`;
  };
  // fmtFloat: 불필요한 소수점을 제거한 실수 포맷 (예: 2.00 -> 2, 2.10 -> 2.1)
  const fmtFloat = (v, maxDigits = 2) => {
    if (v == null || v === '' || Number.isNaN(Number(v))) return '-';
    return Number(v).toLocaleString('ko-KR', { maximumFractionDigits: maxDigits });
  };

// ── SignalSettings (module-level: App 재렌더와 무관하게 안정적인 컴포넌트 identity 유지) ──
// 아이콘 ~30개를 포함한 배열 전체가 매번 새로 생성되고 있었다. module-level로 이동.
const NAV_ITEMS = [
  // ── 최상단 섹션 (포트폴리오, 모바일에서 빠르게 찾을 수 있도록 맨 위로 배치) ──
  { key: 'buy_candidates',   icon: <Target size={17} style={{color:'#b45309'}} />,           label: '매수후보' },
  { key: 'portfolio',        icon: <Wallet size={17} style={{color:'#9333ea'}} />,           label: '계좌현황' },
  null,
  // ── 상단 섹션 (시황) ───────────────────────────
  { key: 'macro',            icon: <LayoutDashboard size={17} />,                            label: '주요 지표' },
  { key: 'analysis',         icon: <BarChart3 size={17} />,                                 label: '국내 종목' },
  { key: 'surge_drop',       icon: <TrendingUp size={17} style={{color:'#dc2626'}} />,      label: '급등주' },
  { key: 'watchlist',        icon: <Star size={17} style={{color:'#b45309'}} />,            label: '관심종목' },
  { key: 'insight',          icon: <Eye size={17} style={{color:'#7c3aed'}} />,             label: 'AI 심층 분석' },
  { key: 'us_stocks',        icon: <Globe size={17} style={{color:'#0284c7'}} />,           label: '미국 종목' },
  { key: 'quant_indicators', icon: <Database size={17} style={{color:'#2563eb'}} />,        label: '퀀트지표' },
  { key: 'stock_rs',         icon: <BarChart3 size={17} style={{color:'#7c3aed'}} />,        label: '종합 RS' },
  { key: 'market_radar',     icon: <span style={{fontSize:'14px',lineHeight:1}}>🛰</span>,   label: '섹터 분류' },   // 2026-09-27: 반도체 섹터 아래로 이동 + 이름 변경(사용자 지시) — 섹터별 기업 분류/시세 표
  { key: 'semiconductor_sector', icon: <Cpu size={17} style={{color:'#2563eb'}} />,         label: '반도체 섹터' },
  { key: 'hot_sector',       icon: <span style={{fontSize:'14px',lineHeight:1}}>🎯</span>,   label: 'HOT섹터' },
  { key: 'market_indicators',icon: <Globe size={17} style={{color:'#b45309'}} />,           label: '수급 현황' },
  null,
  // ── 중간 섹션 (발굴/매매) ──────────────────────
  // 2026-09-27(사용자 지시): 전략 센터·실험 로드맵 내부의 가로 탭을 Stock Info처럼 왼쪽 메뉴 항목으로 재배열.
  // 각 항목은 StrategyHub/ExperimentRoadmapView에 initialHubTab/initialPageTab을 넘겨 그 탭으로 바로 연다(MarketRadarView initialSector와 동일 패턴).
  { key: 'strategy_hub',          icon: <Cpu size={17} style={{color:'#b45309'}} />,            label: '성과 매트릭스' },
  { key: 'strategy_hub_continuous', icon: <span style={{fontSize:'14px',lineHeight:1}}>💰</span>, label: '1억원 연속운용' },
  { key: 'strategy_hub_desc',      icon: <span style={{fontSize:'14px',lineHeight:1}}>📘</span>, label: '전략 설명' },
  { key: 'strategy_hub_ledger',    icon: <span style={{fontSize:'14px',lineHeight:1}}>🧪</span>, label: '검증 이력' },
  { key: 'strategy_hub_factor',    icon: <span style={{fontSize:'14px',lineHeight:1}}>🔬</span>, label: '팩터 검증' },
  { key: 'strategy_hub_datalab',   icon: <span style={{fontSize:'14px',lineHeight:1}}>🧭</span>, label: '데이터 라우팅' },
  { key: 'strategy_hub_research',  icon: <span style={{fontSize:'14px',lineHeight:1}}>🎯</span>, label: '3배 후보 연구' },
  { key: 'backtest',               icon: <FlaskConical size={17} style={{color:'#9333ea'}} />,   label: '백테스트 실행' },
  { key: 'exp_roadmap',            icon: <span style={{fontSize:'14px',lineHeight:1}}>🧪</span>, label: '실험 로드맵' },
  { key: 'exp_roadmap_turnaround', icon: <span style={{fontSize:'14px',lineHeight:1}}>📈</span>, label: '턴어라운드 후보' },
  { key: 'exp_roadmap_cherry',     icon: <span style={{fontSize:'14px',lineHeight:1}}>🍒</span>, label: '체리형부식 스크리닝' },
  { key: 'exp_roadmap_consensus',  icon: <span style={{fontSize:'14px',lineHeight:1}}>📊</span>, label: '컨센서스 상향' },
  { key: 'exp_roadmap_hardening',  icon: <span style={{fontSize:'14px',lineHeight:1}}>🛡️</span>, label: '정확도 강화계획' },
  { key: 'tenbagger',        icon: <span style={{fontSize:'14px',lineHeight:1}}>💎</span>,   label: '조건 필터' },
  { key: 'tenbagger_proj',   icon: <span style={{fontSize:'14px',lineHeight:1}}>🚀</span>,   label: '텐버거 프로젝트' },
  { key: 'screener',         icon: <Search size={17} style={{color:'#0284c7'}} />,           label: 'AI 스크리너' },
  { key: 'lead_stock_screener', icon: <Target size={17} style={{color:'#047857'}} />,         label: '주도주 조건 스크리너' },
  { key: 'megatrend',        icon: <Activity size={17} style={{color:'#15803d'}} />,         label: '메가트렌드' },
  { key: 'company_reports', icon: <span style={{fontSize:'14px',lineHeight:1}}>🗂️</span>,   label: '기업 보고서' },
  { key: 'energy_outlook',  icon: <span style={{fontSize:'14px',lineHeight:1}}>🛢️</span>,   label: '에너지 투자 가이드' },
  { key: 'cherry_notes',    icon: <span style={{fontSize:'14px',lineHeight:1}}>🍒</span>,   label: '체리형부 노트(관리자)' },
  { key: 'gems_daily',      icon: <span style={{fontSize:'14px',lineHeight:1}}>🧠</span>,   label: 'Gemini 학습 결과' },
  { key: 'sector_rotation',  icon: <span style={{fontSize:'14px',lineHeight:1}}>🔄</span>,   label: '섹터 로테이션' },
  { key: 'peer_compare',     icon: <span style={{fontSize:'14px',lineHeight:1}}>⚖️</span>,   label: '동종기업 비교' },
  { key: 'sector_taxonomy',  icon: <span style={{fontSize:'14px',lineHeight:1}}>🧬</span>,   label: '종목 다중분류' },
  { key: 'global_foreign_flow', icon: <span style={{fontSize:'14px',lineHeight:1}}>🌏</span>, label: '자금 흐름' },
  { key: 'dart_excel',      icon: <span style={{fontSize:'14px',lineHeight:1}}>📊</span>,   label: 'DART v22 엑셀' },
  { key: 'dart_contracts',   icon: <span style={{fontSize:'14px',lineHeight:1}}>📋</span>,   label: '수주공시' },
  { key: 'trend',            icon: <TrendingUp size={17} style={{color:'#7c3aed'}} />,       label: '가상 매매' },
  { key: 'reports',          icon: <Newspaper size={17} style={{color:'#047857'}} />,        label: '섹터보고서' },
  { key: 'telegram',         icon: <Send size={17} style={{color:'#0284c7'}} />,             label: '텔레그램' },
  // backtest 메뉴는 strategy_hub로 통합 (nav에서 제거)
  { key: 'hs_trade2',        icon: <Ship size={17} style={{color:'#2563eb'}} />,             label: '수출입분석' },
  { key: 'export_health',    icon: <Globe size={17} style={{color:'#047857'}} />,            label: '수출경쟁력' },
  { key: 'employment',       icon: <Users size={17} style={{color:'#15803d'}} />,            label: '고용정보' },
  { key: 'etf_check',        icon: <span style={{fontSize:'14px',lineHeight:1}}>📊</span>,   label: 'ETF 자금' },
  null,
  // ── 하단 섹션 (기타 분석) ─────────────────────
  { key: 'detailed_analysis', icon: <FileText size={17} style={{color:'#0284c7'}} />,        label: '상세분석' },
  { key: 'signal_impact',    icon: <span style={{fontSize:'14px',lineHeight:1}}>🔬</span>,   label: '시그널 영향성 분석' },
  { key: 'risk_gate',        icon: <span style={{fontSize:'14px',lineHeight:1}}>🛡️</span>,   label: '리스크게이트' },
  null,
  { key: 'settings',         icon: <Settings size={17} style={{color:'#334155'}} />,         label: '설정' },
];

// 2026-09-27 전면 개편: 사이드바는 모듈(info/lab/admin)별로 hub/modules.js의 SECTIONS 순서대로 구성한다.
// NAV_DEFS = 탭 키 → {icon,label} (위 NAV_ITEMS에서 파생 + 관리자 전용 항목).
// 메뉴 라벨 앞뒤의 이모지는 왼쪽 아이콘과 겹쳐 아이콘이 2개로 보이므로 제거한다(2026-09-27).
const stripEmoji = (l) => l.replace(/[\p{Extended_Pictographic}\uFE0F\u200D]/gu, '').replace(/\s+/g, ' ').trim();
const NAV_DEFS = {
  ...Object.fromEntries(NAV_ITEMS.filter(Boolean).map((it) => [it.key, { ...it, label: stripEmoji(it.label) }])),
  admin_home: { key: 'admin_home', icon: <LayoutDashboard size={17} />, label: '관리자 개요' },
  system_map: { key: 'system_map', icon: <Activity size={17} />,        label: '시스템 현황' },
  admin_ki:   { key: 'admin_ki',   icon: <Globe size={17} />,           label: 'Key Indicator 관리' },
  admin_telegram: { key: 'admin_telegram', icon: <span style={{fontSize:'14px',lineHeight:1}}>📡</span>, label: '텔레그램 채널 관리' },
  llm_console: { key: 'llm_console', icon: <span style={{fontSize:'14px',lineHeight:1}}>🤖</span>, label: 'AI 어시스턴트' },
  system:     { key: 'system',     icon: <Server size={17} />,          label: '수집 상태' },
  feedback_board: { key: 'feedback_board', icon: <span style={{fontSize:'14px',lineHeight:1}}>📮</span>, label: '개선 요청 게시판' },
};
const moduleNav = (moduleKey) => MODULES[moduleKey].sections.map((sec) => ({
  label: sec.label, locked: !!sec.locked, items: sec.tabs.map((k) => NAV_DEFS[k]).filter(Boolean),
}));

// 모바일 바텀 내비게이션 — 모듈별 핵심 탭 4개 + 메뉴
const BOTTOM_NAV_BY_MODULE = {
  info:  ['macro', 'analysis', 'us_stocks', 'market_radar'],
  lab:   ['strategy_hub', 'trend', 'tenbagger', 'tenbagger_proj'],
  'stock-llm': ['llm_console'],
  admin: ['admin_home', 'system_map', 'risk_gate', 'settings'],
};

const App = ({ module = 'info', tab, isAdmin = false, onLogout, onLogin }) => {
  const isMobile = useIsMobile();
  // 2026-09-27: 화면(탭)의 정본은 URL(/info/<탭>, /lab/<탭>, /admin/<탭>)이다. hub/Root.jsx가 module·tab을 내려준다.
  // setActiveTab은 URL 이동으로 바뀌어 다른 모듈의 탭(예: Lab→종목 분석)으로의 교차 이동도 그대로 동작한다.
  const activeTab = tab || MODULES[module].defaultTab;
  // StockAnalysis is stateful and should stay mounted after its first visit,
  // but it must not run its effects before the analysis tab has ever opened.
  const [analysisVisited, setAnalysisVisited] = useState(() => activeTab === 'analysis');
  useEffect(() => {
    if (activeTab === 'analysis') setAnalysisVisited(true);
  }, [activeTab]);
  const setActiveTab = React.useCallback((t) => {
    const target = moduleOfTab(t) || module;
    navigate(tabPath(target, t));
  }, [module]);
  // 2026-09-27: 「내 투자」(매수후보·계좌현황)는 관리자 비밀번호로 연다 — 별도 계좌현황 비밀번호는 없앴다. 로그인 상태의 정본은 Root의 관리자 세션.
  // 잠금 해제 상태는 서버 쿠키(sd_invest, 30분)가 정본 — 관리자 로그인과 별개다. 1분마다 확인해 만료되면 다시 잠근다.
  const [investUnlocked, setInvestUnlocked] = useState(false);
  const portfolioAuth = investUnlocked;
  const refreshInvest = React.useCallback(() => fetch(API('/api/admin-auth/invest-status'), { credentials: 'same-origin' }).then((r) => (r.ok ? r.json() : null)).then((d) => setInvestUnlocked(!!(d && d.unlocked))).catch(() => {}), []);
  usePageVisiblePolling(refreshInvest, 60000, module === 'info');
  const pendingTabRef = React.useRef(null);
  const [pwPromptOpen, setPwPromptOpen] = useState(false);
  const [pwPromptValue, setPwPromptValue] = useState('');
  const [pwPromptError, setPwPromptError] = useState(false);
  const [pwPromptMsg, setPwPromptMsg] = useState('비밀번호가 틀렸습니다.');
  const askAdminPassword = (targetTab) => { pendingTabRef.current = targetTab || null; setPwPromptError(false); setPwPromptValue(''); setPwPromptOpen(true); };
  const [selectedStock, setSelectedStock] = useState(() => _lsGet('sd_selectedStock', '005930'));
  // 2026-09-27: 국내 종목 상세의 재무 지표 타일에 RS(종합 상대강도)를 추가. 기존 fetchStockDetail 체인과 별개로
  // 가볍게 조회한다(/api/stock-analysis-rs/stock/{code}는 대시보드 캐시를 재사용해 재계산하지 않음).
  const [stockRs, setStockRs] = useState(null);
  React.useEffect(() => {
    let stale = false;
    setStockRs(null);
    if (activeTab !== 'analysis' || !isKrStockCode(selectedStock)) return undefined;
    fetch(API(`/api/stock-analysis-rs/stock/${selectedStock}`))
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => { if (!stale && d?.success) setStockRs(d.data); })
      .catch(() => {});
    return () => { stale = true; };
  }, [selectedStock, activeTab]);
  // 2026-11-29: 국내 종목 상세에 수출입(HS코드 기반) 증가/감소 신호등 추가. hs_trade_lab(/hs 프록시, main.py 서브마운트)의
  // company_export_growth_signal을 가볍게 조회 — 매핑된 기업만 응답, 매핑 없으면 detail:null.
  // undefined=아직 조회 전/조회 중, false=조회 완료했으나 HS 매핑 없음, object=매핑된 신호 데이터
  const [stockExportSignal, setStockExportSignal] = useState(undefined);
  const [exportBreakdownOpen, setExportBreakdownOpen] = useState(false);  // 수출 신호 타일 클릭 → 품목별 표
  React.useEffect(() => {
    let stale = false;
    setStockExportSignal(undefined);
    setExportBreakdownOpen(false);
    if (activeTab !== 'analysis' || !isKrStockCode(selectedStock)) return undefined;
    fetch(API(`/hs/api/signals/company/${selectedStock}`))
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => { if (!stale && d?.message === 'ok') setStockExportSignal(d.detail === null ? false : d.detail); })
      .catch(() => {});
    return () => { stale = true; };
  }, [selectedStock, activeTab]);
  const [shortData, setShortData]         = React.useState(null); // 대차잔고 + 실제 공매도 거래
  const [execData, setExecData]           = React.useState(null); // 체결강도(나무API)
  const [watchlist, setWatchlist] = useState([]);
  const [chartData, setChartData] = useState([]);
  const [finTable, setFinTable] = useState([]);
  const [summStats, setSummStats] = useState(null);
  const [aiReport, setAiReport] = useState(null);
  const [macroData, setMacroData] = useState(() => {
    try {
      const raw = localStorage.getItem('sd_macroCache');
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      // TTL: 장중 5분, 장외 30분. (미국지수/원자재 지연 체감 최소화)
      if (!parsed.ts) return null;
      const ttl = anyMarketOpen() ? 300000 : 1800000;
      if (Date.now() - parsed.ts > ttl) return null;
      return parsed.data ?? parsed; // 신형({data,ts}) / 구형(raw object) 모두 지원
    } catch { return null; }
  });
  const [sysStats, setSysStats] = useState(null);
  const [loading, setLoading]         = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = React.useState([]);
  const [showSearchDrop, setShowSearchDrop] = React.useState(false);
  const [chartDays, setChartDays]     = useState(() => _lsGet('sd_chartDays', 30));
  const [quarterTable, setQuarterTable] = useState([]);
  const [cfAnnual, setCfAnnual]       = useState([]);   // 연간 현금흐름표
  const [cfQuarter, setCfQuarter]     = useState([]);   // 분기 현금흐름표
  const [cellStatuses, setCellStatuses] = useState([]); // 예외·검증 불가 칸(읽기 전용)
  const [stockExtra, setStockExtra]   = useState(null); // 매입재료비/재고/수주잔고
  const [stockQualitySignals, setStockQualitySignals] = useState(null); // 수주·선수금·현금전환 설명 신호
  const [stockInsight, setStockInsight] = useState(null); // 역사적밸류/수급/임원매매/신용잔고
  const [stockChData, setStockChData] = useState(null);  // CH시트: 사업부문/직원수/매출채권/판관비
  const [stockEstimate, setStockEstimate] = useState(null); // KIS 종목추정실적
  const [stockKiwoom, setStockKiwoom] = useState(null); // 키움 확장 수급/신용/프로그램 시그널
  const [companyIntel, setCompanyIntel] = useState(null); // 체리형부식 기업분석 DB
  const [reportType, setReportType]   = useState('CFS'); // 'CFS'(연결) | 'OFS'(별도)
  const [finBasisUsed, setFinBasisUsed] = useState(null); // 백엔드가 실제 적용한 기준(X-Report-Type-Used) — 지주사 선호 OFS 등으로 요청과 다를 수 있다
  const [hasOfs, setHasOfs]           = useState(null);  // null=미확인 true=있음 false=없음
  const [consensus, setConsensus]     = useState(null); // 컨센서스 (목표주가)
  const [consensusMonths, setConsensusMonths] = useState(12); // 컨센서스 기간 (6/12/24개월)
  const [consensusExpanded, setConsensusExpanded] = useState(false); // 컨센서스 전체 보기 토글
  const [finPeriodTab, setFinPeriodTab] = useState('annual'); // annual | quarter
  const [cfPeriodTab, setCfPeriodTab] = useState('annual');   // annual | quarter
  const cfPollRef = React.useRef(null);   // 현금흐름 폴링 타이머
  const finQuarterScrollRef = React.useRef(null);
  const cfQuarterScrollRef = React.useRef(null);
  const [collecting, setCollecting]   = useState(false);
  const [selectedStockName, setSelectedStockName] = useState(""); // 종목명 (watchlist 없어도 표시)
  // StockAnalysis 컴포넌트 안정화용 ref (App 재렌더마다 최신 상태 주입)
  const _saState = React.useRef({});
  // MacroDashboard 컴포넌트 안정화용 ref — 2026-07-17: React.memo(()=>{...})는 매 App
  // 렌더마다 새 함수를 감싸는 것이라 memo 자체가 무효(비교할 props가 없음)했고, 홈 화면이
  // 300초 매크로 폴링마다 통째로 언마운트+리마운트되며 cashRange/kospiTab 등 선택상태가
  // 초기화되던 버그의 원인이었다. StockAnalysis와 동일한 패턴(useState 지연초기화로 컴포넌트
  // 정체성 고정 + ref로 최신값 주입)으로 수정.
  const _macroState = React.useRef({});

  const scrollToRightEdge = React.useCallback((ref) => {
    const el = ref?.current;
    if (!el) return;
    // 렌더/레이아웃 완료 이후 우측 끝(최신)으로 이동
    requestAnimationFrame(() => {
      el.scrollLeft = el.scrollWidth;
      setTimeout(() => { try { el.scrollLeft = el.scrollWidth; } catch { /* 의도적으로 무시 */ } }, 40);
    });
  }, []);

  useEffect(() => {
    if (finPeriodTab === 'quarter' && quarterTable.length > 0) {
      scrollToRightEdge(finQuarterScrollRef);
    }
  }, [finPeriodTab, quarterTable, scrollToRightEdge]);

  useEffect(() => {
    if (cfPeriodTab === 'quarter' && cfQuarter.length > 0) {
      scrollToRightEdge(cfQuarterScrollRef);
    }
  }, [cfPeriodTab, cfQuarter, scrollToRightEdge]);

  // localStorage 동기화 (탭/종목 전환 시 저장 → 새로고침 후 복원)
  const changeTab = React.useCallback((tab) => {
    _lsSet('sd_activeTab', tab);
    React.startTransition(() => setActiveTab(tab));
  }, [setActiveTab]);

  const changeStock = React.useCallback((code) => {
    const nextCode = String(code || '').trim();
    if (!nextCode) return;
    _lsSet('sd_selectedStock', nextCode);
    // A stock switch must not display the previous stock's payload while the
    // new requests are in flight. The analysis view is keyed by this code too.
    setSelectedStockName('');
    setChartData([]);
    setFinTable([]);
    setQuarterTable([]);
    setCfAnnual([]);
    setCfQuarter([]);
    setSummStats(null);
    setAiReport(null);
    setMarketInfo({});
    setShortData(null);
    setExecData(null);
    setStockExtra(null);
    setStockQualitySignals(null);
    setStockInsight(null);
    setStockChData(null);
    setStockEstimate(null);
    setStockKiwoom(null);
    setCompanyIntel(null);
    setConsensus(null);
    setHasOfs(null);
    setFinBasisUsed(null);  // 이전 종목의 적용 기준(CFS/OFS) 표시가 새 종목에 남지 않게 초기화
    setSelectedStock(nextCode);
  }, []);

  const changeChartDays = React.useCallback((d) => {
    _lsSet('sd_chartDays', d);
    setChartDays(d);
  }, []);

  const fetchWatchlist = useCallback(async () => {
    try {
      const res = await fetch(API('/api/commands/watchlist'));
      if (res.ok) setWatchlist(await res.json());
    } catch (e) { console.error("Watchlist fetch error", e); }
  }, []);

  const fetchMacro = useCallback(async () => {
    try {
      // /api/realtime/macro: 장중이면 Yahoo 즉시 갱신 후 반환, 장외면 DB 최신값 반환
      const res = await fetch(API('/api/realtime/macro'));
      if (res.ok) {
        const data = await res.json();
        setMacroData(data);
        try {
          localStorage.setItem('sd_macroCache', JSON.stringify({ data, ts: Date.now() }));
        } catch { /* 의도적으로 무시 */ }
      }
    } catch (e) { console.error("Macro fetch error", e); }
  }, []);


  const fetchSystem = useCallback(async () => {
    try {
      const res = await fetch(API('/api/dashboard/stats'));
      if (res.ok) setSysStats(await res.json());
    } catch (e) { console.error("System fetch error", e); }
  }, []);

  // 차트 기간 변경 — 보유 데이터보다 긴 기간 요청 시 재fetch
  const handleChartDaysChange = (days) => {
    changeChartDays(days);
    // 현재 로드된 데이터가 요청 기간보다 짧으면 재fetch
    if (days > chartData.length) {
      fetchStockDetail(days);
    }
  };

  // 전체 데이터 로드 (종목/탭 변경 시)
  const [marketInfo, setMarketInfo] = React.useState({});
  const fetchIdRef = React.useRef(0);
  const detailAbortRef = React.useRef(null);

  const fetchStockDetail = useCallback(async (days) => {
    if (!selectedStock || selectedStock === 'None') return;

    // 이번 fetch의 고유 ID — 종목이 바뀌면 이 ID가 outdated됨
    const myId = ++fetchIdRef.current;
    const isStale = () => fetchIdRef.current !== myId;  // 종목이 바뀌었으면 true
    if (detailAbortRef.current) detailAbortRef.current.abort();
    const controller = new AbortController();
    detailAbortRef.current = controller;

    const d = days !== undefined ? days : chartDays;
    // 기존 데이터를 유지한 채 갱신해 화면 깜박임을 줄인다.
    // (analysis 탭 + 최초 로드/명시적 종목 전환 시에만 오버레이)
    if (days === undefined && activeTab === 'analysis') setLoading(true);
    setCollecting(false);
    if (cfPollRef.current) { clearInterval(cfPollRef.current); cfPollRef.current = null; }

    // fetch 대상 종목코드를 지역변수로 고정 (클로저 내 stale 방지)
    const code = selectedStock;
    const timedFetch = (url, ms = 15000) =>
      Promise.race([
        fetch(url, { signal: controller.signal }),
        new Promise((resolve) => setTimeout(() => resolve(null), ms)),
      ]);
    const safeJson = async (res, fallback) => {
      try {
        if (!res || !res.ok) return fallback;
        return await res.json();
      } catch {
        return fallback;
      }
    };

    try {
      // ① 온디맨드 수집 트리거 + 종목명 취득
      fetch(API(`/api/commands/analyze/${code}`), { method: 'POST', signal: controller.signal })
        .then(r => r.ok ? r.json() : null)
        .then(data => { if (!isStale() && data?.stock_name) setSelectedStockName(data.stock_name); })
        .catch(() => {});

      // ① 시장정보 fetch
      fetch(API(`/api/dashboard/market-info/${code}`), { signal: controller.signal })
        .then(r => r.ok ? r.json() : null)
        .then(data => { if (!isStale() && data) setMarketInfo(data); })
        .catch(() => {});

      // 분석 탭에서는 stock-bundle의 short_sell을 사용한다. insight 탭만 기존 호출을 유지한다.
      if (activeTab !== 'analysis') {
        fetch(API(`/api/buy-candidates/short-sell/${code}`), { signal: controller.signal })
          .then(r => r.ok ? r.json() : null)
          .then(data => { if (!isStale()) setShortData(data); })
          .catch(() => { if (!isStale()) setShortData(null); });
      }

      // ② 체결강도 (나무 플러그 API) — 별도 fetch + 60초 폴링
      if (isKrStockCode(code)) {
        const fetchExec = () => {
          if (typeof document !== 'undefined' && document.visibilityState !== 'visible') return;
          if (!isKRMarketOpen()) return;
          fetch(API(`/api/namu/execution/${code}`), { signal: controller.signal })
            .then(r => r.ok ? r.json() : null)
            .then(data => { if (!isStale() && data?.cttr != null) setExecData(data); })
            .catch(() => {});
        };
        fetchExec();
        const execTimer = setInterval(() => { if (!isStale()) fetchExec(); else clearInterval(execTimer); }, 60000);
        const onVisibility = () => { if (document.visibilityState === 'visible') fetchExec(); };
        document.addEventListener('visibilitychange', onVisibility);
        controller.signal.addEventListener('abort', () => {
          clearInterval(execTimer);
          document.removeEventListener('visibilitychange', onVisibility);
        }, { once: true });
      }

      // ② OFS 존재 여부는 Promise.all에 포함해 별도 연결 제거
      setHasOfs(null);
      setFinBasisUsed(null);

      // 요청 기간 이상 항상 확보 (최소 365일, 10년 탭도 대응)
      const fetchDays = Math.max(d, 365);
      const [chartRes, tableRes, quarterRes, summRes, aiRes, cfARes, cfQRes, consRes, ofsRes] = await Promise.all([
        timedFetch(API(`/api/dashboard/chart/${code}?days=${fetchDays}`)),
        timedFetch(API(`/api/dashboard/financial-table/${code}?type=annual&report_type=CFS`)),
        timedFetch(API(`/api/dashboard/financial-table/${code}?type=quarter&report_type=CFS`)),
        timedFetch(API(`/api/dashboard/fundamentals/${code}`)),
        timedFetch(API(`/api/reports/latest/${code}`)),
        timedFetch(API(`/api/dashboard/cashflow/${code}?type=annual&report_type=CFS`)),
        timedFetch(API(`/api/dashboard/cashflow/${code}?type=quarter&report_type=CFS`)),
        isKrStockCode(code) ? timedFetch(API(`/api/consensus/${code}`)) : Promise.resolve(null),
        isKrStockCode(code) ? timedFetch(API(`/api/dashboard/financial-table/${code}?type=annual&report_type=OFS`)) : Promise.resolve(null),
      ]);

      if (isStale()) return;  // 종목 전환됨 → 결과 버림

      const chartDataFetched = await safeJson(chartRes, []);
      const annualTableData = await safeJson(tableRes, []);
      if (!isStale()) setFinBasisUsed(tableRes?.headers?.get?.('X-Report-Type-Used') || null);
      const quarterTableData = await safeJson(quarterRes, []);
      const aiReportData = await safeJson(aiRes, null);
      const consData = await safeJson(consRes, { records: [] });
      const cfAData = await safeJson(cfARes, []);
      const cfQData = await safeJson(cfQRes, []);
      const ofsData = await safeJson(ofsRes, []);

      if (!isStale()) setHasOfs(Array.isArray(ofsData) && ofsData.length > 0);
      if (!isStale()) setChartData(Array.isArray(chartDataFetched) ? chartDataFetched : []);
      if (!isStale()) setFinTable(Array.isArray(annualTableData) ? annualTableData : []);
      if (!isStale()) setQuarterTable(Array.isArray(quarterTableData) ? quarterTableData : []);
      if (!isStale()) setAiReport(aiReportData);
      if (!isStale()) setConsensus(consData || { records: [] });
      if (!isStale()) { setCfAnnual(cfAData); setCfQuarter(cfQData); }

      // 현금흐름 백그라운드 수집 중 → 15초 간격으로 최대 8회 폴링
      if (cfAData.length === 0 && isKrStockCode(code)) {
        if (cfPollRef.current) clearInterval(cfPollRef.current);
        let cfTry = 0;
        cfPollRef.current = setInterval(async () => {
          if (isStale() || cfTry >= 8) { clearInterval(cfPollRef.current); return; }
          cfTry++;
          try {
            const [ra, rq] = await Promise.all([
              fetch(API(`/api/dashboard/cashflow/${code}?type=annual`), { signal: controller.signal }),
              fetch(API(`/api/dashboard/cashflow/${code}?type=quarter`), { signal: controller.signal }),
            ]);
            if (isStale()) { clearInterval(cfPollRef.current); return; }
            const da = ra.ok ? await ra.json() : [];
            const dq = rq.ok ? await rq.json() : [];
            if (da.length > 0 || dq.length > 0) {
              setCfAnnual(da); setCfQuarter(dq);
              clearInterval(cfPollRef.current);
            }
          } catch { /* 의도적으로 무시 */ }
        }, 15000);
      }

      {
        const sData = await safeJson(summRes, null);
        if (!sData) {
          if (!isStale()) setLoading(false);
          return;
        }
        if (!isStale()) setSummStats(sData);

        // PBR/PER가 null이면 백그라운드 스크래핑 중 → 5초 후 재조회
        if (sData && sData.pbr === null && sData.per === null && isKrStockCode(code)) {
          setTimeout(async () => {
            if (isStale()) return;
            try {
              const r2 = await timedFetch(API(`/api/dashboard/fundamentals/${code}`), 12000);
              if (!isStale()) {
                const d2 = await safeJson(r2, null);
                if (d2?.pbr !== null || d2?.per !== null) setSummStats(d2);
              }
            } catch { /* 의도적으로 무시 */ }
          }, 5000);
        }

        if (sData?.collecting) {
          if (!isStale()) setCollecting(true);
          let pollCount = 0;
          const poll = async () => {
            if (isStale()) return;  // ★ 종목 바뀌면 폴링 즉시 중단
            pollCount++;
            if (pollCount > 12) { if (!isStale()) setCollecting(false); return; }
            await new Promise(r => setTimeout(r, 25000));
            if (isStale()) return;  // ★ 대기 후 다시 체크
            try {
              const [c2, t2, q2, s2, cf2a, cf2q] = await Promise.all([
                timedFetch(API(`/api/dashboard/chart/${code}?days=365`), 12000),
                timedFetch(API(`/api/dashboard/financial-table/${code}?type=annual`), 12000),
                timedFetch(API(`/api/dashboard/financial-table/${code}?type=quarter`), 12000),
                timedFetch(API(`/api/dashboard/fundamentals/${code}`), 12000),
                timedFetch(API(`/api/dashboard/cashflow/${code}?type=annual`), 12000),
                timedFetch(API(`/api/dashboard/cashflow/${code}?type=quarter`), 12000),
              ]);
              if (isStale()) return;
              {
                const cd = await safeJson(c2, []);
                const td = await safeJson(t2, []);
                const qd = await safeJson(q2, []);
                const dA = await safeJson(cf2a, []);
                const dQ = await safeJson(cf2q, []);
                if (!isStale() && cd.length > 0) setChartData(cd);
                if (!isStale() && td.length > 0) setFinTable(td);
                if (!isStale() && qd.length > 0) setQuarterTable(qd);
                if (!isStale() && dA.length > 0) setCfAnnual(dA);
                if (!isStale() && dQ.length > 0) setCfQuarter(dQ);
                const s2d = await safeJson(s2, null);
                if (!isStale()) {
                  if (s2d) {
                    setSummStats(s2d);
                    if (s2d?.collecting) poll();
                    else setCollecting(false);
                  } else {
                    setCollecting(false);
                  }
                }
              }
            } catch { if (!isStale()) setCollecting(false); }
          };
          poll();
        } else {
          // 데이터가 없으면 10초 후 1회 재시도
          const hasNoData = chartDataFetched.length === 0;
          if (hasNoData) {
            setTimeout(async () => {
              if (isStale()) return;  // ★ 타이머 발동 전에 종목 바뀌면 취소
              try {
                const [c3, t3, q3] = await Promise.all([
                  timedFetch(API(`/api/dashboard/chart/${code}?days=365`), 12000),
                  timedFetch(API(`/api/dashboard/financial-table/${code}?type=annual`), 12000),
                  timedFetch(API(`/api/dashboard/financial-table/${code}?type=quarter`), 12000),
                ]);
                if (isStale()) return;
                const cd = await safeJson(c3, []);
                const td = await safeJson(t3, []);
                const qd = await safeJson(q3, []);
                if (!isStale() && cd.length > 0) setChartData(cd);
                if (!isStale() && td.length > 0) setFinTable(td);
                if (!isStale() && qd.length > 0) setQuarterTable(qd);
              } catch { /* 의도적으로 무시 */ }
            }, 10000);
          }
        }
      }
    } catch (e) { if (e?.name !== "AbortError" && !isStale()) console.error("Detail load error", e); }  // 종목/탭 전환으로 취소된 요청은 오류가 아니다
    finally { if (!isStale()) setLoading(false); }
  }, [selectedStock, activeTab]);

  useEffect(() => { fetchWatchlist(); fetchSystem(); }, []);

  // ── hasOfs=false 확정 시 OFS 탭 선택 중이면 CFS로 강제 전환 ──────────
  React.useEffect(() => {
    if (hasOfs === false && reportType === 'OFS') setReportType('CFS');
  }, [hasOfs]);

  // ── reportType(연결/별도) 변경 시 재무제표·현금흐름 재조회 ──────────
  const reportTypePrevRef = React.useRef(null);
  React.useEffect(() => {
    if (activeTab !== "analysis" && activeTab !== "insight") return;
    if (!selectedStock || !isKrStockCode(selectedStock)) return;
    if (reportTypePrevRef.current === null) {
      reportTypePrevRef.current = reportType;
      return;
    }
    if (reportTypePrevRef.current === reportType) return;
    reportTypePrevRef.current = reportType;
    const controller = new AbortController();
    const codeSnapshot = selectedStock; // 클로저로 현재 종목코드 고정
    Promise.allSettled([
      fetch(API(`/api/cell-status/${selectedStock}`), { signal: controller.signal }).catch(() => null),
      fetch(API(`/api/dashboard/financial-table/${selectedStock}?type=annual&report_type=${reportType}`), { signal: controller.signal }),
      fetch(API(`/api/dashboard/financial-table/${selectedStock}?type=quarter&report_type=${reportType}`), { signal: controller.signal }),
      fetch(API(`/api/dashboard/cashflow/${selectedStock}?type=annual&report_type=${reportType}`), { signal: controller.signal }),
      fetch(API(`/api/dashboard/cashflow/${selectedStock}?type=quarter&report_type=${reportType}`), { signal: controller.signal }),
    ]).then(async ([stResult, tResult, qResult, caResult, cqResult]) => {
      if (controller.signal.aborted) return; // 종목 전환 시 취소됨
      const unwrap = (result) => result.status === 'fulfilled' ? result.value : null;
      const st = unwrap(stResult);
      const t = unwrap(tResult);
      const q = unwrap(qResult);
      const ca = unwrap(caResult);
      const cq = unwrap(cqResult);
      if (st?.ok) setCellStatuses(await st.json()); else setCellStatuses([]);
      setFinBasisUsed(t?.headers?.get?.('X-Report-Type-Used') || null);
      if (t?.ok) setFinTable(await t.json()); else setFinTable([]);
      if (q?.ok) setQuarterTable(await q.json()); else setQuarterTable([]);
      if (ca?.ok) setCfAnnual(await ca.json()); else setCfAnnual([]);
      if (cq?.ok) setCfQuarter(await cq.json()); else setCfQuarter([]);
    });
    return () => controller.abort();
  }, [reportType, selectedStock, activeTab]);

  // ── 매크로 300초 폴링 ────────────────────────────────────────
  // 앱 마운트 시 즉시 1회 + 이후 300초마다 자동 갱신
  usePageVisiblePolling(fetchMacro, anyMarketOpen() ? 300000 : null, true);  // 매크로 값은 여러 화면에서 쓰이므로 탭 제한 없이 가시성만 반영

  useEffect(() => {
    if (activeTab !== "analysis" && activeTab !== "insight") return undefined;
    fetchStockDetail();
    return () => {
      if (detailAbortRef.current) detailAbortRef.current.abort();
    };
  }, [selectedStock, activeTab]);

  // 탭 전환과 개별 종목 변경 뒤 이전 화면의 스크롤 위치를 이어받지 않는다.
  useEffect(() => {
    const el = document.getElementById('main-scroll');
    if (el && typeof el.scrollTo === 'function') {
      el.scrollTo({ top: 0, behavior: 'auto' });
    }
  }, [activeTab, selectedStock]);

  const handleSearch = async (e, overrideCode = null) => {
    if (e) e.preventDefault();
    const q = overrideCode || searchQuery.trim();
    if (!q) return;
    setShowSearchDrop(false); setSearchResults([]);
    // 드롭다운 클릭: 즉시 네비게이션 후 백그라운드 fetch
    if (overrideCode) {
      changeStock(overrideCode);
      changeTab("analysis");
      setSearchQuery("");
      fetch(API(`/api/commands/analyze/${encodeURIComponent(overrideCode)}`), { method: 'POST' })
        .then(r => r.ok ? r.json() : null)
        .then(d => { if (d?.stock_name) setSelectedStockName(d.stock_name); fetchWatchlist(); })
        .catch(() => {});
      return;
    }
    // Enter 키: API 응답 대기 후 이동 (종목코드 모를 때)
    setLoading(true);
    try {
      const res = await fetch(API(`/api/commands/analyze/${encodeURIComponent(q)}`), { method: 'POST' });
      if (res.ok) {
        const data = await res.json();
        changeStock(data.stock_code);
        if (data.stock_name) setSelectedStockName(data.stock_name);
        setSearchQuery("");
        fetchWatchlist();
        changeTab("analysis");
      }
    } catch (e) { console.error("Search error", e); }
    finally { setLoading(false); }
  };

  // 헤더 검색 자동완성
  React.useEffect(() => {
    if (!searchQuery.trim()) { setSearchResults([]); setShowSearchDrop(false); return; }
    const t = setTimeout(async () => {
      try {
        const res = await fetch(API(`/api/search?q=${encodeURIComponent(searchQuery.trim())}`));
        if (res.ok) {
          const data = await res.json();
          setSearchResults(data);
          setShowSearchDrop(data.length > 0);
        }
      } catch { /* 의도적으로 무시 */ }
    }, 200);
    return () => clearTimeout(t);
  }, [searchQuery]);

  // ── 전역 포맷터 ─────────────────────────────────────────────────────
  // fmtWonRaw: 원화 원값(원 단위)을 사람이 읽기 쉬운 단위로 변환
  const formatWon = (val) => {
    if (val == null || val === "" || val === "N/A") return "-";
    const n = Number(val); if (isNaN(n)) return "-";
    const abs = Math.abs(n), sign = n < 0 ? "-" : "";
    if (abs >= 1e12) return sign + (abs/1e12).toLocaleString('ko-KR',{maximumFractionDigits:1}) + "조원";
    if (abs >= 1e8)  return sign + Math.round(abs/1e8).toLocaleString('ko-KR') + "억원";
    if (abs >= 1e4)  return sign + Math.round(abs/1e4).toLocaleString('ko-KR') + "만원";
    return sign + Math.round(abs).toLocaleString('ko-KR') + "원";
  };
  // fmtPct: % 값 소수점 1자리 표시
  // ──────────────────────────────────────────────────────────────────

  const handleRemoveWatchlist = async (stock_code) => {
    try {
      const res = await fetch(API(`/api/commands/watchlist/${stock_code}`), { method: 'DELETE' });
      if (res.ok) setWatchlist(prev => prev.filter(i => i.stock_code !== stock_code));
    } catch (e) { console.error("Watchlist delete error", e); }
  };

  // ── 탭별 타이틀 ─────────────────────────────────────────────
  const TAB_TITLES = {
    macro:          "글로벌 마켓 개요",
    analysis:       "개별 종목",
    us_stocks:      "미국 주식",
    quant_indicators: "퀀트 주요지표",
    semiconductor_sector: "반도체 섹터",
    watchlist:      "관심종목 리스트",
    buy_candidates: "📋 매수 후보 시그널 보드",
    portfolio:      "계좌현황",
    settings:       "시스템 설정",
    screener:       "AI 종목 스크리너",
    trend:          "가상 매매 Leading",
    reports:        "섹터 보고서",
    insight:        "AI 심층 분석",
    system:         "시스템 관리",
    telegram:       "텔레그램 종목 언급 순위",
    tenbagger_proj: "💎 텐버거 발굴 프로젝트",
    hs_trade:       "수출입분석",
    hs_trade2:      "수출입 분석",
    detailed_analysis: "상세분석 게시판",
    signal_impact:  "시그널 영향성 분석",
    feedback_board: "개선 요청 게시판 — 사이트·페이지를 골라 개선 요청을 남기고 처리 상태를 확인",
    admin_home:     "관리자 개요",
    system_map:     "시스템 현황 — 코드·API·데이터·프로세스 자동 집계",
    admin_ki:       "Key Indicator 관리 — 콘솔 · KAI 관제 센터",
    admin_telegram: "텔레그램 채널 관리 — 채널 등록·수집 항목(PDF/본문/사진) 설정",
    gems_daily:      "Gemini 리서치 학습 결과",
  };




  // ── 매수후보 시그널 보드 ────────────────────────────────────────


  // ── 관심종목 ─────────────────────────────────────────────────
  const WatchlistView = () => {
    const [addQuery, setAddQuery] = React.useState("");
    const [adding, setAdding] = React.useState(false);
    const [searchResults, setSearchResults] = React.useState([]);
    const [showDropdown, setShowDropdown] = React.useState(false);

    useEffect(() => {
      if (!addQuery.trim()) { setSearchResults([]); setShowDropdown(false); return; }
      const t = setTimeout(async () => {
        try {
          const res = await fetch(API(`/api/search?q=${encodeURIComponent(addQuery)}`));
          if (res.ok) { setSearchResults(await res.json()); setShowDropdown(true); }
        } catch { /* 의도적으로 무시 */ }
      }, 300);
      return () => clearTimeout(t);
    }, [addQuery]);

    const handleAdd = async (query = addQuery, e = null) => {
      if (e) e.preventDefault();
      if (!query.trim()) return;
      setAdding(true); setShowDropdown(false);
      try {
        const res = await fetch(API(`/api/commands/analyze/${encodeURIComponent(query.trim())}`), { method: 'POST' });
        if (res.ok) { setAddQuery(""); fetchWatchlist(); }
        else { const d = await res.json(); alert(`종목 추가 실패: ${d.detail || '알 수 없는 오류'}`); }
      } catch { alert('네트워크 오류가 발생했습니다.'); }
      finally { setAdding(false); }
    };

    return (
      <div className="fade-in" style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
        <div className="glass-panel" style={{ padding: '1.2rem', display: 'flex', alignItems: 'center', justifyContent: 'space-between', position: 'relative' }}>
          <div className="section-title" style={{ marginBottom: 0 }}>
            <Star size={20} color="var(--accent-purple)" />
            <h2 style={{ fontSize: '1.1rem' }}>관심종목 리스트</h2>
            <span style={{ marginLeft: '0.5rem', padding: '0.2rem 0.7rem', background: 'rgba(124,58,237,0.15)', borderRadius: '20px', fontSize: '0.75rem', color: 'var(--accent-purple)' }}>
              {watchlist.length}종목
            </span>
          </div>
          <form onSubmit={(e) => handleAdd(addQuery, e)} style={{ display: 'flex', gap: '0.5rem' }}>
            <input
              type="text" placeholder="종목명 입력 (ex. 삼성전자)"
              value={addQuery} onChange={e => setAddQuery(e.target.value)}
              onFocus={() => { if (searchResults.length > 0) setShowDropdown(true); }}
              style={{ padding: '0.45rem 0.9rem', borderRadius: '8px', background: 'rgba(15,23,42,0.06)', border: '1px solid var(--glass-border)', color: 'var(--text-primary)', fontSize: '0.85rem', width: '220px' }}
            />
            <button type="submit" disabled={adding} style={{ padding: '0.45rem 1rem', borderRadius: '8px', background: adding ? 'rgba(124,58,237,0.3)' : 'var(--accent-purple)', border: 'none', color: 'var(--text-primary)', cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '0.4rem', fontWeight: 600 }}>
              <Plus size={15} />{adding ? '추가 중...' : '추가'}
            </button>
          </form>
          {showDropdown && searchResults.length > 0 && (
            <div style={{ position: 'absolute', top: '100%', right: '1.2rem', width: '300px', background: 'rgba(255,255,255,0.95)', backdropFilter: 'blur(10px)', border: '1px solid var(--glass-border)', borderRadius: '8px', marginTop: '4px', zIndex: 50, boxShadow: '0 10px 30px rgba(0,0,0,0.5)' }}>
              {searchResults.map((item, idx) => (
                <div key={idx} onClick={() => handleAdd(item.code)}
                  style={{ padding: '0.75rem 1rem', cursor: 'pointer', display: 'flex', justifyContent: 'space-between', borderBottom: idx === searchResults.length - 1 ? 'none' : '1px solid rgba(15,23,42,0.2)' }}
                  onMouseOver={e => e.currentTarget.style.background = 'rgba(15,23,42,0.1)'}
                  onMouseOut={e => e.currentTarget.style.background = 'transparent'}>
                  <span style={{ fontWeight: 600 }}>{item.name}</span>
                  <span style={{ color: 'var(--text-secondary)' }}>{item.code}</span>
                </div>
              ))}
            </div>
          )}
        </div>
        {watchlist.length === 0 ? (
          <div className="glass-panel" style={{ padding: '3rem', textAlign: 'center', color: 'var(--text-secondary)' }}>
            <StarOff size={40} style={{ margin: '0 auto 1rem', display: 'block', opacity: 0.4 }} />
            <p>등록된 관심종목이 없습니다.</p>
            <p style={{ fontSize: '0.8rem', marginTop: '0.4rem' }}>위 검색상자에 종목명을 입력해 주세요.</p>
          </div>
        ) : (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: '0.75rem' }}>
            {watchlist.map((item, idx) => (
              <div key={item.stock_code} className="glass-panel"
                style={{ padding: '1.2rem 1.4rem', display: 'flex', alignItems: 'center', justifyContent: 'space-between', border: selectedStock === item.stock_code ? '1px solid var(--accent-mint)' : '1px solid var(--glass-border)', animation: `fadeIn 0.3s ease ${idx * 0.04}s both` }}>
                <div style={{ flex: 1, cursor: 'pointer' }} onClick={() => { changeStock(item.stock_code); changeTab('analysis'); }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '0.3rem' }}>
                    <span style={{ fontSize: '0.65rem', padding: '0.15rem 0.5rem', background: 'rgba(37,99,235,0.1)', borderRadius: '4px', color: 'var(--accent-mint)' }}>{item.stock_code}</span>
                    {selectedStock === item.stock_code && <span style={{ fontSize: '0.65rem', color: 'var(--accent-mint)' }}>● 선택중</span>}
                  </div>
                  <p style={{ fontWeight: 700, fontSize: '0.95rem' }}>{item.stock_name || item.stock_code}</p>
                </div>
                <div style={{ display: 'flex', gap: '0.4rem' }}>
                  <button onClick={() => { changeStock(item.stock_code); changeTab('analysis'); }} style={{ padding: '0.4rem 0.6rem', borderRadius: '6px', border: 'none', background: 'rgba(37,99,235,0.15)', color: 'var(--accent-mint)', cursor: 'pointer' }}><Eye size={15} /></button>
                  <button onClick={() => handleRemoveWatchlist(item.stock_code)} style={{ padding: '0.4rem 0.6rem', borderRadius: '6px', border: 'none', background: 'rgba(251,113,133,0.12)', color: 'var(--accent-red)', cursor: 'pointer' }}><Trash2 size={15} /></button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    );
  };


    // ── 매크로 대시보드 ──────────────────────────────────────────
  const [MacroDashboard] = React.useState(() => function MacroDashboard() {
    const { macroData, isMobile, fetchMacro } = _macroState.current;
    const [lastUpdated, setLastUpdated] = React.useState(() => new Date().toLocaleTimeString('ko-KR'));
    const [marketCash, setMarketCash] = React.useState(null);
    const [cashRange, setCashRange] = React.useState(60); // 60/180/365/1095
    const [kospiTab,   setKospiTab]   = React.useState('90');
    const [kosdaqTab,  setKosdaqTab]  = React.useState('90');
    const [nasdaqTab,  setNasdaqTab]  = React.useState('90');
    const [sp500Tab,   setSp500Tab]   = React.useState('90');
    const [treasuryTabs, setTreasuryTabs] = React.useState({ US2Y:'90', US10Y:'90', US30Y:'90' }); // 90/180/365
    const [commodityTabs, setCommodityTabs] = React.useState({ 'USD/KRW':'90', GOLD:'90', OIL:'90' });
    // lastUpdated는 fetchMacro 완료 시 업데이트 (불필요한 5분 타이머 제거)

    // 구버전({KOSPI:...}) / 신버전({index:{KOSPI:...}}) 정규화
    const norm = (data) => {
      if (!data) return { idx:{}, vix:{}, comm:{}, tsy:{} };
      if (data.index && typeof data.index === 'object')
        return { idx: data.index||{}, vix: data.vix||{}, comm: data.commodities||{}, tsy: data.us_treasury||{} };
      return {
        idx:  { KOSPI: data.KOSPI||{}, KOSDAQ: data.KOSDAQ||{} },
        vix:  data.VIX || {},
        comm: { 'USD/KRW': data['USD/KRW']||{}, GOLD: data.GOLD||{}, OIL: data.OIL||{} },
        tsy: {},
      };
    };
    const { idx, vix, comm, tsy } = norm(macroData);
    const hasData = !!(idx.KOSPI?.value || idx.KOSDAQ?.value || comm['USD/KRW']?.value);

    React.useEffect(() => {
      let alive = true;
      fetch(API(`/api/market-indicators/market-cash?days=${cashRange}`))
        .then(r => r.ok ? r.json() : null)
        .then(d => { if (alive) setMarketCash(d); })
        .catch(() => { if (alive) setMarketCash(null); });
      return () => { alive = false; };
    }, [cashRange]);

    // ── 포맷 헬퍼 ──
    const fv = (v, dec=0) => (v == null ? '-' : Number(v).toLocaleString('ko-KR', {maximumFractionDigits: dec}));
    // fq: 지수 수급 — 항상 억원 단위 고정, 천단위 콤마, 소수점 없음
    const fq = (v) => {
      if (v == null) return '-';
      const n = Number(v);
      if (n === 0) return '-';
      const sign = n > 0 ? '+' : '-';
      return sign + Math.round(Math.abs(n)).toLocaleString('ko-KR') + '억';
    };
    const pc  = (v) => v > 0 ? '#dc2626' : v < 0 ? '#2563eb' : 'rgba(15,23,42,0.35)';
    const arr = (v) => v >= 0 ? '▲' : '▼';

    // VIX 단계 색상
    const vixColor = (v) =>
      !v     ? '#047857' :
      v >= 40 ? '#dc2626' :
      v >= 20 ? '#c2410c' : '#047857';
    const vixLabel = (v) =>
      !v     ? '-' :
      v >= 40 ? '극심한 공포' :
      v >= 20 ? '주의단계' : '안정적';
    const riskColor = (level) => level === '위험' ? '#dc2626' : level === '주의' ? '#c2410c' : '#047857';

    // VIX 전용 차트 컴포넌트 (IIFE 대신 컴포넌트로 분리)
    const VixChart = ({ data, color }) => {
      if (!data || data.length < 2) return (
        <div style={{ height:'100%', display:'flex', alignItems:'center', justifyContent:'center', color:'var(--text-secondary)', fontSize:'0.75rem' }}>
          VIX 히스토리 수집 중...
        </div>
      );
      const vvals  = data.map(d => d.close).filter(v => v != null);
      const vMin   = Math.min(...vvals);
      const vMax   = Math.max(...vvals);
      const vPad   = (vMax - vMin) * 0.08 || 1;
      const vTicks = [0, Math.floor(data.length / 2), data.length - 1]
                     .map(i => data[i]?.date).filter(Boolean);
      return (
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data} margin={{ top:4, right:24, left:2, bottom:0 }}>
            <defs>
              <linearGradient id="vixG" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%"  stopColor={color} stopOpacity={0.35} />
                <stop offset="95%" stopColor={color} stopOpacity={0}    />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(15,23,42,0.05)" />
            <XAxis dataKey="date" ticks={vTicks}
              tick={{ fontSize:9, fill:'rgba(15,23,42,0.3)' }}
              tickFormatter={v => v?.slice(5)} axisLine={false} tickLine={false} />
            <YAxis domain={[vMin - vPad, vMax + vPad]}
              tick={{ fontSize:9, fill:'rgba(15,23,42,0.3)' }}
              tickFormatter={v => v.toFixed(1)} axisLine={false} tickLine={false}
              width={28} tickCount={4} />
            <Tooltip
              contentStyle={{ background:'rgba(255,255,255,0.95)', border:'1px solid rgba(15,23,42,0.2)', borderRadius:'6px', fontSize:'0.72rem' }}
              formatter={v => [Number(v).toFixed(1), 'VIX']}
              labelFormatter={v => v?.slice(5)}
            />
            <ReferenceLine y={20} stroke="rgba(234,88,12,0.5)" strokeDasharray="4 2" />
            <ReferenceLine y={40} stroke="rgba(220,38,38,0.5)"  strokeDasharray="4 2" />
            <Area type="monotone" dataKey="close" stroke={color} strokeWidth={1.5} fill="url(#vixG)" dot={false} />
          </AreaChart>
        </ResponsiveContainer>
      );
    };

    // 미니 스파크라인 (X/Y축 포함, 최솟값-최댓값 기반 도메인)
    const MiniChart = ({ data, color, height = 70, dec = 2 }) => {
      if (!data || data.length < 2) return (
        <div style={{ height, display:'flex', alignItems:'center', justifyContent:'center', color:'rgba(15,23,42,0.88)', fontSize:'0.7rem' }}>
          히스토리 수집 중
        </div>
      );
      const vals = data.map(d => d.close).filter(v => v != null && !isNaN(v));
      const minV = Math.min(...vals);
      const maxV = Math.max(...vals);
      const pad  = (maxV - minV) * 0.08 || maxV * 0.01;
      const domMin = minV - pad;
      const domMax = maxV + pad;

      // X축: 처음·중간·마지막 날짜만 표시
      const tickIdxs = [0, Math.floor(data.length / 2), data.length - 1];
      const xTicks   = tickIdxs.map(i => data[i]?.date).filter(Boolean);

      const fmtDate = (d) => d ? d.slice(5) : ''; // "MM-DD"

      return (
        <ResponsiveContainer width="100%" height={height}>
          <AreaChart data={data} margin={{ top: 4, right: 8, left: 2, bottom: 0 }}>
            <defs>
              <linearGradient id={`grad_${color.replace('#','')}`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%"  stopColor={color} stopOpacity={0.3} />
                <stop offset="95%" stopColor={color} stopOpacity={0}   />
              </linearGradient>
            </defs>
            <XAxis
              dataKey="date"
              ticks={xTicks}
              tickFormatter={fmtDate}
              tick={{ fontSize: 9, fill: 'rgba(15,23,42,0.35)' }}
              axisLine={false}
              tickLine={false}
              interval="preserveStartEnd"
            />
            <YAxis
              domain={[domMin, domMax]}
              tick={{ fontSize: 9, fill: 'rgba(15,23,42,0.35)' }}
              tickFormatter={v => Number(v).toLocaleString('ko-KR', { maximumFractionDigits: dec })}
              axisLine={false}
              tickLine={false}
              width={40}
              tickCount={3}
            />
            <Tooltip
              contentStyle={{ background:'rgba(255,255,255,0.95)', border:'1px solid rgba(15,23,42,0.2)', borderRadius:'6px', fontSize:'0.72rem' }}
              formatter={(v) => [Number(v).toLocaleString('ko-KR', { maximumFractionDigits: dec }), '']}
              labelFormatter={fmtDate}
            />
            <Area type="monotone" dataKey="close" stroke={color} strokeWidth={1.5}
              fill={`url(#grad_${color.replace('#','')})`} dot={false} />
          </AreaChart>
        </ResponsiveContainer>
      );
    };

    if (!hasData) return (
      <div className="fade-in glass-panel" style={{ padding:'3rem', textAlign:'center', color:'var(--text-secondary)' }}>
        <div style={{ display:'flex', alignItems:'center', justifyContent:'center', gap:'0.6rem', marginBottom:'0.8rem' }}>
          <div style={{ width:'14px', height:'14px', borderRadius:'50%', border:'2px solid var(--accent-mint)', borderTopColor:'transparent', animation:'spin 0.8s linear infinite' }} />
          <p style={{ fontWeight:600, color:'var(--accent-mint)' }}>매크로 데이터 조회 중...</p>
        </div>
        <p style={{ fontSize:'0.78rem' }}>
          {macroData ? '데이터를 파싱하는 중입니다.' : 'data_collector.py 실행 후 300초 이내에 자동으로 채워집니다.'}
        </p>
        <button onClick={fetchMacro} style={{ marginTop:'1rem', padding:'0.4rem 1rem', borderRadius:'6px', border:'1px solid var(--accent-mint)', background:'transparent', color:'var(--accent-mint)', cursor:'pointer', fontSize:'0.8rem' }}>
          새로고침
        </button>
      </div>
    );

    const card  = { padding:'1.2rem 1.4rem' };
    const lbl   = { fontSize:'0.7rem', color:'var(--text-secondary)', fontWeight:600, letterSpacing:'0.05em', marginBottom:'0.4rem' };
    const big   = { fontSize:'1.5rem', fontWeight:700, lineHeight:1.2 };

    return (
    <div className="fade-in" style={{ display:'flex', flexDirection:'column', gap:'1.1rem' }}>

      {/* 시장 시그널 보드 */}
      <SignalBoard scope="market" />

      {/* 오늘의 섹터 신호 (추세추종 집중/탈출 + 낙폭과대 반등) */}
      <SectorSignalSummary onOpenDetail={() => setActiveTab('sector_rotation')} changeStock={changeStock} />

      {/* 예탁금 추이 (한국은행 ECOS/네이버 폴백) */}
      <div className="glass-panel" style={{ padding:'1rem' }}>
        <div style={{display:'flex',justifyContent:'space-between',alignItems:'center',gap:'0.6rem',flexWrap:'wrap',marginBottom:'0.7rem'}}>
          <div style={{fontSize:'0.82rem',fontWeight:700,color:'#2563eb'}}>💰 예탁금/신용잔고</div>
          <div style={{display:'flex',gap:'0.35rem',alignItems:'center'}}>
            {[[60,'60일'],[180,'6개월'],[365,'1년'],[1095,'3년']].map(([d,l])=>(
              <button key={d} onClick={()=>setCashRange(d)} style={{
                padding:'0.14rem 0.5rem', borderRadius:'4px', fontSize:'0.68rem', cursor:'pointer',
                border: cashRange===d ? '1px solid #2563eb' : '1px solid rgba(15,23,42,0.2)',
                background: cashRange===d ? 'rgba(37,99,235,0.15)' : 'transparent',
                color: cashRange===d ? '#2563eb' : 'rgba(15,23,42,0.88)', fontWeight: cashRange===d ? 700 : 500,
              }}>{l}</button>
            ))}
          </div>
        </div>
        <div style={{fontSize:'0.7rem',color:'var(--text-secondary)',marginBottom:'0.6rem'}}>
          출처: {(marketCash?.source || '').startsWith('ecos') ? '한국은행 ECOS' : '네이버 증시자금동향'} · 좌축(고객예탁금)=조 · 우축(신용융자)=억 · 최신기준일: {marketCash?.latest_date || '-'} · 업데이트: {marketCash?.updated_at || '-'}
        </div>
        {marketCash?.rows?.length > 0 ? (
          <ResponsiveContainer width="100%" height={210}>
            <ComposedChart data={marketCash.rows} margin={{top:4,right:8,left:2,bottom:0}}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(15,23,42,0.06)" />
              <XAxis dataKey="date" tick={{fontSize:9,fill:'#334155'}} tickFormatter={d=>d?.slice(5)} interval="preserveStartEnd" />
              <YAxis yAxisId="left" tick={{fontSize:9,fill:'#2563eb'}} tickFormatter={v=>`${(Number(v||0)/10000).toFixed(1)}조`} />
              <YAxis yAxisId="right" orientation="right" tick={{fontSize:9,fill:'#b45309'}} tickFormatter={v=>`${Math.round(Number(v||0)).toLocaleString()}`} />
              <Tooltip
                contentStyle={{background:'rgba(255,255,255,0.95)',border:'1px solid rgba(15,23,42,0.2)',borderRadius:'6px',fontSize:'0.72rem'}}
                formatter={(v,n)=>[
                  n==='customer_deposit_100m' ? `${(Number(v||0)/10000).toFixed(2)}조` : `${Number(v||0).toLocaleString()}억`,
                  n==='customer_deposit_100m' ? '고객예탁금' : n==='credit_balance_100m' ? '신용융자잔고' : n==='kospi_trade_value_100m' ? '코스피 거래대금' : '코스닥 거래대금'
                ]}
                labelFormatter={l=>`날짜: ${l}`}
              />
              <Legend formatter={(v)=> v==='customer_deposit_100m' ? '고객예탁금' : v==='credit_balance_100m' ? '신용융자잔고' : v==='kospi_trade_value_100m' ? '코스피 거래대금' : '코스닥 거래대금'} />
              <Area yAxisId="left" type="monotone" dataKey="customer_deposit_100m" stroke="#2563eb" fill="rgba(37,99,235,0.15)" strokeWidth={2} />
              <Line yAxisId="right" type="monotone" dataKey="credit_balance_100m" stroke="#b45309" dot={false} strokeWidth={2} />
            </ComposedChart>
          </ResponsiveContainer>
        ) : (
          <div style={{fontSize:'0.78rem',color:'var(--text-secondary)',padding:'0.7rem 0.2rem'}}>예탁금 데이터를 불러오는 중입니다.</div>
        )}
      </div>

      {/* 갱신 상태 */}
      <div style={{ display:'flex', alignItems:'center', gap:'0.5rem', fontSize:'0.72rem', color:'var(--text-secondary)', flexWrap:'wrap' }}>
        <span style={{ width:'6px', height:'6px', borderRadius:'50%', background:'var(--accent-mint)', flexShrink:0 }} />
        <span>300초 자동 갱신</span>
        {idx.KOSPI?.date  && <span style={{color:'rgba(5,150,105,0.9)'}}>KOSPI ({idx.KOSPI.date})</span>}
        {idx.KOSDAQ?.date && <span style={{color:'rgba(37,99,235,0.9)'}}>KOSDAQ ({idx.KOSDAQ.date})</span>}
        {idx.NASDAQ?.date && <span style={{color:'rgba(124,58,237,0.9)'}}>NASDAQ ({idx.NASDAQ.date})</span>}
        {idx['S&P500']?.date && <span style={{color:'rgba(234,88,12,0.9)'}}>S&P500 ({idx['S&P500'].date})</span>}
        <button onClick={fetchMacro} style={{ marginLeft:'auto', padding:'0.15rem 0.6rem', borderRadius:'4px', border:'1px solid rgba(15,23,42,0.2)', background:'transparent', color:'rgba(15,23,42,0.88)', cursor:'pointer', fontSize:'0.7rem' }}>새로고침</button>
      </div>

      {/* ══ PARA 1: KOSPI / KOSDAQ ══ */}
      <div style={{ display:'grid', gridTemplateColumns:isMobile?'1fr':'1fr 1fr', gap:'1rem' }}>
        {[['KOSPI','#047857',kospiTab,setKospiTab],['KOSDAQ','#2563eb',kosdaqTab,setKosdaqTab]].map(([name,idxColor,idxTab,setIdxTab]) => {
          const d = idx[name] || {};
          const noSupply = !d.frn_net_buy && !d.inst_net_buy;
          const histData = idxTab==='90'?(d.history_90||[]):idxTab==='365'?(d.history_365||[]):(d.history_1095||[]);
          // 탭별 기간 수익률 계산
          const calcPeriodReturn = (hist) => {
            if (!hist || hist.length < 2) return null;
            const first = hist[0]?.close; const last = hist[hist.length-1]?.close;
            if (!first || !last || first === 0) return null;
            return ((last - first) / first * 100);
          };
          const ret90   = calcPeriodReturn(d.history_90   || []);
          const ret365  = calcPeriodReturn(d.history_365  || []);
          const ret1095 = calcPeriodReturn(d.history_1095 || []);
          const retMap  = {'90': ret90, '365': ret365, '1095': ret1095};
          const currRet = retMap[idxTab];
          return (
            <div key={name} className="glass-panel" style={{ padding:'1.2rem 1.4rem' }}>
              {/* 헤더: 지수명 + 날짜 인라인 */}
              <div style={{ display:'flex', alignItems:'center', gap:'0.5rem', marginBottom:'0.35rem' }}>
                <span style={{ ...lbl, marginBottom:0 }}>{name}</span>
                <span style={{ fontSize:'0.65rem', color:'var(--text-secondary)' }}>{d.date||'-'}</span>
              </div>
              {/* 지수 값 */}
              <div style={{ display:'flex', alignItems:'baseline', gap:'0.5rem', flexWrap:'wrap', marginBottom:'0.8rem' }}>
                <span style={big}>{fv(d.value)}</span>
                {d.value != null && d.change != null && (() => {
                  const chgPct = d.change || 0;
                  const diff = d.value - d.value / (1 + chgPct / 100);
                  const clr = pc(chgPct);
                  const pStr = Math.abs(chgPct) < 0.1 ? Math.abs(chgPct).toFixed(2) : Math.abs(chgPct).toFixed(1);
                  return (
                    <span style={{ display:'flex', alignItems:'baseline', gap:'0.3rem' }}>
                      <span style={{ fontSize:'0.9rem', fontWeight:700, color:clr }}>
                        {arr(chgPct)} {diff >= 0 ? '+' : '-'}{Math.round(Math.abs(diff)).toLocaleString('ko-KR')}
                      </span>
                      <span style={{ fontSize:'0.8rem', fontWeight:600, color:clr }}>
                        ({pStr}%)
                      </span>
                    </span>
                  );
                })()}
              </div>
              {/* 수급: 당일(좌) + 5일 누적(우) */}
              <div style={{ display:'grid', gridTemplateColumns:'1fr 1fr', gap:'0.8rem', marginBottom:'0.9rem' }}>
                <div style={{ borderLeft:'2px solid rgba(15,23,42,0.2)', paddingLeft:'0.7rem' }}>
                  <div style={{ display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:'0.25rem' }}>
                    <span style={{ fontSize:'0.65rem', color:'var(--text-secondary)', fontWeight:600 }}>당일 수급</span>
                    {noSupply && <span style={{ fontSize:'0.6rem', color:'rgba(15,23,42,0.88)' }}>수집 중</span>}
                  </div>
                  {[{label:'외국인',val:d.frn_net_buy},{label:'기관',val:d.inst_net_buy},{label:'개인',val:d.ind_net_buy}].map(({label,val})=>(
                    <div key={label} style={{ display:'flex', justifyContent:'space-between', padding:'0.1rem 0' }}>
                      <span style={{ fontSize:'0.7rem', color:'var(--text-secondary)' }}>{label}</span>
                      <span style={{ fontSize:'0.76rem', fontWeight:700, color:val>0?'#047857':val<0?'#dc2626':'rgba(15,23,42,0.88)' }}>{fq(val)}</span>
                    </div>
                  ))}
                </div>
                <div style={{ borderLeft:'2px solid rgba(15,23,42,0.2)', paddingLeft:'0.7rem' }}>
                  <span style={{ fontSize:'0.65rem', color:'var(--text-secondary)', fontWeight:600, display:'block', marginBottom:'0.25rem' }}>5일 누적</span>
                  {[{label:'외국인',val:d.frn_5d},{label:'기관',val:d.inst_5d},{label:'개인',val:d.ind_5d}].map(({label,val})=>(
                    <div key={label} style={{ display:'flex', justifyContent:'space-between', padding:'0.1rem 0' }}>
                      <span style={{ fontSize:'0.7rem', color:'var(--text-secondary)' }}>{label}</span>
                      <span style={{ fontSize:'0.76rem', fontWeight:700, color:val>0?'#047857':val<0?'#dc2626':'rgba(15,23,42,0.88)' }}>{fq(val)}</span>
                    </div>
                  ))}
                </div>
              </div>
              <div style={{ borderTop:'1px solid var(--glass-border)', paddingTop:'0.7rem' }}>
                <div style={{ display:'flex', alignItems:'center', gap:'0.4rem', marginBottom:'0.5rem', flexWrap:'wrap' }}>
                  {[['90','3개월'],['365','1년'],['1095','3년']].map(([val,label])=>(
                    <button key={val} onClick={()=>setIdxTab(val)} style={{
                      padding:'0.15rem 0.55rem', borderRadius:'4px', fontSize:'0.68rem', cursor:'pointer',
                      fontWeight:idxTab===val?700:400,
                      border:idxTab===val?`1px solid ${idxColor}`:'1px solid rgba(15,23,42,0.12)',
                      background:idxTab===val?`${idxColor}22`:'transparent',
                      color:idxTab===val?idxColor:'rgba(15,23,42,0.88)',
                    }}>{label}</button>
                  ))}
                  {currRet != null && (
                    <span style={{
                      fontSize:'0.78rem', fontWeight:700,
                      color: currRet >= 0 ? '#dc2626' : '#2563eb',
                      marginLeft:'0.2rem',
                    }}>
                      {currRet >= 0 ? '▲' : '▼'} {Math.abs(currRet).toFixed(1)}%
                    </span>
                  )}
                </div>
                <MiniChart data={histData} color={idxColor} height={90} dec={2} />
              </div>
            </div>
          );
        })}
      </div>

      {/* ══ PARA 1-a: KOSPI200 / KOSDAQ150 (파생 지수, 2-column) ══ */}
      {(() => {
        const kp200  = idx['KOSPI200']  || null;
        const kq150  = idx['KOSDAQ150'] || null;
        if (!kp200?.value && !kq150?.value) return null;
        const Cell = ({label, d}) => d?.value ? (
          <div style={{ display:'flex', alignItems:'baseline', gap:'0.5rem' }}>
            <span style={{ fontSize:'0.78rem', fontWeight:700, color:'rgba(15,23,42,0.88)' }}>{label}</span>
            <span style={{ fontSize:'0.95rem', fontWeight:800 }}>{fv(d.value, 2)}</span>
            {d.change != null && (() => {
              const chgPct = d.change || 0;
              const pStr = Math.abs(chgPct) < 0.1 ? Math.abs(chgPct).toFixed(2) : Math.abs(chgPct).toFixed(1);
              return (
                <span style={{ fontSize:'0.8rem', fontWeight:700, color:pc(chgPct) }}>
                  {arr(chgPct)} {pStr}%
                </span>
              );
            })()}
            <span style={{ fontSize:'0.65rem', color:'var(--text-secondary)' }}>{d.date || ''}</span>
          </div>
        ) : <span style={{ fontSize:'0.75rem', color:'var(--text-secondary)' }}>-</span>;
        return (
          <div style={{ display:'grid', gridTemplateColumns:isMobile?'1fr':'1fr 1fr', gap:'1rem' }}>
            <div className="glass-panel" style={{ padding:'0.75rem 1.2rem', display:'flex', alignItems:'center', gap:'1rem' }}>
              <span style={{ fontSize:'0.7rem', color:'var(--text-secondary)', fontWeight:600 }}>📈 KOSPI200</span>
              <Cell label="" d={kp200} />
            </div>
            <div className="glass-panel" style={{ padding:'0.75rem 1.2rem', display:'flex', alignItems:'center', gap:'1rem' }}>
              <span style={{ fontSize:'0.7rem', color:'var(--text-secondary)', fontWeight:600 }}>📈 KOSDAQ150</span>
              <Cell label="" d={kq150} />
            </div>
          </div>
        );
      })()}

      {/* ══ PARA 1-b: 나스닥 / S&P500 ══ */}
      <div style={{ display:'grid', gridTemplateColumns:isMobile?'1fr':'1fr 1fr', gap:'1rem' }}>
        {[['NASDAQ','#7c3aed',nasdaqTab,setNasdaqTab],['S&P500','#c2410c',sp500Tab,setSp500Tab]].map(([name,idxColor,idxTab,setIdxTab]) => {
          const d = idx[name] || {};
          const histData = idxTab==='90'?(d.history_90||[]):idxTab==='365'?(d.history_365||[]):(d.history_1095||[]);
          const calcPeriodReturn = (hist) => {
            if (!hist || hist.length < 2) return null;
            const first = hist[0]?.close; const last = hist[hist.length-1]?.close;
            if (!first || !last || first === 0) return null;
            return ((last - first) / first * 100);
          };
          const retMap = {'90': calcPeriodReturn(d.history_90||[]), '365': calcPeriodReturn(d.history_365||[]), '1095': calcPeriodReturn(d.history_1095||[])};
          const currRet = retMap[idxTab];
          return (
            <div key={name} className="glass-panel" style={{ padding:'1.2rem 1.4rem' }}>
              <div style={{ marginBottom:'0.9rem' }}>
                <div style={{ display:'flex', alignItems:'center', gap:'0.5rem', marginBottom:'0.35rem' }}>
                  <span style={{ ...lbl, marginBottom:0 }}>{name}</span>
                  <span style={{ fontSize:'0.65rem', color:'var(--text-secondary)' }}>{d.date||'-'}</span>
                </div>
                <div style={{ display:'flex', alignItems:'baseline', gap:'0.5rem', flexWrap:'wrap' }}>
                  <span style={big}>{fv(d.value, 2)}</span>
                  {d.value != null && d.change != null && (() => {
                    const chgPct = d.change || 0;
                    const diff = d.value - d.value / (1 + chgPct / 100);
                    const clr = pc(chgPct);
                    const pctStr = Math.abs(chgPct) < 0.1
                      ? Math.abs(chgPct).toFixed(2)
                      : Math.abs(chgPct).toFixed(1);
                    return (
                      <span style={{ display:'flex', alignItems:'baseline', gap:'0.3rem' }}>
                        <span style={{ fontSize:'0.9rem', fontWeight:700, color:clr }}>
                          {arr(chgPct)} {diff >= 0 ? '+' : '-'}{Math.abs(diff).toFixed(1)}
                        </span>
                        <span style={{ fontSize:'0.8rem', fontWeight:600, color:clr }}>
                          ({pctStr}%)
                        </span>
                      </span>
                    );
                  })()}
                </div>
              </div>
              <div style={{ borderTop:'1px solid var(--glass-border)', paddingTop:'0.7rem' }}>
                <div style={{ display:'flex', alignItems:'center', gap:'0.4rem', marginBottom:'0.5rem', flexWrap:'wrap' }}>
                  {[['90','3개월'],['365','1년'],['1095','3년']].map(([val,label])=>(
                    <button key={val} onClick={()=>setIdxTab(val)} style={{
                      padding:'0.15rem 0.55rem', borderRadius:'4px', fontSize:'0.68rem', cursor:'pointer',
                      fontWeight:idxTab===val?700:400,
                      border:idxTab===val?`1px solid ${idxColor}`:'1px solid rgba(15,23,42,0.12)',
                      background:idxTab===val?`${idxColor}22`:'transparent',
                      color:idxTab===val?idxColor:'rgba(15,23,42,0.88)',
                    }}>{label}</button>
                  ))}
                  {currRet != null && (
                    <span style={{
                      fontSize:'0.78rem', fontWeight:700,
                      color: currRet >= 0 ? '#dc2626' : '#2563eb',
                      marginLeft:'0.2rem',
                    }}>
                      {currRet >= 0 ? '▲' : '▼'} {Math.abs(currRet).toFixed(1)}%
                    </span>
                  )}
                </div>
                <MiniChart data={histData} color={idxColor} height={90} dec={2} />
              </div>
            </div>
          );
        })}
      </div>

      {/* ══ PARA 2: VIX + 30일 그래프 ══ */}
      <div className="glass-panel" style={card}>
        <div style={{ display:'flex', alignItems:'center', gap:'0.5rem', marginBottom:'0.4rem' }}>
          <span style={{ ...lbl, marginBottom:0 }}>VIX — 공포지수 (CBOE Volatility Index)</span>
          <span style={{ fontSize:'0.65rem', color:'var(--text-secondary)' }}>{vix.date||'-'}</span>
        </div>
        <div style={{ display:'grid', gridTemplateColumns:isMobile?'1fr':'180px 1fr', gap:'1.5rem', alignItems:'flex-start' }}>
          {/* 좌: 수치 + 배지 */}
          <div>
            <div style={{ display:'flex', alignItems:'baseline', gap:'0.5rem' }}>
              <span style={{ ...big, color: vixColor(vix.value) }}>{vix.value ?? '-'}</span>
              {vix.change != null && (
                <span style={{ fontSize:'0.82rem', fontWeight:600, color: pc(vix.change) }}>
                  {arr(vix.change)} {Math.abs(vix.change).toFixed(1)}%
                </span>
              )}
            </div>
            <div style={{
              display:'inline-block', marginTop:'0.7rem',
              padding:'0.2rem 0.8rem', borderRadius:'20px',
              fontSize:'0.72rem', fontWeight:700,
              background: vix.value >= 40 ? 'rgba(220,38,38,0.15)'  : vix.value >= 20 ? 'rgba(234,88,12,0.15)' : 'rgba(5,150,105,0.15)',
              color:       vix.value >= 40 ? '#dc2626'               : vix.value >= 20 ? '#c2410c'              : '#047857',
              border: `1px solid ${vix.value>=40?'rgba(220,38,38,0.35)':vix.value>=20?'rgba(234,88,12,0.35)':'rgba(5,150,105,0.35)'}`,
            }}>
              {vixLabel(vix.value)}
            </div>
            {/* 임계선 범례 */}
            <div style={{ marginTop:'0.7rem', display:'flex', flexDirection:'column', gap:'0.2rem' }}>
              {[['#047857','< 20','안정적'],['#c2410c','20~40','주의단계'],['#dc2626','≥ 40','극심한 공포']].map(([color,range,desc])=>(
                <div key={range} style={{ display:'flex', alignItems:'center', gap:'0.35rem', fontSize:'0.67rem', color:'var(--text-secondary)' }}>
                  <span style={{ width:'8px', height:'8px', borderRadius:'50%', background:color, flexShrink:0 }} />
                  <span style={{ color }}>{range}</span>
                  <span>{desc}</span>
                </div>
              ))}
            </div>
          </div>
          {/* 우: 30일 차트 */}
          <div>
            <p style={{ fontSize:'0.67rem', color:'var(--text-secondary)', marginBottom:'0.3rem' }}>30일 추이</p>
            <div style={{ height:'130px' }}>
              <VixChart data={vix.history||[]} color={vixColor(vix.value)} />
            </div>
          </div>
        </div>
      </div>

      {/* ══ PARA 2-b: 미국 국채 2Y/10Y/30Y ══ */}
      <div className="glass-panel" style={card}>
        <div style={{ display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:'0.6rem' }}>
          <span style={{ ...lbl, marginBottom:0 }}>미국 국채 금리 (2Y / 10Y / 30Y)</span>
          <span style={{ fontSize:'0.65rem', color:'var(--text-secondary)' }}>{tsy.updated_at || '-'}</span>
        </div>
        <div style={{ marginTop:'0.1rem', display:'grid', gridTemplateColumns:'1fr 1fr', gap:'0.6rem' }}>
          <div style={{ fontSize:'0.75rem', color:'var(--text-secondary)' }}>
            10Y-2Y: <span style={{ fontWeight:700, color:(tsy.spreads?.['10Y_minus_2Y'] ?? 0) < 0 ? '#dc2626' : '#2563eb' }}>
              {tsy.spreads?.['10Y_minus_2Y'] == null ? '-' : `${tsy.spreads['10Y_minus_2Y'].toFixed(2)}%p`}
            </span>
            <span style={{ marginLeft:'0.45rem' }}>(장단기 역전 체크)</span>
          </div>
          <div style={{ fontSize:'0.75rem', color:'var(--text-secondary)' }}>
            30Y-10Y: <span style={{ fontWeight:700, color:(tsy.spreads?.['30Y_minus_10Y'] ?? 0) < 0 ? '#dc2626' : '#2563eb' }}>
              {tsy.spreads?.['30Y_minus_10Y'] == null ? '-' : `${tsy.spreads['30Y_minus_10Y'].toFixed(2)}%p`}
            </span>
            <span style={{ marginLeft:'0.45rem' }}>(희귀 위험 조합)</span>
          </div>
        </div>

        {(() => {
          const isInversion = (tsy.spreads?.['10Y_minus_2Y'] ?? 0) < 0 || (tsy.spreads?.['30Y_minus_10Y'] ?? 0) < 0;
          const isDanger = (tsy.risk?.level === '위험') || isInversion;
          const isWarn = (tsy.risk?.level === '주의');
          const riskBg = isDanger ? 'rgba(220,38,38,0.16)' : isWarn ? 'rgba(234,88,12,0.16)' : 'rgba(5,150,105,0.10)';
          const riskBd = isDanger ? 'rgba(220,38,38,0.45)' : isWarn ? 'rgba(234,88,12,0.45)' : 'rgba(5,150,105,0.35)';
          return (
        <div style={{ marginTop:'0.65rem', padding:'0.5rem 0.7rem', borderRadius:'8px',
          background:riskBg, border:`1px solid ${riskBd}` }}>
          <div style={{ display:'flex', alignItems:'center', gap:'0.5rem', marginBottom:'0.3rem' }}>
            <span style={{ fontSize:'0.72rem', color:'var(--text-secondary)' }}>오늘 금리 위험신호</span>
            <span style={{ fontSize:'0.72rem', fontWeight:700, color:riskColor(tsy.risk?.level) }}>
              {tsy.risk?.level || '데이터 대기'}
            </span>
          </div>
          <div style={{ fontSize:'0.73rem', color:'rgba(15,23,42,0.88)', lineHeight:1.5, whiteSpace:'pre-line' }}>
            {tsy.ai_summary || '수집 중입니다.'}
          </div>
        </div>
          );
        })()}

        <div style={{ marginTop:'0.7rem', display:'grid', gridTemplateColumns:isMobile?'1fr':'repeat(3, 1fr)', gap:'1rem' }}>
          {[
            { key:'US2Y', label:'미국 2년물', unit:'%', color:'#2563eb', interp:(v)=> v==null?'-': v>=4.8 ? '정책금리 고점 부담' : '단기 정책 기대 반영' },
            { key:'US10Y', label:'미국 10년물', unit:'%', color:'#b45309', interp:(v)=> v==null?'-': v>=5.0 ? '금융시장 스트레스 급증 가능' : v>=4.5 ? '위험자산 압박 구간' : '비교적 안정 구간' },
            { key:'US30Y', label:'미국 30년물', unit:'%', color:'#dc2626', interp:(v)=> v==null?'-': v>=5.5 ? '매우 위험한 수준 가능' : v>=5.0 ? '장기 재정 신뢰 우려' : '정상~주의 구간' },
          ].map(({ key, label, unit, color, interp }) => {
            const d = tsy[key] || {};
            const ttab = treasuryTabs[key] || '90';
            const th = d.history || [];
            const calcTsyReturn = (days) => {
              if (!th.length || th.length < 2) return null;
              const sorted = [...th].sort((a,b) => a.date > b.date ? 1 : -1);
              const cutoff = new Date(); cutoff.setDate(cutoff.getDate() - days);
              const filtered = sorted.filter(r => new Date(r.date) >= cutoff);
              if (filtered.length < 2) return null;
              const first = filtered[0]?.close; const last = filtered[filtered.length-1]?.close;
              if (first == null || first === 0 || last == null) return null;
              return ((last - first) / first * 100);
            };
            const tRetMap = { '90': calcTsyReturn(90), '180': calcTsyReturn(180), '365': calcTsyReturn(365) };
            const tCurRet = tRetMap[ttab];
            const tDays = ttab === '90' ? 90 : ttab === '180' ? 180 : 365;
            const tHistFiltered = (() => {
              if (!th.length) return [];
              const sorted = [...th].sort((a,b) => a.date > b.date ? 1 : -1);
              const cutoff = new Date(); cutoff.setDate(cutoff.getDate() - tDays);
              return sorted.filter(r => new Date(r.date) >= cutoff);
            })();
            const trendUp = (tCurRet ?? 0) >= 0;
            const trendColor = tCurRet == null ? 'rgba(15,23,42,0.45)' : (trendUp ? '#dc2626' : '#2563eb');
            return (
              <div key={key} className="glass-panel" style={{ padding:'0.9rem 1rem' }}>
                <div style={{ display:'flex', justifyContent:'space-between', alignItems:'flex-start', marginBottom:'0.18rem' }}>
                  <p style={{ fontSize:'0.75rem', color:'var(--text-secondary)', marginBottom:0 }}>{label}</p>
                  <div style={{ textAlign:'right' }}>
                    <p style={{ fontSize:'0.72rem', color:'var(--text-secondary)', marginBottom:'0.12rem' }}>{d.date || '-'}</p>
                    <p style={{ fontSize:'0.7rem', color:'var(--text-secondary)' }}>{interp(d.value)}</p>
                  </div>
                </div>
                <h3 style={{ fontSize:'2rem', lineHeight:1, marginBottom:'0.15rem', color:'var(--text-primary)', fontWeight:800 }}>
                  {d.value == null ? '-' : Number(d.value).toFixed(2)}<span style={{ fontSize:'1rem', color:'var(--text-secondary)', marginLeft:'0.2rem' }}>{unit}</span>
                </h3>
                <div style={{ display:'flex', alignItems:'center', gap:'0.5rem', marginBottom:'0.32rem' }}>
                  <span style={{ fontSize:'0.96rem', color:pc(d.change||0), fontWeight:700 }}>
                    {d.change == null ? '-' : `${arr(d.change)} ${Math.abs(d.change).toFixed(2)}%`}
                  </span>
                </div>
                <div style={{ display:'flex', alignItems:'center', gap:'0.35rem', marginBottom:'0.35rem', flexWrap:'wrap' }}>
                  {[
                    ['90','3개월'],
                    ['180','6개월'],
                    ['365','1년'],
                  ].map(([k, lbl]) => {
                    const active = ttab === k;
                    return (
                      <button
                        key={k}
                        onClick={() => setTreasuryTabs(prev => ({ ...prev, [key]: k }))}
                        style={{
                          fontSize:'0.67rem', padding:'0.1rem 0.45rem', borderRadius:'4px',
                          border:`1px solid ${active ? 'rgba(37,99,235,0.6)' : 'rgba(15,23,42,0.15)'}`,
                          background: active ? 'rgba(37,99,235,0.12)' : 'transparent',
                          color: active ? '#2563eb' : 'rgba(15,23,42,0.88)', cursor:'pointer'
                        }}
                      >
                        {lbl}
                      </button>
                    );
                  })}
                  <span style={{
                    fontSize:'0.8rem', fontWeight:700, marginLeft:'0.2rem',
                    color: tCurRet == null ? 'rgba(15,23,42,0.88)' : (tCurRet >= 0 ? '#dc2626' : '#2563eb')
                  }}>
                    {tCurRet == null ? '-' : `${tCurRet >= 0 ? '▲' : '▼'} ${Math.abs(tCurRet).toFixed(2)}%`}
                  </span>
                </div>
                <MiniChart data={tHistFiltered} color={tCurRet == null ? color : (trendUp ? '#dc2626' : '#2563eb')} height={85} dec={2} />
              </div>
            );
          })}
        </div>
      </div>

      {/* ══ PARA 3: 원달러·금·유가 + 미니차트 ══ */}
      <div style={{ display:'grid', gridTemplateColumns:isMobile?'1fr':'repeat(3, 1fr)', gap:'1rem' }}>
        {[
          { key:'USD/KRW', label:'원/달러 환율', unit:'원',      color:'#2563eb', dec:2 },
          { key:'GOLD',    label:'금 (XAU/USD)', unit:'USD/oz',  color:'#b45309', dec:1 },
          { key:'OIL',     label:'WTI 원유',     unit:'USD/bbl', color:'#c2410c', dec:2 },
        ].map(({ key, label, unit, color, dec }) => {
          const d = comm[key] || {};
          const commTab = commodityTabs[key] || '90';
          const setCommTab = (val) => setCommodityTabs(prev => ({ ...prev, [key]: val }));
          const commHistory = d.history || [];
          // 탭별 기간 수익률
          const calcCommReturn = (days) => {
            if (commHistory.length < 2) return null;
            const sorted = [...commHistory].sort((a,b) => a.date > b.date ? 1 : -1);
            const cutoff = new Date(); cutoff.setDate(cutoff.getDate() - days);
            const filtered = sorted.filter(r => new Date(r.date) >= cutoff);
            if (filtered.length < 2) return null;
            const first = filtered[0]?.close; const last = filtered[filtered.length-1]?.close;
            if (!first || first === 0) return null;
            return ((last - first) / first * 100);
          };
          const commRetMap = {'90': calcCommReturn(90), '365': calcCommReturn(365), '1095': calcCommReturn(1095)};
          const commCurrRet = commRetMap[commTab];
          const commHistFiltered = (() => {
            if (!commHistory.length) return [];
            const sorted = [...commHistory].sort((a,b) => a.date > b.date ? 1 : -1);
            const days = commTab==='90'?90:commTab==='365'?365:1095;
            const cutoff = new Date(); cutoff.setDate(cutoff.getDate() - days);
            return sorted.filter(r => new Date(r.date) >= cutoff);
          })();
          return (
            <div key={key} className="glass-panel" style={card}>
              <div style={{ display:'flex', justifyContent:'space-between', alignItems:'flex-start' }}>
                <p style={lbl}>{label}</p>
                <p style={{ fontSize:'0.65rem', color:'var(--text-secondary)' }}>{d.date||'-'}</p>
              </div>
              <div style={{ display:'flex', alignItems:'baseline', gap:'0.4rem' }}>
                <span style={{ fontSize:'1.3rem', fontWeight:700 }}>{fv(d.value, dec)}</span>
                <span style={{ fontSize:'0.68rem', color:'var(--text-secondary)' }}>{unit}</span>
                <span style={{ fontSize:'0.8rem', fontWeight:700, color: pc(d.change) }}>
                  {arr(d.change||0)} {Math.abs(d.change||0).toFixed(1)}%
                </span>
              </div>
              <div style={{ marginBottom:'0.4rem' }} />
              {/* 탭 버튼 + 기간 수익률 */}
              <div style={{ display:'flex', alignItems:'center', gap:'0.3rem', marginBottom:'0.4rem', flexWrap:'wrap' }}>
                {[['90','3개월'],['365','1년'],['1095','3년']].map(([val,lbl2])=>(
                  <button key={val} onClick={()=>setCommTab(val)} style={{
                    padding:'0.1rem 0.45rem', borderRadius:'4px', fontSize:'0.65rem', cursor:'pointer',
                    fontWeight:commTab===val?700:400,
                    border:commTab===val?`1px solid ${color}`:'1px solid rgba(15,23,42,0.12)',
                    background:commTab===val?`${color}22`:'transparent',
                    color:commTab===val?color:'rgba(15,23,42,0.88)',
                  }}>{lbl2}</button>
                ))}
                {commCurrRet != null && (
                  <span style={{
                    fontSize:'0.75rem', fontWeight:700,
                    color: commCurrRet >= 0 ? '#dc2626' : '#2563eb',
                    marginLeft:'0.1rem',
                  }}>
                    {commCurrRet >= 0 ? '▲' : '▼'} {Math.abs(commCurrRet).toFixed(1)}%
                  </span>
                )}
              </div>
              <MiniChart data={commHistFiltered.length ? commHistFiltered : commHistory} color={color} height={70} dec={dec} />
            </div>
          );
        })}
      </div>

    </div>
    );
  });

  // ── 개별 종목 분석 ───────────────────────────────────────────
  // useState 초기화 함수 내부에서 1회만 생성 → 매 렌더마다 새 함수 타입 생성을 방지
  const [StockAnalysis] = React.useState(() => function StockAnalysis({ cellStatuses: cellStatusesProp } = {}) {
    const {
      selectedStock, chartData, chartDays, activeTab,
      finTable, quarterTable, cfAnnual, cfQuarter,
      cellStatuses: cellStatusesFromState,
      finPeriodTab, setFinPeriodTab, cfPeriodTab, setCfPeriodTab,
      summStats, collecting, selectedStockName, watchlist, marketInfo,
      setActiveTab, fetchStockDetail, cfQuarterScrollRef,
      stockChData, setStockChData, stockExtra, setStockExtra,
      stockQualitySignals, setStockQualitySignals,
      stockInsight, setStockInsight,
      stockEstimate, setStockEstimate,
      stockKiwoom, setStockKiwoom,
      companyIntel, setCompanyIntel,
      reportType, setReportType,
      hasOfs, setHasOfs, finQuarterScrollRef,
      shortData, consensus, setConsensus,
      consensusExpanded, setConsensusExpanded,
      consensusMonths, setConsensusMonths,
    } = _saState.current;
    const isMobile = useIsMobile();
    const [saSubTab, setSaSubTab] = React.useState('overview');
    const [chartTip, setChartTip] = React.useState(null);
    const [actionTip, setActionTip] = React.useState(null);
    const [corporateActions, setCorporateActions] = React.useState([]);
    const [showInstBar, setShowInstBar] = React.useState(false);
    const [showFrnBar,  setShowFrnBar]  = React.useState(false);
    const [localSummStats, setLocalSummStats] = React.useState(null);
    const [localChartData, setLocalChartData] = React.useState([]);
    const [localCompanyIntel, setLocalCompanyIntel] = React.useState(null);
    const [parentVsConsolidated, setParentVsConsolidated] = React.useState(null);

    // 핵심 재무 요약·차트는 부모 fetchStockDetail이 단일 소유한다.
    // 여기서는 부모 응답을 내부 fallback 상태에 동기화해 중복 HTTP 요청을 만들지 않는다.
    React.useEffect(() => {
      if (activeTab !== 'analysis') return;
      if (!selectedStock || !isKrStockCode(selectedStock)) {
        setStockBundleLoading(false);
        setLocalSummStats(null);
        setLocalChartData([]);
        return;
      }
      setLocalSummStats(summStats || null);
      setLocalChartData(Array.isArray(chartData) ? chartData : []);
    }, [selectedStock, activeTab, summStats, chartData]);

    // ── 국내종목 상세 보조 데이터 번들 조회 (12개 API → 1회 호출) ─────────────
    const [chartSignals, setChartSignals] = React.useState(null);
    const [revenueMix, setRevenueMix] = React.useState(null);  // 2026-10-05 국내/해외·제품별 매출 구성
    const [stockBundleLoading, setStockBundleLoading] = React.useState(false);
    React.useEffect(() => {
      if (activeTab !== 'analysis') return;
      if (!selectedStock || !isKrStockCode(selectedStock)) {
        setCorporateActions([]);
        setChartSignals(null);
        setRevenueMix(null);
        setStockQualitySignals(null);
        setStockExtra(null);
        setStockChData(null);
        setStockInsight(null);
        setStockEstimate(null);
        setStockKiwoom(null);
        setParentVsConsolidated(null);
        setDataQuality(null);
        setDqExpanded(false);
        setDisclosures([]);
        setExtraSignals(null);
        setExtraSignalsLoading(false);
        setNotices([]);
        setMajorHolders({ current_holders: [], history: [] });
        setLocalCompanyIntel(null);
        if (setCompanyIntel) setCompanyIntel(null);
        return;
      }
      const snap = selectedStock;
      setStockBundleLoading(true);
      fetch(API(`/api/dashboard/stock-bundle/${selectedStock}`))
        .then(r => r.ok ? r.json() : null)
        .then(bundle => {
          if (selectedStock !== snap) return;
          if (!bundle) {
            setStockBundleLoading(false);
            return;
          }
          setCorporateActions(Array.isArray(bundle.corporate_actions?.events) ? bundle.corporate_actions.events : []);
          setChartSignals(bundle.chart_signals?.ok ? bundle.chart_signals : null);
          setRevenueMix(bundle.revenue_mix?.ok ? bundle.revenue_mix : null);
          setStockQualitySignals(bundle.stock_quality_signals ?? null);
          setStockExtra(bundle.stock_extra ?? null);
          setStockChData(bundle.ch_data ?? null);
          setStockInsight(bundle.stock_insight ?? null);
          setStockEstimate(bundle.estimated_performance ?? null);
          setStockKiwoom(bundle.kiwoom_summary ?? null);
          setShortData(bundle.short_sell ?? null);
          setParentVsConsolidated(bundle.parent_vs_consolidated ?? null);
          setDataQuality(bundle.data_quality ?? null);
          setDisclosures(Array.isArray(bundle.disclosures) ? bundle.disclosures : []);
          setExtraSignals(bundle.extra_signals ?? null);
          setExtraSignalsLoading(false);
          setNotices(Array.isArray(bundle.notices) ? bundle.notices : []);
          setMajorHolders(bundle.major_holders || { current_holders: [], history: [] });
          setRiskSignals(bundle.risk_signals?.risk_signals || []);
          const intel = bundle.company_intel?.found ? bundle.company_intel : null;
          setLocalCompanyIntel(intel);
          if (setCompanyIntel) setCompanyIntel(intel);
          setStockBundleLoading(false);
        })
        .catch(() => setStockBundleLoading(false));
    }, [selectedStock, activeTab]);

    // 📐 차트 시그널 10분 폴링 (초기값은 bundle에서)
    React.useEffect(() => {
      if (activeTab !== 'analysis') return undefined;
      if (!selectedStock || !isKrStockCode(selectedStock)) return undefined;
      let cancelled = false;
      const controller = new AbortController();
      let lastLoadAt = Date.now();  // 초기값은 stock-bundle이 채웠으므로 진입 직후 재조회하지 않는다
      const MIN_GAP_MS = 60 * 1000;  // focus·visibilitychange가 연달아 발생해도 1분에 1회만 조회
      const loadChartSignals = (force = false) => {
        const now = Date.now();
        if (!force && now - lastLoadAt < MIN_GAP_MS) return;
        lastLoadAt = now;
        fetch(API(`/api/extra-signals/chart/${selectedStock}?_=${now}`), { signal: controller.signal })
          .then(r => r.ok ? r.json() : null)
          .then(d => { if (!cancelled) setChartSignals(d && d.ok ? d : null); })
          .catch(e => { if (!cancelled && e?.name !== 'AbortError') setChartSignals(null); });
      };
      const onVisible = () => { if (!document.hidden) loadChartSignals(); };
      const onFocus = () => loadChartSignals();
      const timer = window.setInterval(() => loadChartSignals(true), 10 * 60 * 1000);
      document.addEventListener('visibilitychange', onVisible);
      window.addEventListener('focus', onFocus);
      return () => {
        cancelled = true;
        controller.abort();
        window.clearInterval(timer);
        document.removeEventListener('visibilitychange', onVisible);
        window.removeEventListener('focus', onFocus);
      };
    }, [selectedStock, activeTab]);

    const viewChartData = (chartData && chartData.length > 0) ? chartData : localChartData;
    const viewSummStats = summStats || localSummStats;
    const ttmStats = viewSummStats?.ttm || null;
    const forwardIndicator = React.useMemo(() => {
      const rows = stockEstimate?.investment_indicators || [];
      return rows.find(r => r?.is_estimate && r?.per != null) || rows.find(r => r?.per != null) || null;
    }, [stockEstimate]);
    const forwardPer = viewSummStats?.forward_per ?? forwardIndicator?.per ?? null;
    const forwardPeriod = viewSummStats?.forward_period ?? forwardIndicator?.period ?? null;
    const forwardPerSub = forwardPeriod
      ? `${forwardPeriod} 예상 EPS 기준`
      : forwardIndicator?.period
      ? `${forwardIndicator.period} ${forwardIndicator.is_estimate ? '추정' : '기준'}`
      : (viewSummStats?.forward_per != null ? (viewSummStats?.forward_source || '추정 EPS 기준') : 'KIS 추정실적 없음');
    const displayChartData = React.useMemo(() => {
      if (!viewChartData.length) return [];
      return viewChartData.slice(-chartDays);
    }, [viewChartData, chartDays]);
    const viewCompanyIntel = companyIntel || localCompanyIntel;

    // ── 데이터 신뢰도 (bundle에서 로드됨, state만 선언) ──────────────
    const [dataQuality, setDataQuality] = React.useState(null);
    const [dqExpanded, setDqExpanded] = React.useState(false);

    // 종목별 보고서
    const [stockReports, setStockReports] = React.useState([]);
    const [reportsExpanded, setReportsExpanded] = React.useState(false);
    const [pdfExtracts, setPdfExtracts] = React.useState([]);
    const [extractingIds, setExtractingIds] = React.useState(new Set());
    React.useEffect(() => {
      if (activeTab !== 'analysis') return;
      if (!selectedStock) return;
      setStockReports([]);
      setReportsExpanded(false);
      setPdfExtracts([]);
      fetch(API(`/api/reports/stock/${selectedStock}`))
        .then(r => r.ok ? r.json() : [])
        .then(d => setStockReports(d || []))
        .catch(() => {});
      fetch(API(`/api/reports/extracts/${selectedStock}`))
        .then(r => r.ok ? r.json() : [])
        .then(d => setPdfExtracts(d || []))
        .catch(() => {});
    }, [selectedStock, activeTab]);

    // stock-extra, ch-data, stock-insight, estimated-performance, kiwoom-summary
    // → 모두 bundle useEffect에서 처리됨 (위 stock-bundle 호출 참조)

    // ── DART 공시 조회 (5분 폴링 / 장일 08:00~20:00 KST) ────────────
    const [disclosures, setDisclosures] = React.useState([]);
    const [disclosureLoading, setDisclosureLoading] = React.useState(false);
    const [showAllDisclosures, setShowAllDisclosures] = React.useState(false);
    const DISCLOSURE_PREVIEW = 5; // 기본 표시 건수

    const fetchDisclosures = React.useCallback(async () => {
      if (activeTab !== 'analysis') return;
      if (!selectedStock) return;
      // 국내 종목만 (6자리 숫자)
      if (!isKrStockCode(selectedStock)) return;
      try {
        setDisclosureLoading(true);
        const res = await fetch(API(`/api/dashboard/disclosures/${selectedStock}`));
        if (res.ok) setDisclosures(await res.json());
      } catch { /* 의도적으로 무시 */ }
      finally { setDisclosureLoading(false); }
    }, [selectedStock, activeTab]);

    // disclosure 초기값은 bundle에서, 5분 폴링만 유지
    React.useEffect(() => {
      if (activeTab !== 'analysis') return;
      if (!selectedStock) return;
      setShowAllDisclosures(false);
      if (!isDisclosureTime()) return;
      const iv = setInterval(fetchDisclosures, 300000);
      return () => clearInterval(iv);
    }, [selectedStock, fetchDisclosures, activeTab]);

    // ── 추가 시그널 (bundle에서 로드됨, state 선언만) ───────────────
    const [extraSignals, setExtraSignals] = React.useState(null);
    const [extraSignalsLoading, setExtraSignalsLoading] = React.useState(false);
    const [stockHsRevenueContext, setStockHsRevenueContext] = React.useState(null);

    // HS 수출 맥락 — bundle에 없는 별도 조회
    React.useEffect(() => {
      if (activeTab !== 'analysis') return;
      if (!selectedStock || !isKrStockCode(selectedStock)) {
        setStockHsRevenueContext(null);
        return;
      }
      setStockHsRevenueContext(null);
      const snap = selectedStock;
      fetch(API(`/api/quant-major-indicators/stock-context/${selectedStock}?limit=100`))
        .then((r) => r.ok ? r.json() : null)
        .then((data) => { if (selectedStock === snap) setStockHsRevenueContext(data); })
        .catch(() => {});
    }, [selectedStock, activeTab]);

    // notices, majorHolders — bundle에서 로드됨, state만 선언
    const [notices, setNotices] = React.useState([]);
    const [majorHolders, setMajorHolders] = React.useState({ current_holders: [], history: [] });
    const [riskSignals, setRiskSignals] = React.useState([]);

    const numColor = (v) => (v != null && Number(v) < 0) ? 'var(--accent-red)' : 'inherit';
    const fmtSignedQty = (v) => {
      if (v == null || !isFinite(Number(v))) return '-';
      const n = Number(v);
      const sign = n > 0 ? '+' : n < 0 ? '-' : '';
      const a = Math.abs(n);
      if (a >= 100000000) return sign + (a / 100000000).toLocaleString('ko-KR', { maximumFractionDigits: 1 }) + '억주';
      if (a >= 10000) return sign + Math.round(a / 10000).toLocaleString('ko-KR') + '만주';
      return sign + Math.round(a).toLocaleString('ko-KR') + '주';
    };
    const fmtSignedKrw = (v) => {
      if (v == null || !isFinite(Number(v))) return '-';
      const n = Number(v);
      const sign = n > 0 ? '+' : n < 0 ? '-' : '';
      const a = Math.abs(n);
      if (a >= 1e12) return sign + (a / 1e12).toLocaleString('ko-KR', { maximumFractionDigits: 1 }) + '조원';
      if (a >= 1e8) return sign + Math.round(a / 1e8).toLocaleString('ko-KR') + '억원';
      if (a >= 1e4) return sign + Math.round(a / 1e4).toLocaleString('ko-KR') + '만원';
      return sign + Math.round(a).toLocaleString('ko-KR') + '원';
    };
    const fmtKiwoomPct = (v, sign = false) => {
      if (v == null || !isFinite(Number(v))) return '-';
      const n = Number(v);
      const s = sign && n > 0 ? '+' : '';
      return s + n.toLocaleString('ko-KR', { maximumFractionDigits: 2 }) + '%';
    };
    const fmtPanelDate = (raw) => {
      if (!raw) return '-';
      const s = String(raw).trim();
      if (/^\d{8}$/.test(s)) return `${s.slice(0, 4)}-${s.slice(4, 6)}-${s.slice(6, 8)}`;
      if (/^\d{4}-\d{2}-\d{2}/.test(s)) return s.slice(0, 10);
      return s;
    };
    const BUY_FLOW_COLOR = '#dc2626';
    const SELL_FLOW_COLOR = '#047857';
    const posColor = (v) => Number(v || 0) > 0 ? BUY_FLOW_COLOR : Number(v || 0) < 0 ? SELL_FLOW_COLOR : 'rgba(15,23,42,0.64)';
    const flowColor = (v, alpha = 1) => {
      const n = Number(v || 0);
      if (n > 0) return alpha < 1 ? `rgba(220,38,38,${alpha})` : BUY_FLOW_COLOR;
      if (n < 0) return alpha < 1 ? `rgba(5,150,105,${alpha})` : SELL_FLOW_COLOR;
      return alpha < 1 ? `rgba(15,23,42,${alpha})` : 'rgba(15,23,42,0.64)';
    };

  const tableRows = [
      { label:'매출액',    key:'revenue',     fmt:fmtUkWon },
      { label:'매출원가',  key:'cost_of_sales', fmt:fmtUkWon },
      { label:'매출총이익', key:'gross_profit', fmt:fmtUkWon },
      { label:'영업이익',  key:'op_profit',   fmt:fmtUkWon },
      { label:'세전이익',  key:'pretax_income', fmt:fmtUkWon },
      { label:'법인세비용', key:'tax_expense', fmt:fmtUkWon },
      { label:'이자비용',  key:'interest_expense', fmt:fmtUkWon },
      { label:'순이익',    key:'net_income',  fmt:fmtUkWon },
      { label:'영업이익률', key:'opm',        fmt:v => v!=null ? Number(v).toFixed(1)+'%' : '-' },
      { label:'ROA',       key:'roa',         fmt:v => v!=null && isFinite(Number(v)) ? Number(v).toFixed(2)+'%' : '-' },
      { label:'자산',      key:'assets',      fmt:fmtUkWon },
      { label:'부채',      key:'liabilities', fmt:fmtUkWon },
      { label:'자본',      key:'equity',      fmt:fmtUkWon },
      { label:'부채비율',  key:'debt_ratio',  fmt:v => v!=null && isFinite(Number(v)) ? Number(v).toLocaleString('ko-KR', { maximumFractionDigits: 1 })+'%' : '-' },
      { label:'순부채',    key:'net_debt',    fmt:fmtUkWon },
      { label:'이자보상배율', key:'interest_coverage', fmt:v => v!=null && isFinite(Number(v)) ? Number(v).toFixed(2)+'배' : '-' },
      { label:'자본금',    key:'capital',     fmt:fmtUkWon },
    { label:'EPS(원)',   key:'eps',         fmt: v => (v == null || v === 0) ? '-' : Math.round(Number(v)).toLocaleString('ko-KR') },
    { label:'BPS(원)',   key:'bps',         fmt: v => v == null ? '-' : Math.round(Number(v)).toLocaleString('ko-KR') },
    { label:'DPS(원)',   key:'dps',         fmt: v => v == null ? '-' : Math.round(Number(v)).toLocaleString('ko-KR') },
    { label:'배당성향',   key:'payout_ratio', fmt: v => v != null && isFinite(Number(v)) ? Number(v).toFixed(2)+'%' : '-' },
  ];
  const activeFinTableRaw = finPeriodTab === 'annual' ? finTable : quarterTable;
  const periodSortKey = (row) => {
    const period = String(row?.period || '');
    const yearFromPeriod = period.match(/(\d{4})/)?.[1];
    const qFromPeriod = period.match(/[Qq](\d)|(\d)\s*분기/)?.[1] || period.match(/[Qq](\d)|(\d)\s*분기/)?.[2];
    const year = Number(row?.year ?? yearFromPeriod ?? 0);
    const quarter = Number(row?.quarter ?? qFromPeriod ?? 0);
    return (Number.isFinite(year) ? year : 0) * 10 + (Number.isFinite(quarter) ? quarter : 0);
  };
  const sortByPeriodAsc = (rows) => [...(rows || [])].sort((a, b) => periodSortKey(a) - periodSortKey(b));
  const activeFinTable = React.useMemo(
    () => sortByPeriodAsc(activeFinTableRaw).map((row) => {
      const liabilities = Number(row?.liabilities);
      const equity = Number(row?.equity);
      const debtRatio = isFinite(liabilities) && isFinite(equity) && equity !== 0
        ? (liabilities / equity) * 100
        : null;
      return { ...row, debt_ratio: row?.debt_ratio ?? row?.debt_ratio_pct ?? debtRatio };
    }),
    [activeFinTableRaw]
  );
  const activeCfTable = React.useMemo(
    () => sortByPeriodAsc(cfPeriodTab === 'annual' ? cfAnnual : cfQuarter),
    [cfPeriodTab, cfAnnual, cfQuarter]
  );
    const visibleCellStatuses = cellStatusesProp || cellStatusesFromState || [];
    const fmtStatusValue = (value) => {
      if (value == null || !isFinite(Number(value))) return '-';
      return fmtUkWon(Number(value) / 1e8);
    };
    const cellStatusFor = (t, field) => {
    const hit = findCellStatus(visibleCellStatuses, t, field, reportType);
    if (!hit) return null;
    return <span title={`${hit.reason_label || ''}${hit.approved_basis ? ` · ${hit.approved_basis}` : ''}${hit.db_value != null ? ` · DB ${fmtStatusValue(hit.db_value)}` : ''}${hit.fnguide_value != null ? ` · FnGuide ${fmtStatusValue(hit.fnguide_value)}` : ''}`} style={{ marginLeft:'0.25rem', fontSize:'0.58rem', padding:'1px 4px', borderRadius:'4px', background:hit.status==='exception'?'#e5e7eb':'#fed7aa', color:hit.status==='exception'?'#4b5563':'#c2410c', cursor:'help' }}>{hit.status==='exception'?'예외':'검증 불가'}</span>;
  };
  const finChartRows = React.useMemo(
    () => (activeFinTable || []).map((r) => ({
      period: r.period,
      revenue: Number(r.revenue || 0),
      opm: r.opm != null ? Number(r.opm) : null,  // null 유지 — 0으로 대체하면 음수 데이터 왜곡
    })),
    [activeFinTable]
  );

  // 막대(왼쪽) · 선(오른쪽) Y축의 0을 같은 수직 위치에 정렬하기 위한 도메인 계산
  // 원리: 양측 축에서 0의 '비율 위치'를 동일하게 유지
  //   opmMin < 0이면 → 왼쪽 축도 동일 비율만큼 음수 영역을 확보
  //   leftMin = -(maxRev × |opmMin| / opmMax)
  const finChartDomains = React.useMemo(() => {
    if (!finChartRows || finChartRows.length === 0) return null;
    const maxRev = Math.max(...finChartRows.map(r => r.revenue || 0), 1);
    const opms = finChartRows.map(r => r.opm).filter(v => v != null && isFinite(v));
    // 오른쪽 Y축(이익률)을 -100%~100% 고정 (기업별 스케일 차이 방지)
    // 실제 데이터가 범위 벗어나면 확장
    const opmMin = opms.length > 0 ? Math.min(-100, Math.floor(Math.min(...opms) - 5)) : -100;
    const opmMax = opms.length > 0 ? Math.max(100, Math.ceil(Math.max(...opms) + 5)) : 100;
    // 왼쪽 축 최소값: 두 축의 0이 같은 높이가 되도록 역산
    const leftMin = opmMin < 0 && opmMax > 0
      ? -(maxRev * Math.abs(opmMin) / opmMax)
      : 0;
    return { leftMin: Math.floor(leftMin), leftMax: Math.ceil(maxRev * 1.08), opmMin, opmMax };
  }, [finChartRows]);

  const cfChartRows = React.useMemo(
    () => (activeCfTable || []).map((r) => ({
      period: r.period,
      operating_cf: Number(r.operating_cf || 0),
      investing_cf: Number(r.investing_cf || 0),
      financing_cf: Number(r.financing_cf || 0),
    })),
    [activeCfTable]
  );

    // watchlist → selectedStockName (analyze 응답) → 종목코드 순으로 fallback
    const stockName = watchlist.find(i => i.stock_code === selectedStock)?.stock_name
                   || selectedStockName
                   || selectedStock;
    const latestClose = viewChartData.length > 0 ? viewChartData[viewChartData.length-1].close : null;

    return (
      <div className="fade-in" style={{ display:'flex', flexDirection:'column', gap:'1rem' }}>

        {/* ── 종목 분석 본문 ───────────────────────────── */}
        <div style={{ display:'flex', flexDirection:'column', gap:'1rem' }}>

        {/* 수집 중 배너 */}
        {collecting && (
          <div style={{ padding:'0.75rem 1.2rem', background:'rgba(37,99,235,0.09)', border:'1px solid rgba(37,99,235,0.3)', borderRadius:'8px', display:'flex', alignItems:'center', gap:'0.75rem' }}>
            <div style={{ width:'14px', height:'14px', borderRadius:'50%', border:'2px solid var(--accent-mint)', borderTopColor:'transparent', animation:'spin 0.8s linear infinite', flexShrink:0 }}/>
            <div style={{ fontSize:'0.83rem' }}>
              <span style={{ fontWeight:700, color:'var(--accent-mint)' }}>📡 실시간 데이터 수집 중</span>
              <span style={{ marginLeft:'0.5rem', color:'rgba(37,99,235,0.9)' }}>
                — Yahoo Finance · KIS · DART에서 주가 1년치 및 재무데이터를 수집 중입니다. 10초마다 자동 업데이트 (최대 4분).
              </span>
            </div>
          </div>
        )}
        {/* 재무 없음 경고 (수집 완료 후에도 재무 없는 경우) */}
        {/* ⚠️ 2026-08-27: 기존엔 revenue===null만으로 "DART 미등록/공시 전"이라 단정했으나,
             금융지주·은행지주 등은 K-IFRS상 매출액 항목 자체가 구조적으로 없고 영업이익·순이익만
             보고되는 경우가 흔함(예: 우리금융지주 — 영업이익 3.7조/순이익 3.2조가 DART·FnGuide·Naver
             3중 검증까지 통과한 A등급인데도 매출액 하나만 null이라는 이유로 "DART 미등록 종목"이라는
             잘못된 경고가 뜨고 있었음). revenue·operating_profit·net_income이 전부 null일 때만
             "데이터 자체가 없음"으로 보고, 매출액만 없는 경우는 별도의 정확한 문구로 구분. */}
        {!collecting && viewSummStats !== null && viewSummStats.revenue === null && viewChartData.length > 0 && (
          viewSummStats.operating_profit === null && viewSummStats.net_income === null ? (
            <div style={{ padding:'0.65rem 1.2rem', background:'rgba(217,119,6,0.08)', border:'1px solid rgba(217,119,6,0.25)', borderRadius:'8px', fontSize:'0.82rem', color:'#b45309', display:'flex', alignItems:'center', gap:'0.6rem' }}>
              <span style={{ fontWeight:700 }}>⚠</span>
              <span>재무제표 없음 — DART 미등록 종목이거나 아직 공시 전입니다. 매일 자정 공시 기준으로 자동 업데이트됩니다.</span>
            </div>
          ) : (
            <div style={{ padding:'0.65rem 1.2rem', background:'rgba(100,116,139,0.08)', border:'1px solid rgba(100,116,139,0.25)', borderRadius:'8px', fontSize:'0.82rem', color:'#334155', display:'flex', alignItems:'center', gap:'0.6rem' }}>
              <span style={{ fontWeight:700 }}>ℹ</span>
              <span>매출액 필드만 비어 있습니다 — 금융지주·SPAC 등은 K-IFRS상 매출액 항목이 구조적으로 없을 수 있고, 그 외에는 원천 자료의 매출액만 누락된 경우입니다. 영업이익·순이익은 아래에 정상 표시됩니다.</span>
            </div>
          )
        )}

        {/* 헤더 */}
        <header className="glass-panel" style={{
          display:isMobile ? 'flex' : 'grid',
          flexDirection:isMobile ? 'column' : undefined,
          gridTemplateColumns:isMobile ? undefined : 'minmax(360px, 0.8fr) minmax(830px, 1.7fr)',
          justifyContent:'space-between',
          alignItems:'start',
          gap:'1rem',
          padding:isMobile ? '1rem' : '1rem 1.5rem',
        }}>
          <div style={{ display:'flex', alignItems:'center', gap:'1rem', flexWrap:'wrap', minWidth:0, width:isMobile ? '100%' : undefined }}>
            {/* 종목명 + 시장정보 블록 */}
            <div>
              <div style={{ display:'flex', alignItems:'baseline', gap:'0.6rem' }}>
                <h2 style={{ fontSize:'1.3rem' }}>{stockName} <span style={{ fontSize:'0.9rem', color:'var(--text-secondary)' }}>({selectedStock})</span></h2>
              </div>
              {/* 종목명 아래: 시장구분·시총·순위 */}
              <div style={{ display:'flex', alignItems:'center', gap:'0.6rem', marginTop:'0.25rem', flexWrap:'wrap' }}>
                {marketInfo.market && (
                  <span style={{ fontSize:'0.7rem', padding:'0.1rem 0.55rem', borderRadius:'20px', fontWeight:700,
                    background: marketInfo.market === 'KOSPI' ? 'rgba(37,99,235,0.15)' : 'rgba(124,58,237,0.15)',
                    color:      marketInfo.market === 'KOSPI' ? 'var(--accent-mint)'    : 'var(--accent-purple)',
                    border:     marketInfo.market === 'KOSPI' ? '1px solid rgba(37,99,235,0.3)' : '1px solid rgba(124,58,237,0.3)',
                  }}>{marketInfo.market}</span>
                )}
                {marketInfo.mktcap && (
                  <span style={{ fontSize:'0.75rem', color:'var(--text-secondary)' }}>
                    시총 <span style={{ color:'var(--text-primary)', fontWeight:600 }}>
                      {fmtUkWon(marketInfo.mktcap)}
                    </span>
                  </span>
                )}
                {marketInfo.mktcap_rank && (
                  <span style={{ fontSize:'0.75rem', color:'var(--text-secondary)' }}>
                    시총순위 <span style={{ color:'var(--text-primary)', fontWeight:600 }}>{marketInfo.mktcap_rank}위</span>
                  </span>
                )}
              </div>
            </div>
            {/* 현재가 */}
            {latestClose && (
              <span style={{ fontSize:'1.6rem', fontWeight:700, color:'var(--accent-mint)' }}>
                {fmtKrw(latestClose)}
              </span>
            )}
            {/* 당일 변동률 + 변동금액 + 유통주식수 */}
            {viewChartData.length >= 1 && (() => {
              const last = viewChartData[viewChartData.length-1];
              let chg = last?.change_rate ?? null;
              let vs  = last?.vs ?? null;
              if (chg == null && viewChartData.length >= 2) {
                const prev = viewChartData[viewChartData.length-2]?.close;
                const curr = last?.close;
                if (prev && curr && prev !== 0) {
                  chg = (curr - prev) / prev * 100;
                  vs  = curr - prev;
                }
              }
              if (chg == null) return null;
              const clr = chg > 0 ? '#dc2626' : chg < 0 ? '#2563eb' : 'rgba(15,23,42,0.4)';

              // 유통주식수 포맷 (주 단위)
              const fmtShares = (v) => {
                if (!v) return null;
                if (v >= 1e8)  return (v/1e8).toFixed(1)+'억주';
                if (v >= 1e4)  return Math.round(v/1e4).toLocaleString('ko-KR')+'만주';
                return Math.round(v).toLocaleString('ko-KR')+'주';
              };
              const issuedShares = viewSummStats?.shares_issued || viewSummStats?.shares_outstanding;
              const rawFloatShares = Number(viewSummStats?.float_shares || 0) || null;
              const rawFloatRatio = viewSummStats?.free_float_ratio != null
                ? Number(viewSummStats.free_float_ratio)
                : (rawFloatShares && issuedShares) ? (rawFloatShares / issuedShares) * 100 : null;
              const impossibleFloat = Boolean(
                (rawFloatShares && issuedShares && rawFloatShares > issuedShares) ||
                (rawFloatRatio != null && rawFloatRatio > 100)
              );
              const floatStr  = impossibleFloat ? null : fmtShares(rawFloatShares);
              const totalStr  = fmtShares(issuedShares);
              const floatRatio = !impossibleFloat && rawFloatRatio != null ? rawFloatRatio.toFixed(1) : null;
              const majorHolder = viewSummStats?.major_holder_name || null;
              const majorRatio = viewSummStats?.major_holder_ratio != null
                ? Number(viewSummStats.major_holder_ratio).toFixed(1)
                : null;
              const quality = viewSummStats?.shareholder_data_quality || null;
              const qualityNote = viewSummStats?.shareholder_quality_note || '';
              const isReview = impossibleFloat || quality === 'review' || quality === 'partial' || quality === 'missing_float' || quality === 'missing_issued';

              return (
                <div style={{ display:'flex', flexDirection:'column', alignItems:'flex-start', gap:'0.1rem' }}>
                  <span style={{ fontSize:'1rem', fontWeight:700, color: clr }}>
                    {chg > 0 ? '▲' : chg < 0 ? '▼' : '▶'} {Math.abs(chg).toFixed(1)}%
                  </span>
                  {vs != null && vs !== 0 && (
                    <span style={{ fontSize:'0.75rem', color: clr, opacity:0.8 }}>
                      ({vs > 0 ? '+' : ''}{Math.round(vs).toLocaleString('ko-KR')}원)
                    </span>
                  )}
                  {/* 유통주식수 배지 */}
                  {(floatStr || isReview) && (
                    <div title={`발행주식 ${totalStr||'-'} / 유통주식 ${floatStr || '검증 중'}${majorHolder ? ` / 주요주주 ${majorHolder}${majorRatio ? ` ${majorRatio}%` : ''}` : ''}${qualityNote ? ` / ${qualityNote}` : ''}`}
                      style={{ marginTop:'0.2rem', display:'inline-flex', alignItems:'center', gap:'0.4rem', flexWrap:'wrap',
                        padding:'0.25rem 0.7rem', borderRadius:'6px', cursor:'help',
                        background:isReview?'rgba(217,119,6,0.08)':'rgba(15,23,42,0.07)',
                        border:isReview?'1px solid rgba(217,119,6,0.28)':'1px solid rgba(15,23,42,0.15)' }}>
                      <span style={{ fontSize:'0.72rem', color:'rgba(15,23,42,0.88)' }}>유통</span>
                      <span style={{ fontSize:'0.85rem', fontWeight:700, color:'rgba(15,23,42,0.88)' }}>{floatStr || '표시 보류'}</span>
                      {floatRatio && (
                        <span style={{ fontSize:'0.75rem', color:'rgba(15,23,42,0.88)' }}>({floatRatio}%)</span>
                      )}
                      {majorHolder && (
                        <>
                          <span style={{ width:'1px', height:'12px', background:'rgba(15,23,42,0.16)' }} />
                          <span style={{ fontSize:'0.72rem', color:'rgba(15,23,42,0.88)' }}>주요주주</span>
                          <span style={{ fontSize:'0.78rem', fontWeight:700, color:'rgba(15,23,42,0.88)' }}>
                            {majorHolder}{majorRatio ? ` ${majorRatio}%` : ''}
                          </span>
                        </>
                      )}
                      {isReview && (
                        <span style={{ fontSize:'0.68rem', color:'#b45309', fontWeight:700 }}>검증필요</span>
                      )}
                    </div>
                  )}
                  {/* 2026-08-29 신설: DART 원문 조회 자체가 안 되는 종목 경고 배지 */}
                  {(viewSummStats?.dart_data_quality === 'no_dart_data' || viewSummStats?.dart_data_quality === 'partial') && (
                    <div title={viewSummStats?.dart_data_quality_note || 'DART 원문 조회에 실패한 이력이 있어 재무 데이터 신뢰도를 확인할 수 없습니다'}
                      style={{ marginTop:'0.2rem', display:'inline-flex', alignItems:'center', gap:'0.4rem',
                        padding:'0.25rem 0.7rem', borderRadius:'6px', cursor:'help',
                        background:'rgba(220,38,38,0.1)', border:'1px solid rgba(220,38,38,0.35)' }}>
                      <span style={{ fontSize:'0.68rem', color:'#dc2626', fontWeight:700 }}>
                        ⚠ {viewSummStats.dart_data_quality === 'no_dart_data' ? 'DART 원문 조회불가' : 'DART 일부연도 조회불가'}
                      </span>
                    </div>
                  )}
                  {/* 2026-09-01 신설: 재무데이터 검증상태 배지 — "3중/4중 검증했다"는 게
                      화면에 전혀 안 보인다는 사용자 지적 반영. 다중소스검증/DART자체검증만/
                      소스간불일치(사람검토필요) 3가지를 실제 건수로 노출 */}
                  {viewSummStats?.verification_summary && (() => {
                    const vs = viewSummStats.verification_summary;
                    const dd = viewSummStats.disputed_detail || [];
                    const total = (vs.multi_source_verified||0) + (vs.dart_only_verified||0) + (vs.disputed||0);
                    if (!total) return null;
                    const disputedTitle = dd.length
                      ? '소스간 불일치(사람 검토 필요):\n' + dd.map(d => `${d.year} ${d.table} ${d.field}`).join('\n')
                      : '소스간 불일치 항목 있음';
                    return (
                      <div style={{ marginTop:'0.2rem', display:'inline-flex', alignItems:'center', gap:'0.5rem', flexWrap:'wrap' }}>
                        <span title="DART+외부소스(FnGuide/Naver/다음금융/Seibro) 2개 이상 일치 확인된 항목수"
                          style={{ fontSize:'0.68rem', color:'#047857', cursor:'help' }}>
                          ✓ 다중소스검증 {vs.multi_source_verified||0}
                        </span>
                        <span title="외부 대조소스가 없어(계약부채/선수금/감가상각비/수주잔고 등) DART 원문 재확인만 수행한 항목수"
                          style={{ fontSize:'0.68rem', color:'rgba(15,23,42,0.88)', cursor:'help' }}>
                          DART자체검증 {vs.dart_only_verified||0}
                        </span>
                        {vs.disputed > 0 && (
                          <span title={disputedTitle}
                            style={{ fontSize:'0.68rem', color:'#dc2626', fontWeight:700, cursor:'help',
                              whiteSpace:'pre-line' }}>
                            ⚠ 소스불일치(검토필요) {vs.disputed}
                          </span>
                        )}
                      </div>
                    );
                  })()}
                </div>
              );
            })()}
          </div>
                  {/* 구분선 + 수급 + 대차잔고/공매도 */}
          {viewChartData.length > 0 && (() => {
            const recent5 = viewChartData.slice(-5);
            const today   = viewChartData[viewChartData.length-1];
            // 당일
            const inst1 = today?.inst_net_buy || 0;
            const frn1  = today?.frn_net_buy  || 0;
            const ind1  = -(inst1 + frn1);
            // 5일 누적 (수량)
            const inst5 = recent5.reduce((s,d)=>s+(d.inst_net_buy||0),0);
            const frn5  = recent5.reduce((s,d)=>s+(d.frn_net_buy||0),0);
            const ind5  = -(inst5 + frn5);
            // 5일 누적 금액 (백만원→억원)
            const inst5a = recent5.reduce((s,d)=>s+(d.inst_net_buy_amt||0),0);
            const frn5a  = recent5.reduce((s,d)=>s+(d.frn_net_buy_amt||0),0);
            const ind5a  = -(inst5a + frn5a);

            const fmtQty = (v) => {
              if (!v) return '-';
              const sg=v>0?'+':'-', a=Math.abs(v);
              if(a>=10000) return sg+Math.round(a/10000).toLocaleString('ko-KR')+'만주';
              return sg+Math.round(a).toLocaleString('ko-KR')+'주';
            };
            const fmtAmt = (v) => {
              if(!v) return null;
              const sg=v>0?'+':'-', a=Math.abs(v);
              if(a>=100) return sg+(a/100).toFixed(1).toLocaleString('ko-KR')+'억원';
              if(a>=1)   return sg+Math.round(a).toLocaleString('ko-KR')+'백만원';
              return null;
            };
            const hasSupply = inst1 !== 0 || frn1 !== 0 || inst5 !== 0 || frn5 !== 0
              || (today?.inst_net_buy_amt||0) !== 0 || (today?.frn_net_buy_amt||0) !== 0;

            // amt가 null/0이면 qty × close로 추정 (단위: 백만원)
            const estAmt = (qty, amt) =>
              (amt != null && amt !== 0) ? amt :
              (qty && today?.close ? Math.round(qty * today.close / 1e6) : null);
            const supplyData = [
              {lbl:'외국인', val1:frn1,  amt1:estAmt(frn1,  today?.frn_net_buy_amt),  val5:frn5,  amt5:frn5a},
              {lbl:'기관',   val1:inst1, amt1:estAmt(inst1, today?.inst_net_buy_amt), val5:inst5, amt5:inst5a},
              {lbl:'개인',   val1:ind1,  amt1:estAmt(ind1,  today?.ind_net_buy_amt),  val5:ind5,  amt5:ind5a},
            ];
            const programTrading = stockKiwoom?.program_trading || null;
            const programLatest = programTrading?.latest || null;
            const hasProgram = Boolean(programLatest);
            const showShortPanel = isKrStockCode(selectedStock);
            const fmtProgramAbsKrw = (v) => {
              if (v == null || !isFinite(Number(v))) return '-';
              const a = Math.abs(Number(v));
              if (a >= 1e12) return (a / 1e12).toLocaleString('ko-KR', { maximumFractionDigits: 1 }) + '조원';
              if (a >= 1e8) return Math.round(a / 1e8).toLocaleString('ko-KR') + '억원';
              if (a >= 1e4) return Math.round(a / 1e4).toLocaleString('ko-KR') + '만원';
              return Math.round(a).toLocaleString('ko-KR') + '원';
            };
            const programRows = hasProgram ? [
              { label:'매수', color:BUY_FLOW_COLOR, todayAmt:programLatest.buy_amt_krw, todayQty:programLatest.buy_qty, fiveAmt:programTrading.five_day_buy_amt_krw, fiveQty:programTrading.five_day_buy_qty, abs:true },
              { label:'매도', color:SELL_FLOW_COLOR, todayAmt:programLatest.sell_amt_krw, todayQty:programLatest.sell_qty, fiveAmt:programTrading.five_day_sell_amt_krw, fiveQty:programTrading.five_day_sell_qty, abs:true },
              { label:'순매수', color:flowColor(programLatest.net_buy_amt_krw), todayAmt:programLatest.net_buy_amt_krw, todayQty:programLatest.net_buy_qty, fiveAmt:programTrading.five_day_net_buy_amt_krw, fiveQty:programTrading.five_day_net_buy_qty },
            ] : [];
            if (!hasSupply && !hasProgram && !shortData && !showShortPanel) return null;

            const supplyDate = fmtPanelDate(today?.date);
            const programDate = fmtPanelDate(programTrading?.latest_dt);
            const borrowDate = fmtPanelDate(shortData?.borrow_latest_date || shortData?.latest_date);
            const shortDate = fmtPanelDate(shortData?.short_latest_date);
            const shortIsStale = shortDate !== '-' && supplyDate !== '-' && shortDate < supplyDate;
            const cardHeaderStyle = {
              minHeight:'30px',
              marginBottom:'0.34rem',
              display:'flex',
              flexDirection:'column',
              alignItems:'center',
              justifyContent:'flex-start',
              gap:'0.08rem',
            };
            const cardTitleStyle = {
              color:'var(--text-secondary)',
              fontSize:'0.68rem',
              lineHeight:1.1,
              letterSpacing:'0.03em',
            };
            const cardDateStyle = {
              fontSize:'0.58rem',
              lineHeight:1.1,
              color:'rgba(180,83,9,0.9)',
              minHeight:'0.64rem',
            };
            const metricTopStyle = {
              minHeight:'37px',
              display:'flex',
              flexDirection:'column',
              alignItems:'center',
              justifyContent:'flex-start',
            };
            const metricBottomStyle = {
              marginTop:'0.26rem',
              paddingTop:'0.26rem',
              borderTop:'1px solid rgba(15,23,42,0.2)',
              minHeight:'45px',
              display:'flex',
              flexDirection:'column',
              alignItems:'center',
              justifyContent:'flex-start',
            };

            return (
              <div style={{ display:'flex', flexDirection:'column', gap:'0.6rem', minWidth:0, width:'100%' }}>
                <div style={{
                  display:'grid',
                  gridTemplateColumns:isMobile
                    ? '1fr'
                    : hasProgram && showShortPanel
                      ? 'minmax(240px, 1.25fr) minmax(225px, 1.2fr) repeat(2, minmax(180px, 1fr))'
                      : `repeat(${1 + (hasProgram ? 1 : 0) + (showShortPanel ? 2 : 0)}, minmax(170px, 1fr))`,
                  gap:'0.75rem',
                  alignItems:'stretch',
                }}>
                  <div style={{
                    display:'grid',
                    gridTemplateColumns:'repeat(3, minmax(64px, 1fr))',
                    columnGap:'0.75rem',
                    rowGap:0,
                    padding:'0.55rem 0.7rem',
                    borderRadius:'10px',
                    background:'rgba(15,23,42,0.02)',
                    border:'1px solid rgba(15,23,42,0.2)',
                    minWidth:0,
                    alignContent:'start',
                  }}>
                  <div style={{ ...cardHeaderStyle, gridColumn:'1 / -1' }}>
                    <p style={cardTitleStyle}>외국인/기관/개인</p>
                    <p style={cardDateStyle}>기준 {supplyDate}</p>
                  </div>
                  {supplyData.map(({lbl,val1,amt1,val5,amt5}) => (
                    <div key={lbl} style={{ textAlign:'center', minWidth:0 }}>
                      <p style={{ color:'var(--text-secondary)', fontSize:'0.68rem', marginBottom:'0.18rem', letterSpacing:'0.03em' }}>
                        {lbl}
                      </p>
                      <div style={metricTopStyle}>
                        <p style={{fontSize:'0.6rem',color:'rgba(15,23,42,0.88)',marginBottom:'0.1rem'}}>1일</p>
                        <p style={{ fontWeight:700, fontSize:'0.78rem', color: flowColor(amt1, 0.95) }}>
                          {fmtAmt(amt1) ?? '-'}
                        </p>
                        <p style={{ fontSize:'0.65rem', color: flowColor(val1, 0.8) }}>{fmtQty(val1)}</p>
                      </div>
                      <div style={metricBottomStyle}>
                        <p style={{fontSize:'0.6rem',color:'rgba(15,23,42,0.88)',marginBottom:'0.1rem'}}>5일누적</p>
                        <p style={{ fontWeight:600, fontSize:'0.72rem', color: flowColor(amt5, 0.9) }}>
                          {fmtAmt(amt5) ?? '-'}
                        </p>
                        <p style={{ fontSize:'0.62rem', color: flowColor(val5, 0.7) }}>{fmtQty(val5)}</p>
                      </div>
                    </div>
                  ))}
                  </div>

                  {hasProgram && (
                      <div style={{
                        textAlign:'center',
                        padding:'0.55rem 0.7rem',
                        borderRadius:'10px',
                        background:'rgba(15,23,42,0.02)',
                        border:'1px solid rgba(15,23,42,0.2)',
                        minWidth:0,
                      }}>
                        <div style={cardHeaderStyle}>
                          <p style={cardTitleStyle}>프로그램</p>
                          <p style={cardDateStyle}>기준 {programDate}{programTrading.history_days ? ` · ${programTrading.history_days}일 보유` : ''}</p>
                        </div>
                        <div style={{display:'grid',gridTemplateColumns:'repeat(3, minmax(58px, 1fr))',gap:'0.85rem',justifyContent:'center',alignItems:'flex-start'}}>
                          {programRows.map((row) => (
                            <div key={row.label} style={{ textAlign:'center', minWidth:0 }}>
                              <p style={{color:'var(--text-secondary)',fontSize:'0.68rem',marginBottom:'0.2rem',letterSpacing:'0.03em'}}>{row.label}</p>
                              <div style={metricTopStyle}>
                                <p style={{fontSize:'0.6rem',color:'rgba(15,23,42,0.88)',marginBottom:'0.1rem'}}>1일</p>
                                <p style={{fontSize:'0.78rem',fontWeight:800,color:row.abs ? row.color : flowColor(row.todayAmt, 0.95),whiteSpace:'nowrap'}}>
                                  {row.abs ? fmtProgramAbsKrw(row.todayAmt) : fmtSignedKrw(row.todayAmt)}
                                </p>
                                <p style={{fontSize:'0.65rem',color:row.abs ? row.color : flowColor(row.todayQty, 0.8),whiteSpace:'nowrap'}}>
                                  {row.abs ? fmtSignedQty(Math.abs(Number(row.todayQty || 0))).replace('+','') : fmtSignedQty(row.todayQty)}
                                </p>
                              </div>
                              <div style={metricBottomStyle}>
                                <p style={{fontSize:'0.6rem',color:'rgba(15,23,42,0.88)',marginBottom:'0.1rem'}}>5일누적</p>
                                <p style={{fontSize:'0.72rem',fontWeight:700,color:row.abs ? row.color : flowColor(row.fiveAmt, 0.9),whiteSpace:'nowrap'}}>
                                  {row.abs ? fmtProgramAbsKrw(row.fiveAmt) : fmtSignedKrw(row.fiveAmt)}
                                </p>
                                <p style={{fontSize:'0.62rem',color:row.abs ? row.color : flowColor(row.fiveQty, 0.7),whiteSpace:'nowrap'}}>
                                  {row.abs ? fmtSignedQty(Math.abs(Number(row.fiveQty || 0))).replace('+','') : fmtSignedQty(row.fiveQty)}
                                </p>
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>
                  )}

                  {showShortPanel && (() => {
                    const data = shortData || {};
                    const fmtBal = (v) => {
                      if(!v) return '-';
                      if(v >= 100000000) return (v/100000000).toFixed(1) + '억주';
                      if(v >= 10000000)  return (v/10000000).toFixed(1)  + '천만주';
                      if(v >= 10000)     return (v/10000).toFixed(1)     + '만주';
                      return Math.round(v).toLocaleString('ko-KR') + '주';
                    };
                    const borrowLights = [
                      {label:'금일', val:data.today, sig:data.today_signal},
                      {label:'5일평균', val:data.avg5, sig:data.week_signal},
                    ];
                    const shortLights = [
                      {label:'금일', val:data.short_today, amt:data.short_amt_today, ratio:data.short_ratio, amtRatio:data.short_amount_ratio, sig:data.short_today_signal},
                      {label:'5일평균', val:data.short_avg5, amt:data.short_amt_avg5, ratio:data.short_ratio_5d, amtRatio:data.short_amount_ratio_5d, sig:data.short_week_signal},
                    ];
                    const signalColor = (sig) => sig === 'green' ? '#15803d' : sig === 'red' ? '#dc2626' : '#334155';
                    return (
                      <>
                        <div style={{
                          textAlign:'center',
                          padding:'0.55rem 0.7rem',
                          borderRadius:'10px',
                          background:'rgba(15,23,42,0.02)',
                          border:'1px solid rgba(15,23,42,0.2)',
                          minWidth:0,
                        }}>
                          <div style={cardHeaderStyle}>
                            <p style={cardTitleStyle}>대차잔고</p>
                            <p style={cardDateStyle}>기준 {shortData ? borrowDate : '수집 중'}</p>
                          </div>
                          <div style={{display:'grid',gridTemplateColumns:'repeat(2, minmax(56px, 1fr))',gap:'5px'}}>
                            {borrowLights.map(({label,val,sig})=>{
                              const color = signalColor(sig);
                              return (
                                <div key={label} style={{display:'flex',flexDirection:'column',alignItems:'center',
                                  padding:'4px 7px',borderRadius:'5px',minWidth:'56px',height:'104px',boxSizing:'border-box',
                                  background:`${color}12`,border:`1px solid ${color}35`}}>
                                  <span style={{fontSize:'0.58rem',color:'rgba(15,23,42,0.88)',marginBottom:'1px'}}>{label}</span>
                                  <div style={metricTopStyle}>
                                    <span style={{fontSize:'0.88rem',fontWeight:700,color,lineHeight:1.1}}>{sig==='green'?'▼':sig==='red'?'▲':'-'}</span>
                                    <span style={{fontSize:'0.65rem',color:'rgba(15,23,42,0.88)',marginTop:'2px',fontWeight:500}}>
                                      {fmtBal(val)}
                                    </span>
                                  </div>
                                </div>
                              );
                            })}
                          </div>
                          <p style={{fontSize:'0.54rem',lineHeight:1.35,color:'rgba(15,23,42,0.88)',margin:'6px 0 0'}}>
                            빌린 뒤 아직 상환되지 않은 주식 수
                          </p>
                        </div>

                        <div style={{
                          textAlign:'center',
                          padding:'0.55rem 0.7rem',
                          borderRadius:'10px',
                          background:'rgba(15,23,42,0.02)',
                          border:'1px solid rgba(15,23,42,0.2)',
                          minWidth:0,
                        }}>
                          <div style={cardHeaderStyle}>
                            <p style={cardTitleStyle}>공매도</p>
                            <p style={{...cardDateStyle,color:shortIsStale?'#b45309':cardDateStyle.color}}>
                              기준 {shortData ? `${shortDate}${shortIsStale ? ' · 수집지연' : ''}` : '수집 중'}
                            </p>
                          </div>
                          <div style={{display:'grid',gridTemplateColumns:'repeat(2, minmax(56px, 1fr))',gap:'5px'}}>
                            {shortLights.map(({label,val,amt,ratio,amtRatio,sig})=>{
                              const color = signalColor(sig);
                              return (
                                <div key={label} style={{display:'flex',flexDirection:'column',alignItems:'center',
                                  padding:'4px 7px',borderRadius:'5px',minWidth:'56px',height:'104px',boxSizing:'border-box',
                                  background:`${color}12`,border:`1px solid ${color}35`}}>
                                  <span style={{fontSize:'0.58rem',color:'rgba(15,23,42,0.88)',marginBottom:'1px'}}>{label}</span>
                                  <div style={{...metricTopStyle,minHeight:'66px'}}>
                                    <span style={{fontSize:'0.88rem',fontWeight:700,color,lineHeight:1.1}}>{sig==='green'?'▼':sig==='red'?'▲':'-'}</span>
                                    <span style={{fontSize:'0.66rem',color:'rgba(15,23,42,0.88)',marginTop:'2px',fontWeight:700}}>{fmtBal(val)}</span>
                                    <span style={{fontSize:'0.57rem',color:'rgba(15,23,42,0.88)',marginTop:'1px'}}>{amt != null ? fmtProgramAbsKrw(amt) : '-'}</span>
                                    <span style={{fontSize:'0.55rem',color:'rgba(15,23,42,0.88)',marginTop:'2px'}}>
                                      거래량 {ratio != null ? `${Number(ratio).toFixed(2)}%` : '-'}
                                    </span>
                                    <span style={{fontSize:'0.53rem',color:'rgba(15,23,42,0.88)'}}>
                                      대금 {amtRatio != null ? `${Number(amtRatio).toFixed(2)}%` : '-'}
                                    </span>
                                  </div>
                                </div>
                              );
                            })}
                          </div>
                          <p style={{fontSize:'0.54rem',lineHeight:1.35,color:'rgba(15,23,42,0.88)',margin:'6px 0 0'}}>
                            실제 공매도 체결 · KIS · 전체 거래량/거래대금 대비
                          </p>
                        </div>
                      </>
                    );
                  })()}
                </div>
              </div>
            );
          })()}

          {/* ── 체결강도 + 매수/매도 비율 (나무 플러그 API) ── */}
          {execData?.cttr != null && (() => {
            const cttr = Number(execData.cttr);
            const bid  = Number(execData.bidrate ?? 0);
            const ask  = Number(execData.askrate ?? 0);
            const cttrColor = cttr >= 120 ? '#dc2626'
              : cttr >= 100 ? '#c2410c'
              : cttr >= 80  ? '#a16207'
              : '#2563eb';
            const cttrBg = cttr >= 100 ? 'rgba(220,38,38,0.08)' : 'rgba(37,99,235,0.08)';
            const bidW = Math.round((bid / (bid + ask + 0.001)) * 100);
            const askW = 100 - bidW;
            return (
              <>
                <div style={{ width:'1px', alignSelf:'stretch', background:'rgba(15,23,42,0.1)', margin:'0 0.3rem' }} />
                <div style={{ display:'flex', flexDirection:'column', gap:'0.4rem', minWidth:'118px', justifyContent:'center' }}>
                  <div style={{ display:'flex', alignItems:'center', gap:'0.5rem' }}>
                    <span style={{ fontSize:'0.6rem', color:'rgba(15,23,42,0.88)', whiteSpace:'nowrap' }}>체결강도</span>
                    <span style={{
                      fontSize:'0.9rem', fontWeight:800, color: cttrColor,
                      background: cttrBg, padding:'0.06rem 0.45rem',
                      borderRadius:'6px', border:`1px solid ${cttrColor}30`
                    }}>{cttr.toFixed(1)}%</span>
                  </div>
                  <div title={`매수 ${bid.toFixed(1)}% / 매도 ${ask.toFixed(1)}%`}>
                    <div style={{ display:'flex', justifyContent:'space-between', fontSize:'0.6rem', marginBottom:'3px' }}>
                      <span style={{ color:'rgba(220,38,38,0.9)', fontWeight:600 }}>매수 {bid.toFixed(1)}%</span>
                      <span style={{ color:'rgba(37,99,235,0.9)', fontWeight:600 }}>매도 {ask.toFixed(1)}%</span>
                    </div>
                    <div style={{ height:'6px', borderRadius:'3px', background:'rgba(15,23,42,0.07)', overflow:'hidden', display:'flex' }}>
                      <div style={{ width:`${bidW}%`, background:'linear-gradient(90deg,#dc2626,#c2410c)', transition:'width 0.6s ease' }} />
                      <div style={{ width:`${askW}%`, background:'linear-gradient(90deg,#2563eb,#4f46e5)', transition:'width 0.6s ease' }} />
                    </div>
                  </div>
                  {execData.time && (
                    <span style={{ fontSize:'0.55rem', color:'rgba(15,23,42,0.88)', textAlign:'right' }}>기준 {execData.time}</span>
                  )}
                </div>
              </>
            );
          })()}
        </header>

        {/* ── 데이터 신뢰도 배지 ───────────────────────────────────────── */}
        {dataQuality && (() => {
          const gradeIcon = { A:'🟢', B:'🔵', 'B+':'🟢', C:'🟡', D:'⚫' }[dataQuality.grade] || '⚫';
          const tierIcon  = { A:'🟢', B:'🟢', C:'🟡', D:'🔴' }[dataQuality.open_tier] || '⚫';
          const statusColor = {
            confirmed: '#047857', ok: '#374151', ambiguous: '#b45309',
            missing: '#dc2626', partial: '#b45309', na: '#4b5563', warning: '#dc2626',
            section_header: 'rgba(15,23,42,0.2)',
          };
          const statusBg = {
            confirmed: 'rgba(5,150,105,0.06)', ambiguous: 'rgba(217,119,6,0.10)',
            missing: 'rgba(220,38,38,0.08)', ok: 'transparent', na: 'transparent',
            partial: 'rgba(217,119,6,0.06)', warning: 'rgba(220,38,38,0.06)',
            section_header: 'rgba(15,23,42,0.03)',
          };
          // OPEN 신뢰등급 배경색
          const tierBg = {A:'rgba(5,150,105,0.08)', B:'rgba(22,163,74,0.08)',
                          C:'rgba(217,119,6,0.08)', D:'rgba(220,38,38,0.08)'};
          // 소스 뱃지 색상
          const srcColor = (s) => {
            if (!s) return '#4b5563';
            if (s.includes('Naver') && s.includes('FnGuide') && s.includes('Seibro')) return '#7c3aed'; // 4중
            if (s.includes('Naver') && s.includes('FnGuide')) return '#2563eb'; // 3중(Naver+FnGuide)
            if (s.includes('Naver') && s.includes('Seibro')) return '#7c3aed';  // 3중(Naver+Seibro)
            if (s.includes('Seibro')) return '#8b5cf6'; // Seibro 포함
            if (s.includes('Naver')) return '#0891b2';  // DART+Naver 2중
            if (s.includes('DART단독')) return '#dc2626';
            if (s.includes('DART 내부')) return '#4f46e5';
            if (s.includes('FnGuide')) return '#374151'; // DART+FnGuide
            if (s.includes('2중')) return '#374151';
            return '#4b5563';
          };
          // 항목 수 집계
          const confirmedItems = dataQuality.items.filter(i => i.status === 'confirmed').length;
          const ambiguousItems = dataQuality.items.filter(i => i.status === 'ambiguous').length;
          return (
            <div className="glass-panel" style={{ padding:'0.75rem 1.1rem', border: `1px solid ${dataQuality.grade_color}33` }}>
              {/* 헤더 행 */}
              <div style={{ display:'flex', alignItems:'center', gap:'0.75rem', cursor:'pointer' }}
                   onClick={() => setDqExpanded(p => !p)}>
                {/* 등급 배지 — 이 카드 전체(현금흐름+재무제표 교차검증)의 종합등급 */}
                <div title="이 종목의 현금흐름·재무제표 교차검증(DART+FnGuide+Naver+Seibro) 종합등급. 시가총액과는 무관합니다."
                     style={{ display:'flex', alignItems:'center', gap:'0.4rem',
                              padding:'0.25rem 0.75rem', borderRadius:'20px',
                              background: `${dataQuality.grade_color}18`,
                              border: `1px solid ${dataQuality.grade_color}55`, flexShrink:0, cursor:'help' }}>
                  <span style={{ fontSize:'0.9rem' }}>{gradeIcon}</span>
                  <span style={{ fontSize:'0.75rem', fontWeight:700, color: dataQuality.grade_color }}>
                    {dataQuality.grade} — {dataQuality.grade_label}
                  </span>
                </div>
                {/* 항목 수 요약 + 투자신뢰등급 */}
                <div style={{ display:'flex', gap:'0.4rem', flexShrink:0, alignItems:'center' }}>
                  {confirmedItems > 0 && (
                    <span title="교차검증 통과(CONFIRMED) 항목 수 — 위 등급 산정에 쓰인 세부 항목 중 확인된 것"
                      style={{ fontSize:'0.68rem', padding:'0.1rem 0.45rem', borderRadius:'10px',
                                   background:'rgba(5,150,105,0.12)', color:'#047857', fontWeight:600, cursor:'help' }}>
                      ✅ {confirmedItems}
                    </span>
                  )}
                  {ambiguousItems > 0 && (
                    <span title={'소스 간 불일치(재확인 필요) 항목: ' +
                        dataQuality.items.filter(i => i.status === 'ambiguous').map(i => i.field).join(', ')}
                      style={{ fontSize:'0.68rem', padding:'0.1rem 0.45rem', borderRadius:'10px',
                                   background:'rgba(217,119,6,0.15)', color:'#b45309', fontWeight:600, cursor:'help' }}>
                      ⚠️ {ambiguousItems}
                    </span>
                  )}
                  {/* OPEN 신뢰등급 배지 — 데이터 품질이 아니라 시가총액 기준 투자등급(별개 지표) */}
                  {dataQuality.open_tier && (
                    <span title="시가총액 기준 투자등급(A~D) — 위 데이터검증 등급과는 무관한 별개 지표입니다. 시총이 작을수록 D에 가까워집니다."
                      style={{ fontSize:'0.67rem', padding:'0.1rem 0.5rem', borderRadius:'10px',
                                   background: tierBg[dataQuality.open_tier] || 'rgba(107,114,128,0.1)',
                                   color: dataQuality.open_tier_color || '#374151',
                                   border:`1px solid ${dataQuality.open_tier_color || '#374151'}44`,
                                   fontWeight:700, cursor:'help' }}>
                      {tierIcon} 시총등급 {dataQuality.open_tier}
                    </span>
                  )}
                  {/* 4중 검증 OK% */}
                  {dataQuality.q4way_total > 0 && (
                    <span title="최근 분기 4중 교차검증(DART+FnGuide+Naver+자체정합성) 통과율"
                      style={{ fontSize:'0.67rem', padding:'0.1rem 0.5rem', borderRadius:'10px',
                                   background: dataQuality.q4way_ok_pct >= 70
                                     ? 'rgba(5,150,105,0.10)' : 'rgba(217,119,6,0.10)',
                                   color: dataQuality.q4way_ok_pct >= 70 ? '#047857' : '#b45309',
                                   fontWeight:600, cursor:'help' }}>
                      분기4중검증 {dataQuality.q4way_ok_pct}%
                    </span>
                  )}
                </div>
                {/* 설명 */}
                <span style={{ fontSize:'0.75rem', color:'var(--text-secondary)', flex:1 }}>
                  {dataQuality.grade_desc}
                  {dataQuality.val_year_min && (
                    <span style={{ marginLeft:'0.5rem', opacity:0.6 }}>
                      {dataQuality.val_year_min === dataQuality.val_year_max
                        ? `(검증기간: ${dataQuality.val_year_min}년)`
                        : `(검증기간: ${dataQuality.val_year_min}~${dataQuality.val_year_max}년, ${dataQuality.val_years?.length || 0}개년)`}
                    </span>
                  )}
                </span>
                {/* 펼치기 버튼 */}
                <span style={{ fontSize:'0.7rem', color:'var(--text-secondary)', flexShrink:0 }}>
                  {dqExpanded ? '▲ 접기' : '▼ 상세보기'}
                </span>
              </div>

              {/* ⚠️ 재확인 필요 항목 — 호버 툴팁만으로는 안 보인다는 지적이 있어 상시 노출 */}
              {ambiguousItems > 0 && (
                <div style={{ marginTop:'0.4rem', fontSize:'0.68rem', color:'#b45309', lineHeight:1.5 }}>
                  ⚠️ 재확인 필요: {dataQuality.items
                    .filter(i => i.status === 'ambiguous')
                    .map(i => `${i.field}(${i.label.replace(/^⚠️\s*/, '')})`)
                    .join(', ')}
                  {!dqExpanded && (
                    <span style={{ opacity:0.7 }}> — '▼ 상세보기'에서 연도별 위치 확인 가능</span>
                  )}
                </div>
              )}

              {/* 연도×항목 매트릭스 (펼쳤을 때) */}
              {dqExpanded && (() => {
                const matYears = dataQuality.matrix_years || [];
                const matData  = dataQuality.matrix_data  || [];
                const lockedYrs = new Set(dataQuality.locked_years || []);

                // 셀 상태별 스타일
                const cellMeta = {
                  V3:   { icon:'✅', color:'#047857', bg:'rgba(5,150,105,0.12)', tip:'DART+FnGuide+Naver 3중 검증' },
                  V2:   { icon:'✔',  color:'#2563eb', bg:'rgba(37,99,235,0.10)', tip:'DART+FnGuide 2중 검증' },
                  V1:   { icon:'◎',  color:'#334155', bg:'rgba(100,116,139,0.08)', tip:'DART 단독 수집' },
                  CALC: { icon:'~',  color:'#b45309', bg:'rgba(217,119,6,0.09)',  tip:'Q4 역산/파생값' },
                  MISS: { icon:'—',  color:'rgba(15,23,42,0.88)', bg:'transparent', tip:'미수집' },
                  WARN: { icon:'⚠',  color:'#c2410c', bg:'rgba(234,88,12,0.10)', tip:'소스 간 불일치 — 재확인 필요' },
                };
                const cm = (s) => cellMeta[s] || cellMeta.MISS;

                const groups = [...new Set(matData.map(r => r.group))];

                return (
                  <div style={{ marginTop:'0.75rem', borderTop:'1px solid rgba(15,23,42,0.2)', paddingTop:'0.65rem' }}>
                    {/* CFS/OFS 배지 */}
                    <div style={{ display:'flex', gap:'0.4rem', marginBottom:'0.55rem', flexWrap:'wrap', alignItems:'center' }}>
                      <span style={{ fontSize:'0.65rem', color:'rgba(15,23,42,0.88)' }}>데이터 구성:</span>
                      {(dataQuality.cfs_years?.length > 0) && (
                        <span style={{ fontSize:'0.63rem', padding:'0.08rem 0.45rem', borderRadius:'6px', background:'rgba(5,150,105,0.12)', color:'#047857', border:'1px solid rgba(5,150,105,0.25)' }}>
                          연결(CFS) {dataQuality.cfs_years.length}개년
                        </span>
                      )}
                      {(dataQuality.ofs_fin_years > 0) && (
                        <span style={{ fontSize:'0.63rem', padding:'0.08rem 0.45rem', borderRadius:'6px', background:'rgba(79,70,229,0.12)', color:'#4f46e5', border:'1px solid rgba(79,70,229,0.25)' }}>
                          별도(OFS) {dataQuality.ofs_fin_years}개년
                        </span>
                      )}
                      {(lockedYrs.size > 0) && (
                        <span style={{ fontSize:'0.63rem', padding:'0.08rem 0.45rem', borderRadius:'6px', background:'rgba(217,119,6,0.10)', color:'#b45309', border:'1px solid rgba(217,119,6,0.25)' }}>
                          🔒 잠금 {[...lockedYrs].sort().join(', ')}
                        </span>
                      )}
                    </div>

                    {/* 매트릭스 테이블 */}
                    {matData.length > 0 ? (
                      <div style={{ overflowX:'auto' }}>
                        <table style={{ borderCollapse:'collapse', fontSize:'0.68rem', minWidth:'520px' }}>
                          <thead>
                            <tr>
                              <th style={{ width:'80px', textAlign:'left', padding:'0.2rem 0.4rem 0.4rem 0', color:'rgba(15,23,42,0.88)', fontWeight:600, fontSize:'0.62rem' }}>항목</th>
                              {matYears.map(yr => (
                                <th key={yr} style={{
                                  width:'56px', textAlign:'center', padding:'0.2rem 0.2rem 0.4rem',
                                  color: lockedYrs.has(yr) ? '#b45309' : 'rgba(15,23,42,0.88)',
                                  fontWeight: lockedYrs.has(yr) ? 700 : 600, fontSize:'0.62rem',
                                }}>
                                  {yr}{lockedYrs.has(yr) ? '🔒' : ''}
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {groups.map(grp => {
                              const rows = matData.filter(r => r.group === grp);
                              return rows.map((row, ri) => (
                                <tr key={row.key} style={{ borderTop: ri === 0 ? '1px solid rgba(15,23,42,0.2)' : '1px solid rgba(15,23,42,0.04)' }}>
                                  {ri === 0 && (
                                    <td rowSpan={rows.length} style={{
                                      padding:'0.15rem 0.4rem 0.15rem 0',
                                      verticalAlign:'middle', textAlign:'left',
                                      fontSize:'0.58rem', fontWeight:700, letterSpacing:'0.06em',
                                      color:'rgba(15,23,42,0.88)', textTransform:'uppercase',
                                      writingMode:'vertical-rl', textOrientation:'upright',
                                      width:'18px', paddingRight:'0.25rem',
                                      borderRight:'1px solid rgba(15,23,42,0.2)',
                                    }}>
                                      {grp}
                                    </td>
                                  )}
                                  <td style={{ padding:'0.22rem 0.4rem', color:'rgba(15,23,42,0.88)', whiteSpace:'nowrap', minWidth:'52px' }}>
                                    {row.label}
                                  </td>
                                  {matYears.map(yr => {
                                    const cell = row.cells?.[yr] || row.cells?.[String(yr)] || { s:'MISS' };
                                    const m = cm(cell.s);
                                    return (
                                      <td key={yr} title={`${row.label} ${yr}년: ${m.tip}${cell.src ? ` (${cell.src})` : ''}`}
                                        style={{
                                          textAlign:'center', padding:'0.18rem 0.15rem',
                                          background: m.bg,
                                          borderLeft:'1px solid rgba(15,23,42,0.2)',
                                        }}>
                                        <div style={{ color: m.color, fontSize:'0.72rem', lineHeight:1, fontWeight: cell.s === 'MISS' ? 400 : 700 }}>
                                          {m.icon}
                                        </div>
                                        {cell.src && cell.s !== 'MISS' && (
                                          <div style={{ fontSize:'0.52rem', color:'rgba(15,23,42,0.88)', marginTop:'0.1rem', lineHeight:1 }}>
                                            {cell.src}
                                          </div>
                                        )}
                                      </td>
                                    );
                                  })}
                                </tr>
                              ));
                            })}
                          </tbody>
                        </table>
                      </div>
                    ) : (
                      <div style={{ fontSize:'0.73rem', color:'rgba(15,23,42,0.88)', padding:'0.5rem 0' }}>매트릭스 데이터 없음 (API 업데이트 필요)</div>
                    )}

                    {/* 범례 */}
                    <div style={{ marginTop:'0.6rem', display:'flex', gap:'0.55rem', flexWrap:'wrap', fontSize:'0.62rem', color:'rgba(15,23,42,0.88)' }}>
                      {Object.entries(cellMeta).map(([k, v]) => (
                        <span key={k} title={v.tip}>
                          <span style={{ color: v.color, fontWeight:700 }}>{v.icon}</span> {k}
                          <span style={{ marginLeft:'0.15rem', opacity:0.7 }}>= {v.tip.split(' ')[0]}</span>
                        </span>
                      ))}
                    </div>

                    {/* 최근 보정 로그 (접어두기) */}
                    {!!(dataQuality.recent_fixes?.length) && (
                      <div style={{ marginTop:'0.55rem', padding:'0.4rem 0.55rem', border:'1px solid rgba(37,99,235,0.2)', borderRadius:'7px', background:'rgba(37,99,235,0.04)' }}>
                        <div style={{ fontSize:'0.62rem', color:'rgba(15,23,42,0.88)', marginBottom:'0.18rem', fontWeight:700 }}>최근 자동 보정</div>
                        {dataQuality.recent_fixes.slice(0, 3).map((f, i) => (
                          <div key={i} style={{ fontSize:'0.65rem', color:'rgba(15,23,42,0.88)', lineHeight:1.4 }}>
                            • {f.ts?.slice(0, 16)} · {f.target} · {f.reason}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })()}
            </div>
          );
        })()}

        {/* 결정 D11(2026-10-07): DART 원문 단위 의심 기간 표시 — 외부 대조 불가, 백테스트 입력에서는 제외됨 */}
        {revenueMix?.unit_suspect && (
          <div style={{ padding:'0.45rem 0.8rem', borderRadius:'8px', background:'rgba(220,38,38,0.08)', border:'1px solid rgba(220,38,38,0.35)', fontSize:'0.72rem', color:'#b91c1c' }}>
            ⚠ 단위 의심 — 일부 기간 재무값이 DART 원문 자체에서 1,000배(또는 100만 배)로 공시된 것으로 보입니다. 외부(FnGuide) 대조가 안 되는 기간이라 값을 고치지 않았고 백테스트 입력에서는 제외합니다. 해당 기간: {String(revenueMix.unit_suspect).replace(/^.*?:\s*/, '')}
          </div>
        )}
        {/* 재무 지표 + 52주 고저가 + RS + 수출입 신호등 (9칸) */}
        <div style={{ display:'grid', gridTemplateColumns:'repeat(9,1fr)', gap:'0.75rem' }}>
          {[
            { label:'매출액',   val: formatWon(viewSummStats?.revenue) },
            { label:'영업이익', val: formatWon(viewSummStats?.operating_profit) },
            { label:'순이익',   val: formatWon(viewSummStats?.net_income) },
            { label:'OPM',     val: viewSummStats?.opm != null ? Number(viewSummStats.opm).toFixed(1)+'%' : '-' },
            { label:'거래량 비율', val: viewSummStats?.volume_ratio_20d != null ? `${fmtFloat(viewSummStats.volume_ratio_20d, 2)}배` : '-',
              sub: (viewSummStats?.latest_volume && viewSummStats?.avg_volume_20d) ? `당일 ${fmtNum(viewSummStats.latest_volume)} / 20일평균 ${fmtNum(viewSummStats.avg_volume_20d)}` : '당일/20일평균' },
            { label:'52주 최고가', val: viewSummStats?.high52 != null ? fmtKrw(viewSummStats.high52) : '-',
              sub: viewSummStats?.high52 && latestClose ? `현재 ${((latestClose/viewSummStats.high52-1)*100).toFixed(1)}%` : '',
              color: viewSummStats?.high52 && latestClose && latestClose >= viewSummStats.high52 * 0.95 ? '#15803d' : '#dc2626' },
            { label:'52주 최저가', val: viewSummStats?.low52 != null ? fmtKrw(viewSummStats.low52) : '-',
              sub: viewSummStats?.low52 && latestClose ? `현재 +${((latestClose/viewSummStats.low52-1)*100).toFixed(1)}%` : '',
              color:'#b45309' },
            // 종합 RS(전 종목 대비 12M 초과수익 퍼센타일, 0~100) — 종합 RS 페이지(routes/stock_analysis_rs.py)와 동일 산식, 대시보드 캐시 재사용.
            // _saState.current 로 읽는다: 이 컴포넌트는 안정화 패턴(useState(() => function StockAnalysis(){...}))이라
            // 최초 생성 시 클로저가 고정돼 App 상태(stockRs)를 직접 참조하면 값이 절대 갱신되지 않는다(다른 stock* 필드들과 동일한 이유).
            { label:'RS (종합)', val: _saState.current.stockRs?.rs != null ? Number(_saState.current.stockRs.rs).toFixed(0) : '-',
              sub: _saState.current.stockRs ? `1M ${Number(_saState.current.stockRs.rs_1m||0).toFixed(0)} · 3M ${Number(_saState.current.stockRs.rs_3m||0).toFixed(0)} · 6M ${Number(_saState.current.stockRs.rs_6m||0).toFixed(0)}` : (isKrStockCode(_saState.current.selectedStock) ? '조회 중...' : '국내 종목만 제공'),
              color: _saState.current.stockRs?.rs != null ? (_saState.current.stockRs.rs >= 80 ? '#15803d' : _saState.current.stockRs.rs >= 50 ? '#b45309' : '#dc2626') : 'inherit' },
            // 수출 신호등(2026-11-29 신규) — hs_trade_lab의 HS코드 매핑 기반 수출 YoY. exact/provisional HS 매핑된
            // 기업만 값이 뜨고, 매핑이 없으면(비제조업·HS 추적 대상 아님 등) "HS 매핑 없음"으로 표시(0으로 보여주지 않음).
            // 2026-11-29(사용자 지적): 이 기업이 "수입"하는 원재료·장비까지 섞으면 실제로 만들지 않는 품목의 수치가
            // 그 기업 수출 실적처럼 보일 수 있어(예: 반도체회사가 수입하는 장비 증가를 수출 증가로 오인) 수출(export)
            // 매핑만 집계한다. 수입 매핑은 있지만 수출 매핑이 없으면 "수출 매핑 없음"으로 구분해서 표시(수입 건수만 참고 표기).
            (() => {
              const es = _saState.current.stockExportSignal;
              const SIG_LABEL = { green:'🟢 증가', yellow:'🟡 보합', red:'🔴 감소', insufficient_data:'데이터 부족' };
              const SIG_COLOR = { green:'#15803d', yellow:'#b45309', red:'#dc2626', insufficient_data:'inherit' };
              if (!isKrStockCode(_saState.current.selectedStock)) {
                return { label:'수출 신호', val:'-', sub:'국내 종목만 제공' };
              }
              if (es === undefined) return { label:'수출 신호', val:'조회 중...' };
              if (es === false) return { label:'수출 신호', val:'-', sub:'HS 매핑 없음' };
              const importN = es.imports_for_reference?.length || 0;
              if (!es.export_mapping_exists) {
                return { label:'수출 신호', val:'-', sub: importN ? `수출 매핑 없음(수입 품목 ${importN}건은 참고용)` : 'HS 매핑 없음' };
              }
              return {
                label:'수출 신호',
                val: SIG_LABEL[es.signal] || '데이터 부족',
                sub: `${es.representative_sector_name || es.stock_name} · YoY ${es.yoy_growth_pct != null ? (es.yoy_growth_pct>0?'+':'')+es.yoy_growth_pct.toFixed(1)+'%' : '-'} · 수출품목 ${es.summary?.green||0}🟢/${es.summary?.yellow||0}🟡/${es.summary?.red||0}🔴${importN ? ` (수입 ${importN}건 별도)` : ''}`,
                color: SIG_COLOR[es.signal] || 'inherit',
                onClick: () => _saState.current.setExportBreakdownOpen((o) => !o),
              };
            })(),
          ].map(({label,val,sub,color,onClick}) => (
            <div key={label} className="glass-panel" onClick={onClick}
              style={{ padding:'0.9rem 1rem', cursor: onClick ? 'pointer' : undefined }}
              title={onClick ? '클릭하면 품목별 수출 신호를 펼칩니다' : undefined}>
              <p style={{ fontSize:'0.75rem', color:'var(--text-secondary)', marginBottom:'0.3rem' }}>{label}{onClick ? (_saState.current.exportBreakdownOpen ? ' ▲' : ' ▼') : ''}</p>
              <h3 style={{ fontSize:'1rem', color: color||'inherit' }}>{val || '-'}</h3>
              {sub && <p style={{ fontSize:'0.65rem', color:'var(--text-secondary)', marginTop:'0.2rem' }}>{sub}</p>}
            </div>
          ))}
        </div>
        {_saState.current.exportBreakdownOpen && _saState.current.stockExportSignal?.products?.length > 0 && (
          <div className="glass-panel" style={{ padding:'0.9rem 1rem', overflowX:'auto' }}>
            <p style={{ fontSize:'0.75rem', color:'var(--text-secondary)', marginBottom:'0.5rem' }}>
              품목별 수출 신호 (최근 3개월 평균 vs 전년 동기 · ±15% 기준 · 수출 매핑만 집계)
            </p>
            <table style={{ width:'100%', fontSize:'0.75rem', borderCollapse:'collapse' }}>
              <thead>
                <tr style={{ textAlign:'left', color:'var(--text-secondary)' }}>
                  <th style={{ padding:'0.25rem 0.5rem' }}>HS코드</th>
                  <th style={{ padding:'0.25rem 0.5rem' }}>품목</th>
                  <th style={{ padding:'0.25rem 0.5rem' }}>구분</th>
                  <th style={{ padding:'0.25rem 0.5rem', textAlign:'right' }}>YoY</th>
                  <th style={{ padding:'0.25rem 0.5rem' }}>신호</th>
                  <th style={{ padding:'0.25rem 0.5rem' }}>매핑</th>
                </tr>
              </thead>
              <tbody>
                {_saState.current.stockExportSignal.products.map((pr) => {
                  const lab = { green:'🟢 증가', yellow:'🟡 보합', red:'🔴 감소', insufficient_data:'데이터 부족' }[pr.signal] || '데이터 부족';
                  const col = { green:'#15803d', yellow:'#b45309', red:'#dc2626' }[pr.signal] || 'inherit';
                  return (
                    <tr key={`${pr.hs_code}-${pr.sector_name}`} style={{ borderTop:'1px solid var(--border-color, #e5e7eb)' }}>
                      <td style={{ padding:'0.25rem 0.5rem', fontVariantNumeric:'tabular-nums' }}>{pr.hs_code}</td>
                      <td style={{ padding:'0.25rem 0.5rem' }}>{pr.hs_name || '-'}</td>
                      <td style={{ padding:'0.25rem 0.5rem', color:'var(--text-secondary)' }}>{String(pr.sector_name || '').replace(/^\uFEFF/, '')}</td>
                      <td style={{ padding:'0.25rem 0.5rem', textAlign:'right', color: col }}>
                        {pr.yoy_growth_pct != null ? `${pr.yoy_growth_pct > 0 ? '+' : ''}${Number(pr.yoy_growth_pct).toFixed(1)}%` : '-'}
                      </td>
                      <td style={{ padding:'0.25rem 0.5rem', color: col }}>{lab}</td>
                      <td style={{ padding:'0.25rem 0.5rem', color:'var(--text-secondary)' }}>{pr.mapping_status === 'exact' ? '확정' : '잠정'}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* TTM + Forward Valuation */}
        <div style={{ display:'grid', gridTemplateColumns:'repeat(5,1fr)', gap:'0.75rem' }}>
          {[
            { label:'TTM 매출', val: formatWon(ttmStats?.revenue), sub: ttmStats?.period_end ? `${ttmStats.period_start}~${ttmStats.period_end}` : '최근 4개 분기', dim: !ttmStats?.revenue, color:'#0284c7' },
            { label:'TTM 영업이익', val: formatWon(ttmStats?.operating_profit), sub: '공시 분기 합산', dim: !ttmStats?.operating_profit, color:'#047857' },
            { label:'TTM 순이익', val: formatWon(ttmStats?.net_income), sub: '공시 분기 합산', dim: !ttmStats?.net_income, color:'#b45309' },
            { label:'TTM OPM', val: ttmStats?.opm != null ? Number(ttmStats.opm).toFixed(1)+'%' : '-', sub: ttmStats?.available ? 'TTM 영업이익률' : (ttmStats?.message || '최근 4분기 부족'), dim: ttmStats?.opm == null, color:'#2563eb' },
            { label:'Forward PER', val: forwardPer != null ? fmtFloat(forwardPer, 2)+'x' : '-', sub: forwardPerSub, dim: forwardPer == null, color:'#7c3aed' },
          ].map(({label,val,sub,dim,color}) => (
            <div key={label} className="glass-panel" style={{ padding:'0.9rem 1rem' }}>
              <p style={{ fontSize:'0.75rem', color:'var(--text-secondary)', marginBottom:'0.3rem' }}>{label}</p>
              <h3 style={{ fontSize:'1rem', color: dim ? 'var(--text-secondary)' : color }}>{val || '-'}</h3>
              <p style={{ fontSize:'0.65rem', color:'var(--text-secondary)', marginTop:'0.2rem' }}>{sub}</p>
            </div>
          ))}
        </div>

        {/* 밸류에이션: PBR / PER / EPS / BPS / ROE / ROA (6칸) */}
        <div style={{ display:'grid', gridTemplateColumns:'repeat(6,1fr)', gap:'0.75rem' }}>
          {[
            { label:'PBR', val: viewSummStats?.pbr != null ? fmtFloat(viewSummStats.pbr, 2)+'x' : '-',
              sub: viewSummStats?.pbr != null ? (viewSummStats.source||'네이버금융') : (collecting ? '📡 조회 중...' : '자정 업데이트 후 표시'), dim: viewSummStats?.pbr==null, color:'var(--accent-purple)' },
            /* TTM EPS가 적자면 연간 PER로 대체하지 않아 라벨과 값의 기준을 일치시킨다.
                 과거엔 이 조건을 구분 못 하고 무조건 viewSummStats.per(연간 기준 PER)로 대체 표시해서
                 "PER (TTM) 36.9x"처럼 라벨은 TTM인데 실제로는 오래된 연간 흑자 실적 기준 값이 뜨는
                 모순이 있었음(같은 카드의 EPS(원)은 정확히 TTM 적자로 표시되는데 PER만 양수로 보임).
                 TTM 데이터 자체가 없을 때만(신규상장 등 4분기 미충족) 연간값으로 대체. */
            { label:'PER (TTM)', val: ttmStats?.available
                ? (ttmStats.per != null ? fmtFloat(ttmStats.per, 2)+'x' : '-')
                : (viewSummStats?.per != null ? fmtFloat(viewSummStats.per, 2)+'x' : '-'),
              sub: ttmStats?.available
                ? (ttmStats.per != null ? '최근 4분기 EPS 기준' : 'TTM 적자 — PER 산정 불가')
                : (collecting ? '📡 조회 중...' : (viewSummStats?.per==null ? '업데이트 후 표시' : `${viewSummStats.source||'네이버금융'}(연간)`)),
              dim: ttmStats?.available ? ttmStats.per == null : viewSummStats?.per==null, color:'var(--accent-purple)' },
            { label:'EPS (원)', val: (ttmStats?.eps ?? viewSummStats?.trailing_eps ?? viewSummStats?.eps) != null ? fmtNum(ttmStats?.eps ?? viewSummStats?.trailing_eps ?? viewSummStats?.eps)+'원' : '-',
              sub: ttmStats?.eps != null ? 'TTM EPS' : '최근 연간/DB 기준', dim: ttmStats?.eps==null && viewSummStats?.trailing_eps==null && viewSummStats?.eps==null, color:'#047857' },
            { label:'BPS (원)', val: viewSummStats?.bps != null ? fmtNum(viewSummStats.bps)+'원' : '-',
              sub: '최신 연간', dim: viewSummStats?.bps==null, color:'#2563eb' },
            { label:'ROE', val: viewSummStats?.roe != null ? Number(viewSummStats.roe).toFixed(1)+'%' : '-',
              sub: '자기자본이익률', dim: viewSummStats?.roe==null,
              color: viewSummStats?.roe != null ? (viewSummStats.roe >= 15 ? '#15803d' : viewSummStats.roe >= 8 ? '#b45309' : viewSummStats.roe < 0 ? '#dc2626' : 'inherit') : 'inherit' },
            { label:'ROA', val: viewSummStats?.roa != null ? Number(viewSummStats.roa).toFixed(1)+'%' : '-',
              sub: '총자산이익률', dim: viewSummStats?.roa==null,
              color: viewSummStats?.roa != null ? (viewSummStats.roa >= 5 ? '#15803d' : viewSummStats.roa < 0 ? '#dc2626' : 'inherit') : 'inherit' },
          ].map(({label,val,sub,dim,color}) => (
            <div key={label} className="glass-panel" style={{ padding:'0.9rem 1rem' }}>
              <p style={{ fontSize:'0.75rem', color:'var(--text-secondary)', marginBottom:'0.3rem' }}>{label}</p>
              <h3 style={{ fontSize:'1rem', color: dim ? 'var(--text-secondary)' : color }}>{val}</h3>
              <p style={{ fontSize:'0.65rem', color:'var(--text-secondary)', marginTop:'0.2rem' }}>{sub}</p>
            </div>
          ))}
        </div>

        {/* 차트 영역 */}
        <div style={{ display:'flex', flexDirection:'column', gap:'0.75rem' }}>
          {/* 종목 시그널 보드 */}
          <SignalBoard scope="stock" stockCode={selectedStock} key={selectedStock} />

          {/* 추가 시그널 */}
          {isKrStockCode(selectedStock) && extraSignalsLoading && (
            <div style={{ padding:'1rem 1.2rem', background:'var(--surface)', borderRadius:'10px', border:'1px solid var(--border)', color:'var(--text-secondary)', fontSize:'0.85rem', display:'flex', alignItems:'center', gap:'0.5rem' }}>
              <div style={{ width:'12px', height:'12px', borderRadius:'50%', border:'2px solid var(--accent-mint)', borderTopColor:'transparent', animation:'spin 0.8s linear infinite', flexShrink:0 }}/>
              추가 시그널 로딩 중...
            </div>
          )}
          {isKrStockCode(selectedStock) && !extraSignalsLoading && extraSignals && (() => {
            const sigColor = s => s==='green'?'#15803d':s==='red'?'#dc2626':s==='yellow'?'#b45309':'#374151';
            const sigLabelColor = (s, isGrey) => isGrey ? 'var(--text-secondary)' : s==='green'?'#15803d':s==='red'?'#dc2626':s==='yellow'?'#b45309':'var(--text-secondary)';
            const em = extraSignals.employment || {};
            const ex = extraSignals.exports || {};
            const st = extraSignals.sector_trend || {};
            const su = extraSignals.supply || {};
            const er = extraSignals.etf_ratio || {};
            const ei = extraSignals.etf_inclusion || {};
            const fmt억 = v => {
              if (v == null || v === 0) return '-';
              const sign = v < 0 ? '-' : '+';
              const a = Math.abs(v);
              // ⚠️ 2026-08-23: 정수로 반올림하면(예: -0.99억→"-1억") 상단 패널의
              // 백만원 단위 표시("-99백만원")와 동일 데이터인데도 다른 값처럼 보였다.
              // 소수 1자리까지 보존해 두 패널이 서로 검증 가능하게 맞춘다.
              const disp = a >= 10 ? Math.round(a).toLocaleString('ko-KR') : a.toFixed(1);
              return sign + disp + '억';
            };
            const fmtNet = v => v == null ? '-' : (v > 0 ? `+${v.toLocaleString('ko-KR')}명` : `${v.toLocaleString('ko-KR')}명`);
            const etfNoData = !(ei.etf_count > 0 && ei.amt_억);
            const etfRatioNoData = er.diff_1d == null;
            const cards = [
              {
                icon:'👥', title:'고용 트렌드', signal: em.signal, isGrey: !em.signal || em.signal === 'gray',
                label: em.label || '데이터 없음',
                body: (() => {
                  const rows = [];
                  if (em.current_workers != null)
                    rows.push(['현재 인원', em.current_workers.toLocaleString('ko-KR') + '명']);
                  if (em.net_1m != null) {
                    rows.push(['1개월', fmtNet(em.net_1m)]);
                    rows.push(['3개월', fmtNet(em.net_3m)]);
                    rows.push(['6개월', fmtNet(em.net_6m)]);
                  } else if (em.net_1y != null) {
                    rows.push(['1년', fmtNet(em.net_1y)]);
                  }
                  return rows.length ? rows : null;
                })(),
              },
              {
                icon:'🚢', title:'수출/계약', signal: ex.signal, isGrey: !ex.signal || ex.signal === 'gray',
                label: ex.label || '데이터 없음',
                body: (() => {
                  const xp = ex.export;
                  if (!xp && !ex.contracts) return null;
                  const rows = [];
                  if (xp?.trend_desc) rows.push(['수출 추세', xp.trend_desc]);
                  if (xp?.mom_pct != null) rows.push([`MoM (${xp.latest_ym||''})`, (xp.mom_pct>0?'+':'')+xp.mom_pct.toFixed(1)+'%']);
                  if (xp?.hs_items?.length) {
                    xp.hs_items.forEach((h) => {
                      const val = h.flow_type === 'import' ? (h.import_val || 0) : (h.export_val || 0);
                      const flow = h.flow_type === 'import' ? '수입' : '수출';
                      // ⚠️ 2026-08-23: mapping_status가 'exact'(확정)가 아니면(예: 'provisional' 잠정)
                      // HS코드-기업 매핑 자체가 확정된 게 아니므로 이를 표시하지 않으면 확정된 것처럼 오인됨.
                      const mapNote = h.mapping_status && h.mapping_status !== 'exact' ? ` · 매핑 ${h.mapping_status}(잠정)` : '';
                      rows.push([`HS ${h.hs_code} (${flow})`, `${h.hs_name} · ${fmt억(val)}${mapNote}`]);
                    });
                  }
                  if (xp?.shared_stocks?.length) {
                    const names = xp.shared_stocks.slice(0,2).map(s=>s.name);
                    const extra = (xp.shared_hs_cnt||0) > xp.shared_stocks.length ? ` 외 ${(xp.shared_hs_cnt||0)-xp.shared_stocks.length}개사` : '';
                    rows.push(['△ 공동', names.join(', ') + extra]);
                  }
                  rows.push(['계약', ex.contracts ? `${ex.contracts.count}건` : '공시 없음']);
                  return rows.length ? rows : null;
                })(),
              },
              {
                icon:'🏭', title:'섹터 트렌드', signal: st.signal_5d || 'gray', isGrey: !st.signal_5d,
                label: st.label || st.sector_key || '데이터 없음',
                body: (st.chg_5d != null || st.chg_10d != null || st.chg_30d != null) ? [
                  // sector_large(예: 정보기술)는 넓은 분류라 세부업종(sector_mid, 예: 반도체)을 함께 표시 —
                  // 트렌드 평균 계산 자체는 sector_large 기준(신뢰도 확보)을 그대로 유지, 표시만 보강.
                  ...(st.sector_mid && st.sector_mid !== st.label ? [['업종(세부)', st.sector_mid]] : []),
                  ['5일', st.chg_5d  != null ? (st.chg_5d >0?'+':'')+st.chg_5d .toFixed(1)+'%' : '-'],
                  ['10일', st.chg_10d != null ? (st.chg_10d>0?'+':'')+st.chg_10d.toFixed(1)+'%' : '-'],
                  ['30일', st.chg_30d != null ? (st.chg_30d>0?'+':'')+st.chg_30d.toFixed(1)+'%' : '-'],
                ] : null,
              },
              {
                icon:'🌊', title:'외국인/기관 수급',
                signal: (() => { const f=su.signal_frn_5d,i=su.signal_inst_5d; if(!f)return'gray'; if(f==='green'&&i==='green')return'green'; if(f==='red'&&i==='red')return'red'; return'yellow'; })(),
                isGrey: !su.signal_frn_5d,
                label: (() => { const f=su.signal_frn_5d,i=su.signal_inst_5d; if(!f)return'수급 데이터'; const ft=f==='green'?'외국인↑':f==='red'?'외국인↓':'외국인→'; const it=i==='green'?'기관↑':i==='red'?'기관↓':'기관→'; return`${ft}/${it}`; })(),
                body: su.frn_amt_5d != null ? [
                  ['외국인 5일',fmt억(su.frn_amt_5d)],['외국인 10일',fmt억(su.frn_amt_10d)],['외국인 30일',fmt억(su.frn_amt_30d)],
                  ['기관 5일',fmt억(su.inst_amt_5d)],['기관 10일',fmt억(su.inst_amt_10d)],['기관 30일',fmt억(su.inst_amt_30d)],
                ] : null,
              },
              {
                icon:'📊', title:'ETF 편입', signal: ei.signal, isGrey: etfNoData,
                label: ei.label || '데이터 없음',
                body: ei.etf_count > 0 ? [
                  ['편입규모', ei.amt_억 ? ei.amt_억.toLocaleString('ko-KR')+'억' : '-'],
                  ['시총대비', `${(ei.ratio||0).toFixed(2)}%`],
                ] : [['ETF 편입 없음', '']],
              },
              {
                icon:'📈', title:'ETF 비중 추이', signal: er.signal, isGrey: etfRatioNoData || etfNoData,
                label: er.label || '데이터 없음',
                body: er.diff_1d != null ? [
                  ['전일대비', (er.diff_1d>=0?'+':'')+er.diff_1d.toFixed(3)+'%p '+(er.diff_1d>=0?'증가':'감소')],
                  ['5일전대비', (er.diff_5d>=0?'+':'')+er.diff_5d.toFixed(3)+'%p '+(er.diff_5d>=0?'증가':'감소')],
                ] : null,
              },
            ];
            return (
              <section className="glass-panel" style={{ overflow:'hidden' }}>
                <div style={{ padding:'0.45rem 1rem', borderBottom:'1px solid var(--glass-border)',
                  fontSize:'0.75rem', fontWeight:600, color:'var(--text-secondary)', display:'flex', alignItems:'center', gap:'0.4rem' }}>
                  <span>🔎</span> 추가 시그널
                </div>
                <div style={{ display:'grid', gridTemplateColumns:'repeat(6,1fr)', gap:'0.5rem', padding:'0.5rem 0.75rem 0.75rem' }}>
                  {cards.map((c, ci) => {
                    const borderColor = c.isGrey ? 'rgba(107,114,128,0.3)' : sigColor(c.signal);
                    const bgBase = c.isGrey
                      ? 'rgba(107,114,128,0.06)'
                      : c.signal === 'green' ? 'rgba(22,163,74,0.06)'
                      : c.signal === 'red'   ? 'rgba(220,38,38,0.06)'
                      : c.signal === 'yellow'? 'rgba(217,119,6,0.05)'
                      : 'rgba(107,114,128,0.04)';
                    return (
                      <div key={ci} style={{
                        padding:'0.75rem 0.9rem',
                        borderRadius:'8px',
                        borderTop: `2px solid ${borderColor}`,
                        border: `1px solid ${c.isGrey ? 'rgba(107,114,128,0.15)' : borderColor+'28'}`,
                        borderTopWidth: '2px',
                        background: bgBase,
                        boxShadow: !c.isGrey && c.signal !== 'gray'
                          ? `inset 0 1px 0 ${borderColor}20`
                          : 'none',
                      }}>
                        <div style={{ display:'flex', alignItems:'center', gap:'0.35rem', marginBottom:'0.3rem' }}>
                          <span style={{ fontSize:'0.95rem', lineHeight:1 }}>{c.icon}</span>
                          <span style={{ fontSize:'0.68rem', fontWeight:700,
                            color: c.isGrey ? '#1e293b' : sigColor(c.signal) }}>
                            {c.title}
                          </span>
                        </div>
                        <p style={{
                          fontSize:'0.72rem',
                          color: sigLabelColor(c.signal, c.isGrey),
                          fontWeight: (!c.isGrey && (c.signal === 'green' || c.signal === 'red')) ? 600 : 400,
                          marginBottom:'0.4rem', lineHeight:1.4,
                        }}>{c.label}</p>
                        {c.body && (
                          <div style={{
                            display:'flex', flexDirection:'column', gap:'0.18rem',
                            opacity: c.isGrey ? 0.45 : 1,
                            padding:'0.3rem 0.4rem',
                            background:'rgba(0,0,0,0.18)',
                            borderRadius:'5px',
                            border:'1px solid rgba(15,23,42,0.2)',
                          }}>
                            {c.body.map(([k,v], bi) => (
                              <div key={bi} style={{ display:'flex', justifyContent:'space-between', fontSize:'0.63rem' }}>
                                <span style={{ color:'#1e293b' }}>{k}</span>
                                <span style={{ color: v?.startsWith('+') ? '#15803d' : v?.startsWith('-') ? '#dc2626' : 'rgba(15,23,42,0.88)', fontWeight:500 }}>{v}</span>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </section>
            );
          })()}

          {/* 기간 버튼 */}
          <div style={{ display:'flex', gap:'0.4rem', justifyContent:'flex-end' }}>
            {[{label:'30일',days:30},{label:'180일',days:180},{label:'1년',days:365},{label:'3년',days:1095},{label:'10년',days:3650}].map(({label,days}) => (
              <button key={days} onMouseDown={e => e.preventDefault()} onClick={() => handleChartDaysChange(days)} style={{
                padding:'0.3rem 0.75rem', borderRadius:'6px', fontSize:'0.78rem', cursor:'pointer', fontWeight:600,
                border: chartDays===days ? '1px solid var(--accent-mint)' : '1px solid var(--glass-border)',
                background: chartDays===days ? 'rgba(37,99,235,0.15)' : 'transparent',
                color: chartDays===days ? 'var(--accent-mint)' : 'var(--text-secondary)',
              }}>{label}</button>
            ))}
          </div>

          {/* candle chart */}
          <div className="glass-panel" style={{ padding:'1rem' }}>
            <div style={{ display:'flex', alignItems:'center', gap:'1rem', marginBottom:'0.6rem', flexWrap:'wrap' }}>
              <p style={{ fontSize:'0.8rem', color:'var(--text-secondary)' }}>주가 차트 ({chartDays>=3650?'10년':chartDays>=1095?'3년':chartDays===365?'1년':chartDays+'일'})</p>
              {viewChartData.length > 0 && (
                <div style={{ display:'flex', gap:'0.8rem', fontSize:'0.68rem' }}>
                  {[['MA5','#a16207'],['MA20','#c2410c'],['MA60','#7c3aed']].map(([lb,cl]) => (
                    <span key={lb} style={{ display:'flex', alignItems:'center', gap:'0.25rem' }}>
                      <span style={{ display:'inline-block', width:'16px', height:'2px', background:cl }}/><span style={{ color:'var(--text-secondary)' }}>{lb}</span>
                    </span>
                  ))}
                  {[['양봉','#dc2626'],['음봉','#2563eb']].map(([lb,cl]) => (
                    <span key={lb} style={{ display:'flex', alignItems:'center', gap:'0.3rem' }}>
                      <span style={{ display:'inline-block', width:'8px', height:'10px', background:cl, borderRadius:'1px' }}/><span style={{ color:'var(--text-secondary)' }}>{lb}</span>
                    </span>
                  ))}
                  {corporateActions.length > 0 && (
                    <span style={{ display:'flex', alignItems:'center', gap:'0.3rem' }}>
                      <span style={{ color:'#a16207', fontSize:'0.8rem' }}>◆</span>
                      <span style={{ color:'var(--text-secondary)' }}>자본행위</span>
                    </span>
                  )}
                </div>
              )}
            </div>
            {viewChartData.length === 0 ? (
              <div style={{ display:'flex', flexDirection:'column', alignItems:'center', justifyContent:'center', height:'260px', gap:'0.6rem' }}>
                {collecting ? <><div style={{width:'22px',height:'22px',borderRadius:'50%',border:'2px solid var(--accent-mint)',borderTopColor:'transparent',animation:'spin 0.8s linear infinite'}}/><span style={{color:'var(--accent-mint)',fontSize:'0.8rem'}}>주가 수집 중...</span></> : <span style={{color:'var(--text-secondary)',fontSize:'0.8rem'}}>주가 데이터 없음</span>}
              </div>
            ) : (typeof window !== 'undefined' && window.localStorage.getItem('chart_engine') !== 'svg') ? (
              <React.Suspense fallback={<div style={{height:'340px'}} />}>
                <PriceChart data={displayChartData} actions={corporateActions} height={340} />
              </React.Suspense>
            ) : (() => {
              const mc=(arr,n)=>arr.map((_,i)=>{if(i<n-1)return null;return arr.slice(i-n+1,i+1).reduce((s,d)=>s+(d.close||0),0)/n;});
              const ma5=mc(displayChartData,5),ma20=mc(displayChartData,20),ma60=mc(displayChartData,60);
              const W=900,HC=220,HV=55,PL=58,PR=8,PT=10,PB=20,N=displayChartData.length;
              const minP=Math.min(...displayChartData.map(d=>d.low||d.close||0))*0.998;
              const maxP=Math.max(...displayChartData.map(d=>d.high||d.close||0))*1.002;
              const maxV=Math.max(...displayChartData.map(d=>d.volume||0))||1;
              const xs=(W-PL-PR)/N,xp=i=>PL+(i+0.5)*xs;
              const yp=v=>PT+(1-(v-minP)/(maxP-minP))*(HC-PT-PB);
              const yv=v=>HV-2-(v/maxV)*(HV-4);
              const pt=Array.from({length:4},(_,i)=>minP+(maxP-minP)*i/3);
              const fp=v=>v>=100000?(v/10000).toFixed(0)+"만":Math.round(v).toLocaleString("ko-KR");
              const xt=Array.from({length:5},(_,i)=>Math.floor(i*(N-1)/4));
              const tip = chartTip;
              const cw=Math.max(1,xs*0.6);
              const actionColors={stock_split:'#0891b2',stock_merge:'#7c3aed',bonus_issue:'#047857',rights_issue:'#c2410c',shares_change:'#a16207',stock_split_effective:'#0284c7',stock_merge_effective:'#8b5cf6'};
              const visibleActions=corporateActions.map(action=>{
                if (action.date<displayChartData[0]?.date || action.date>displayChartData[N-1]?.date) return null;
                const idx=displayChartData.findIndex(d=>d.date>=action.date);
                return idx>=0 ? {...action,idx} : null;
              }).filter(Boolean);
              return (
                <div style={{position:"relative"}}>
                  <svg viewBox={`0 0 ${W} ${HC+HV+8}`} style={{width:"100%",height:"auto",cursor:"crosshair"}} onMouseLeave={()=>{setChartTip(null);setActionTip(null);}}>
                    {pt.map((v,i)=>(<g key={i}><line x1={PL} x2={W-PR} y1={yp(v)} y2={yp(v)} stroke="rgba(15,23,42,0.05)" strokeWidth="1"/><text x={PL-4} y={yp(v)+4} textAnchor="end" fontSize="9" fill="rgba(100,116,139,0.8)">{fp(v)}</text></g>))}
                    <line x1={PL} x2={W-PR} y1={HC-PB} y2={HC-PB} stroke="rgba(15,23,42,0.08)" strokeWidth="1"/>
                    <line x1={PL} x2={W-PR} y1={HC+2} y2={HC+2} stroke="rgba(15,23,42,0.06)" strokeWidth="1"/>
                    {xt.map(i=>(<text key={i} x={xp(i)} y={HC-2} textAnchor="middle" fontSize="9" fill="rgba(100,116,139,0.8)">{displayChartData[i]?.date?.slice(5).replace("-","/")}</text>))}
                    {displayChartData.map((d,i)=>{const u=(d.close||0)>=(d.open||d.close||0);const vh=HV-2-yv(d.volume||0);return <rect key={i} x={xp(i)-cw/2} y={HC+2+yv(d.volume||0)} width={cw} height={Math.max(1,vh)} fill={u?"rgba(220,38,38,0.35)":"rgba(37,99,235,0.35)"}/>;}) }
                    {displayChartData.map((d,i)=>{const o=d.open||d.close||0,h=d.high||d.close||0,l=d.low||d.close||0,c=d.close||0,u=c>=o,cl=u?"#dc2626":"#2563eb",bT=yp(Math.max(o,c)),bH=Math.max(1,Math.abs(yp(o)-yp(c))),cx=xp(i);return(<g key={i} onMouseEnter={()=>setChartTip({i,x:cx,d,ma5:ma5[i],ma20:ma20[i],ma60:ma60[i]})}><line x1={cx} x2={cx} y1={yp(h)} y2={bT} stroke={cl} strokeWidth="1"/><rect x={cx-cw/2} y={bT} width={cw} height={bH} fill={u?cl:"none"} stroke={cl} strokeWidth="1"/><line x1={cx} x2={cx} y1={bT+bH} y2={yp(l)} stroke={cl} strokeWidth="1"/></g>);}) }
                    {(()=>{let p="";displayChartData.forEach((d,i)=>{if(d.close!=null)p+=p===''?`M${xp(i)},${yp(d.close)}`:`L${xp(i)},${yp(d.close)}`;});return <path d={p} fill="none" stroke="var(--accent-mint)" strokeWidth="1.5" opacity="0.7"/>;})()}
                    {[{ma:ma5,cl:"#a16207",w:1.2,da:"4 3"},{ma:ma20,cl:"#c2410c",w:1.5,da:"5 3"},{ma:ma60,cl:"#7c3aed",w:1.5,da:"6 3"}].map(({ma,cl,w,da},li)=>{let p="";ma.forEach((v,i)=>{if(v!=null)p+=ma[i-1]!=null?` L${xp(i)},${yp(v)}`:`M${xp(i)},${yp(v)}`;});return <path key={li} d={p} fill="none" stroke={cl} strokeWidth={w} strokeDasharray={da}/>;}) }
                    {visibleActions.map((action,ai)=>{const x=xp(action.idx),color=actionColors[action.event_type]||'#a16207',labelY=14+(ai%3)*12;return(
                      <g key={`${action.date}_${action.event_type}`} style={{cursor:action.url?'pointer':'default'}}
                        onMouseEnter={()=>{setChartTip(null);setActionTip({...action,x,color});}}
                        onClick={()=>{if(action.url) window.open(action.url,'_blank','noopener,noreferrer');}}>
                        <line x1={x} x2={x} y1={PT} y2={HC-PB} stroke={color} strokeWidth="1.2" strokeDasharray="3 3" opacity="0.85"/>
                        <path d={`M${x},${labelY+7} l-5,-7 h10 z`} fill={color}/>
                        <text x={x+7} y={labelY+4} fontSize="8" fontWeight="700" fill={color}>{action.label}</text>
                      </g>
                    );})}
                    {tip&&<line x1={tip.x} x2={tip.x} y1={PT} y2={HC-PB} stroke="rgba(15,23,42,0.2)" strokeWidth="1" strokeDasharray="4 2"/>}
                  </svg>
                  {tip&&(()=>{const d=tip.d,u=(d.close||0)>=(d.open||d.close||0),chg=d.open?((d.close-d.open)/d.open*100):0;return(<div style={{position:"absolute",top:8,left:tip.x>W*0.6?"5%":"55%",background:"rgba(255,255,255,0.97)",border:"1px solid rgba(15,23,42,0.2)",borderRadius:"8px",padding:"0.6rem 0.8rem",fontSize:"0.72rem",lineHeight:1.8,minWidth:"140px",pointerEvents:"none"}}><div style={{fontWeight:700,color:"var(--text-primary)",marginBottom:"0.2rem"}}>{d.date}</div>{[["시가",d.open],["고가",d.high],["저가",d.low],["종가",d.close]].map(([lb,v])=>(<div key={lb} style={{display:"flex",justifyContent:"space-between",gap:"1rem"}}><span style={{color:"var(--text-secondary)"}}>{lb}</span><span style={{color:u?"#dc2626":"#2563eb",fontWeight:600}}>{Math.round(v||0).toLocaleString("ko-KR")}</span></div>))}<div style={{display:"flex",justifyContent:"space-between",gap:"1rem"}}><span style={{color:"var(--text-secondary)"}}>{"등락"}</span><span style={{color:u?"#dc2626":"#2563eb",fontWeight:600}}>{chg>=0?"+":""}{chg.toFixed(1)}%</span></div><div style={{display:"flex",justifyContent:"space-between",gap:"1rem"}}><span style={{color:"var(--text-secondary)"}}>{"거래량"}</span><span style={{color:"rgba(15,23,42,0.88)"}}>{Math.round(d.volume||0).toLocaleString("ko-KR")}</span></div><div style={{borderTop:"1px solid rgba(15,23,42,0.2)",marginTop:"0.3rem",paddingTop:"0.3rem"}}>{[["MA5",tip.ma5,"#a16207"],["MA20",tip.ma20,"#c2410c"],["MA60",tip.ma60,"#7c3aed"]].map(([lb,v,cl])=>v!=null&&(<div key={lb} style={{display:"flex",justifyContent:"space-between",gap:"1rem"}}><span style={{color:cl}}>{lb}</span><span style={{color:cl}}>{Math.round(v).toLocaleString("ko-KR")}</span></div>))}</div></div>);})()}
                  {actionTip&&(<div style={{position:'absolute',top:8,left:actionTip.x>W*0.6?'5%':'55%',background:'rgba(255,255,255,0.98)',border:`1px solid ${actionTip.color}`,borderRadius:'8px',padding:'0.6rem 0.8rem',fontSize:'0.72rem',lineHeight:1.55,maxWidth:'320px',pointerEvents:'none'}}>
                    <div style={{fontWeight:800,color:actionTip.color,marginBottom:'0.2rem'}}>{actionTip.date} · {actionTip.label}</div>
                    <div style={{color:'var(--text-primary)'}}>{actionTip.title}</div>
                    <div style={{color:'var(--text-secondary)',fontSize:'0.65rem',marginTop:'0.25rem'}}>{actionTip.source}{actionTip.url?' · 클릭하면 원문 열기':''}</div>
                  </div>)}
                </div>
              );
            })()}
          </div>

          {/* 수급 차트 */}
          {(() => {
            const supLabel = chartDays>=3650?'10년':chartDays>=1095?'3년':chartDays===365?'1년':chartDays+'일';
            const btnStyle = (on, color) => ({
              padding:'0.15rem 0.55rem', borderRadius:'5px', fontSize:'0.68rem', cursor:'pointer', fontWeight:600,
              border: `1px solid ${on ? color : 'rgba(15,23,42,0.88)'}`,
              background: on ? `${color}22` : 'transparent',
              color: on ? color : 'rgba(15,23,42,0.88)',
            });
            return (
          <div className="glass-panel" style={{ padding:'1rem' }}>
            <div style={{ display:'flex', alignItems:'center', gap:'0.5rem', marginBottom:'0.5rem', flexWrap:'wrap' }}>
              <p style={{ fontSize:'0.8rem', color:'var(--text-secondary)', marginRight:'0.3rem' }}>순매수 ({supLabel})</p>
              {/* 누적선 범례 (항상 표시) */}
              <span style={{ fontSize:'0.68rem', color:'#b91c1c' }}>- - 기관누적</span>
              <span style={{ fontSize:'0.68rem', color:'#dc2626' }}>— 외국인누적</span>
              {/* 바차트 토글 버튼 */}
              <div style={{ marginLeft:'auto', display:'flex', gap:'0.3rem' }}>
                <button style={btnStyle(showInstBar,'#b91c1c')} onMouseDown={e=>e.preventDefault()} onClick={()=>setShowInstBar(v=>!v)}>
                  기관 일별 {showInstBar?'숨기기':'표시'}
                </button>
                <button style={btnStyle(showFrnBar,'#dc2626')} onMouseDown={e=>e.preventDefault()} onClick={()=>setShowFrnBar(v=>!v)}>
                  외국인 일별 {showFrnBar?'숨기기':'표시'}
                </button>
              </div>
            </div>
            {viewChartData.length===0 ? (
              <div style={{ display:'flex', flexDirection:'column', alignItems:'center', justifyContent:'center', height:'130px', gap:'0.6rem' }}>
                {collecting
                  ? <><div style={{width:'22px',height:'22px',borderRadius:'50%',border:'2px solid var(--accent-mint)',borderTopColor:'transparent',animation:'spin 0.8s linear infinite'}}/><span style={{color:'var(--accent-mint)',fontSize:'0.8rem'}}>수급 수집 중...</span></>
                  : <span style={{color:'var(--text-secondary)',fontSize:'0.8rem'}}>수급 데이터 없음 — 조회 시 KIS API로 자동 수집됩니다</span>}
              </div>
            ) : (() => {
              let ci=0, cf=0;
              const d2 = displayChartData.map(d => { ci+=d.inst_net_buy||0; cf+=d.frn_net_buy||0; return {...d,inst_cum:ci,frn_cum:cf}; });
              // 수급 데이터 존재 여부 (모두 0이면 KIS 미수집 상태)
              const hasSupplyData = d2.some(d => d.inst_net_buy !== 0 || d.frn_net_buy !== 0);
              return (
                <>
                {!hasSupplyData && (
                  <div style={{textAlign:'center',padding:'0.4rem',fontSize:'0.72rem',color:'#1e293b',background:'rgba(217,119,6,0.05)',borderRadius:'6px',marginBottom:'0.4rem',border:'1px solid rgba(217,119,6,0.15)'}}>
                    ⚠ 기관/외국인 수급 데이터 없음 — KIS API 수집 대기 중 (자정 배치 또는 data_collector.py 실행 필요)
                  </div>
                )}
                <ResponsiveContainer width="100%" height={180}>
                  <ComposedChart data={d2} margin={{top:5,right:5,bottom:0,left:0}} barCategoryGap="20%">
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(15,23,42,0.05)" />
                    <XAxis dataKey="date" tick={{fontSize:11,fill:'#334155',fontWeight:600}} tickLine={false} interval="preserveStartEnd"
                      tickFormatter={d => d ? d.slice(5).replace('-','/') : ''} />
                    <YAxis yAxisId="bar" domain={[dataMin => Math.min(0, dataMin), dataMax => Math.max(0, dataMax)]} tick={{fontSize:9,fill:'#1e293b'}} tickLine={false} axisLine={false} width={62}
                      tickFormatter={v=>{const a=Math.abs(v),s=v<0?'-':'';if(a>=10000)return s+(a/10000).toFixed(1)+'만주';if(a>=1000)return s+(a/1000).toFixed(0)+'천주';return s+a.toLocaleString('ko-KR')+'주';}}/>
                    <YAxis yAxisId="line" orientation="right" domain={[dataMin => Math.min(0, dataMin), dataMax => Math.max(0, dataMax)]} tick={{fontSize:9,fill:'#1e293b'}} tickLine={false} axisLine={false} width={62}
                      tickFormatter={v=>{const a=Math.abs(v),s=v<0?'-':'';if(a>=10000)return s+(a/10000).toFixed(1)+'만';if(a>=1000)return s+(a/1000).toFixed(0)+'천';return s+a.toLocaleString('ko-KR');}}/>
                    <ReferenceLine yAxisId="bar" y={0} stroke="rgba(15,23,42,0.45)" strokeWidth={1.5} strokeDasharray="4 2"/>
                    <ReferenceLine yAxisId="line" y={0} stroke="rgba(15,23,42,0.15)" strokeWidth={1}/>
                    <Tooltip contentStyle={{background:'rgba(255,255,255,0.95)',border:'1px solid rgba(15,23,42,0.2)',borderRadius:'8px',fontSize:'0.78rem'}}
                      formatter={(v,n)=>{const a=Math.abs(v),s=v>=0?'+':'-';return[a>=10000?s+(a/10000).toFixed(1)+'만주':s+a.toLocaleString('ko-KR')+'주',n];}}/>
                    {showInstBar && <Bar yAxisId="bar" dataKey="inst_net_buy" name="기관(일)" barSize={chartDays<=30?10:chartDays<=180?4:chartDays<=365?2:1}>
                      {d2.map((e,i)=><Cell key={i} fill={e.inst_net_buy>=0?'#b91c1c':'#2563eb'} fillOpacity={0.9}/>)}
                    </Bar>}
                    {showFrnBar && <Bar yAxisId="bar" dataKey="frn_net_buy" name="외국인(일)" barSize={chartDays<=30?10:chartDays<=180?4:chartDays<=365?2:1}>
                      {d2.map((e,i)=><Cell key={i} fill={e.frn_net_buy>=0?'#dc2626':'#1d4ed8'} fillOpacity={0.9}/>)}
                    </Bar>}
                    <Line yAxisId="line" type="monotone" dataKey="inst_cum" name="기관(누적)" stroke="#b91c1c" dot={false} strokeWidth={1.5} strokeDasharray="5 3"/>
                    <Line yAxisId="line" type="monotone" dataKey="frn_cum" name="외국인(누적)" stroke="#dc2626" dot={false} strokeWidth={2}/>
                  </ComposedChart>
                </ResponsiveContainer>
                </>
              );
            })()}
          </div>
            );
          })()}
        </div>

        {/* ── 📐 차트 시그널 v2 (추세/수급/차트 3섹션, 2026-07-18 재설계) ─────── */}
        {chartSignals && (
          <section className="glass-panel" style={{ marginTop:'0.8rem' }}>
            <div style={{ padding:'0.6rem 1rem', borderBottom:'1px solid var(--glass-border)',
              display:'flex', alignItems:'center', gap:'0.7rem', flexWrap:'wrap' }}>
              <span style={{ fontSize:'0.8rem', fontWeight:600, color:'#0284c7' }}>
                📐 차트 시그널 — 추세·수급·차트 판독
              </span>
              <span style={{ fontSize:'0.68rem', color:'var(--text-secondary)', marginLeft:'auto' }}>
                기준일 {chartSignals.base_date}
              </span>
            </div>
            <div style={{ display:'grid', gridTemplateColumns: isMobile ? '1fr' : 'repeat(3, 1fr)', gap:0 }}>
              {(chartSignals.sections || []).map((sec, si) => (
                <div key={sec.key} style={{
                  borderRight: !isMobile && si < 2 ? '1px solid rgba(15,23,42,0.2)' : 'none',
                  borderBottom: isMobile && si < 2 ? '1px solid rgba(15,23,42,0.2)' : 'none' }}>
                  <div style={{ padding:'0.55rem 0.9rem 0.35rem' }}>
                    <div style={{ fontSize:'0.74rem', fontWeight:700, color:'var(--text-secondary)', marginBottom:'0.25rem' }}>
                      {sec.title}
                    </div>
                    <div style={{ fontSize:'0.83rem', fontWeight:700, lineHeight:1.35,
                      color: sec.state === 'up' ? '#047857' : sec.state === 'down' ? '#dc2626'
                           : sec.state === 'warn' ? '#b45309' : 'rgba(15,23,42,0.75)' }}>
                      {sec.headline}
                    </div>
                  </div>
                  <div style={{ padding:'0.2rem 0.9rem 0.7rem' }}>
                    {(sec.items || []).map((it, ii) => (
                      <div key={ii} style={{ display:'flex', gap:'0.45rem', alignItems:'flex-start',
                        padding:'0.28rem 0', borderTop: ii > 0 ? '1px solid rgba(15,23,42,0.2)' : 'none' }}>
                        <span style={{ fontSize:'0.72rem', flexShrink:0, width:'14px', textAlign:'center',
                          color: it.state === 'up' ? '#047857' : it.state === 'down' ? '#dc2626' : 'rgba(15,23,42,0.88)' }}>
                          {it.state === 'up' ? '▲' : it.state === 'down' ? '▼' : '―'}
                        </span>
                        <div style={{ minWidth:0 }}>
                          <div style={{ fontSize:'0.66rem', color:'var(--text-secondary)' }}>{it.label}</div>
                          <div style={{ fontSize:'0.74rem', color:'var(--text-primary)', lineHeight:1.4 }}>{it.statement}</div>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
            <div style={{
              margin:'0 1rem 0.7rem',
              padding:'0.65rem 0.8rem',
              border:'1px solid rgba(2,132,199,0.18)',
              borderRadius:'8px',
              background:'rgba(14,165,233,0.06)',
              display:'grid',
              gridTemplateColumns:isMobile ? '1fr' : 'repeat(3, minmax(0, 1fr))',
              gap:'0.55rem 0.9rem',
              fontSize:'0.68rem',
              lineHeight:1.55,
              color:'var(--text-secondary)'
            }}>
              <div>
                <div style={{ color:'#0284c7', fontWeight:800, marginBottom:'0.15rem' }}>추세 지표</div>
                <b style={{ color:'#1e293b' }}>MA20/60/120</b>은 각각 최근 20·60·120거래일 종가 평균입니다.
                단기선이 장기선 위에 있으면 상승 구조, 아래에 있으면 하락 구조로 봅니다.
                <br/>
                <b style={{ color:'#1e293b' }}>골든/데드크로스</b>는 MA20이 MA60을 위/아래로 교차하는 신호입니다.
              </div>
              <div>
                <div style={{ color:'#0284c7', fontWeight:800, marginBottom:'0.15rem' }}>수급·체력 지표</div>
                <b style={{ color:'#1e293b' }}>RSI</b>는 최근 상승/하락 압력의 강도입니다. 보통 30 이하는 과매도,
                70 이상은 과열로 보지만 추세가 강하면 과열 상태가 이어질 수 있습니다.
                <br/>
                <b style={{ color:'#1e293b' }}>평균 매수가(VWAP20)</b>는 최근 20일 거래량 가중 평균가격입니다.
                현재가가 그 아래면 최근 매수자 손실권으로 본전 매물이 나올 수 있습니다.
                <br/>
                <b style={{ color:'#1e293b' }}>외국인/기관 수급</b>은 5일·20일 누적 순매수입니다. 동반 매수는 우호적,
                동반 매도는 부담으로 봅니다.
              </div>
              <div>
                <div style={{ color:'#0284c7', fontWeight:800, marginBottom:'0.15rem' }}>차트 지지·저항</div>
                <b style={{ color:'#1e293b' }}>MA20</b>은 평균선이고,
                <b style={{ color:'#1e293b' }}> 20거래일 지지/저항</b>은 실제 최근 최저가/최고가입니다.
                <br/>
                최근 20거래일 동안 실제로 찍은 최저가와 최고가입니다. 지지선 이탈은 최근 매수 방어선 붕괴,
                저항선 돌파는 최근 매물대를 넘는 신호로 해석합니다. MA20과는 다른 값입니다.
              </div>
            </div>
            {chartSignals.score && (
              <div style={{ padding:'0.55rem 1rem', borderTop:'1px solid var(--glass-border)',
                display:'flex', alignItems:'center', gap:'0.8rem', flexWrap:'wrap' }}>
                <span style={{ fontSize:'0.8rem', fontWeight:700,
                  color: chartSignals.score.verdict_color === 'green' ? '#047857'
                       : chartSignals.score.verdict_color === 'red' ? '#dc2626' : '#b45309' }}>
                  {chartSignals.score.verdict}
                </span>
                <span style={{ fontSize:'0.7rem', color:'var(--text-secondary)' }}>
                  단기 타이밍(단기추세·주봉·캔들): 상승 신호 {chartSignals.score.bottom}/{chartSignals.score.max} · 하락 신호 {chartSignals.score.top}/{chartSignals.score.max}
                </span>
                <span style={{ fontSize:'0.64rem', color:'var(--text-secondary)', flexBasis:'100%' }}>
                  {chartSignals.score.note}
                </span>
              </div>
            )}
          </section>
        )}


        <StockDecisionEvidencePanel stockCode={selectedStock} active={activeTab === 'analysis'} />
        <InvestmentDecisionTaskPanel stockCode={selectedStock} active={activeTab === 'analysis'} />

        {/* ── 매출 구성: 국내/해외(XBRL 지역 주석, 합계 확인분) · 제품/부문별(사업보고서) — 2026-10-05 ── */}
        {isKrStockCode(selectedStock) && revenueMix && (
          <section className="glass-panel">
            <div style={{ padding:'0.6rem 1rem', borderBottom:'1px solid var(--glass-border)', fontSize:'0.8rem', fontWeight:700, color:'var(--text)' }}>
              📑 사업보고서 지표 — 매출 구성·연구개발·가동률·비용·차입금·배당
            </div>
            <div style={{ padding:'0.7rem 1rem', display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(280px, 1fr))', gap:'1rem' }}>
              <div>
                <div style={{ fontSize:'0.72rem', fontWeight:700, marginBottom:'0.4rem' }}>국내 / 해외 매출</div>
                {(revenueMix.geography||[]).length === 0 ? (
                  <div style={{ fontSize:'0.7rem', color:'var(--text-secondary)' }}>XBRL 지역 주석 미공시(사업보고서 표 추출 예정)</div>
                ) : (revenueMix.geography||[]).map(g => {
                  const dom = g.total ? g.domestic / g.total * 100 : null;
                  return (
                    <div key={g.year} style={{ marginBottom:'0.45rem' }}>
                      <div style={{ display:'flex', justifyContent:'space-between', fontSize:'0.68rem' }}>
                        <span>{g.year}년 {g.report_type === 'OFS' ? '(별도)' : ''}</span>
                        <span>국내 {dom != null ? dom.toFixed(1) : '-'}% · 해외 {g.overseas_pct != null ? Number(g.overseas_pct).toFixed(1) : '-'}%</span>
                      </div>
                      <div style={{ display:'flex', height:'10px', borderRadius:'5px', overflow:'hidden', background:'var(--line)' }}>
                        <div style={{ width:`${dom||0}%`, background:'#1a73e8' }} />
                        <div style={{ width:`${g.overseas_pct||0}%`, background:'#f59e0b' }} />
                      </div>
                      <div style={{ fontSize:'0.6rem', color:'var(--text-secondary)', marginTop:'2px' }}>
                        {Object.entries(g.regions||{}).sort((a,b)=>b[1]-a[1]).slice(0,6).map(([k,v]) => `${k} ${g.total ? (v/g.total*100).toFixed(1) : '-'}%`).join(' · ')}
                      </div>
                    </div>
                  );
                })}
              </div>
              <div>
                <div style={{ fontSize:'0.72rem', fontWeight:700, marginBottom:'0.4rem' }}>제품·부문별 매출 {revenueMix.product_mix_year ? `(${revenueMix.product_mix_year}년)` : ''}</div>
                {(revenueMix.product_mix||[]).length === 0 ? (
                  <div style={{ fontSize:'0.7rem', color:'var(--text-secondary)' }}>사업보고서 제품별 매출 미수집</div>
                ) : (() => { const pm = (revenueMix.product_mix||[]).filter(p => (p.pct||0) >= 0.05); const cnt = {}; pm.forEach(p => { cnt[p.category] = (cnt[p.category]||0)+1; });
                    return pm.slice(0,8).map(p => ({...p, _label: (!p.category || cnt[p.category] > 1) ? [p.category, p.product].filter(Boolean).join(' · ') : p.category})); })().map((p, idx) => (
                  <div key={idx} style={{ marginBottom:'0.3rem' }}>
                    <div style={{ display:'flex', justifyContent:'space-between', fontSize:'0.66rem', gap:'0.5rem' }}>
                      <span style={{ overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap' }} title={[p.category, p.product].filter(Boolean).join(' · ')}>{p._label}</span>
                      <span>{p.pct != null ? Number(p.pct).toFixed(1) + '%' : '-'}</span>
                    </div>
                    <div style={{ height:'6px', borderRadius:'3px', background:'var(--line)' }}>
                      <div style={{ width:`${Math.min(100, p.pct||0)}%`, height:'100%', borderRadius:'3px', background:'#10b981' }} />
                    </div>
                  </div>
                ))}
              </div>
            </div>
            {(() => {
              const m = revenueMix; const eok = v => v == null ? '-' : (Math.abs(v) >= 1e12 ? (v/1e12).toFixed(1)+'조' : Math.round(v/1e8).toLocaleString()+'억');
              const badge = st => st === 'confirmed' || st === 'ok' ? <span style={{color:'#15803d'}}>✓</span> : <span style={{color:'#b45309'}} title="외부(FnGuide) 대조 전 또는 불일치 — DART 원문 값">미확정</span>;
              const card = (title, body) => (
                <div style={{ border:'1px solid var(--line)', borderRadius:'8px', padding:'0.5rem 0.6rem' }}>
                  <div style={{ fontSize:'0.7rem', fontWeight:700, marginBottom:'0.3rem' }}>{title}</div>
                  <div style={{ fontSize:'0.64rem', lineHeight:1.5 }}>{body}</div>
                </div>);
              const xa = (m.extra_accounts||[])[0];
              const LBL = {short_borrowings:'단기차입금', long_borrowings:'장기차입금', bonds:'사채', trade_other_receivables:'매출채권 등', finance_costs:'금융원가', interest_expense:'이자비용', interest_paid:'이자 지급'};
              const cards = [];
              if ((m.segments||[]).length) cards.push(card(`🏢 영업부문 (${m.segment_year}년${m.segments[0]?.status === 'ok_gross' ? ', 부문 간 거래 포함' : ''})`,
                m.segments[0]?.status === 'single_segment' ? <div>단일 부문 (매출 {eok(m.segments[0].revenue)})</div> :
                m.segments.slice(0,7).map((r,i) => <div key={i}>{r.segment} {r.pct != null ? r.pct.toFixed(1)+'%' : ''} ({eok(r.revenue)}{r.op_profit != null ? ', 영업이익 '+eok(r.op_profit) : ''})</div>)));
              if ((m.rd||[]).length) cards.push(card('🔬 연구개발비', (m.rd||[]).slice(0,4).map(r => <div key={r.year}>{r.year}년 {eok(r.rd_krw)} · 매출 대비 {r.ratio_pct != null ? r.ratio_pct+'%' : '-'} {badge(r.status)}</div>)));
              if ((m.capacity||[]).length) cards.push(card(`🏭 가동률 (${m.capacity_year}년)`, m.capacity.slice(0,6).map((r,i) => <div key={i}>{r.item} {r.util_pct}% {badge(r.status)}</div>)));
              if ((m.cost_nature||[]).length) cards.push(card(`🧾 비용 구성 (${m.cost_nature_year}년)`, m.cost_nature.map((r,i) => <div key={i}>{r.category} {r.total ? (r.amount/r.total*100).toFixed(1) : '-'}% ({eok(r.amount)}) {i===0 ? badge(r.status) : null}</div>)));
              if (xa) cards.push(card(`🏦 차입금·채권·이자 (${xa.year}년)`, Object.entries(LBL).filter(([k]) => xa[k]).map(([k,l]) => <div key={k}>{l} {eok(xa[k].value)} {badge(xa[k].status)}</div>)));
              if ((m.dividends||[]).length) cards.push(card('💰 배당', m.dividends.slice(0,5).map(r => <div key={r.year}>{r.year}년 주당 {r.dps != null ? Number(r.dps).toLocaleString()+'원' : '-'} · 배당성향 {r.payout_pct != null ? r.payout_pct+'%' : '-'} · 수익률 {r.yield_pct != null ? r.yield_pct+'%' : '-'}</div>)));
              if ((m.raw_material||[]).length) cards.push(card(`⚙️ 주요 원재료 가격 (${m.raw_material_year}년)`, m.raw_material.slice(0,6).map((r,i) => <div key={i}>{r.item}: {r.price != null ? Number(r.price).toLocaleString() : '-'}{r.unit ? ' '+r.unit : ''}{r.prior != null && r.prior ? ` (전년 대비 ${((r.price/r.prior-1)*100).toFixed(1)}%)` : ''}</div>)));
              return cards.length ? <div style={{ padding:'0 1rem 0.7rem', display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(220px, 1fr))', gap:'0.6rem' }}>{cards}</div> : null;
            })()}
            <div style={{ padding:'0 1rem 0.6rem', fontSize:'0.6rem', color:'var(--text-secondary)' }}>{revenueMix.note}</div>
          </section>
        )}

        {isKrStockCode(selectedStock) && riskSignals.length > 0 && (
          <section className="glass-panel" style={{ border: '1px solid rgba(220,38,38,0.35)', marginBottom: '0.7rem' }}>
            <div style={{ padding:'0.6rem 1rem', fontWeight:700, color:'#b91c1c' }}>
              ⚠ 위험 신호 <span style={{ fontSize:'0.72rem', fontWeight:400 }}>최근 3년 · {riskSignals.length}건</span>
            </div>
            {riskSignals.slice(0, 8).map((s, i) => {
              const prominent = ['high', 'medium'].includes(s.severity);
              const severe = s.severity === 'high';
              const body = <div style={{ padding:'0.45rem 1rem', borderTop:'1px solid rgba(15,23,42,0.12)', color: severe ? '#b91c1c' : 'var(--text-primary)' }}>
                <span style={{ fontSize:'0.7rem', marginRight:'0.5rem' }}>{s.rcept_dt}</span><b>{s.risk_type}</b>{s.audit_opinion ? ` · ${s.audit_opinion}` : ''}
                {prominent && <span style={{ marginLeft:'0.5rem', fontSize:'0.62rem', fontWeight:700, color: severe ? '#b91c1c' : '#b45309' }}>{s.severity.toUpperCase()}</span>}
                {s.dart_url && <a href={s.dart_url} target="_blank" rel="noopener noreferrer" style={{ marginLeft:'0.6rem', fontSize:'0.68rem' }}>공시</a>}
                {s.source_excerpt && <div style={{ marginTop:'0.25rem', fontSize:'0.67rem', lineHeight:1.4 }}>{s.source_excerpt.slice(0, 240)}</div>}
              </div>;
              return prominent ? <div key={`${s.rcept_no}-${s.risk_type}-${i}`}>{body}</div> : <details key={`${s.rcept_no}-${s.risk_type}-${i}`}><summary style={{ padding:'0.45rem 1rem', borderTop:'1px solid rgba(15,23,42,0.12)', fontSize:'0.72rem' }}>{s.rcept_dt} · {s.risk_type} · {s.severity}</summary>{body}</details>;
            })}
          </section>
        )}
        {/* ── DART 공시 정보 ────────────────────────────────────── */}
        {isKrStockCode(selectedStock) && (
          <section className="glass-panel">
            <div style={{ padding:'0.6rem 1rem', borderBottom:'1px solid var(--glass-border)',
              display:'flex', alignItems:'center', justifyContent:'space-between' }}>
              <span style={{ fontSize:'0.8rem', fontWeight:600, color:'var(--accent-yellow, #a16207)' }}>
                📢 최근 공시 (최근 1년 / 최대 100건)
              </span>
              <div style={{ display:'flex', alignItems:'center', gap:'0.5rem' }}>
                {disclosureLoading && (
                  <span style={{ width:'10px', height:'10px', borderRadius:'50%',
                    border:'2px solid var(--accent-yellow, #a16207)',
                    borderTopColor:'transparent', display:'inline-block',
                    animation:'spin 0.8s linear infinite' }} />
                )}
                <button onClick={fetchDisclosures}
                  style={{ padding:'0.15rem 0.5rem', borderRadius:'4px', fontSize:'0.7rem',
                    background:'rgba(202,138,4,0.1)', border:'1px solid rgba(202,138,4,0.3)',
                    color:'#a16207', cursor:'pointer' }}>
                  새로고침
                </button>
              </div>
            </div>
            {disclosures.length === 0 ? (
              <div style={{ padding:'1.2rem', textAlign:'center', fontSize:'0.82rem',
                color:'var(--text-secondary)' }}>
                {disclosureLoading
                  ? 'DART 공시 조회 중...'
                  : '최근 1년 내 공시가 없습니다'}
              </div>
            ) : (() => {
              const visible = showAllDisclosures
                ? disclosures
                : disclosures.slice(0, DISCLOSURE_PREVIEW);
              const hasMore = disclosures.length > DISCLOSURE_PREVIEW;
              return (
                <div style={{ display:'flex', flexDirection:'column' }}>
                  {visible.map((d, i) => (
                    <div key={d.rcept_no || i}
                      style={{ display:'flex', alignItems:'flex-start', gap:'0.75rem',
                        padding:'0.55rem 1rem',
                        borderBottom: '1px solid rgba(15,23,42,0.2)',
                        background: i % 2 === 0 ? 'rgba(15,23,42,0.01)' : 'transparent' }}>
                      {/* 날짜 */}
                      <span style={{ fontSize:'0.72rem', color:'var(--text-secondary)',
                        whiteSpace:'nowrap', flexShrink:0, marginTop:'0.1rem' }}>
                        {d.rcept_dt}
                      </span>
                      {/* 보고서명 */}
                      <div style={{ flex:1, minWidth:0 }}>
                        {d.dart_url ? (
                          <a href={d.dart_url} target="_blank" rel="noopener noreferrer"
                            style={{ fontSize:'0.82rem', color:'var(--text-primary)',
                              textDecoration:'none', display:'block',
                              overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap' }}
                            title={d.report_nm}>
                            {d.report_nm}
                          </a>
                        ) : (
                          <span style={{ fontSize:'0.82rem',
                            overflow:'hidden', textOverflow:'ellipsis', display:'block',
                            whiteSpace:'nowrap' }}>
                            {d.report_nm}
                          </span>
                        )}
                        {d.flr_nm && d.flr_nm !== d.corp_name && (
                          <span style={{ fontSize:'0.68rem', color:'var(--text-secondary)' }}>
                            제출: {d.flr_nm}
                          </span>
                        )}
                      </div>
                      {/* 원문 링크 */}
                      {d.dart_url && (
                        <a href={d.dart_url} target="_blank" rel="noopener noreferrer"
                          style={{ padding:'0.2rem 0.5rem', borderRadius:'4px', fontSize:'0.68rem',
                            background:'rgba(202,138,4,0.1)', border:'1px solid rgba(202,138,4,0.25)',
                            color:'#a16207', textDecoration:'none', whiteSpace:'nowrap',
                            flexShrink:0, alignSelf:'center' }}>
                          원문
                        </a>
                      )}
                    </div>
                  ))}
                  {/* 더 보기 / 접기 버튼 */}
                  {hasMore && (
                    <button onClick={() => setShowAllDisclosures(v => !v)}
                      style={{ width:'100%', padding:'0.55rem', border:'none',
                        borderTop:'1px solid rgba(15,23,42,0.2)',
                        background:'rgba(15,23,42,0.02)',
                        color:'var(--text-secondary)', fontSize:'0.78rem',
                        cursor:'pointer', display:'flex', alignItems:'center',
                        justifyContent:'center', gap:'0.3rem' }}>
                      {showAllDisclosures
                        ? `▲ 접기`
                        : `▼ 더 보기 (${disclosures.length - DISCLOSURE_PREVIEW}건 더)`}
                    </button>
                  )}
                </div>
              );
            })()}
          </section>
        )}

        {/* ── KRX 공지사항 (종목기본정보 변동) ─────────────────────── */}
        {isKrStockCode(selectedStock) && notices.length > 0 && (
          <section className="glass-panel">
            <div style={{ padding:'0.6rem 1rem', borderBottom:'1px solid var(--glass-border)',
              display:'flex', alignItems:'center', justifyContent:'space-between' }}>
              <span style={{ fontSize:'0.8rem', fontWeight:600, color:'#2563eb' }}>
                🔔 종목 공지사항 (KRX 변동 — 최근 {notices.length}건)
              </span>
              <span style={{ fontSize:'0.66rem', color:'var(--text-secondary)' }}>
                상장주식수·소속부·종목명 변경 자동 추적
              </span>
            </div>
            <div style={{ maxHeight:'200px', overflowY:'auto' }}>
              {notices.map((n, i) => (
                <div key={i} style={{ padding:'0.45rem 1rem',
                  borderBottom: i < notices.length-1 ? '1px solid rgba(15,23,42,0.2)' : 'none',
                  display:'flex', gap:'0.75rem', alignItems:'flex-start' }}>
                  <span style={{ fontSize:'0.7rem', color:'var(--text-secondary)', whiteSpace:'nowrap', flexShrink:0 }}>
                    {n.change_date || n.date || ''}
                  </span>
                  <span style={{ fontSize:'0.78rem' }}>{n.change_type || n.type || ''}</span>
                  <span style={{ fontSize:'0.78rem', color:'var(--text-secondary)', flex:1 }}>
                    {n.old_value && n.new_value ? `${n.old_value} → ${n.new_value}` : (n.description || '')}
                  </span>
                </div>
              ))}
            </div>
          </section>
        )}

        {/* ── 대주주 (현재 주요주주) ─────────────────────────────────
             임원 매매 이력(dart_insider_holdings)은 아래 "심층 인사이트" 카드에서
             자사주/CB·BW 이벤트와 함께 한 번만 표시한다(중복 제거, 2026-09 정리). */}
        {isKrStockCode(selectedStock) && majorHolders.current_holders.length > 0 && (
          <section className="glass-panel">
            <div style={{ padding:'0.6rem 1rem', borderBottom:'1px solid var(--glass-border)' }}>
              <span style={{ fontSize:'0.8rem', fontWeight:600, color:'#7c3aed' }}>
                👤 대주주 현황
              </span>
            </div>
            <div style={{ padding:'0.5rem 1rem 0.6rem' }}>
              <p style={{ fontSize:'0.7rem', color:'var(--text-secondary)', marginBottom:'0.35rem' }}>현재 주요주주</p>
              <div style={{ display:'flex', flexWrap:'wrap', gap:'0.4rem' }}>
                {majorHolders.current_holders.slice(0, 8).map((h, i) => (
                  <span key={i} style={{ fontSize:'0.73rem', padding:'0.15rem 0.5rem',
                    background:'rgba(124,58,237,0.12)', borderRadius:'4px',
                    border:'1px solid rgba(124,58,237,0.25)' }}>
                    {/* 2026-11-29: API 필드는 repror/stkqy/stkrt(DART 5% 보고) — holder_name/hold_ratio 만 읽어 이름이 빈칸이었다 */}
                    <b>{h.holder_name ?? h.repror ?? '-'}</b>{' '}
                    {(h.hold_ratio ?? h.stkrt) != null ? `${Number(h.hold_ratio ?? h.stkrt).toFixed(2)}%` : (h.ratio_status || '')}
                    {h.stkqy != null ? ` · ${Number(h.stkqy).toLocaleString()}주` : ''}
                    {h.rcept_dt ? ` · ${h.rcept_dt} 보고` : ''}
                  </span>
                ))}
              </div>
            </div>
          </section>
        )}

        {/* ── 심층 인사이트 (역사적밸류/분기수급/임원매매/CB-BW/신용잔고/외국인지분) ── */}
        {stockInsight && (() => {
          const si = stockInsight;
          const fmtNum = v => v == null ? '-' : Number(v).toLocaleString();
          const fmtPct = v => v == null ? '-' : `${v}%`;
          const shareCoverage = si.share_change_coverage;

          // 색상 유틸
          const posNeg = v => ({color: v > 0 ? '#047857' : v < 0 ? '#dc2626' : 'rgba(15,23,42,0.88)'});

          return (
            <section className="glass-panel" style={{overflow:'clip'}}>
              <div style={{padding:'0.6rem 1rem', borderBottom:'1px solid var(--glass-border)', display:'flex', alignItems:'center', gap:'0.5rem', flexWrap:'wrap'}}>
                <span style={{fontSize:'0.8rem', fontWeight:700, color:'#7c3aed'}}>🔍 심층 인사이트</span>
                {si.pbr_percentile != null && (
                  <span style={{fontSize:'0.72rem', padding:'2px 8px', borderRadius:'99px',
                    background: si.pbr_percentile <= 25 ? 'rgba(5,150,105,0.15)' : si.pbr_percentile >= 75 ? 'rgba(220,38,38,0.15)' : 'rgba(217,119,6,0.15)',
                    color: si.pbr_percentile <= 25 ? '#047857' : si.pbr_percentile >= 75 ? '#dc2626' : '#b45309',
                  }}>현재PBR {si.current_pbr} — 역사적 {si.pbr_percentile}%분위{si.pbr_percentile <= 25 ? ' (저평가구간)' : si.pbr_percentile >= 75 ? ' (고평가구간)' : ''}</span>
                )}
                {si.has_buyback && <span style={{fontSize:'0.72rem', padding:'2px 8px', borderRadius:'99px', background:'rgba(124,58,237,0.15)', color:'#7c3aed'}}>자사주 취득/소각</span>}
                {si.has_dilution && <span style={{fontSize:'0.72rem', padding:'2px 8px', borderRadius:'99px', background:'rgba(220,38,38,0.15)', color:'#dc2626'}}>CB/BW 희석 이벤트</span>}
                {shareCoverage && (
                  <span title={shareCoverage.note} style={{fontSize:'0.72rem', padding:'2px 8px', borderRadius:'99px',
                    background: shareCoverage.status === 'event_detected' ? 'rgba(234,88,12,0.15)' : 'rgba(100,116,139,0.12)',
                    color: shareCoverage.status === 'event_detected' ? '#c2410c' : '#334155'}}>
                    {shareCoverage.status === 'event_detected' ? `주식수 기준 ${fmtNum(shareCoverage.current_outstanding_shares)}주` : '주식수 변동 공시 미확인'}
                  </span>
                )}
                {si.liquidity_risk?.at_risk && (
                  <span style={{fontSize:'0.72rem', padding:'2px 8px', borderRadius:'99px', background:'rgba(220,38,38,0.25)', color:'#b91c1c', border:'1px solid rgba(220,38,38,0.5)', fontWeight:700}}>
                    🚨 풋옵션 현금부족 위험
                  </span>
                )}
              </div>

              <div style={{display:'grid', gridTemplateColumns:'1fr 1fr', gap:'0', borderBottom:'1px solid var(--glass-border)'}}>

                {/* 역사적 PBR/PER */}
                {(() => {
                  const valuationRows = (Array.isArray(si.valuation) ? si.valuation : [])
                    .map((r) => ({
                      ...r,
                      label: `${r.year}Q${r.quarter}`,
                      pbrValue: Number(r.pbr),
                      perValue: Number(r.per),
                    }))
                    .filter((r) => Number.isFinite(r.pbrValue) || Number.isFinite(r.perValue));
                  const median = (values) => {
                    const sorted = values.filter(Number.isFinite).sort((a, b) => a - b);
                    if (!sorted.length) return null;
                    const middle = Math.floor(sorted.length / 2);
                    return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
                  };
                  const pbrValues = valuationRows.map((r) => r.pbrValue).filter(Number.isFinite);
                  const perValues = valuationRows.map((r) => r.perValue).filter(Number.isFinite);
                  const pbrMedian = median(pbrValues);
                  const perMedian = median(perValues);
                  const latestPbr = [...valuationRows].reverse().find((r) => Number.isFinite(r.pbrValue))?.pbrValue;
                  const latestPer = [...valuationRows].reverse().find((r) => Number.isFinite(r.perValue))?.perValue;
                  return (
                  <div style={{padding:'0.8rem 1rem', borderRight:'1px solid var(--glass-border)'}}>
                    <div style={{fontSize:'0.75rem', fontWeight:600, color:'#7c3aed', marginBottom:'0.5rem'}}>📈 역사적 PBR / PER</div>
                    {valuationRows.length > 1 ? <>
                      <div style={{display:'flex', gap:'0.75rem', flexWrap:'wrap', fontSize:'0.66rem', color:'rgba(15,23,42,0.88)', marginBottom:'0.25rem'}}>
                        <span style={{color:'#7c3aed'}}>PBR 현재 {latestPbr == null ? '-' : latestPbr.toFixed(2)} · 중앙값 {pbrMedian == null ? '-' : pbrMedian.toFixed(2)}</span>
                        <span style={{color:'#0284c7'}}>PER 현재 {latestPer == null ? '-' : latestPer.toFixed(1)} · 중앙값 {perMedian == null ? '-' : perMedian.toFixed(1)}</span>
                      </div>
                      <div style={{fontSize:'0.62rem', color:'var(--text-secondary)', marginBottom:'0.25rem'}}>
                        점선: 현재·중앙값 · 범위: 관측된 최소~최대
                        {valuationRows.some((r) => r.is_derived) && ' · 분기 EPS/BPS와 분기말 종가로 파생된 값 포함'}
                      </div>
                      <ResponsiveContainer width="100%" height={180}>
                        <ComposedChart data={valuationRows} margin={{top:8,right:8,left:-12,bottom:0}}>
                          <CartesianGrid strokeDasharray="3 3" stroke="rgba(15,23,42,0.1)" />
                          <XAxis dataKey="label" tick={{fontSize:9,fill:'#334155'}} interval="preserveStartEnd" />
                          <YAxis yAxisId="pbr" tick={{fontSize:9,fill:'#7c3aed'}} width={34} tickFormatter={(v) => Number(v).toFixed(1)} />
                          <YAxis yAxisId="per" orientation="right" tick={{fontSize:9,fill:'#0284c7'}} width={34} tickFormatter={(v) => Number(v).toFixed(0)} />
                          <Tooltip formatter={(v,n) => [Number(v).toFixed(n === 'perValue' ? 1 : 2), n === 'perValue' ? 'PER' : 'PBR']} />
                          <Legend wrapperStyle={{fontSize:'0.65rem'}} formatter={(v) => v === 'pbrValue' ? 'PBR' : 'PER'} />
                          {pbrValues.length > 1 && <ReferenceArea yAxisId="pbr" y1={Math.min(...pbrValues)} y2={Math.max(...pbrValues)} fill="#7c3aed" fillOpacity={0.06} />}
                          {perValues.length > 1 && <ReferenceArea yAxisId="per" y1={Math.min(...perValues)} y2={Math.max(...perValues)} fill="#0284c7" fillOpacity={0.04} />}
                          {pbrMedian != null && <ReferenceLine yAxisId="pbr" y={pbrMedian} stroke="#7c3aed" strokeDasharray="4 3" />}
                          {perMedian != null && <ReferenceLine yAxisId="per" y={perMedian} stroke="#0284c7" strokeDasharray="4 3" />}
                          <Line yAxisId="pbr" type="monotone" dataKey="pbrValue" name="pbrValue" stroke="#7c3aed" strokeWidth={2} dot={{r:2}} connectNulls />
                          <Line yAxisId="per" type="monotone" dataKey="perValue" name="perValue" stroke="#0284c7" strokeWidth={2} dot={{r:2}} connectNulls />
                        </ComposedChart>
                      </ResponsiveContainer>
                    </> : <div style={{padding:'1.2rem 0', fontSize:'0.72rem', color:'var(--text-secondary)'}}>역사적 PBR/PER 시계열이 없습니다.</div>}
                  </div>
                  );
                })()}

                {/* 분기별 투자자 수급 */}
                {si.has_investor_flow && (
                  <div style={{padding:'0.8rem 1rem'}}>
                    <div style={{fontSize:'0.75rem', fontWeight:600, color:'#0284c7', marginBottom:'0.5rem'}}>💰 분기 투자자 순매수 (억원)</div>
                    <div style={{overflowX:'auto'}}>
                      <table style={{width:'100%', fontSize:'0.72rem', borderCollapse:'collapse'}}>
                        <thead><tr>
                          <th style={{textAlign:'left', padding:'2px 4px', color:'rgba(15,23,42,0.88)', fontWeight:400}}>구분</th>
	                          {sortByPeriodAsc(si.investor_flow).slice(-6).map((r,i) => <th key={i} style={{textAlign:'right', padding:'2px 4px', color:'rgba(15,23,42,0.88)', fontWeight:400}}>{r.year}Q{r.quarter}</th>)}
                        </tr></thead>
                        <tbody>
                          {[['개인','individual','#b45309'],['외국인','foreign','#047857'],['기관','institution','#7c3aed']].map(([label,key,color]) => (
                            <tr key={key}>
                              <td style={{padding:'2px 4px', color, whiteSpace:'nowrap'}}>{label}</td>
	                              {sortByPeriodAsc(si.investor_flow).slice(-6).map((r,i) => <td key={i} style={{textAlign:'right', padding:'2px 4px', ...posNeg(r[key])}}>{r[key] > 0 ? '+' : ''}{fmtNum(r[key])}</td>)}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </div>

              <div style={{display:'grid', gridTemplateColumns:'1fr 1fr', gap:'0'}}>

                {/* 임원 매매 + 자사주 */}
                <div style={{padding:'0.8rem 1rem', borderRight:'1px solid var(--glass-border)'}}>
                  <div style={{fontSize:'0.75rem', fontWeight:600, color:'#b45309', marginBottom:'0.5rem'}}>👤 임원 매매 (최근 1년)</div>
                  {si.has_insider ? (
                    <div style={{maxHeight:'150px', overflowY:'auto'}}>
                      {si.insider_trading.map((r,i) => (
                        <div key={i} style={{display:'flex', justifyContent:'space-between', padding:'2px 0', fontSize:'0.72rem', borderBottom:'1px solid rgba(15,23,42,0.2)'}}>
                          <span style={{color:'rgba(15,23,42,0.88)'}}>{r.date.slice(5)} {r.name} <span style={{color:'rgba(15,23,42,0.88)'}}>{r.title}</span></span>
                          <span style={{...posNeg(r.change_amount), fontWeight:600}}>{r.direction === '매수' ? '▲' : r.direction === '매도' ? '▼' : '━'} {fmtNum(Math.abs(r.change_amount))}주</span>
                        </div>
                      ))}
                    </div>
                  ) : <span style={{fontSize:'0.72rem', color:'rgba(15,23,42,0.88)'}}>최근 1년 임원 매매 없음</span>}
                  {si.has_buyback && (
                    <div style={{marginTop:'0.5rem'}}>
                      <div style={{fontSize:'0.72rem', color:'#7c3aed', marginBottom:'3px'}}>🔄 자사주 취득/소각</div>
                      {si.buyback.map((r,i) => (
                        <div key={i} style={{fontSize:'0.7rem', color:'rgba(15,23,42,0.88)', padding:'1px 0'}}>
                          {r.date} <span style={{color: r.type.includes('소각') ? '#047857' : r.type.includes('취득') ? '#7c3aed' : '#b45309'}}>{r.type}</span>
                        </div>
                      ))}
                    </div>
                  )}
                  {si.liquidity_risk && (
                    <div style={{marginTop:'0.5rem', padding:'0.5rem 0.6rem', borderRadius:8,
                      background: si.liquidity_risk.at_risk ? 'rgba(220,38,38,0.12)' : 'rgba(5,150,105,0.08)',
                      border: si.liquidity_risk.at_risk ? '1px solid rgba(220,38,38,0.4)' : '1px solid rgba(5,150,105,0.3)'}}>
                      <div style={{fontSize:'0.72rem', fontWeight:700, color: si.liquidity_risk.at_risk ? '#b91c1c' : '#047857', marginBottom:'2px'}}>
                        {si.liquidity_risk.at_risk ? '🚨 풋옵션(조기상환청구권) 현금부족 위험' : '✅ 풋옵션 대비 현금 충분'}
                      </div>
                      <div style={{fontSize:'0.68rem', color:'rgba(15,23,42,0.88)'}}>
                        {si.liquidity_risk.put_option_date} 풋옵션 개시 — 상환필요액 {fmtNum(si.liquidity_risk.amount_억)}억
                        vs 보유현금 {si.liquidity_risk.current_cash_억 != null ? fmtNum(si.liquidity_risk.current_cash_억) + '억' : '알수없음'}
                        {si.liquidity_risk.at_risk && ` — 부족액 ${fmtNum(si.liquidity_risk.shortfall_억)}억`}
                      </div>
                    </div>
                  )}
                  {si.has_dilution && (
                    <div style={{marginTop:'0.5rem'}}>
                      <div style={{fontSize:'0.72rem', color:'#dc2626', marginBottom:'3px', display:'flex', alignItems:'center', gap:'0.4rem'}}>
                        ⚠️ CB/BW 희석 이벤트
                        <span style={{fontSize:'0.66rem', fontWeight:700, padding:'1px 6px', borderRadius:99,
                          background: si.dilution_count_1y >= 3 ? 'rgba(220,38,38,0.25)' : 'rgba(220,38,38,0.1)'}}>
                          최근1년 {si.dilution_count_1y}건 · 최근3년 {si.dilution_count_3y}건
                        </span>
                      </div>
                      {si.dilution_count_1y >= 3 && (
                        <div style={{fontSize:'0.66rem', color:'#b91c1c', marginBottom:'3px'}}>
                          최근 1년 내 희석 공시 3건 이상 — walk-forward 검증상 이런 종목은 12개월 뒤 -30% 이상
                          하락 확률이 평균보다 뚜렷이 높았습니다.
                        </div>
                      )}
                      {si.dilution_events.map((r,i) => (
                        <div key={i} style={{fontSize:'0.7rem', color:'rgba(15,23,42,0.88)', padding:'0.3rem 0', borderBottom:'1px solid rgba(15,23,42,0.2)'}}>
                          <div>
                            <b style={{color:'#b91c1c'}}>{r.date} [{r.type}]</b>
                            {r.issue_amount_억 ? ` ${fmtNum(r.issue_amount_억)}억` : ''}
                            {r.potential_shares ? ` · 잠재 신주 ${fmtNum(r.potential_shares)}주` : ''}
                            {r.dilution_pct != null ? ` · 기준 희석 ${Number(r.dilution_pct).toFixed(2)}%` : ''}
                            {r.conversion_price ? ` · 전환/발행가 ${fmtNum(r.conversion_price)}원` : ''}
                            {r.put_option_date ? ` · 풋 ${r.put_option_date}` : ''}
                          </div>
                          <div style={{fontSize:'0.64rem', color:'var(--text-secondary)', marginTop:'2px'}}>{r.impact_note}</div>
                        </div>
                      ))}
                      <div style={{fontSize:'0.63rem', color:'var(--text-secondary)', marginTop:'4px'}}>
                        기준 희석률은 해당 공시 시점의 발행주식수 기준입니다. 전환·행사·상환 완료 여부를 합산하지 않아 현재 희석률로 단정하지 않습니다.
                      </div>
                      {si.dilution_count_3y > si.dilution_events.length && (
                        <div style={{fontSize:'0.66rem', color:'var(--text-secondary)', marginTop:'2px'}}>
                          ...외 {si.dilution_count_3y - si.dilution_events.length}건 더 있음(최근 3년 기준)
                        </div>
                      )}
                    </div>
                  )}
                </div>

                {/* 신용잔고 + 외국인지분율 */}
                <div style={{padding:'0.8rem 1rem'}}>
                  <div style={{fontSize:'0.75rem', fontWeight:600, color:'#c2410c', marginBottom:'0.5rem'}}>📊 신용잔고 / 외국인지분율 (최근 60일)</div>
                  <div style={{display:'flex', gap:'0.7rem', flexWrap:'wrap', fontSize:'0.64rem', color:'rgba(15,23,42,0.88)', marginBottom:'0.35rem'}}>
                    <span><i style={{display:'inline-block', width:18, borderTop:'2px solid #dc2626', marginRight:4, verticalAlign:'middle'}} />빨강/초록 = 신용잔고(주) 좌축</span>
                    <span><i style={{display:'inline-block', width:18, borderTop:'2px solid #0284c7', marginRight:4, verticalAlign:'middle'}} />파랑 = 외국인지분율(%) 우축</span>
                  </div>
                  {si.has_credit && si.credit_balance.length >= 2 && (() => {
                    const arr = si.credit_balance;
                    const first = arr[0].qty, last = arr[arr.length-1].qty;
                    const chg = last - first;
                    const chgPct = first ? ((chg/first)*100).toFixed(1) : null;
                    const vals = arr.map(r => Number(r.qty || 0)).filter(v => isFinite(v));
                    const minQ = Math.min(...vals);
                    const maxQ = Math.max(...vals);
                    const rangeQ = maxQ - minQ || 1;
                    const lineColor = chg < 0 ? '#047857' : '#dc2626';
                    const pointFor = (r, i) => {
                      const x = (i / Math.max(arr.length - 1, 1)) * 100;
                      const y = 42 - ((Number(r.qty || 0) - minQ) / rangeQ) * 34;
                      return { x, y };
                    };
                    return (
                      <div style={{marginBottom:'0.7rem'}}>
                        <div style={{display:'flex',justifyContent:'space-between',gap:'0.6rem',alignItems:'baseline',flexWrap:'wrap',fontSize:'0.72rem', color:'rgba(15,23,42,0.88)'}}>
                          <span>
                            신용잔고 <b style={{color:'rgba(15,23,42,0.88)'}}>{fmtNum(last)}주</b>
                            <span style={posNeg(chg)}> ({chg > 0 ? '+' : ''}{fmtNum(chg)}주 {chgPct ? `${chgPct}%` : ''})</span>
                          </span>
                          <span style={{fontSize:'0.66rem',color:'rgba(15,23,42,0.88)'}}>
                            60일전 {fmtNum(first)}주
                          </span>
                        </div>
                        <div style={{display:'grid',gridTemplateColumns:'repeat(4, minmax(0, 1fr))',gap:'0.35rem',marginTop:'0.38rem',fontSize:'0.62rem'}}>
                          {[
                            ['최신', last, 'rgba(15,23,42,0.86)'],
                            ['60일전', first, 'rgba(15,23,42,0.62)'],
                            ['최저', minQ, '#047857'],
                            ['최고', maxQ, '#dc2626'],
                          ].map(([label, value, color]) => (
                            <div key={label} style={{padding:'0.25rem 0.35rem',borderRadius:'5px',background:'rgba(15,23,42,0.035)',border:'1px solid rgba(15,23,42,0.2)'}}>
                              <div style={{color:'rgba(15,23,42,0.88)',marginBottom:'0.08rem'}}>{label}</div>
                              <div style={{color,fontWeight:750,whiteSpace:'nowrap'}}>{fmtNum(value)}주</div>
                            </div>
                          ))}
                        </div>
                        <svg width="100%" height="54" viewBox="0 0 100 54" preserveAspectRatio="none" style={{display:'block', marginTop:'0.38rem', overflow:'visible'}}>
                          <line x1="0" y1="8" x2="100" y2="8" stroke="rgba(15,23,42,0.07)" strokeWidth="1" vectorEffect="non-scaling-stroke" />
                          <line x1="0" y1="25" x2="100" y2="25" stroke="rgba(15,23,42,0.05)" strokeWidth="1" vectorEffect="non-scaling-stroke" />
                          <line x1="0" y1="42" x2="100" y2="42" stroke="rgba(15,23,42,0.07)" strokeWidth="1" vectorEffect="non-scaling-stroke" />
                          <polyline
                            fill="none"
                            stroke={lineColor}
                            strokeWidth="2"
                            strokeLinecap="round"
                            strokeLinejoin="round"
                            opacity="0.9"
                            vectorEffect="non-scaling-stroke"
                            points={arr.map((r,i) => {
                              const p = pointFor(r, i);
                              return `${p.x},${p.y}`;
                            }).join(' ')}
                          />
                          {arr.map((r,i) => {
                            if (i !== 0 && i !== arr.length - 1) return null;
                            const p = pointFor(r, i);
                            return <circle key={i} cx={p.x} cy={p.y} r="2.8" vectorEffect="non-scaling-stroke" fill={i === arr.length - 1 ? lineColor : 'rgba(15,23,42,0.55)'} />;
                          })}
                        </svg>
                        <div style={{fontSize:'0.68rem', color:'rgba(15,23,42,0.88)', display:'flex', justifyContent:'space-between'}}>
                          <span>{arr[0]?.date?.slice(0,6)}</span><span>{arr[arr.length-1]?.date?.slice(0,6)}</span>
                        </div>
                        <div style={{fontSize:'0.64rem', color:'var(--text-secondary)', marginTop:'0.18rem'}}>신용잔고 최신 기준일: {arr[arr.length - 1]?.date || '-'}</div>
                      </div>
                    );
                  })()}
                  {si.has_foreign && si.foreign_ownership.length >= 2 && (() => {
                    const arr = si.foreign_ownership;
                    const first = arr[0].weight, last = arr[arr.length-1].weight;
                    const chg = (last - first).toFixed(2);
                    const min = Math.min(...arr.map(r => r.weight||0));
                    const max = Math.max(...arr.map(r => r.weight||0));
                    const range = max - min || 1;
                    return (
                      <div>
                        <div style={{fontSize:'0.72rem', color:'rgba(15,23,42,0.88)'}}>
                          외국인 지분율 {fmtPct(last)} (<span style={posNeg(Number(chg))}>{Number(chg)>0?'+':''}{chg}%p</span> vs 60일전)
                        </div>
                        <svg width="100%" height="40" viewBox="0 0 100 40" preserveAspectRatio="none" style={{display:'block', marginTop:'4px'}}>
                          <polyline
                            fill="none" stroke="#0284c7" strokeWidth="1.5" opacity="0.8"
                            vectorEffect="non-scaling-stroke"
                            points={arr.map((r,i) => {
                              const x = (i / (arr.length-1)) * 100;
                              const y = 38 - ((r.weight - min)/range)*34;
                              return `${x},${y}`;
                            }).join(' ')}
                          />
                        </svg>
                        <div style={{fontSize:'0.68rem', color:'rgba(15,23,42,0.88)', display:'flex', justifyContent:'space-between'}}>
                          <span>{arr[0]?.date?.slice(0,6)}</span><span>{arr[arr.length-1]?.date?.slice(0,6)}</span>
                        </div>
                        <div style={{fontSize:'0.64rem', color:'var(--text-secondary)', marginTop:'0.18rem'}}>최신 기준일: {arr[arr.length - 1]?.date || '-'}</div>
                      </div>
                    );
                  })()}
                  {(!si.has_credit || si.credit_balance.length < 2) && (!si.has_foreign || si.foreign_ownership.length < 2) && (
                    <div style={{padding:'0.8rem 0', fontSize:'0.72rem', color:'var(--text-secondary)'}}>신용잔고·외국인지분율 시계열이 없습니다.</div>
                  )}
                </div>
              </div>
            </section>
          );
        })()}

                {/* 연결/별도 탭 */}
        <div style={{ display:'flex', gap:'0.5rem', marginBottom:'0.5rem', alignItems:'center' }}>
          {['CFS', 'OFS'].filter(rt => rt === 'CFS' || hasOfs !== false).map(rt => (
            <button
              key={rt}
              onClick={() => setReportType(rt)}
              style={{
                padding:'0.3rem 0.9rem', borderRadius:'6px', border:'none', cursor:'pointer',
                fontSize:'0.75rem', fontWeight:600,
                background: reportType === rt ? 'var(--accent-mint)' : 'rgba(15,23,42,0.06)',
                color: reportType === rt ? '#0a0a14' : 'var(--text-secondary)',
                transition:'all 0.15s',
              }}
            >
              {rt === 'CFS' ? '연결' : '별도'}
            </button>
          ))}
          <span style={{ fontSize:'0.7rem', color:'var(--text-secondary)', marginLeft:'0.3rem' }}>
            {finBasisUsed === 'MIXED' ? '연결·별도 혼합 기준' : (finBasisUsed || reportType) === 'CFS' ? '연결재무제표 기준' : '별도(개별)재무제표 기준'}
            {finBasisUsed && finBasisUsed !== reportType && (
              <span style={{ color:'#b45309', marginLeft:'0.4rem' }} title="연간 재무제표가 없는 종목은 분기 값으로 대체 표시하며, 이때 연결·별도 행이 섞일 수 있습니다.">
                ({reportType === 'CFS' ? '연결' : '별도'} 요청 → {finBasisUsed === 'OFS' ? '별도' : finBasisUsed === 'MIXED' ? '연결·별도 혼합' : '연결'} 기준으로 표시 중)
              </span>
            )}
            {hasOfs === false && <span style={{ color:'rgba(15,23,42,0.88)', marginLeft:'0.4rem' }}>(별도재무제표 미제출)</span>}
          </span>
        </div>

        {/* 재무제표 */}
        <section className="glass-panel" style={{ overflow:'visible' }}>
          <div style={{ padding:'0.6rem 1rem', borderBottom:'1px solid var(--glass-border)', display:'flex', alignItems:'center', gap:'0.6rem' }}>
            <span style={{ fontSize:'0.8rem', fontWeight:600, color:'var(--accent-mint)' }}>재무제표</span>
            <div style={{ display:'flex', gap:'0.35rem' }}>
              <button onClick={() => setFinPeriodTab('annual')} style={{ padding:'0.2rem 0.6rem', borderRadius:'6px', border:'none', cursor:'pointer', fontSize:'0.72rem', fontWeight:600, background: finPeriodTab==='annual' ? 'rgba(37,99,235,0.22)' : 'rgba(15,23,42,0.06)', color: finPeriodTab==='annual' ? '#2563eb' : 'var(--text-secondary)' }}>연간실적</button>
              <button onClick={() => setFinPeriodTab('quarter')} style={{ padding:'0.2rem 0.6rem', borderRadius:'6px', border:'none', cursor:'pointer', fontSize:'0.72rem', fontWeight:600, background: finPeriodTab==='quarter' ? 'rgba(124,58,237,0.22)' : 'rgba(15,23,42,0.06)', color: finPeriodTab==='quarter' ? '#7c3aed' : 'var(--text-secondary)' }}>분기실적</button>
            </div>
            <span style={{ fontSize:'0.7rem', color:'var(--text-secondary)', marginLeft:'auto' }}>
	              {finPeriodTab === 'quarter' ? '분기는 오른쪽 최신 기준' : '연간은 오른쪽 최신 기준'}
            </span>
          </div>
          <div style={{ padding:'0.6rem 1rem', borderBottom:'1px solid var(--glass-border)' }}>
            <ResponsiveContainer width="100%" height={220}>
              <ComposedChart data={finChartRows}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(15,23,42,0.08)" />
                <XAxis dataKey="period" stroke="rgba(15,23,42,0.6)" tick={{fontSize:11}} />
                <YAxis yAxisId="left" stroke="rgba(15,23,42,0.6)"
                  domain={finChartDomains ? [finChartDomains.leftMin, finChartDomains.leftMax] : [0, 'auto']}
                  tickFormatter={v => v < 0 ? '' : (v >= 1e8 ? `${Math.round(v/1e8)}억` : `${Math.round(v)}`)}
                />
                <YAxis yAxisId="right" orientation="right" stroke="rgba(15,23,42,0.6)"
                  tickFormatter={v => `${Number(v).toFixed(0)}%`}
                  domain={finChartDomains ? [finChartDomains.opmMin, finChartDomains.opmMax] : ['auto', 'auto']}
                />
                <ReferenceLine yAxisId="right" y={0} stroke="rgba(15,23,42,0.35)" strokeDasharray="4 2" />
                <Tooltip formatter={(val, name) => name === '영업이익률(%)' ? `${Number(val).toFixed(1)}%` : `${Math.round(Number(val)/1e8).toLocaleString()}억`} />
                <Legend />
                <Bar yAxisId="left" dataKey="revenue" name="매출" fill="#0891b2" />
                <Line yAxisId="right" type="monotone" dataKey="opm" name="영업이익률(%)" stroke="#e11d48" strokeWidth={2} dot={false} connectNulls={false} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
          {activeFinTable.length === 0 ? (
            <div style={{ padding:'1.5rem', textAlign:'center', fontSize:'0.85rem' }}>
              {collecting
                ? <span style={{display:'inline-flex',alignItems:'center',gap:'0.5rem',color:'var(--accent-mint)'}}>
                    <span style={{width:'12px',height:'12px',borderRadius:'50%',border:'2px solid var(--accent-mint)',borderTopColor:'transparent',display:'inline-block',animation:'spin 0.8s linear infinite'}}/>
                    DART에서 재무제표 수집 중...
                  </span>
                : <span style={{color:'var(--text-secondary)'}}>
                    {reportType === 'OFS' ? '별도재무제표 없음 — 이 종목은 별도(개별) 재무제표 데이터가 없습니다' : '연간 재무데이터 없음 — 매일 자정 DART 공시 기준으로 자동 업데이트됩니다'}
                  </span>}
            </div>
          ) : (
            <div
              ref={finPeriodTab === 'quarter' ? finQuarterScrollRef : undefined}
              style={{
                width:'100%',
                display:'block',
                borderTop:'1px solid rgba(100,116,139,0.18)',
                overflowX: finPeriodTab === 'quarter' ? 'scroll' : 'visible',
                overflowY:'hidden',
                WebkitOverflowScrolling:'touch',
              }}
            >
            <table className="premium-table" style={{ width: finPeriodTab === 'annual' ? '100%' : 'max-content', minWidth: finPeriodTab === 'annual' ? '100%' : `${130 + (activeFinTable.length * 118)}px`, tableLayout: finPeriodTab === 'annual' ? 'fixed' : 'auto' }}>
              <thead><tr>
                <th style={{ minWidth:'130px', position:'sticky', left:0, background:'rgba(255,255,255,0.97)' }}>기간</th>
                {activeFinTable.map((t,i) => <th key={i} style={{ textAlign:'right', minWidth:'118px' }}>{t.period}</th>)}
              </tr></thead>
              <tbody>{tableRows.map(row => (
                <tr key={row.key}>
                  <td style={{ color:'var(--text-secondary)', fontWeight:600, whiteSpace:'nowrap', position:'sticky', left:0, background:'rgba(255,255,255,0.97)' }}>{row.label}</td>
                          {activeFinTable.map((t,i) => <td key={i} style={{ textAlign:'right', color:numColor(t[row.key]), whiteSpace:'nowrap' }}>{row.fmt(t[row.key])}{cellStatusFor(t,row.key)}</td>)}
                </tr>
              ))}</tbody>
            </table>
            <div style={{padding:'0.45rem 1rem',fontSize:'0.65rem',color:'var(--text-secondary)'}}>예외: 원문과 DB는 일치하나 FnGuide와 정의가 다른 칸 / 검증 불가: 독립 검증원이 없는 칸, KPI 분모에서 제외</div>
            </div>
          )}
        </section>

        {/* ── 키움 확장 수급정보 (공시 재무와 별도) ── */}
        {isKrStockCode(selectedStock) && stockKiwoom?.ok && stockKiwoom?.has_data && (
          <section className="glass-panel" style={{ overflow:'clip', border:'1px solid rgba(37,99,235,0.24)' }}>
            <div style={{
              padding:'0.6rem 1rem',
              borderBottom:'1px solid var(--glass-border)',
              display:'flex',
              alignItems:'center',
              gap:'0.6rem',
              flexWrap:'wrap',
            }}>
              <span style={{ fontSize:'0.8rem', fontWeight:700, color:'#2563eb' }}>Kiwoom 확장정보</span>
              <span style={{
                fontSize:'0.68rem',
                padding:'2px 8px',
                borderRadius:'99px',
                background:'rgba(37,99,235,0.12)',
                color:'#2563eb',
                border:'1px solid rgba(37,99,235,0.24)',
                fontWeight:700,
              }}>수급·신용·프로그램</span>
              <span style={{ fontSize:'0.68rem', color:'rgba(37,99,235,0.9)', marginLeft:'auto' }}>
                공시 재무제표 아님
              </span>
            </div>
            <div style={{ padding:'0.55rem 1rem', fontSize:'0.72rem', color:'rgba(15,23,42,0.88)', borderBottom:'1px solid rgba(15,23,42,0.2)' }}>
              {stockKiwoom.notice || '키움 수급/신용/프로그램 보조 시그널입니다.'}
            </div>
            <div style={{
              padding:'0.85rem 1rem',
              display:'grid',
              gridTemplateColumns:'repeat(auto-fit, minmax(190px, 1fr))',
              gap:'0.65rem',
            }}>
              {stockKiwoom.foreign_flow && (
                <div style={{ border:'1px solid rgba(15,23,42,0.2)', borderRadius:'8px', padding:'0.75rem', background:'rgba(15,23,42,0.025)' }}>
                  <div style={{ fontSize:'0.72rem', color:'#2563eb', fontWeight:700 }}>외국인지분</div>
                  <div style={{ marginTop:'0.4rem', fontSize:'1.05rem', fontWeight:800 }}>
                    {fmtKiwoomPct(stockKiwoom.foreign_flow.weight)}
                  </div>
                  <div style={{ marginTop:'0.28rem', fontSize:'0.72rem', color:posColor(stockKiwoom.foreign_flow.five_day_change_qty) }}>
                    5일 순변동 {fmtSignedQty(stockKiwoom.foreign_flow.five_day_change_qty)}
                  </div>
                  <div style={{ marginTop:'0.18rem', fontSize:'0.66rem', color:'rgba(15,23,42,0.88)' }}>
                    기준 {stockKiwoom.foreign_flow.dt || '-'}
                  </div>
                </div>
              )}
              {stockKiwoom.credit_balance && (
                <div style={{ border:'1px solid rgba(15,23,42,0.2)', borderRadius:'8px', padding:'0.75rem', background:'rgba(15,23,42,0.025)' }}>
                  <div style={{ fontSize:'0.72rem', color:'#2563eb', fontWeight:700 }}>신용잔고</div>
                  <div style={{ marginTop:'0.4rem', fontSize:'1.05rem', fontWeight:800 }}>
                    {fmtKiwoomPct(stockKiwoom.credit_balance.credit_ratio)}
                  </div>
                  <div style={{ marginTop:'0.28rem', fontSize:'0.72rem', color:posColor(stockKiwoom.credit_balance.credit_balance_qty_chg) }}>
                    전일대비 {fmtSignedQty(stockKiwoom.credit_balance.credit_balance_qty_chg)}
                  </div>
                  <div style={{ marginTop:'0.18rem', fontSize:'0.66rem', color:'rgba(15,23,42,0.88)' }}>
                    잔고 {fmtSignedQty(stockKiwoom.credit_balance.credit_balance_qty)} · {stockKiwoom.credit_balance.dt || '-'}
                  </div>
                </div>
              )}
              {stockKiwoom.investor_flow && (
                <div style={{ border:'1px solid rgba(15,23,42,0.2)', borderRadius:'8px', padding:'0.75rem', background:'rgba(15,23,42,0.025)' }}>
                  <div style={{ fontSize:'0.72rem', color:'#2563eb', fontWeight:700 }}>투자자별 5일 순매수</div>
                  <div style={{ marginTop:'0.42rem', display:'grid', gap:'0.25rem', fontSize:'0.72rem' }}>
                    <div style={{ display:'flex', justifyContent:'space-between', gap:'0.5rem' }}>
                      <span style={{ color:'rgba(15,23,42,0.88)' }}>외국인</span>
                      <b style={{ color:posColor(stockKiwoom.investor_flow.foreign_net_qty_5d) }}>{fmtSignedQty(stockKiwoom.investor_flow.foreign_net_qty_5d)}</b>
                    </div>
                    <div style={{ display:'flex', justifyContent:'space-between', gap:'0.5rem' }}>
                      <span style={{ color:'rgba(15,23,42,0.88)' }}>기관</span>
                      <b style={{ color:posColor(stockKiwoom.investor_flow.institution_net_qty_5d) }}>{fmtSignedQty(stockKiwoom.investor_flow.institution_net_qty_5d)}</b>
                    </div>
                    <div style={{ display:'flex', justifyContent:'space-between', gap:'0.5rem' }}>
                      <span style={{ color:'rgba(15,23,42,0.88)' }}>개인</span>
                      <b style={{ color:posColor(stockKiwoom.investor_flow.individual_net_qty_5d) }}>{fmtSignedQty(stockKiwoom.investor_flow.individual_net_qty_5d)}</b>
                    </div>
                  </div>
                  <div style={{ marginTop:'0.28rem', fontSize:'0.66rem', color:'rgba(15,23,42,0.88)' }}>
                    기준 {stockKiwoom.investor_flow.period_start_dt || '-'} ~ {stockKiwoom.investor_flow.latest_dt || '-'}
                  </div>
                </div>
              )}
              {stockKiwoom.program_trading && (
                <div style={{ border:'1px solid rgba(15,23,42,0.2)', borderRadius:'8px', padding:'0.75rem', background:'rgba(15,23,42,0.025)' }}>
                  <div style={{ fontSize:'0.72rem', color:'#2563eb', fontWeight:700 }}>프로그램매매</div>
                  <div style={{ marginTop:'0.4rem', fontSize:'1.05rem', fontWeight:800, color:posColor(stockKiwoom.program_trading.latest?.net_buy_amt_krw) }}>
                    {fmtSignedKrw(stockKiwoom.program_trading.latest?.net_buy_amt_krw)}
                  </div>
                  <div style={{ marginTop:'0.28rem', fontSize:'0.72rem', color:posColor(stockKiwoom.program_trading.five_day_net_buy_amt_krw) }}>
                    5일 누적 {fmtSignedKrw(stockKiwoom.program_trading.five_day_net_buy_amt_krw)}
                  </div>
                  <div style={{ marginTop:'0.18rem', fontSize:'0.66rem', color:'rgba(15,23,42,0.88)' }}>
                    수량 {fmtSignedQty(stockKiwoom.program_trading.five_day_net_buy_qty)} · {stockKiwoom.program_trading.latest_dt || '-'}
                  </div>
                  <div style={{ marginTop:'0.55rem', display:'grid', gap:'0.24rem', fontSize:'0.68rem' }}>
                    {[
                      ['금일 매수', stockKiwoom.program_trading.latest?.buy_amt_krw, stockKiwoom.program_trading.latest?.buy_qty, BUY_FLOW_COLOR, false],
                      ['금일 매도', stockKiwoom.program_trading.latest?.sell_amt_krw, stockKiwoom.program_trading.latest?.sell_qty, SELL_FLOW_COLOR, false],
                      ['1년 순매수', stockKiwoom.program_trading.one_year_net_buy_amt_krw, stockKiwoom.program_trading.one_year_net_buy_qty, flowColor(stockKiwoom.program_trading.one_year_net_buy_amt_krw), true],
                    ].map(([label, amt, qty, color, signed]) => (
                      <div key={label} style={{ display:'flex', justifyContent:'space-between', gap:'0.5rem', borderTop:'1px solid rgba(15,23,42,0.2)', paddingTop:'0.24rem' }}>
                        <span style={{ color:'rgba(15,23,42,0.88)' }}>{label}</span>
                        <span style={{ color, fontWeight:750, textAlign:'right' }}>
                          {signed ? fmtSignedKrw(amt) : fmtSignedKrw(Math.abs(Number(amt || 0))).replace('+','')}
                          <span style={{ color:'rgba(15,23,42,0.88)', fontWeight:500 }}> · {signed ? fmtSignedQty(qty) : fmtSignedQty(Math.abs(Number(qty || 0))).replace('+','')}</span>
                        </span>
                      </div>
                    ))}
                  </div>
                  {Array.isArray(stockKiwoom.program_trading.history_1y) && stockKiwoom.program_trading.history_1y.length > 0 && (
                    <div style={{ marginTop:'0.55rem', maxHeight:'130px', overflowY:'auto', borderTop:'1px solid rgba(15,23,42,0.2)', paddingTop:'0.35rem' }}>
                      <div style={{ display:'grid', gridTemplateColumns:'70px 1fr 1fr 1fr', gap:'0.35rem', fontSize:'0.6rem', color:'rgba(15,23,42,0.88)', marginBottom:'0.22rem' }}>
                        <span>일자</span><span style={{textAlign:'right'}}>매수</span><span style={{textAlign:'right'}}>매도</span><span style={{textAlign:'right'}}>순매수</span>
                      </div>
                      {stockKiwoom.program_trading.history_1y.slice(0, 24).map((row) => (
                        <div key={`${row.dt}-${row.market_channel || 'KRX'}`} style={{ display:'grid', gridTemplateColumns:'70px 1fr 1fr 1fr', gap:'0.35rem', fontSize:'0.62rem', padding:'0.12rem 0', borderBottom:'1px solid rgba(15,23,42,0.2)' }}>
                          <span style={{ color:'rgba(15,23,42,0.88)' }}>{String(row.dt || '').slice(5)}</span>
                          <span style={{ textAlign:'right', color:BUY_FLOW_COLOR }}>{fmtSignedKrw(Math.abs(Number(row.buy_amt_krw || 0))).replace('+','')}</span>
                          <span style={{ textAlign:'right', color:SELL_FLOW_COLOR }}>{fmtSignedKrw(Math.abs(Number(row.sell_amt_krw || 0))).replace('+','')}</span>
                          <span style={{ textAlign:'right', color:flowColor(row.net_buy_amt_krw), fontWeight:700 }}>{fmtSignedKrw(row.net_buy_amt_krw)}</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
              {stockKiwoom.realtime_quote && (
                <div style={{ border:'1px solid rgba(15,23,42,0.2)', borderRadius:'8px', padding:'0.75rem', background:'rgba(15,23,42,0.025)' }}>
                  <div style={{ fontSize:'0.72rem', color:'#2563eb', fontWeight:700 }}>실시간 체결</div>
                  <div style={{ marginTop:'0.4rem', fontSize:'1.05rem', fontWeight:800 }}>
                    체결강도 {stockKiwoom.realtime_quote.trade_strength == null ? '-' : Number(stockKiwoom.realtime_quote.trade_strength).toLocaleString('ko-KR', { maximumFractionDigits: 1 })}
                  </div>
                  <div style={{ marginTop:'0.28rem', fontSize:'0.72rem', color:'rgba(15,23,42,0.88)' }}>
                    현재가 {stockKiwoom.realtime_quote.last_price == null ? '-' : Math.round(Number(stockKiwoom.realtime_quote.last_price)).toLocaleString('ko-KR') + '원'}
                  </div>
                  <div style={{ marginTop:'0.18rem', fontSize:'0.66rem', color:'rgba(15,23,42,0.88)' }}>
                    갱신 {stockKiwoom.realtime_quote.updated_at || '-'}
                  </div>
                </div>
              )}
            </div>
            <div style={{ padding:'0.45rem 1rem', fontSize:'0.68rem', color:'rgba(15,23,42,0.88)', borderTop:'1px solid rgba(15,23,42,0.2)' }}>
              출처: {stockKiwoom.source} · 키움 데이터는 매수/매도 단독 조건이 아니라 DART/KIS/가격 추세와 함께 검증합니다.
            </div>
          </section>
        )}

        {/* ── 키움 기반 종목별 수급·대차 분석 ───────────────────────── */}
        {isKrStockCode(selectedStock) && (stockBundleLoading || stockKiwoom?.ok) && (() => {
          if (stockBundleLoading) {
            return (
              <section className="glass-panel" style={{ overflow:'clip', border:'1px solid rgba(5,150,105,0.24)' }}>
                <div style={{padding:'0.8rem 1rem', color:'var(--text-secondary)', fontSize:'0.72rem'}}>수급·대차·조건검색 데이터를 불러오는 중...</div>
              </section>
            );
          }
          const flow = stockKiwoom.flow_analysis || {};
          const supply = Array.isArray(flow.supply_history) ? flow.supply_history : [];
          const shortHistory = Array.isArray(flow.short_history) ? flow.short_history : [];
          const creditHistory = Array.isArray(flow.credit_history) ? flow.credit_history : [];
          const conditions = stockKiwoom.condition_membership || {};
          const supplySummary = flow.supply_summary || {};
          const toEok = (v) => v == null ? '-' : `${v >= 0 ? '+' : ''}${(Number(v) / 100).toLocaleString('ko-KR', { maximumFractionDigits: 0 })}억`;
          const chartRows = supply.map((row) => ({
            dateKey: String(row.dt || '').slice(0, 10),
            date: String(row.dt || '').slice(5),
            foreign: Number(row.foreign_cum_amt || 0) / 100,
            institution: Number(row.institution_cum_amt || 0) / 100,
          }));
          const normalizedDate = (value) => String(value || '').replace(/^(\d{4})(\d{2})(\d{2})$/, '$1-$2-$3').slice(0, 10);
          const flowDates = [...new Set([
            ...chartRows.map((row) => row.dateKey),
            ...shortHistory.map((row) => normalizedDate(row.dt)),
            ...creditHistory.map((row) => normalizedDate(row.dt)),
          ].filter(Boolean))].sort();
          const changeOf = (rows, valueKey, index) => {
            const current = Number(rows[index]?.[valueKey]);
            const previous = Number(rows[index - 1]?.[valueKey]);
            return Number.isFinite(current) && Number.isFinite(previous) ? current - previous : null;
          };
          const changeRows = [...shortHistory].sort((a, b) => normalizedDate(a.dt).localeCompare(normalizedDate(b.dt)));
          const creditChangeRows = [...creditHistory].sort((a, b) => normalizedDate(a.dt).localeCompare(normalizedDate(b.dt)));
          const shortIndex = new Map(changeRows.map((row, index) => [normalizedDate(row.dt), changeOf(changeRows, 'short_qty', index)]));
          const borrowIndex = new Map(changeRows.map((row, index) => [normalizedDate(row.dt), changeOf(changeRows, 'borrow_bal_qty', index)]));
          const creditIndex = new Map(creditChangeRows.map((row, index) => [normalizedDate(row.dt), changeOf(creditChangeRows, 'credit_balance_qty', index)]));
          const flowChartRows = flowDates.map((dateKey) => {
            const supplyRow = chartRows.find((row) => row.dateKey === dateKey);
            return {
              date: dateKey.slice(5),
              foreign: supplyRow?.foreign,
              institution: supplyRow?.institution,
              shortChange: shortIndex.get(dateKey),
              borrowChange: borrowIndex.get(dateKey),
              creditChange: creditIndex.get(dateKey),
            };
          });
          const conditionEvents = Array.isArray(conditions.events) ? conditions.events : [];
          const conditionRows = [...new Set(conditionEvents.map((event) => `${event.condition_id || ''}|${event.condition_name || ''}`))].map((key) => {
            const [conditionId, conditionName] = key.split('|');
            const events = conditionEvents
              .filter((event) => String(event.condition_id || '') === conditionId && String(event.condition_name || '') === conditionName)
              .sort((a, b) => String(a.event_at || '').localeCompare(String(b.event_at || '')));
            const entries = events.filter((event) => event.event_type === 'IN');
            const latestEntry = entries[entries.length - 1];
            const exit = events.find((event) => event.event_type === 'OUT' && latestEntry && String(event.event_at || '') >= String(latestEntry.event_at || ''));
            const entryDate = latestEntry?.event_at ? String(latestEntry.event_at).slice(0, 10) : null;
            const exitDate = exit?.event_at ? String(exit.event_at).slice(0, 10) : null;
            const end = exitDate ? new Date(exitDate) : new Date();
            const start = entryDate ? new Date(entryDate) : null;
            const daysHeld = start && !Number.isNaN(start.getTime()) ? Math.max(0, Math.floor((end - start) / 86400000)) : null;
            return { conditionId, conditionName, entryDate, exitDate, daysHeld };
          });
          const latestShort = shortHistory[shortHistory.length - 1];
          const latestCredit = creditHistory[creditHistory.length - 1];
          return (
            <section className="glass-panel" style={{ overflow:'clip', border:'1px solid rgba(5,150,105,0.24)' }}>
              <div style={{ padding:'0.6rem 1rem', borderBottom:'1px solid var(--glass-border)', display:'flex', gap:'0.55rem', alignItems:'center', flexWrap:'wrap' }}>
                <span style={{ fontSize:'0.8rem', fontWeight:700, color:'#047857' }}>종목 수급·대차 변화</span>
                <span style={{ fontSize:'0.67rem', color:'rgba(5,150,105,0.9)' }}>누적 수급 · 공매도/대차 · 신용 · 조건식</span>
                <span style={{ marginLeft:'auto', fontSize:'0.66rem', color:'rgba(15,23,42,0.88)' }}>신호 단독 매수 금지</span>
              </div>
              <div style={{ padding:'0.8rem 1rem', display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(210px, 1fr))', gap:'0.7rem' }}>
                <div style={{ border:'1px solid rgba(15,23,42,0.2)', borderRadius:8, padding:'0.7rem' }}>
                  <div style={{ color:'#047857', fontSize:'0.72rem', fontWeight:700 }}>기관·외국인 누적 수급</div>
                  <div style={{ marginTop:'0.45rem', fontSize:'0.72rem', display:'grid', gap:'0.22rem' }}>
                    <span>외국인 5일 <b style={{ color:posColor(supplySummary.foreign_net_amt_5d) }}>{toEok(supplySummary.foreign_net_amt_5d)}</b></span>
                    <span>기관 5일 <b style={{ color:posColor(supplySummary.institution_net_amt_5d) }}>{toEok(supplySummary.institution_net_amt_5d)}</b></span>
                    <span style={{ color:'rgba(15,23,42,0.88)' }}>기준 {supplySummary.latest_dt || '-'}</span>
                  </div>
                  {chartRows.length > 1 && <ResponsiveContainer width="100%" height={115}>
                    <LineChart data={chartRows} margin={{top:8,right:5,left:-15,bottom:0}}>
                      <XAxis dataKey="date" tick={{fontSize:9,fill:'#334155'}} interval="preserveStartEnd" />
                      <YAxis tick={{fontSize:9,fill:'#334155'}} width={36} />
                      <Tooltip formatter={(v,n)=>[`${Number(v).toLocaleString()}억`, n === 'foreign' ? '외국인 누적' : '기관 누적']} />
                      <ReferenceLine y={0} stroke="rgba(15,23,42,0.25)" />
                      <Line type="monotone" dataKey="foreign" stroke="#b45309" dot={false} strokeWidth={1.7} />
                      <Line type="monotone" dataKey="institution" stroke="#dc2626" dot={false} strokeWidth={1.7} />
                    </LineChart>
                  </ResponsiveContainer>}
                </div>
                <div style={{ border:'1px solid rgba(15,23,42,0.2)', borderRadius:8, padding:'0.7rem', gridColumn:'span 2' }}>
                  <div style={{ color:'#047857', fontSize:'0.72rem', fontWeight:700 }}>공매도·대차·신용 변화</div>
                  <div style={{ marginTop:'0.45rem', fontSize:'0.72rem', display:'grid', gap:'0.28rem' }}>
                    <span>대차잔고 {latestShort?.borrow_bal_qty == null ? '-' : Number(latestShort.borrow_bal_qty).toLocaleString('ko-KR') + '주'}</span>
                    <span style={{ color:posColor(latestShort?.borrow_bal_qty_change) }}>전일 대차 {latestShort?.borrow_bal_qty_change == null ? '-' : `${Number(latestShort.borrow_bal_qty_change) >= 0 ? '+' : ''}${Number(latestShort.borrow_bal_qty_change).toLocaleString()}주`}</span>
                    <span>공매도 수량 {latestShort?.short_qty == null ? '-' : Number(latestShort.short_qty).toLocaleString('ko-KR') + '주'}</span>
                    <span>신용잔고 {latestCredit?.credit_balance_qty == null ? '-' : Number(latestCredit.credit_balance_qty).toLocaleString('ko-KR') + '주'}</span>
                    <span style={{ color:'rgba(15,23,42,0.88)', fontSize:'0.65rem' }}>기준 {latestShort?.dt || latestCredit?.dt || '-'}</span>
                  </div>
                  {flowChartRows.length > 1 ? <>
                    <div style={{display:'flex',gap:'0.7rem',flexWrap:'wrap',fontSize:'0.63rem',color:'rgba(15,23,42,0.88)',margin:'0.55rem 0 0.2rem'}}>
                      <span style={{color:'#b45309'}}>━ 외국인 누적</span><span style={{color:'#dc2626'}}>━ 기관 누적</span>
                      <span style={{color:'#7c3aed'}}>━ 공매도 증감</span><span style={{color:'#f97316'}}>━ 대차잔고 증감</span><span style={{color:'#0284c7'}}>━ 신용잔고 증감</span>
                    </div>
                    <div style={{fontSize:'0.62rem',color:'var(--text-secondary)',marginBottom:'0.2rem'}}>좌축: 누적 순매수(억원) · 우축: 전일 대비 수량 증감(주)</div>
                    <ResponsiveContainer width="100%" height={190}>
                      <ComposedChart data={flowChartRows} margin={{top:8,right:8,left:-10,bottom:0}}>
                        <CartesianGrid strokeDasharray="3 3" stroke="rgba(15,23,42,0.1)" />
                        <XAxis dataKey="date" tick={{fontSize:9,fill:'#334155'}} interval="preserveStartEnd" />
                        <YAxis yAxisId="flow" tick={{fontSize:9,fill:'#047857'}} width={42} />
                        <YAxis yAxisId="change" orientation="right" tick={{fontSize:9,fill:'#475569'}} width={46} />
                        <Tooltip formatter={(value, name) => [value == null ? '-' : Number(value).toLocaleString('ko-KR', {maximumFractionDigits:1}), name]} />
                        <ReferenceLine yAxisId="flow" y={0} stroke="rgba(15,23,42,0.25)" />
                        <ReferenceLine yAxisId="change" y={0} stroke="rgba(15,23,42,0.18)" />
                        <Line yAxisId="flow" type="monotone" dataKey="foreign" name="외국인 누적(억원)" stroke="#b45309" dot={false} strokeWidth={1.8} connectNulls />
                        <Line yAxisId="flow" type="monotone" dataKey="institution" name="기관 누적(억원)" stroke="#dc2626" dot={false} strokeWidth={1.8} connectNulls />
                        <Line yAxisId="change" type="monotone" dataKey="shortChange" name="공매도 증감(주)" stroke="#7c3aed" dot={false} strokeWidth={1.4} connectNulls />
                        <Line yAxisId="change" type="monotone" dataKey="borrowChange" name="대차잔고 증감(주)" stroke="#f97316" dot={false} strokeWidth={1.4} connectNulls />
                        <Line yAxisId="change" type="monotone" dataKey="creditChange" name="신용잔고 증감(주)" stroke="#0284c7" dot={false} strokeWidth={1.4} connectNulls />
                      </ComposedChart>
                    </ResponsiveContainer>
                  </> : <div style={{padding:'0.8rem 0',fontSize:'0.72rem',color:'var(--text-secondary)'}}>수급·공매도·대차·신용 변화 시계열이 없습니다.</div>}
                </div>
                <div style={{ border:'1px solid rgba(15,23,42,0.2)', borderRadius:8, padding:'0.7rem' }}>
                  <div style={{ color:'#047857', fontSize:'0.72rem', fontWeight:700 }}>키움 조건검색 편입·편출</div>
                  <div style={{ marginTop:'0.45rem', fontSize:'0.72rem', color:conditions.connected ? '#15803d' : 'rgba(15,23,42,0.88)' }}>
                    {conditions.notice}
                  </div>
                  {(conditions.current || []).length > 0 && <div style={{ marginTop:'0.4rem', display:'flex', flexWrap:'wrap', gap:'0.28rem' }}>
                    {(conditions.current || []).map((condition, index) => <span key={`${condition.condition_id}-${index}`} style={{ padding:'0.14rem 0.36rem', borderRadius:4, background:'rgba(5,150,105,0.12)', border:'1px solid rgba(5,150,105,0.3)', color:'#15803d', fontSize:'0.65rem' }}>
                      {condition.condition_name || `조건식 ${condition.condition_id}`}
                    </span>)}
                  </div>}
                  {conditionRows.length > 0 ? conditionRows.slice(-6).reverse().map((row, index) => <div key={`${row.conditionId}-${index}`} style={{ marginTop:'0.4rem', paddingTop:'0.35rem', borderTop:'1px solid rgba(15,23,42,0.14)', fontSize:'0.66rem' }}>
                    <div style={{fontWeight:700, color:'rgba(15,23,42,0.88)'}}>{row.conditionName || row.conditionId || '조건식'}</div>
                    <div style={{display:'grid',gridTemplateColumns:'1fr 1fr',gap:'0.15rem 0.45rem',marginTop:'0.18rem',color:'rgba(15,23,42,0.88)'}}>
                      <span>편입일: <b style={{color:'#dc2626'}}>{row.entryDate || '-'}</b></span>
                      <span>편출일: <b style={{color:'#2563eb'}}>{row.exitDate || '현재 편입'}</b></span>
                      <span>보유일수: <b>{row.daysHeld == null ? '-' : `${row.daysHeld}일`}</b></span>
                    </div>
                  </div>) : <div style={{marginTop:'0.45rem',fontSize:'0.68rem',color:'var(--text-secondary)'}}>편입·편출 이력이 없습니다.</div>}
                </div>
              </div>
            </section>
          );
        })()}

        {/* ── KIS 종목추정실적 (공시 재무와 별도) ── */}
	        {isKrStockCode(selectedStock) && stockEstimate?.available && (() => {
	          const estimateIncomeRows = sortByPeriodAsc(stockEstimate.income_statement || []);
	          const estimateIndicatorRows = sortByPeriodAsc(stockEstimate.investment_indicators || []);
	          return (
	          <section className="glass-panel" style={{ overflow:'clip', border:'1px solid rgba(217,119,6,0.28)' }}>
            <div style={{
              padding:'0.6rem 1rem',
              borderBottom:'1px solid var(--glass-border)',
              display:'flex',
              alignItems:'center',
              gap:'0.6rem',
              flexWrap:'wrap',
            }}>
              <span style={{ fontSize:'0.8rem', fontWeight:700, color:'#b45309' }}>추정실적</span>
              <span style={{
                fontSize:'0.68rem',
                padding:'2px 8px',
                borderRadius:'99px',
                background:'rgba(217,119,6,0.14)',
                color:'#b45309',
                border:'1px solid rgba(217,119,6,0.26)',
                fontWeight:700,
              }}>KIS 추정치</span>
              {stockEstimate.opinion && (
                <span style={{ fontSize:'0.72rem', color:'rgba(15,23,42,0.88)' }}>
                  투자의견 <b style={{ color:'#b45309' }}>{stockEstimate.opinion}</b>
                </span>
              )}
              {stockEstimate.estimate_date && (
                <span style={{ fontSize:'0.7rem', color:'var(--text-secondary)' }}>
                  기준일 {String(stockEstimate.estimate_date).replace(/^(\d{4})(\d{2})(\d{2})$/, '$1-$2-$3')}
                </span>
              )}
              <span style={{ fontSize:'0.68rem', color:'rgba(217,119,6,0.9)', marginLeft:'auto' }}>
                실제 공시 재무제표 아님
              </span>
            </div>
            <div style={{ padding:'0.55rem 1rem', fontSize:'0.72rem', color:'rgba(15,23,42,0.88)', borderBottom:'1px solid rgba(15,23,42,0.2)' }}>
              {stockEstimate.notice || '추정실적입니다. 공시 재무제표와 구분해서 보세요.'}
            </div>
            <div style={{ overflowX:'auto', WebkitOverflowScrolling:'touch' }}>
              <table className="premium-table" style={{ width:'max-content', minWidth:'100%' }}>
                <thead>
                  <tr>
                    <th style={{ minWidth:'150px', position:'sticky', left:0, background:'rgba(255,255,255,0.97)' }}>추정실적 항목</th>
	                    {estimateIncomeRows.map((r, i) => (
                      <th key={i} style={{ textAlign:'right', minWidth:'105px' }}>
                        {r.period}
                        {r.is_estimate && <span style={{ marginLeft:'0.25rem', color:'#b45309', fontSize:'0.64rem' }}>추정</span>}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {[
                    ['매출액 추정', 'revenue_억원', '억원'],
                    ['매출액 증가율 추정', 'revenue_growth_pct', '%'],
                    ['영업이익 추정', 'operating_profit_억원', '억원'],
                    ['영업이익 증가율 추정', 'operating_profit_growth_pct', '%'],
                    ['순이익 추정', 'net_income_억원', '억원'],
                    ['순이익 증가율 추정', 'net_income_growth_pct', '%'],
                  ].map(([label, key, unit]) => (
                    <tr key={key}>
                      <td style={{ color:'#b45309', fontWeight:600, whiteSpace:'nowrap', position:'sticky', left:0, background:'rgba(255,255,255,0.97)' }}>
                        {label}
                      </td>
	                      {estimateIncomeRows.map((r, i) => {
                        const v = r[key];
                        const isPct = unit === '%';
                        const color = v == null ? 'rgba(15,23,42,0.25)' : v < 0 ? '#dc2626' : isPct ? '#047857' : 'rgba(15,23,42,0.88)';
                        return (
                          <td key={i} style={{ textAlign:'right', color, whiteSpace:'nowrap' }}>
                            {v == null ? '—' : `${Number(v).toLocaleString('ko-KR', { maximumFractionDigits:isPct ? 1 : 0 })}${unit}`}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                  {[
                    ['EPS 추정', 'eps_원', '원'],
                    ['PER 추정', 'per', '배'],
                    ['ROE 추정', 'roe_pct', '%'],
                    ['EV/EBITDA 추정', 'ev_ebitda', '배'],
                    ['부채비율 추정', 'debt_ratio_pct', '%'],
                  ].map(([label, key, unit]) => (
                    <tr key={key}>
                      <td style={{ color:'rgba(217,119,6,0.9)', fontWeight:600, whiteSpace:'nowrap', position:'sticky', left:0, background:'rgba(255,255,255,0.97)' }}>
                        {label}
                      </td>
	                      {estimateIndicatorRows.map((r, i) => {
                        const v = r[key];
                        return (
                          <td key={i} style={{ textAlign:'right', color:v == null ? 'rgba(15,23,42,0.88)' : 'rgba(15,23,42,0.78)', whiteSpace:'nowrap' }}>
                            {v == null ? '—' : `${Number(v).toLocaleString('ko-KR', { maximumFractionDigits: unit === '원' ? 0 : 1 })}${unit}`}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div style={{ padding:'0.45rem 1rem', fontSize:'0.68rem', color:'rgba(15,23,42,0.88)', borderTop:'1px solid rgba(15,23,42,0.2)' }}>
              출처: {stockEstimate.source} · {stockEstimate.coverage_note}
            </div>
	          </section>
	          );
	        })()}

        {/* ── 컨센서스 (목표주가) ── */}
        {isKrStockCode(selectedStock) && (() => {
          const allRecords = consensus?.records || [];
          if (allRecords.length === 0) {
            return (
              <section className="glass-panel" style={{ overflow:'visible' }}>
                <div style={{ padding:'0.6rem 1rem', borderBottom:'1px solid var(--glass-border)', display:'flex', alignItems:'center', justifyContent:'space-between', gap:'0.5rem' }}>
                  <span style={{ fontSize:'0.8rem', fontWeight:600, color:'#b45309' }}>🎯 컨센서스 (목표주가)</span>
                  <span style={{ fontSize:'0.7rem', color:'var(--text-secondary)' }}>출처: 한경 컨센서스</span>
                </div>
                <div style={{ padding:'1rem', fontSize:'0.8rem', color:'var(--text-secondary)', display:'flex', justifyContent:'space-between', alignItems:'center', gap:'0.8rem', flexWrap:'wrap' }}>
                  <span>{consensus?.coverage === false ? '증권사 리포트 커버리지 없음(수집은 정상)' : '컨센서스 데이터가 없거나 아직 동기화되지 않았습니다.'}</span>
                  <button onClick={() => fetchStockDetail()} style={{ padding:'0.28rem 0.7rem', borderRadius:'6px', border:'1px solid var(--glass-border)', background:'rgba(15,23,42,0.04)', color:'var(--text-secondary)', cursor:'pointer', fontSize:'0.72rem' }}>
                    다시 조회
                  </button>
                </div>
              </section>
            );
          }

          const fmtPrice = v => v ? Math.round(v).toLocaleString('ko-KR') + '원' : '-';
          const opinionColor = op => {
            const l = (op || '').toLowerCase();
            if (['매수','buy','strong buy','적극매수','강력매수'].includes(l)) return '#15803d';
            if (['매도','sell','underperform','비중축소'].includes(l)) return '#dc2626';
            return '#334155';
          };
          const isBuy  = op => ['매수','buy','strong buy','적극매수','강력매수'].includes((op||'').toLowerCase());
          const isSell = op => ['매도','sell','underperform','비중축소'].includes((op||'').toLowerCase());
          const chgPct = (cur, prev) => {
            if (!cur || !prev || prev === 0) return null;
            return ((cur - prev) / prev * 100).toFixed(1);
          };

          // 기간 필터링
          const cutoff = new Date();
          cutoff.setMonth(cutoff.getMonth() - consensusMonths);
          const records = allRecords.filter(r => !r.report_date || new Date(r.report_date) >= cutoff);

          // 필터된 레코드 기준으로 요약 재계산
          const targets = records.filter(r => r.target_price > 0).map(r => r.target_price);
          const avgTarget = targets.length ? targets.reduce((a, b) => a + b, 0) / targets.length : null;
          const maxTarget = targets.length ? Math.max(...targets) : null;
          const minTarget = targets.length ? Math.min(...targets) : null;
          const buyCnt  = records.filter(r => isBuy(r.opinion)).length;
          const holdCnt = records.filter(r => r.opinion && !isBuy(r.opinion) && !isSell(r.opinion)).length;
          const sellCnt = records.filter(r => isSell(r.opinion)).length;

          const displayedRecords = consensusExpanded ? records : records.slice(0, 6);
          return (
            <section className="glass-panel" style={{ overflow:'clip' }}>
              {/* 헤더: 타이틀 | 요약 통계 | 기간 탭 */}
              <div style={{ padding:'0.6rem 1rem', borderBottom:'1px solid var(--glass-border)',
                display:'flex', alignItems:'center', flexWrap:'wrap', gap:'0.5rem' }}>
                <span style={{ fontSize:'0.8rem', fontWeight:600, color:'#b45309' }}>🎯 컨센서스 (목표주가)</span>
                {/* 요약 통계 — 목표주가 옆 */}
                <div style={{ display:'flex', gap:'0.8rem', fontSize:'0.75rem', flexWrap:'wrap', marginLeft:'0.5rem' }}>
                  <span>평균 <b style={{ color:'#b45309' }}>{fmtPrice(avgTarget)}</b></span>
                  <span style={{ color:'var(--text-secondary)' }}>최고 <b style={{ color:'#2563eb' }}>{fmtPrice(maxTarget)}</b></span>
                  <span style={{ color:'var(--text-secondary)' }}>최저 <b style={{ color:'#dc2626' }}>{fmtPrice(minTarget)}</b></span>
                  {(buyCnt + holdCnt + sellCnt) > 0 && (
                    <span style={{ color:'var(--text-secondary)', fontSize:'0.72rem' }}>
                      <span style={{ color:'#15803d' }}>매수{buyCnt}</span>
                      {' / '}
                      <span style={{ color:'#334155' }}>중립{holdCnt}</span>
                      {sellCnt > 0 && <><span> / </span><span style={{ color:'#dc2626' }}>매도{sellCnt}</span></>}
                    </span>
                  )}
                </div>
                {/* 기간 탭 — 오른쪽 끝 */}
                <div style={{ display:'flex', background:'rgba(15,23,42,0.05)', borderRadius:'6px', padding:'2px', gap:'1px', marginLeft:'auto' }}>
                  <span style={{ fontSize:'0.68rem', color:'var(--text-secondary)', padding:'0.2rem 0.4rem', alignSelf:'center' }}>{records.length}건</span>
                  {[6,12,24].map(m => (
                    <button key={m} onMouseDown={e => e.preventDefault()} onClick={() => setConsensusMonths(m)}
                      style={{ padding:'0.2rem 0.55rem', borderRadius:'4px', fontSize:'0.7rem', fontWeight:600,
                        border:'none', cursor:'pointer', transition:'all 0.15s',
                        background: consensusMonths === m ? 'rgba(217,119,6,0.25)' : 'transparent',
                        color: consensusMonths === m ? '#b45309' : 'var(--text-secondary)' }}>
                      {m}개월
                    </button>
                  ))}
                </div>
              </div>
              <div style={{ overflowX:'auto' }}>
                <table className="premium-table" style={{ width:'100%', minWidth:'640px' }}>
                  <thead><tr>
                    <th style={{ textAlign:'left', minWidth:'80px' }}>날짜</th>
                    <th style={{ textAlign:'left', minWidth:'90px' }}>증권사</th>
                    <th style={{ textAlign:'left', minWidth:'60px' }}>애널리스트</th>
                    <th style={{ textAlign:'center', minWidth:'55px' }}>의견</th>
                    <th style={{ textAlign:'right', minWidth:'90px' }}>목표주가</th>
                    <th style={{ textAlign:'right', minWidth:'80px' }}>직전대비</th>
                    <th style={{ textAlign:'left' }}>리포트</th>
                  </tr></thead>
                  <tbody>
                    {displayedRecords.map((r, i) => {
                      const pct = chgPct(r.target_price, r.prev_target_price);
                      return (
                        <tr key={r.id || i}>
                          <td style={{ color:'var(--text-secondary)', fontSize:'0.78rem' }}>{r.report_date}</td>
                          <td style={{ fontWeight:600, fontSize:'0.8rem' }}>{r.securities_firm}</td>
                          <td style={{ color:'var(--text-secondary)', fontSize:'0.75rem' }}>{r.analyst || '-'}</td>
                          <td style={{ textAlign:'center' }}>
                            <span style={{ fontSize:'0.72rem', fontWeight:700, color: opinionColor(r.opinion) }}>
                              {r.opinion || '-'}
                            </span>
                          </td>
                          <td style={{ textAlign:'right', fontWeight:700, color:'#b45309', fontSize:'0.82rem' }}>
                            {fmtPrice(r.target_price)}
                          </td>
                          <td style={{ textAlign:'right', fontSize:'0.75rem',
                            color: pct == null ? 'var(--text-secondary)' : parseFloat(pct) > 0 ? '#2563eb' : parseFloat(pct) < 0 ? '#dc2626' : 'var(--text-secondary)' }}>
                            {pct == null ? '-' : `${parseFloat(pct) > 0 ? '+' : ''}${pct}%`}
                          </td>
                          <td style={{ maxWidth:'240px', overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap',
                            fontSize:'0.72rem', color:'rgba(15,23,42,0.88)' }}>
                            {r.report_idx ? (
                              <a href={`https://consensus.hankyung.com/analysis/view/${r.report_idx}`}
                                target="_blank" rel="noopener noreferrer"
                                style={{ color:'#4f46e5', textDecoration:'none' }}>
                                {(r.report_title || '').replace(/\(\d{6}\)\s*/g, '').slice(0, 50)}
                              </a>
                            ) : (
                              <span>{(r.report_title || '-').slice(0, 50)}</span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              {/* 전체 보기 토글 */}
              {records.length > 6 && (
                <div style={{ textAlign:'center', padding:'0.5rem', borderTop:'1px solid var(--glass-border)' }}>
                  <button onClick={() => setConsensusExpanded(p => !p)}
                    style={{ fontSize:'0.75rem', padding:'0.3rem 1.2rem', borderRadius:'6px', cursor:'pointer',
                      background:'rgba(15,23,42,0.05)', border:'1px solid var(--glass-border)',
                      color:'var(--text-secondary)', fontWeight:600 }}>
                    {consensusExpanded ? `▲ 접기` : `▼ 전체 보기 (${records.length}건)`}
                  </button>
                </div>
              )}
            </section>
          );
        })()}

        {/* ── 현금흐름표 ── */}
        {(() => {
          const cfRows = [
            { key:'operating_cf', label:'영업활동현금흐름', hint:'영업에서 창출한 현금' },
            { key:'investing_cf', label:'투자활동현금흐름', hint:'설비·투자에 사용한 현금' },
            { key:'financing_cf', label:'재무활동현금흐름', hint:'차입·배당 등 재무활동' },
            { key:'capex',        label:'설비투자(CapEx)',  hint:'유형자산 취득(절대값) = FnGuide 유형자산의증가' },
            { key:'capex_intangible', label:'└ 무형자산 투자', hint:'무형자산 취득(개발비·소프트웨어 등) = FnGuide 무형자산의증가', optional:true },
            { key:'free_cf',      label:'잉여현금흐름(FCF)',hint:'영업CF - CapEx' },
            { key:'cash_end',     label:'기말현금',         hint:'기말 현금및현금성자산' },
            { key:'depreciation', label:'감가상각비',       hint:"현금흐름표 '감가상각비' 행 = FnGuide 표시값. 회사마다 사용권자산(리스) 상각 포함 여부가 다름 — 아래 내역 참고" },
            { key:'dep_ppe',      label:'└ 유형자산 감가상각', hint:'주석 공시 — 공장·설비 등', optional:true },
            { key:'dep_rou',      label:'└ 사용권자산 상각',  hint:'주석 공시 — 리스(빌린 건물·장비). 현금 지출이 아니며 CapEx 아님', optional:true },
            { key:'amort_intangible', label:'무형자산 상각', hint:'기타무형자산상각비 + 개발비상각', optional:true },
          ].filter(r => !r.optional || activeCfTable.some(t => t[r.key] != null));
          const cfColor = (key, val) => {
            if (val == null) return 'rgba(15,23,42,0.5)';
            if (key === 'investing_cf' || key === 'financing_cf') return 'rgba(15,23,42,0.7)';
            if (key === 'capex') return val > 0 ? '#b45309' : 'rgba(15,23,42,0.5)';
            return val > 0 ? '#2563eb' : '#dc2626';
          };
          const fmtCf = v => v == null ? '-' : (v >= 0 ? '+' : '') + v.toLocaleString() + '억';

          return (
              <section className="glass-panel" style={{ overflow:'clip' }}>
                <div style={{ padding:'0.6rem 1rem', borderBottom:'1px solid var(--glass-border)', display:'flex', alignItems:'center', gap:'0.6rem' }}>
                  <span style={{ fontSize:'0.8rem', fontWeight:600, color:'#7c3aed' }}>현금흐름표</span>
                  <div style={{ display:'flex', gap:'0.35rem' }}>
                    <button onClick={() => setCfPeriodTab('annual')} style={{ padding:'0.2rem 0.6rem', borderRadius:'6px', border:'none', cursor:'pointer', fontSize:'0.72rem', fontWeight:600, background: cfPeriodTab==='annual' ? 'rgba(37,99,235,0.22)' : 'rgba(15,23,42,0.06)', color: cfPeriodTab==='annual' ? '#2563eb' : 'var(--text-secondary)' }}>연간실적</button>
                    <button onClick={() => setCfPeriodTab('quarter')} style={{ padding:'0.2rem 0.6rem', borderRadius:'6px', border:'none', cursor:'pointer', fontSize:'0.72rem', fontWeight:600, background: cfPeriodTab==='quarter' ? 'rgba(124,58,237,0.22)' : 'rgba(15,23,42,0.06)', color: cfPeriodTab==='quarter' ? '#7c3aed' : 'var(--text-secondary)' }}>분기실적</button>
                  </div>
                  <span style={{ fontSize:'0.7rem', color:'var(--text-secondary)', marginLeft:'auto' }}>(억원)</span>
                </div>
                <div style={{ padding:'0.6rem 1rem', borderBottom:'1px solid var(--glass-border)' }}>
                  <ResponsiveContainer width="100%" height={220}>
                    <ComposedChart data={cfChartRows}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(15,23,42,0.08)" />
                      <XAxis dataKey="period" stroke="rgba(15,23,42,0.6)" />
                      <YAxis stroke="rgba(15,23,42,0.6)" />
                      <Tooltip />
                      <Legend />
                      <Bar dataKey="operating_cf" name="영업CF" fill="#0891b2" />
                      <Line type="monotone" dataKey="investing_cf" name="투자CF" stroke="#c2410c" strokeWidth={2} dot={false} />
                      <Line type="monotone" dataKey="financing_cf" name="재무CF" stroke="#7c3aed" strokeWidth={2} dot={false} />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>
                {activeCfTable.length === 0 ? (
                  <div style={{ padding:'1.5rem', textAlign:'center', fontSize:'0.85rem', color:'var(--text-secondary)' }}>
                    현금흐름 데이터 없음 — DART 미공시이거나 수집 전입니다
                  </div>
                ) : (
                  <div
                    ref={cfPeriodTab === 'quarter' ? cfQuarterScrollRef : undefined}
                    style={{
                      overflowX: cfPeriodTab === 'quarter' ? 'scroll' : 'visible',
                      overflowY:'hidden',
                      WebkitOverflowScrolling:'touch',
                      width:'100%',
                      display:'block',
                      borderTop:'1px solid rgba(100,116,139,0.18)',
                    }}
                  >
                  <table className="premium-table" style={{ width: cfPeriodTab === 'annual' ? '100%' : 'max-content', minWidth: cfPeriodTab === 'annual' ? '100%' : `${130 + (activeCfTable.length * 118)}px`, tableLayout: cfPeriodTab === 'annual' ? 'fixed' : 'auto' }}>
                    <thead><tr>
                      <th style={{ minWidth:'130px', position:'sticky', left:0, background:'rgba(255,255,255,0.97)' }}>항목</th>
                      {activeCfTable.map((t,i) => <th key={i} style={{ textAlign:'right', minWidth:'118px' }}>{t.period}</th>)}
                    </tr></thead>
                    <tbody>{cfRows.map(row => (
                      <tr key={row.key}>
                        <td title={row.hint} style={{ color:'var(--text-secondary)', fontWeight:600, whiteSpace:'nowrap', position:'sticky', left:0, background:'rgba(255,255,255,0.97)', cursor:'help' }}>{row.label}</td>
                        {activeCfTable.map((t,i) => (
                          <td key={i} style={{ textAlign:'right', color:cfColor(row.key, t[row.key]), whiteSpace:'nowrap' }}>
                            {fmtCf(t[row.key])}{cellStatusFor(t,row.key)}
                          </td>
                        ))}
                      </tr>
                    ))}</tbody>
                  </table>
                  <div style={{padding:'0.45rem 1rem',fontSize:'0.65rem',color:'var(--text-secondary)'}}>예외: 원문과 DB는 일치하나 FnGuide와 정의가 다른 칸 / 검증 불가: 독립 검증원이 없는 칸, KPI 분모에서 제외</div>
                  </div>
                )}
              </section>
          );
        })()}

        {/* ── 수주·품질 보조 신호 ── */}
        {stockQualitySignals && (
          <section className="glass-panel" style={{overflow:'clip'}}>
            <div style={{padding:'0.6rem 1rem', borderBottom:'1px solid var(--glass-border)', display:'flex', alignItems:'center', gap:'0.6rem', flexWrap:'wrap'}}>
              <span style={{fontSize:'0.8rem', fontWeight:600, color:'#0284c7'}}>🧭 수주·품질 보조지표</span>
              <span style={{fontSize:'0.68rem', padding:'1px 7px', borderRadius:'99px', background:'rgba(220,38,38,0.14)', color:'#b91c1c'}}>
                매수랭킹 미채택
              </span>
              <span style={{fontSize:'0.68rem', color:'var(--text-secondary)', marginLeft:'auto'}}>설명용 근거</span>
            </div>
            {(() => {
              const q = stockQualitySignals;
              const adv = q.contract_advance || {};
              const inv = q.inventory_sales || {};
              const cash = q.cash_conversion || {};
              const latestOrder = (q.recent_order_contracts || [])[0] || null;
              const fmtPct = v => v == null ? '-' : `${Number(v).toFixed(1)}%`;
              const fmtEok = v => v == null ? '-' : `${Number(v).toLocaleString('ko-KR', {maximumFractionDigits:1})}억`;
              const metricCards = [
                {
                  label:'선수금/계약부채',
                  value: adv.advance_억 != null ? fmtEok(adv.advance_억) : '-',
                  sub: adv.fiscal_year ? `${adv.fiscal_year}Q${adv.fiscal_quarter} · 매출대비 ${fmtPct(adv.advance_to_revenue_pct)}` : '데이터 없음',
                  tone: adv.signal_score >= 4 && adv.quality_flag === 'ok' ? '#047857' : '#334155',
                },
                {
                  label:'최근 수주공시',
                  value: latestOrder ? fmtEok(latestOrder.contract_amount_억) : '-',
                  sub: latestOrder ? `${latestOrder.rcept_dt || '-'} · 매출대비 ${fmtPct(latestOrder.revenue_ratio_pct)}` : '최근 대형 수주공시 없음',
                  tone: latestOrder && Number(latestOrder.revenue_ratio_pct || 0) >= 10 ? '#047857' : '#334155',
                },
                {
                  label:'현금전환',
                  value: cash.fcf_4q_억 != null ? fmtEok(cash.fcf_4q_억) : '-',
                  sub: cash.fiscal_year ? `${cash.fiscal_year}Q${cash.fiscal_quarter} · ${cash.signal_label || '중립'}` : '데이터 없음',
                  tone: cash.risk_score >= 4 ? '#dc2626' : cash.signal_score >= 4 ? '#047857' : '#334155',
                },
                {
                  label:'재고·매출·수주',
                  value: inv.inventory_억 != null ? fmtEok(inv.inventory_억) : '-',
                  sub: inv.fiscal_year ? `${inv.fiscal_year}Q${inv.fiscal_quarter} · ${inv.signal_label || '중립'}` : '데이터 없음',
                  tone: inv.risk_score >= 4 ? '#dc2626' : inv.signal_score >= 4 ? '#b45309' : '#334155',
                },
              ];
              return (
                <div style={{padding:'0.75rem 1rem', display:'flex', flexDirection:'column', gap:'0.7rem'}}>
                  <div style={{display:'grid', gridTemplateColumns:isMobile?'1fr':'repeat(4,minmax(0,1fr))', gap:'0.55rem'}}>
                    {metricCards.map(c => (
                      <div key={c.label} style={{padding:'0.58rem 0.65rem', borderRadius:8, background:'rgba(15,23,42,0.03)', border:'1px solid rgba(15,23,42,0.2)'}}>
                        <div style={{fontSize:'0.64rem', color:'var(--text-secondary)', marginBottom:3}}>{c.label}</div>
                        <div style={{fontSize:'0.9rem', fontWeight:900, color:c.tone}}>{c.value}</div>
                        <div style={{fontSize:'0.62rem', color:'rgba(15,23,42,0.88)', marginTop:3, lineHeight:1.45}}>{c.sub}</div>
                      </div>
                    ))}
                  </div>
                  <div style={{display:'flex', gap:'0.45rem', flexWrap:'wrap'}}>
                    {(q.positive_flags || []).map(flag => (
                      <span key={`p-${flag}`} style={{fontSize:'0.68rem', padding:'0.18rem 0.5rem', borderRadius:'99px', background:'rgba(5,150,105,0.12)', color:'#047857', border:'1px solid rgba(5,150,105,0.22)'}}>+ {flag}</span>
                    ))}
                    {(q.caution_flags || []).map(flag => (
                      <span key={`c-${flag}`} style={{fontSize:'0.68rem', padding:'0.18rem 0.5rem', borderRadius:'99px', background:'rgba(217,119,6,0.10)', color:'#b45309', border:'1px solid rgba(217,119,6,0.22)'}}>주의: {flag}</span>
                    ))}
                    {!(q.positive_flags || []).length && !(q.caution_flags || []).length && (
                      <span style={{fontSize:'0.68rem', color:'rgba(15,23,42,0.88)'}}>특이 신호 없음</span>
                    )}
                  </div>
                  <div style={{fontSize:'0.68rem', lineHeight:1.55, color:'rgba(15,23,42,0.88)', borderTop:'1px solid rgba(15,23,42,0.2)', paddingTop:'0.55rem'}}>
                    {q.backtest_note || '이 지표는 후보 설명용으로만 표시합니다.'}
                  </div>
                </div>
              );
            })()}
          </section>
        )}

        {/* ── 매입재료비 / 재고자산 / 수주잔고 ── */}
        {stockExtra && (
          <section className="glass-panel" style={{overflow:'clip'}}>
            <div style={{padding:'0.6rem 1rem', borderBottom:'1px solid var(--glass-border)', display:'flex', alignItems:'center', gap:'0.6rem', flexWrap:'wrap'}}>
              <span style={{fontSize:'0.8rem', fontWeight:600, color:'#b45309'}}>📦 원가·재고·수주</span>
              {stockChData?.has_ofs_annual && <span style={{fontSize:'0.7rem', padding:'1px 7px', borderRadius:'99px', background:'rgba(79,70,229,0.18)', color:'#4f46e5'}}>연결+별도</span>}
              <span style={{fontSize:'0.7rem', color:'var(--text-secondary)', marginLeft:'auto'}}>(억원)</span>
            </div>
            {(() => {
              const costRows = stockExtra.cost_quarterly || [];
              const backlogRows = stockExtra.order_backlog || [];
              const matAnnual = stockExtra.material_annual || [];
              const avail = stockChData?.availability || {};
              const fmtV = v => v == null ? '-' : Number(v).toLocaleString();
              const asNum = v => Number.isFinite(Number(v)) ? Number(v) : null;
              const periodRank = r => ((asNum(r?.year) || 0) * 10) + (asNum(r?.quarter) || 0);
              const UnavailBadge = ({reason}) => reason
                ? <span style={{fontSize:'0.72rem', color:'rgba(15,23,42,0.88)', fontStyle:'italic'}}>{reason}</span>
                : null;

              // 연간 컬럼: 재고Q4 + 원재료 + 수주잔고 합산
              const yearSet = new Set();
              costRows.filter(r => asNum(r.quarter) === 4 && r.inventory != null).forEach(r => yearSet.add(asNum(r.year)));
              matAnnual.forEach(r => yearSet.add(asNum(r.year)));
              backlogRows.forEach(r => yearSet.add(asNum(r.year)));
              (stockChData?.order_backlog || []).forEach(r => yearSet.add(asNum(r.year)));
              const annualYears = [...yearSet].filter(Boolean).sort((a,b) => a-b).slice(-7);

              // 수주잔고: stock-extra + ch-data 병합 (중복제거)
              const mergedBacklog = [...backlogRows];
              (stockChData?.order_backlog || []).forEach(b => {
                if (!mergedBacklog.find(x => asNum(x.year) === asNum(b.year) && (asNum(x.quarter) || 4) === (asNum(b.quarter) || 4)))
                  mergedBacklog.push(b);
              });

              const recentCost = [...costRows]
                .filter(r => asNum(r.quarter) > 0)
                .sort((a, b) => periodRank(a) - periodRank(b))
                .slice(-9);

              return (
                <div>
                  {/* ── 연간 추이 테이블 ── */}
                  <div style={{overflowX:'auto', WebkitOverflowScrolling:'touch'}}>
                    <table className="premium-table" style={{width:'max-content', minWidth:'100%'}}>
                      <thead><tr>
                        <th style={{minWidth:'150px', position:'sticky', left:0, background:'rgba(255,255,255,0.97)'}}>연간 추이</th>
                        {annualYears.length > 0
                          ? annualYears.map(y => <th key={y} style={{textAlign:'right', minWidth:'90px'}}>{y}년</th>)
                          : <th style={{textAlign:'left', color:'rgba(15,23,42,0.88)', fontWeight:'normal'}}>—</th>
                        }
                      </tr></thead>
                      <tbody>
                        {/* 재고자산 연말 */}
                        <tr>
                          <td style={{color:'#b45309', fontWeight:600, whiteSpace:'nowrap', position:'sticky', left:0, background:'rgba(255,255,255,0.97)'}}>재고자산(연말)</td>
                          {annualYears.length > 0
                            ? annualYears.map(y => {
                                const r = costRows.find(x => asNum(x.year) === y && asNum(x.quarter) === 4);
                                return <td key={y} style={{textAlign:'right'}}>{(r?.inventory != null && r.inventory > 0) ? fmtV(r.inventory) : '—'}</td>;
                              })
                            : <td style={{paddingLeft:'0.5rem'}}><UnavailBadge reason={avail.inventory?.reason || '재고자산 미수집'} /></td>
                          }
                        </tr>
                        {/* 원재료 매입액 */}
                        <tr>
                          <td style={{color:'#c2410c', fontWeight:600, whiteSpace:'nowrap', position:'sticky', left:0, background:'rgba(255,255,255,0.97)'}}>원재료매입액</td>
                          {annualYears.length > 0
                            ? annualYears.map(y => {
                                const m = matAnnual.find(x => asNum(x.year) === y);
                                return <td key={y} style={{textAlign:'right', color: m ? '#c2410c' : 'rgba(15,23,42,0.88)'}}>
                                  {m?.material_purchase != null ? Number(m.material_purchase).toLocaleString() : '—'}
                                </td>;
                              })
                            : <td style={{paddingLeft:'0.5rem'}}><UnavailBadge reason={avail.material_purchase?.reason || '사업보고서 미제공'} /></td>
                          }
                        </tr>
                        {/* 수주잔고 */}
                        <tr>
                          <td style={{color:'#047857', fontWeight:600, whiteSpace:'nowrap', position:'sticky', left:0, background:'rgba(255,255,255,0.97)'}}>수주잔고</td>
                          {annualYears.length > 0
                            ? annualYears.map(y => {
                                const b = mergedBacklog.find(x => asNum(x.year) === y && ([4,0,null,undefined].includes(asNum(x.quarter))));
                                const v = b?.backlog_억 ?? b?.backlog_amount;
                                return <td key={y} style={{textAlign:'right', color: v != null ? '#047857' : 'rgba(15,23,42,0.88)'}}>
                                  {v != null ? (Number.isFinite(v) ? Number(v).toLocaleString() : '—') : '—'}
                                </td>;
                              })
                            : <td style={{paddingLeft:'0.5rem'}}><UnavailBadge reason={avail.order_backlog?.reason || '사업보고서 미제공'} /></td>
                          }
                        </tr>
                        {/* 연간 연도는 있지만 수주잔고만 없는 경우 이유 표시 */}
                        {annualYears.length > 0 && mergedBacklog.length === 0 && avail.order_backlog?.reason && (
                          <tr>
                            <td colSpan={annualYears.length + 1} style={{padding:'0.2rem 0.75rem'}}>
                              <UnavailBadge reason={`수주잔고: ${avail.order_backlog.reason}`} />
                            </td>
                          </tr>
                        )}
                        {/* 연간 연도는 있지만 원재료만 없는 경우 이유 표시 */}
                        {annualYears.length > 0 && matAnnual.length === 0 && avail.material_purchase?.reason && (
                          <tr>
                            <td colSpan={annualYears.length + 1} style={{padding:'0.2rem 0.75rem'}}>
                              <UnavailBadge reason={`원재료매입액: ${avail.material_purchase.reason}`} />
                            </td>
                          </tr>
                        )}
                      </tbody>
                    </table>
                  </div>

                  {/* ── 분기별 재고자산 ── */}
                  {recentCost.length > 0 ? (
                    <div style={{overflowX:'auto', WebkitOverflowScrolling:'touch', borderTop:'1px solid var(--glass-border)'}}>
                      <table className="premium-table" style={{width:'max-content', minWidth:'100%'}}>
                        <thead><tr>
                          <th style={{minWidth:'140px', position:'sticky', left:0, background:'rgba(255,255,255,0.97)'}}>분기별 재고</th>
                          {recentCost.map((r,i) => <th key={i} style={{textAlign:'right', minWidth:'90px'}}>{r.year}Q{r.quarter}</th>)}
                        </tr></thead>
                        <tbody>
                          <tr>
                            <td style={{color:'#b45309', fontWeight:600, whiteSpace:'nowrap', position:'sticky', left:0, background:'rgba(255,255,255,0.97)'}}>재고자산</td>
                            {recentCost.map((r,i) => (
                              <td key={i} style={{textAlign:'right'}}>{r.inventory != null ? fmtV(r.inventory) : '—'}</td>
                            ))}
                          </tr>
                          {recentCost.some(r => r.material_cost != null) && (
                            <tr>
                              <td style={{color:'#c2410c', fontWeight:600, whiteSpace:'nowrap', position:'sticky', left:0, background:'rgba(255,255,255,0.97)'}}>매입재료비</td>
                              {recentCost.map((r,i) => (
                                <td key={i} style={{textAlign:'right', color: r.material_cost != null ? 'rgba(15,23,42,0.88)' : 'rgba(15,23,42,0.3)'}}>
                                  {r.material_cost != null && r.material_cost_basis === 'quarterly' ? fmtV(r.material_cost) : '—'}
                                </td>
                              ))}
                            </tr>
                          )}
                        </tbody>
                      </table>
                    </div>
                  ) : (
                    <div style={{padding:'0.4rem 1rem', borderTop:'1px solid var(--glass-border)'}}>
                      <UnavailBadge reason="분기 재고 미수집" />
                    </div>
                  )}
                </div>
              );
            })()}
          </section>
        )}

        {parentVsConsolidated?.rows?.length > 0 && (() => {
          const rows = parentVsConsolidated.rows.slice(-5);
          const illusion = parentVsConsolidated.illusion || {};
          const latest = rows[rows.length - 1];
          const maxRevenue = Math.max(...rows.flatMap(r => [r.cfs_revenue, r.ofs_revenue].filter(v => v != null)), 1);
          const barWidth = value => `${Math.max(2, Math.min(100, Math.abs(Number(value || 0)) / maxRevenue * 100))}%`;
          return (
            <section className="glass-panel" style={{overflow:'clip', border:`1px solid ${illusion.flag ? 'rgba(217,119,6,0.45)' : 'var(--glass-border)'}`}}>
              <div style={{padding:'0.6rem 1rem', borderBottom:'1px solid var(--glass-border)', display:'flex', alignItems:'center', gap:'0.55rem', flexWrap:'wrap'}}>
                <span style={{fontSize:'0.8rem', fontWeight:800, color:'#7c3aed'}}>🏢 본사 vs 연결 매출</span>
                <span style={{fontSize:'0.68rem', color:'var(--text-secondary)'}}>연결 − 별도 = 자회사 기여(근사)</span>
                {illusion.flag && <span style={{fontSize:'0.66rem', fontWeight:800, padding:'0.16rem 0.42rem', borderRadius:5, color:'#b45309', background:'rgba(217,119,6,0.12)', border:'1px solid rgba(217,119,6,0.35)'}}>연결 착시 주의</span>}
              </div>
              <div style={{padding:'0.55rem 1rem 0.25rem', fontSize:'0.7rem', lineHeight:1.5, color: illusion.flag ? '#92400e' : 'var(--text-secondary)'}}>
                {illusion.flag ? illusion.reason : '연결 매출과 본사(별도) 매출의 성장 경로를 비교합니다.'}
              </div>
              <div style={{padding:'0.2rem 1rem 0.75rem', display:'grid', gap:'0.42rem'}}>
                {rows.map(row => (
                  <div key={row.year} style={{display:'grid', gridTemplateColumns:'42px 1fr', gap:'0.5rem', alignItems:'center'}}>
                    <span style={{fontSize:'0.68rem', color:'var(--text-secondary)'}}>{row.year}</span>
                    <div style={{display:'grid', gap:'0.18rem'}}>
                      <div style={{display:'flex', alignItems:'center', gap:'0.42rem'}}>
                        <span style={{width:42, fontSize:'0.62rem', color:'#2563eb'}}>연결</span>
                        <div style={{flex:1, height:8, background:'rgba(37,99,235,0.09)', borderRadius:3}}><div style={{width:barWidth(row.cfs_revenue), height:'100%', background:'#2563eb', borderRadius:3}} /></div>
                        <span style={{width:72, textAlign:'right', fontSize:'0.65rem'}}>{formatWon(row.cfs_revenue)}</span>
                      </div>
                      <div style={{display:'flex', alignItems:'center', gap:'0.42rem'}}>
                        <span style={{width:42, fontSize:'0.62rem', color:'#7c3aed'}}>별도</span>
                        <div style={{flex:1, height:8, background:'rgba(124,58,237,0.09)', borderRadius:3}}><div style={{width:barWidth(row.ofs_revenue), height:'100%', background:'#7c3aed', borderRadius:3}} /></div>
                        <span style={{width:72, textAlign:'right', fontSize:'0.65rem'}}>{formatWon(row.ofs_revenue)}</span>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
              {latest?.subsidiary_share != null && <div style={{padding:'0.45rem 1rem', borderTop:'1px solid var(--glass-border)', fontSize:'0.68rem', color:'var(--text-secondary)'}}>
                최근 {latest.year}년 자회사 기여 비중 약 <b style={{color: latest.subsidiary_share >= 0.15 ? '#b45309' : '#334155'}}>{(latest.subsidiary_share * 100).toFixed(1)}%</b> · {parentVsConsolidated.note}
              </div>}
            </section>
          );
        })()}

        {/* ── 사업현황 (CH시트: 부문별매출/직원수/매출채권/분기P&L) ── */}
        {stockChData && (() => {
          const cd = stockChData;
          const fmt = v => v == null ? '-' : Number(v).toLocaleString();
          const fmtPct = (a, b) => (a != null && b != null && b !== 0) ? `${((a/b)*100).toFixed(1)}%` : '-';
          const posNeg = v => ({color: v > 0 ? '#047857' : v < 0 ? '#dc2626' : 'rgba(15,23,42,0.88)'});

          const segs = cd.segments || {};
          const hasSegs = segs.has_breakdown && (segs.rows || []).length > 0;
          const empList = cd.employees || [];
          const arList = cd.trade_receivable || [];
          const sgaList = cd.sga || [];
          const fin = [...(cd.financials || [])].sort((a,b) => Number(a.year || 0) - Number(b.year || 0));
          const avail = cd.availability || {};
          const hasAny = hasSegs || empList.length > 0 || arList.length > 0 || sgaList.length > 0;
          const UnavailNote = ({reason}) => reason
            ? <div style={{padding:'0.3rem 1rem', fontSize:'0.72rem', color:'rgba(15,23,42,0.88)', fontStyle:'italic'}}>{reason}</div>
            : null;

          if (!hasAny) return null;

          // 세그먼트: 연도별 그룹
          const segByYear = {};
          if (hasSegs) {
            (segs.rows || []).forEach(r => {
              const key = `${r.year}`;
              if (!segByYear[key]) segByYear[key] = [];
              segByYear[key].push(r);
            });
          }
	          const segYears = Object.keys(segByYear).sort((a,b) => Number(a) - Number(b)).slice(-5);
          // 고유 부문명
          const segNames = [...new Set((segs.rows||[]).map(r => r.segment_name))];

          return (
            <section className="glass-panel" style={{overflow:'clip'}}>
              <div style={{padding:'0.6rem 1rem', borderBottom:'1px solid var(--glass-border)', display:'flex', alignItems:'center', gap:'0.6rem', flexWrap:'wrap'}}>
                <span style={{fontSize:'0.8rem', fontWeight:700, color:'#0284c7'}}>📊 사업현황</span>
                {hasSegs && <span style={{fontSize:'0.72rem', padding:'2px 8px', borderRadius:'99px', background:'rgba(2,132,199,0.12)', color:'#0284c7'}}>{segs.source === 'dart_api' ? 'DART API 세그먼트' : 'DB 세그먼트'}</span>}
                {empList.length > 0 && <span style={{fontSize:'0.72rem', padding:'2px 8px', borderRadius:'99px', background:'rgba(5,150,105,0.12)', color:'#047857'}}>직원수 {(empList[0]?.total_emp ?? empList[0]?.emp_no)?.toLocaleString()}명 ({empList[0]?.acmtn_dscd || '연결'})</span>}
                {cd.has_ofs_annual && <span style={{fontSize:'0.7rem', padding:'1px 7px', borderRadius:'99px', background:'rgba(79,70,229,0.18)', color:'#4f46e5'}}>연결+별도</span>}
                <span style={{fontSize:'0.7rem', color:'var(--text-secondary)', marginLeft:'auto'}}>(억원)</span>
              </div>

              {/* ── 부문별 매출 ── */}
              {hasSegs && segNames.length > 0 && (
                <div style={{padding:'0.5rem 0', borderBottom:'1px solid var(--glass-border)'}}>
                  <div style={{fontSize:'0.75rem', fontWeight:600, color:'#0284c7', padding:'0 1rem 0.3rem'}}>부문별 매출액</div>
                  <div style={{overflowX:'auto', WebkitOverflowScrolling:'touch'}}>
                    <table className="premium-table" style={{width:'max-content', minWidth:'100%'}}>
                      <thead><tr>
                        <th style={{minWidth:'150px', position:'sticky', left:0, background:'rgba(255,255,255,0.97)'}}>사업부문</th>
                        {segYears.map(y => <th key={y} style={{textAlign:'right', minWidth:'90px'}}>{y}년</th>)}
                      </tr></thead>
                      <tbody>
                        {segNames.map(nm => (
                          <tr key={nm}>
                            <td style={{color:'#2563eb', fontWeight:600, whiteSpace:'nowrap', position:'sticky', left:0, background:'rgba(255,255,255,0.97)'}}>{nm}</td>
                            {segYears.map(y => {
                              const r = (segByYear[y]||[]).find(x => x.segment_name === nm);
                              const rev = r?.revenue != null ? Math.round(r.revenue/1e8) : null;
                              return <td key={y} style={{textAlign:'right'}}>{rev != null ? rev.toLocaleString() : '-'}</td>;
                            })}
                          </tr>
                        ))}
                        {/* 합계행 */}
                        {(segs.totals||[]).length > 0 && (
                          <tr style={{borderTop:'1px solid var(--glass-border)'}}>
                            <td style={{color:'rgba(15,23,42,0.88)', fontWeight:600, position:'sticky', left:0, background:'rgba(255,255,255,0.97)'}}>합계</td>
                            {segYears.map(y => {
                              const t = (segs.totals||[]).find(x => String(x.year) === y);
                              return <td key={y} style={{textAlign:'right', color:'rgba(15,23,42,0.88)'}}>{t?.revenue != null ? Math.round(t.revenue).toLocaleString() : '-'}</td>;
                            })}
                          </tr>
                        )}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {/* 부문별 미공시 표시 */}
              {!hasSegs && <UnavailNote reason={avail.segments?.reason || '사업부문 별도공시 없음'} />}

              {/* ── 직원수 + 매출채권 + 판관비 ── */}
              {empList.length === 0 && <UnavailNote reason={avail.employees?.reason || '직원현황 사업보고서 미제공'} />}
              {(empList.length > 0 || arList.length > 0 || sgaList.length > 0) && (
                <div style={{display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(180px, 1fr))', gap:'0', borderBottom:'1px solid var(--glass-border)'}}>
                  {empList.length > 0 && (
                    <div style={{padding:'0.8rem 1rem', borderRight:'1px solid var(--glass-border)'}}>
                      <div style={{fontSize:'0.75rem', fontWeight:600, color:'#047857', marginBottom:'0.5rem'}}>👥 직원 현황</div>
                      <div style={{display:'flex', flexDirection:'column', gap:'4px'}}>
                        {empList.slice(0,5).map((e,i) => {
                          const total = e.total_emp ?? e.emp_no;
                          const male = e.male_emp;
                          const female = e.female_emp;
                          const tenure = e.avg_tenure_years;
                          return (
                            <div key={i} style={{fontSize:'0.78rem'}}>
                              <div style={{display:'flex', justifyContent:'space-between'}}>
                                <span style={{color:'rgba(15,23,42,0.88)'}}>{e.year}년{e.reprt_code==='11011'?'':'(반기)'}</span>
                                <span style={{color:'#047857', fontWeight:600}}>{total?.toLocaleString()}명</span>
                              </div>
                              {(male || female) ? (
                                <div style={{color:'rgba(15,23,42,0.88)', fontSize:'0.72rem'}}>
                                  남 {male?.toLocaleString()} / 여 {female?.toLocaleString()}
                                  {tenure ? ` · 평균 ${tenure}년` : ''}
                                </div>
                              ) : null}
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}
                  {arList.length > 0 && (
                    <div style={{padding:'0.8rem 1rem', borderRight: sgaList.length>0 ? '1px solid var(--glass-border)' : 'none'}}>
                      <div style={{fontSize:'0.75rem', fontWeight:600, color:'#c2410c', marginBottom:'0.5rem'}}>📑 매출채권</div>
                      <div style={{display:'flex', flexDirection:'column', gap:'4px'}}>
                        {arList.map((e,i) => (
                          <div key={i} style={{display:'flex', justifyContent:'space-between', fontSize:'0.78rem'}}>
                            <span style={{color:'rgba(15,23,42,0.88)'}}>{e.year}년</span>
                            <span style={{color:'#c2410c', fontWeight:600}}>{fmt(e.ar_억)}억</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                  {sgaList.length > 0 && (
                    <div style={{padding:'0.8rem 1rem'}}>
                      <div style={{fontSize:'0.75rem', fontWeight:600, color:'#9333ea', marginBottom:'0.5rem'}}>📋 판매비·관리비</div>
                      <div style={{display:'flex', flexDirection:'column', gap:'4px'}}>
                        {sgaList.map((e,i) => {
                          const finRow = fin.find(f => f.year === e.year);
                          const sgaPct = finRow?.rev_억 > 0 ? ((e.sga_억 / finRow.rev_억)*100).toFixed(1) : null;
                          return (
                            <div key={i} style={{fontSize:'0.78rem'}}>
                              <div style={{display:'flex', justifyContent:'space-between'}}>
                                <span style={{color:'rgba(15,23,42,0.88)'}}>{e.year}년</span>
                                <span style={{color:'#9333ea', fontWeight:600}}>{fmt(e.sga_억)}억</span>
                              </div>
                              {sgaPct && <div style={{color:'rgba(15,23,42,0.88)', fontSize:'0.72rem'}}>매출 대비 {sgaPct}%</div>}
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>
              )}

            </section>
          );
        })()}


        {viewCompanyIntel?.stock_code === selectedStock && (
          <section className="glass-panel" style={{ padding:'0.95rem 1.05rem', display:'grid', gap:'0.9rem' }}>
            <div style={{ display:'flex', alignItems:'flex-start', justifyContent:'space-between', gap:'0.8rem', flexWrap:'wrap' }}>
              <div>
                <h3 style={{ fontSize:'0.98rem', fontWeight:800, marginBottom:'0.24rem' }}>체리형부식 기업분석</h3>
                <p style={{ margin:0, fontSize:'0.74rem', color:'var(--text-secondary)' }}>
                  기업명 검색 후 자동 실행 · {viewCompanyIntel.stock_name} ({viewCompanyIntel.stock_code})
                </p>
              </div>
              <div style={{ display:'flex', gap:'0.45rem', flexWrap:'wrap', justifyContent:'flex-end' }}>
                <span className="chip">{viewCompanyIntel.sector || "섹터 미분류"}</span>
                <span className="chip">{viewCompanyIntel.industry || "업종 미분류"}</span>
                <span className="chip chip--soft">
                  업데이트 {(() => {
                    const raw = viewCompanyIntel.generated_at || viewCompanyIntel.updated_at || null;
                    return raw ? String(raw).slice(0, 10) : '-';
                  })()}
                </span>
              </div>
            </div>

            <div style={{ display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(220px, 1fr))', gap:'0.75rem' }}>
              <article className="glass-panel" style={{ padding:'0.85rem' }}>
                <h4 style={{ margin:'0 0 0.45rem', fontSize:'0.82rem', fontWeight:800 }}>사업 포지션</h4>
                <p style={{ margin:'0 0 0.65rem', fontSize:'0.77rem', lineHeight:1.6 }}>
                  {viewCompanyIntel.value_chain_position || "밸류체인 포지션을 정리 중입니다."}
                </p>
                <div style={{ display:'grid', gap:'0.45rem' }}>
                  <div>
                    <strong style={{ display:'block', marginBottom:'0.18rem', fontSize:'0.71rem', color:'var(--text-secondary)' }}>사업 모델</strong>
                    <p style={{ margin:0, fontSize:'0.75rem', lineHeight:1.55 }}>
                      {viewCompanyIntel.business_model || "사업 모델 요약이 아직 없습니다."}
                    </p>
                  </div>
                  <div>
                    <strong style={{ display:'block', marginBottom:'0.18rem', fontSize:'0.71rem', color:'var(--text-secondary)' }}>사이클</strong>
                    <p style={{ margin:0, fontSize:'0.75rem', lineHeight:1.55 }}>
                      {viewCompanyIntel.cycle_type || "사이클 판별 전입니다."}
                    </p>
                  </div>
                </div>
              </article>

              <article className="glass-panel" style={{ padding:'0.85rem' }}>
                <h4 style={{ margin:'0 0 0.45rem', fontSize:'0.82rem', fontWeight:800 }}>강세 논거</h4>
                <ul style={{ margin:0, paddingLeft:'1rem', display:'grid', gap:'0.34rem', fontSize:'0.75rem', lineHeight:1.55 }}>
                  {(viewCompanyIntel.bull_points || []).length ? (
                    viewCompanyIntel.bull_points.map((point, index) => <li key={`bull-${index}`}>{point}</li>)
                  ) : (
                    <li>강세 포인트를 정리 중입니다.</li>
                  )}
                </ul>
              </article>

              <article className="glass-panel" style={{ padding:'0.85rem' }}>
                <h4 style={{ margin:'0 0 0.45rem', fontSize:'0.82rem', fontWeight:800 }}>약세 논거</h4>
                <ul style={{ margin:0, paddingLeft:'1rem', display:'grid', gap:'0.34rem', fontSize:'0.75rem', lineHeight:1.55 }}>
                  {(viewCompanyIntel.bear_points || []).length ? (
                    viewCompanyIntel.bear_points.map((point, index) => <li key={`bear-${index}`}>{point}</li>)
                  ) : (
                    <li>리스크 포인트를 정리 중입니다.</li>
                  )}
                </ul>
              </article>
            </div>

            <div style={{ display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(220px, 1fr))', gap:'0.75rem' }}>
              <article className="glass-panel" style={{ padding:'0.85rem' }}>
                <h4 style={{ margin:'0 0 0.5rem', fontSize:'0.82rem', fontWeight:800 }}>핵심 제품</h4>
                <div className="chip-row">
                  {(viewCompanyIntel.main_products || []).length ? (
                    viewCompanyIntel.main_products.map((item, index) => (
                      <span key={`product-${index}`} className="chip">
                        {item}
                      </span>
                    ))
                  ) : (
                    <span className="muted">핵심 제품 정리 중</span>
                  )}
                </div>
              </article>

              <article className="glass-panel" style={{ padding:'0.85rem' }}>
                <h4 style={{ margin:'0 0 0.5rem', fontSize:'0.82rem', fontWeight:800 }}>차별점</h4>
                <div className="chip-row">
                  {(viewCompanyIntel.differentiations || []).length ? (
                    viewCompanyIntel.differentiations.map((item, index) => (
                      <span key={`diff-${index}`} className="chip chip--accent">
                        {item}
                      </span>
                    ))
                  ) : (
                    <span className="muted">차별화 포인트 정리 중</span>
                  )}
                </div>
              </article>

              <article className="glass-panel" style={{ padding:'0.85rem' }}>
                <h4 style={{ margin:'0 0 0.5rem', fontSize:'0.82rem', fontWeight:800 }}>비교 관점</h4>
                <p style={{ margin:'0 0 0.6rem', fontSize:'0.75rem', lineHeight:1.6 }}>
                  {viewCompanyIntel.comparison_summary || "동종 기업 대비 비교 관점을 생성하는 중입니다."}
                </p>
                {viewCompanyIntel.period_comparison_summary && (
                  <p style={{ margin:'0 0 0.6rem', fontSize:'0.73rem', lineHeight:1.55, color:'var(--text-secondary)' }}>
                    {viewCompanyIntel.period_comparison_summary}
                  </p>
                )}
                <div className="chip-row">
                  {(viewCompanyIntel.peer_candidates || []).length ? (
                    viewCompanyIntel.peer_candidates.map((item, index) => (
                      <span key={item?.stock_code || `peer-${index}`} className="chip chip--soft" title={item?.rationale || ''}>
                        {typeof item === 'string' ? item : `${item?.stock_name || ''} · ${item?.stock_code || ''}`}
                      </span>
                    ))
                  ) : (
                    <span className="muted">비교 기업 추천 준비 중</span>
                  )}
                </div>
              </article>
            </div>

            {Array.isArray(viewCompanyIntel.learning_timeline) && viewCompanyIntel.learning_timeline.length > 0 && (
              <div style={{ display:'grid', gap:'0.75rem' }}>
                <div style={{ display:'flex', alignItems:'baseline', justifyContent:'space-between', gap:'0.6rem', flexWrap:'wrap' }}>
                  <h4 style={{ margin:0, fontSize:'0.84rem', fontWeight:800 }}>기간별 학습 비교</h4>
                  <span style={{ fontSize:'0.7rem', color:'var(--text-secondary)' }}>
                    날짜 정제 {viewCompanyIntel.date_quality?.normalized_report_dates || 0}건 · 의심 날짜 {viewCompanyIntel.date_quality?.suspect_cherry_report_dates || 0}건
                  </span>
                </div>
                <div style={{ display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(210px, 1fr))', gap:'0.7rem' }}>
                  {viewCompanyIntel.learning_timeline.map((period) => (
                    <article key={period.period} className="glass-panel" style={{ padding:'0.8rem' }}>
                      <div style={{ display:'flex', alignItems:'center', justifyContent:'space-between', gap:'0.5rem', marginBottom:'0.45rem' }}>
                        <strong style={{ fontSize:'0.8rem' }}>{period.period}</strong>
                        <span style={{ fontSize:'0.69rem', color:'var(--text-secondary)' }}>
                          보고서 {period.reports_count || 0} · 메시지 {period.messages_count || 0}
                        </span>
                      </div>
                      <div className="chip-row" style={{ marginBottom:'0.55rem' }}>
                        {(period.focus_tags || []).length ? (
                          period.focus_tags.map((tag, index) => (
                            <span key={`${period.period}-tag-${index}`} className="chip chip--soft">
                              {tag}
                            </span>
                          ))
                        ) : (
                          <span className="muted">학습 태그 추출 중</span>
                        )}
                      </div>
                      <p style={{ margin:'0 0 0.45rem', fontSize:'0.73rem', color:'var(--text-secondary)', lineHeight:1.5 }}>
                        {(period.top_keywords || []).length ? period.top_keywords.join(', ') : '대표 키워드 집계 중'}
                      </p>
                      {(period.sample_dates || []).length > 0 && (
                        <div style={{ fontSize:'0.68rem', color:'var(--text-secondary)' }}>
                          정제 날짜 예시: {period.sample_dates.slice(0, 3).join(' / ')}
                        </div>
                      )}
                    </article>
                  ))}
                </div>
              </div>
            )}

            {(viewCompanyIntel.analyst_view?.consensus_count > 0 || viewCompanyIntel.analyst_view?.extract_count > 0) && (
              <div style={{ display:'grid', gap:'0.75rem' }}>
                <div style={{ display:'flex', alignItems:'baseline', justifyContent:'space-between', gap:'0.6rem', flexWrap:'wrap' }}>
                  <h4 style={{ margin:0, fontSize:'0.84rem', fontWeight:800 }}>체리형부식 vs 애널리스트 비교</h4>
                  <span style={{ fontSize:'0.7rem', color:'var(--text-secondary)' }}>
                    컨센서스 {viewCompanyIntel.analyst_view?.consensus_count || 0}건 · PDF 추출 {viewCompanyIntel.analyst_view?.extract_count || 0}건
                  </span>
                </div>

                <div style={{ display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(220px, 1fr))', gap:'0.7rem' }}>
                  <article className="glass-panel" style={{ padding:'0.85rem' }}>
                    <h4 style={{ margin:'0 0 0.45rem', fontSize:'0.81rem', fontWeight:800 }}>체리형부식 포인트</h4>
                    <div className="chip-row" style={{ marginBottom:'0.5rem' }}>
                      {(viewCompanyIntel.viewpoint_comparison?.cherry_focus || []).length ? (
                        viewCompanyIntel.viewpoint_comparison.cherry_focus.map((item, index) => (
                          <span key={`cherry-focus-${index}`} className="chip">
                            {item}
                          </span>
                        ))
                      ) : (
                        <span className="muted">핵심 포인트 정리 중</span>
                      )}
                    </div>
                    <p style={{ margin:0, fontSize:'0.73rem', color:'var(--text-secondary)', lineHeight:1.55 }}>
                      {(viewCompanyIntel.main_products || []).length
                        ? `${viewCompanyIntel.main_products.slice(0, 3).join(', ')} 중심으로 사업 구조를 읽습니다.`
                        : '제품/밸류체인 관점 요약 생성 중'}
                    </p>
                  </article>

                  <article className="glass-panel" style={{ padding:'0.85rem' }}>
                    <h4 style={{ margin:'0 0 0.45rem', fontSize:'0.81rem', fontWeight:800 }}>애널리스트 포인트</h4>
                    <div className="chip-row" style={{ marginBottom:'0.5rem' }}>
                      {(viewCompanyIntel.viewpoint_comparison?.analyst_focus || []).length ? (
                        viewCompanyIntel.viewpoint_comparison.analyst_focus.map((item, index) => (
                          <span key={`analyst-focus-${index}`} className="chip chip--soft">
                            {item}
                          </span>
                        ))
                      ) : (
                        <span className="muted">애널리스트 관점 데이터 적음</span>
                      )}
                    </div>
                    <p style={{ margin:0, fontSize:'0.73rem', color:'var(--text-secondary)', lineHeight:1.55 }}>
                      {(viewCompanyIntel.analyst_view?.houses || []).length
                        ? `${viewCompanyIntel.analyst_view.houses.slice(0, 4).join(', ')} 등에서 실적/밸류를 제시했습니다.`
                        : '증권사 리포트 하우스 집계 중'}
                    </p>
                  </article>

                  <article className="glass-panel" style={{ padding:'0.85rem' }}>
                    <h4 style={{ margin:'0 0 0.45rem', fontSize:'0.81rem', fontWeight:800 }}>컨센서스 요약</h4>
                    <div style={{ display:'grid', gap:'0.32rem', fontSize:'0.74rem' }}>
                      <div>평균 목표가: <strong style={{ color:'#b45309' }}>{viewCompanyIntel.analyst_view?.avg_target_price != null ? `${Math.round(viewCompanyIntel.analyst_view.avg_target_price).toLocaleString('ko-KR')}원` : '-'}</strong></div>
                      <div>범위: {viewCompanyIntel.analyst_view?.min_target_price != null ? `${Math.round(viewCompanyIntel.analyst_view.min_target_price).toLocaleString('ko-KR')}원` : '-'} ~ {viewCompanyIntel.analyst_view?.max_target_price != null ? `${Math.round(viewCompanyIntel.analyst_view.max_target_price).toLocaleString('ko-KR')}원` : '-'}</div>
                      <div style={{ color:'var(--text-secondary)' }}>
                        매수 {viewCompanyIntel.analyst_view?.opinion_distribution?.buy || 0} · 중립 {viewCompanyIntel.analyst_view?.opinion_distribution?.hold || 0} · 매도 {viewCompanyIntel.analyst_view?.opinion_distribution?.sell || 0}
                      </div>
                    </div>
                  </article>
                </div>

                <div style={{ display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(240px, 1fr))', gap:'0.7rem' }}>
                  <article className="glass-panel" style={{ padding:'0.85rem' }}>
                    <h4 style={{ margin:'0 0 0.45rem', fontSize:'0.81rem', fontWeight:800 }}>겹치는 논리</h4>
                    <div className="chip-row">
                      {(viewCompanyIntel.viewpoint_comparison?.overlap_points || []).length ? (
                        viewCompanyIntel.viewpoint_comparison.overlap_points.map((item, index) => (
                          <span key={`overlap-${index}`} className="chip chip--accent">
                            {item}
                          </span>
                        ))
                      ) : (
                        <span className="muted">현재 저장된 리포트 기준 명확한 공통분모가 적습니다.</span>
                      )}
                    </div>
                  </article>

                  <article className="glass-panel" style={{ padding:'0.85rem' }}>
                    <h4 style={{ margin:'0 0 0.45rem', fontSize:'0.81rem', fontWeight:800 }}>관점 차이</h4>
                    <ul style={{ margin:0, paddingLeft:'1rem', display:'grid', gap:'0.34rem', fontSize:'0.74rem', lineHeight:1.55 }}>
                      {(viewCompanyIntel.viewpoint_comparison?.difference_points || []).length ? (
                        viewCompanyIntel.viewpoint_comparison.difference_points.map((item, index) => <li key={`diff-point-${index}`}>{item}</li>)
                      ) : (
                        <li>차이점 비교 데이터 정리 중입니다.</li>
                      )}
                    </ul>
                  </article>
                </div>

                {((viewCompanyIntel.analyst_view?.positive_themes || []).length > 0 || (viewCompanyIntel.analyst_view?.risk_themes || []).length > 0) && (
                  <div style={{ display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(240px, 1fr))', gap:'0.7rem' }}>
                    <article className="glass-panel" style={{ padding:'0.85rem' }}>
                      <h4 style={{ margin:'0 0 0.45rem', fontSize:'0.81rem', fontWeight:800 }}>애널리스트가 자주 보는 강점</h4>
                      <div className="chip-row">
                        {(viewCompanyIntel.analyst_view?.positive_themes || []).length ? (
                          viewCompanyIntel.analyst_view.positive_themes.map((item, index) => (
                            <span key={`positive-theme-${index}`} className="chip">
                              {item}
                            </span>
                          ))
                        ) : (
                          <span className="muted">강점 테마 없음</span>
                        )}
                      </div>
                    </article>

                    <article className="glass-panel" style={{ padding:'0.85rem' }}>
                      <h4 style={{ margin:'0 0 0.45rem', fontSize:'0.81rem', fontWeight:800 }}>애널리스트가 자주 적는 리스크</h4>
                      <div className="chip-row">
                        {(viewCompanyIntel.analyst_view?.risk_themes || []).length ? (
                          viewCompanyIntel.analyst_view.risk_themes.map((item, index) => (
                            <span key={`risk-theme-${index}`} className="chip chip--soft">
                              {item}
                            </span>
                          ))
                        ) : (
                          <span className="muted">리스크 테마 없음</span>
                        )}
                      </div>
                    </article>
                  </div>
                )}
              </div>
            )}
          </section>
        )}

        {/* 종목 보고서 */}
        <div className="glass-panel" style={{padding:'1.2rem'}}>
          <div style={{display:'flex',alignItems:'center',justifyContent:'space-between',marginBottom:'0.8rem'}}>
            <h3 style={{fontSize:'0.9rem',fontWeight:700,
              color:'var(--accent-mint)',display:'flex',alignItems:'center',gap:'0.5rem',margin:0}}>
              📄 애널리스트 보고서
              {stockReports.length > 0 && (
                <span style={{fontSize:'0.75rem',fontWeight:400,color:'rgba(15,23,42,0.88)'}}>
                  ({stockReports.length}건)
                </span>
              )}
            </h3>
            <button onClick={()=>setActiveTab('reports')}
              style={{padding:'0.2rem 0.6rem',borderRadius:'5px',fontSize:'0.7rem',cursor:'pointer',
                border:'1px solid var(--glass-border)',background:'transparent',
                color:'var(--text-secondary)'}}>
              섹터 보고서 전체 →
            </button>
          </div>
          {stockReports.length === 0 ? (
            <div style={{padding:'1rem 0',textAlign:'center',color:'var(--text-secondary)',fontSize:'0.82rem'}}>
              <p>이 종목의 수집된 보고서가 없습니다.</p>
              <p style={{fontSize:'0.72rem',marginTop:'0.3rem',opacity:0.6}}>
                텔레그램 채널에서 종목명이 포함된 보고서가 수집되면 여기에 표시됩니다.
              </p>
            </div>
          ) : (() => {
            const REPORT_LIMIT = 7;
            const displayedReports = reportsExpanded ? stockReports : stockReports.slice(0, REPORT_LIMIT);
            return (
              <>
                <div style={{display:'flex',flexDirection:'column',gap:'0.35rem'}}>
                  {displayedReports.map(r => {
                    const hasExtract = pdfExtracts.some(e => e.report_id === r.id);
                    const isExtracting = extractingIds.has(r.id);
                    const handleExtract = () => {
                      if (isExtracting) return;
                      setExtractingIds(prev => new Set([...prev, r.id]));
                      fetch(API(`/api/reports/extract/${r.id}`), { method: 'POST' })
                        .then(res => res.ok ? res.json() : null)
                        .then(d => {
                          if (d?.ok && d?.data) {
                            setPdfExtracts(prev => {
                              const filtered = prev.filter(e => e.report_id !== r.id);
                              return [{ ...d.data, file_name: r.file_name, report_date: r.report_date, channel_id: r.channel_id }, ...filtered];
                            });
                          }
                          setExtractingIds(prev => { const s = new Set(prev); s.delete(r.id); return s; });
                        })
                        .catch(() => setExtractingIds(prev => { const s = new Set(prev); s.delete(r.id); return s; }));
                    };
                    return (
                    <div key={r.id} style={{display:'flex',alignItems:'center',
                      justifyContent:'space-between',padding:'0.5rem 0.75rem',
                      borderRadius:'6px',background:'rgba(15,23,42,0.04)',
                      border:'1px solid var(--glass-border)'}}>
                      <div style={{flex:1,minWidth:0}}>
                        <p style={{fontSize:'0.82rem',fontWeight:600,
                          overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap'}}>
                          {r.file_name}
                        </p>
                        <p style={{fontSize:'0.7rem',color:'var(--text-secondary)',marginTop:'0.1rem'}}>
                          {r.report_date || r.posted_date} | {r.channel_id}
                          {r.file_size ? ` | ${(r.file_size/1024).toFixed(0)}KB` : ''}
                        </p>
                        {r.caption && (
                          <p style={{fontSize:'0.7rem',color:'rgba(15,23,42,0.88)',marginTop:'0.1rem',
                            overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap'}}>
                            {r.caption}
                          </p>
                        )}
                      </div>
                      <div style={{display:'flex',gap:'0.4rem',flexShrink:0,marginLeft:'0.75rem'}}>
                        <button onClick={handleExtract} disabled={isExtracting}
                          title={hasExtract ? '재추출' : 'AI 분석'}
                          style={{padding:'0.3rem 0.6rem',borderRadius:'5px',cursor:isExtracting?'default':'pointer',
                            background: hasExtract ? 'rgba(217,119,6,0.15)' : 'rgba(168,85,247,0.15)',
                            border: hasExtract ? '1px solid rgba(217,119,6,0.3)' : '1px solid rgba(168,85,247,0.3)',
                            color: hasExtract ? '#b45309' : '#9333ea',
                            fontSize:'0.72rem',whiteSpace:'nowrap',opacity:isExtracting?0.6:1}}>
                          {isExtracting ? '⏳ 분석중' : hasExtract ? '✅ 분석됨' : '📊 분석'}
                        </button>
                        <a href={API(`/api/reports/download/${r.id}`)} download={r.saved_name}
                          style={{padding:'0.3rem 0.7rem',borderRadius:'5px',
                            background:'rgba(37,99,235,0.15)',border:'1px solid rgba(37,99,235,0.3)',
                            color:'var(--accent-mint)',fontSize:'0.75rem',textDecoration:'none',
                            whiteSpace:'nowrap'}}>
                          ⬇ 다운로드
                        </a>
                      </div>
                    </div>
                    );
                  })}
                </div>
                {stockReports.length > REPORT_LIMIT && (
                  <div style={{textAlign:'center',paddingTop:'0.6rem',borderTop:'1px solid var(--glass-border)',marginTop:'0.35rem'}}>
                    <button onClick={() => setReportsExpanded(p => !p)}
                      style={{fontSize:'0.75rem',padding:'0.3rem 1.2rem',borderRadius:'6px',cursor:'pointer',
                        background:'rgba(15,23,42,0.05)',border:'1px solid var(--glass-border)',
                        color:'var(--text-secondary)',fontWeight:600}}>
                      {reportsExpanded ? '▲ 접기' : `▼ 전체 보기 (${stockReports.length}건)`}
                    </button>
                  </div>
                )}
              </>
            );
          })()}
        </div>

        {/* 애널리스트 컨센서스 추출 테이블 */}
        {pdfExtracts.length > 0 && (
          <div className="glass-panel" style={{padding:'1.2rem',marginTop:'1rem'}}>
            <h3 style={{fontSize:'0.9rem',fontWeight:700,color:'#9333ea',
              display:'flex',alignItems:'center',gap:'0.4rem',margin:'0 0 0.8rem 0'}}>
              📊 컨센서스 AI 추출 결과
              <span style={{fontSize:'0.72rem',fontWeight:400,color:'rgba(15,23,42,0.88)'}}>
                ({pdfExtracts.length}건)
              </span>
            </h3>
            <div style={{overflowX:'auto'}}>
              <table style={{width:'100%',borderCollapse:'collapse',fontSize:'0.78rem'}}>
                <thead>
                  <tr style={{borderBottom:'1px solid var(--glass-border)',color:'var(--text-secondary)'}}>
                    <th style={{padding:'0.4rem 0.5rem',textAlign:'left',fontWeight:600}}>보고서</th>
                    <th style={{padding:'0.4rem 0.5rem',textAlign:'left',fontWeight:600}}>날짜</th>
                    <th style={{padding:'0.4rem 0.5rem',textAlign:'right',fontWeight:600}}>목표주가</th>
                    <th style={{padding:'0.4rem 0.5rem',textAlign:'center',fontWeight:600}}>의견</th>
                    <th style={{padding:'0.4rem 0.5rem',textAlign:'right',fontWeight:600}}>선행EPS(원)</th>
                    <th style={{padding:'0.4rem 0.5rem',textAlign:'right',fontWeight:600}}>선행매출(억)</th>
                    <th style={{padding:'0.4rem 0.5rem',textAlign:'right',fontWeight:600}}>선행PER(배)</th>
                  </tr>
                </thead>
                <tbody>
                  {pdfExtracts.map((e, i) => (
                    <tr key={e.report_id || i}
                      style={{borderBottom:'1px solid rgba(15,23,42,0.2)',
                        background: i%2===0 ? 'rgba(15,23,42,0.02)' : 'transparent'}}>
                      <td style={{padding:'0.4rem 0.5rem',maxWidth:'200px',
                        overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap',
                        color:'rgba(15,23,42,0.88)'}}>
                        {e.file_name || '-'}
                      </td>
                      <td style={{padding:'0.4rem 0.5rem',color:'var(--text-secondary)',whiteSpace:'nowrap'}}>
                        {e.report_date || '-'}
                      </td>
                      <td style={{padding:'0.4rem 0.5rem',textAlign:'right',
                        fontWeight:600,color:'#b45309'}}>
                        {e.target_price != null ? e.target_price.toLocaleString('ko-KR') + '원' : '-'}
                      </td>
                      <td style={{padding:'0.4rem 0.5rem',textAlign:'center'}}>
                        {e.opinion ? (
                          <span style={{padding:'0.15rem 0.5rem',borderRadius:'4px',fontSize:'0.72rem',fontWeight:700,
                            background: /매수|BUY|buy|긍정/i.test(e.opinion) ? 'rgba(22,163,74,0.2)'
                              : /중립|HOLD|hold/i.test(e.opinion) ? 'rgba(217,119,6,0.2)'
                              : /매도|SELL|sell|부정/i.test(e.opinion) ? 'rgba(220,38,38,0.2)' : 'rgba(15,23,42,0.1)',
                            color: /매수|BUY|buy|긍정/i.test(e.opinion) ? '#15803d'
                              : /중립|HOLD|hold/i.test(e.opinion) ? '#b45309'
                              : /매도|SELL|sell|부정/i.test(e.opinion) ? '#dc2626' : '#334155'}}>
                            {e.opinion}
                          </span>
                        ) : '-'}
                      </td>
                      <td style={{padding:'0.4rem 0.5rem',textAlign:'right',color:'rgba(15,23,42,0.88)'}}>
                        {e.fwd_eps_1y != null ? Math.round(e.fwd_eps_1y).toLocaleString('ko-KR') : '-'}
                      </td>
                      <td style={{padding:'0.4rem 0.5rem',textAlign:'right',color:'rgba(15,23,42,0.88)'}}>
                        {e.fwd_rev_1y != null ? Math.round(e.fwd_rev_1y).toLocaleString('ko-KR') : '-'}
                      </td>
                      <td style={{padding:'0.4rem 0.5rem',textAlign:'right',color:'rgba(15,23,42,0.88)'}}>
                        {e.fwd_per != null ? e.fwd_per.toFixed(1) + 'x' : '-'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* 주요 수출 품목 — 부가 참고 정보라 페이지 맨 아래로 이동(2026-08-23).
            2026-11-29: 검토 전 후보(provisional) 매핑은 표시하지 않는다(에이엘티 같은 OSAT 서비스 기업 오표시 방지, 일반 규칙). */}
        {stockHsRevenueContext?.hs_mappings?.some((item) => item.flow_type === 'export' && ['exact','verified','composite'].includes(item.mapping_status)) && (
          <section className="glass-panel" style={{ padding:'0.9rem 1.05rem' }}>
            <div style={{ display:'flex', alignItems:'baseline', justifyContent:'space-between', gap:'0.6rem', flexWrap:'wrap', marginBottom:'0.65rem' }}>
              <h3 style={{ fontSize:'0.92rem', fontWeight:800 }}>주요 수출 품목</h3>
              <span style={{ fontSize:'0.68rem', color:'var(--text-secondary)' }}>HS Trade · DART 사업부문 매출 교차검증</span>
            </div>
            <div style={{ overflowX:'auto' }}>
              <table style={{ width:'100%', minWidth:720, borderCollapse:'collapse', fontSize:'0.75rem' }}>
                <thead><tr style={{ color:'var(--text-secondary)', borderBottom:'1px solid rgba(15,23,42,0.2)' }}>
                  {['HS 코드','수출 품목','매핑','매출 비중','근거 수준'].map((head) => <th key={head} style={{ padding:'0.44rem', textAlign:head === '매출 비중' ? 'right' : 'left' }}>{head}</th>)}
                </tr></thead>
                <tbody>{stockHsRevenueContext.hs_mappings.filter((item) => item.flow_type === 'export' && ['exact','verified','composite'].includes(item.mapping_status)).map((item, index) => {
                  const indicator = (stockHsRevenueContext.quant_indicators || []).find((row) =>
                    (row.matching_hs_mappings || []).some((mapping) => String(mapping.hs_code) === String(item.hs_code))
                    && row.revenue_exposure_pct != null
                  );
                  const hasExposure = indicator?.revenue_exposure_pct != null;
                  return <tr key={`${item.hs_code}-${item.flow_type}-${item.display_name || item.hs_name || index}`} style={{ borderBottom:'1px solid rgba(15,23,42,0.2)' }}>
                    <td style={{ padding:'0.5rem', fontFamily:'monospace' }}>{item.hs_code}</td>
                    <td style={{ padding:'0.5rem', fontWeight:750 }}>{item.display_name || item.hs_name}</td>
                    <td style={{ padding:'0.5rem', color:item.mapping_status === 'exact' ? '#047857' : '#b45309' }}>{item.mapping_status}</td>
                    <td style={{ padding:'0.5rem', textAlign:'right', color:hasExposure ? '#047857' : 'var(--text-secondary)', fontWeight:hasExposure ? 800 : 500 }}>
                      {hasExposure ? `연관 사업부 ${Number(indicator.revenue_exposure_pct).toFixed(1)}%` : '제품별 미공시'}
                    </td>
                    <td style={{ padding:'0.5rem', color:'var(--text-secondary)' }} title={indicator?.exposure_basis || ''}>
                      {hasExposure ? '연관 사업부 매출 비중' : '회사 공시에서 품목 매출 분리 불가'}
                    </td>
                  </tr>;
                })}</tbody>
              </table>
            </div>
          </section>
        )}

        </div>{/* end 종목 분석 wrapper */}
      </div>
    );
  });

  // ── 스크리너 ─────────────────────────────────────────────────

  // ── Peak 전략 뷰 (독립 컴포넌트) ─────────────────────────────


  // ── 계좌현황 ─────────────────────────────────────────────


  // ── 수출입 분석 2 ────────────────────────────────────────────


  // ── 섹터 보고서 페이지 ────────────────────────────────────────


  // ── 시그널 설정 관리 ─────────────────────────────────────────

  // ── AI 리포트 ─────────────────────────────────────────────────
  // [버그 ④ 수정] insight 탭 컴포넌트 구현 및 return에 연결
  const AIInsight = () => {
    const [generating, setGenerating] = React.useState(false);

    const handleGenerate = async () => {
      setGenerating(true);
      try {
        const res = await fetch(API(`/api/reports/generate/${selectedStock}`), { method: 'POST' });
        if (res.ok) setAiReport(await res.json());
      } catch (e) { console.error("Report generate error", e); }
      finally { setGenerating(false); }
    };

    const stockName = watchlist.find(i => i.stock_code === selectedStock)?.stock_name || selectedStock;

    return (
      <div className="fade-in" style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
        <div className="glass-panel" style={{ padding: '1.2rem', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <div className="section-title" style={{ marginBottom: 0 }}>
            <Cpu size={20} color="var(--accent-purple)" />
            <h2>AI 분석 리포트</h2>
            <span style={{ marginLeft: '0.5rem', fontSize: '0.85rem', color: 'var(--text-secondary)' }}>{stockName} ({selectedStock})</span>
          </div>
          <button onClick={handleGenerate} disabled={generating}
            style={{ padding: '0.45rem 1rem', borderRadius: '8px', background: generating ? 'rgba(124,58,237,0.3)' : 'var(--accent-purple)', border: 'none', color: 'var(--text-primary)', cursor: 'pointer', fontWeight: 600, fontSize: '0.85rem' }}>
            {generating ? '생성 중...' : '리포트 생성'}
          </button>
        </div>

        {aiReport ? (
          <div className="glass-panel" style={{ padding: '1.5rem' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '1rem' }}>
              <FileText size={16} color="var(--accent-purple)" />
              <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
                생성일시: {aiReport.report_date ? new Date(aiReport.report_date).toLocaleString('ko-KR') : '-'}
              </p>
            </div>
            {(() => {
              // 2026-11-29: 오래된 리포트를 최신처럼 보여주지 않는다(사용자 지적: 실행되지 않는 느낌).
              const ageDays = aiReport.report_date ? Math.floor((Date.now() - new Date(aiReport.report_date).getTime()) / 86400000) : null;
              const mismatch = aiReport.stock_code && aiReport.stock_code !== selectedStock;
              if (!mismatch && (ageDays == null || ageDays < 7)) return null;
              return (
                <div style={{ marginBottom: '0.8rem', padding: '0.6rem 0.8rem', borderRadius: '8px', background: 'rgba(245,158,11,0.12)', border: '1px solid rgba(245,158,11,0.4)', color: '#b45309', fontSize: '0.8rem' }}>
                  {mismatch ? '선택한 종목과 다른 종목의 리포트입니다. ' : ''}
                  {ageDays != null && ageDays >= 7 ? `이 리포트는 ${ageDays}일 전에 생성된 것입니다. ` : ''}
                  최신 분석이 필요하면 위의 「리포트 생성」을 누르세요.
                </div>
              );
            })()}
            <pre style={{ whiteSpace: 'pre-wrap', fontFamily: 'inherit', lineHeight: 1.8, color: 'var(--text-primary)', fontSize: '0.9rem' }}>
              {aiReport.content}
            </pre>
          </div>
        ) : (
          <div className="glass-panel" style={{ padding: '3rem', textAlign: 'center', color: 'var(--text-secondary)' }}>
            <Cpu size={40} style={{ margin: '0 auto 1rem', display: 'block', opacity: 0.3 }} />
            <p>아직 생성된 리포트가 없습니다.</p>
            <p style={{ fontSize: '0.8rem', marginTop: '0.4rem' }}>위 버튼을 눌러 AI 분석 리포트를 생성하세요.</p>
          </div>
        )}
      </div>
    );
  };


  // ── DART 수주공시 알림 뷰 ────────────────────────────────────

  // ── 대세종목 발굴 뷰 (V10/V11/V12) ─────────────────────────


  // ── 텐버거 헌터 뷰 ────────────────────────────────────────

  // ── 백테스트 뷰 ───────────────────────────────────────────

  // ── 전략 센터 (AI 종목 발굴 + 백테스트 통합) ──────────────────────────────

  // ── 설정 ──────────────────────────────────────────────────


  // ── 텔레그램 모니터 설정 ─────────────────────────────────────


  // ── 텔레그램 종목 언급 순위 ─────────────────────────────────

  // ── 고용 정보 ─────────────────────────────────────────────────

  // ── 기업별 인원 그래프 (월별 추이) ────────────────────────────


  // ── 시스템 상태 ──────────────────────────────────────────────
  const SystemStatus = () => {
    const fr = sysStats?.data_freshness || {};
    const fmtYm = (ym) => ym ? `${ym.slice(0,4)}.${ym.slice(4,6)}` : '-';
    const healthByKey = Object.fromEntries((sysStats?.dataset_health || []).map(item => [item.key, item]));
    const healthStyle = {
      healthy: { label:'정상', color:'#047857' },
      stale: { label:'업데이트 지연', color:'#dc2626' },
      partial: { label:'부분 수집', color:'#b45309' },
      missing: { label:'미수집', color:'#dc2626' },
      error: { label:'점검 필요', color:'#dc2626' },
    };

    const DATA_SOURCE_ROWS = [
      { healthKey:'kr_price', category: '주가 (한국)', source: 'KIS API', data: '일별 OHLCV (전 종목)', schedule: '장중 1분마다 (09:00-15:30)', table: 'price_history', status: '수집 중', color: '#047857', freshness: fr.kr_price_latest ? `최신: ${fr.kr_price_latest}` : null },
      { category: '주가 (한국)', source: 'KRX API', data: '전 종목 일별 OHLCV + 지수(코스피/코스닥/200/150)', schedule: '18:00 (영업일)', table: 'price_history', status: '수집 중', color: '#047857' },
      { category: '주가 (한국)', source: 'Yahoo Finance', data: '해외지수(NASDAQ, S&P500, DOW)', schedule: '00:10 (nightly)', table: 'price_history', status: '수집 중', color: '#047857' },
      { category: '주가 (미국)', source: 'yfinance', data: 'S&P500+NASDAQ-100 516종목 일별 OHLCV 5년치', schedule: '매일 자동 갱신', table: 'us_price_history (us_market.db)', status: '수집 중', color: '#047857', freshness: fr.us_price_latest ? `최신: ${fr.us_price_latest} · ${fr.us_stock_count ?? '-'}종목` : null },
      { healthKey:'investor_flow', category: '수급', source: 'KIS/Kiwoom', data: '기관/외국인/개인 순매수(금액·수량)', schedule: '장중 5분마다 + 19:00(보완)', table: 'kiwoom_investor_daily', status: '수집 중', color: '#047857' },
      { category: '수급', source: '네이버금융 스크래핑', data: '3~20년치 기관/외국인 순매수 (백필)', schedule: '1회성 수집(collect_naver_investor.py)', table: 'price_history', status: '완료', color: '#2563eb' },
      { healthKey:'program_market', category: '수급', source: 'KIS/Kiwoom', data: '프로그램 매매 시장 차익/비차익 순매수', schedule: '매일 18:20 + 보강 수집', table: 'broker_program_market_daily', status: '자동수집', color: '#047857', freshness: fr.program_market_latest ? `최신: ${fr.program_market_latest}` : null },
      { healthKey:'program_stock', category: '수급', source: 'Kiwoom', data: '종목별 프로그램 매수/매도/순매수', schedule: '매일 18:50 전종목', table: 'broker_program_stock_daily', status: '자동수집', color: '#047857', freshness: fr.program_stock_latest ? `최신: ${fr.program_stock_latest}` : null },
      { healthKey:'foreign_holding', category: '수급', source: 'Kiwoom', data: '외국인 보유수량·지분율', schedule: '매일 19:15 전종목', table: 'kiwoom_foreign_flow', status: '자동수집', color: '#047857' },
      { category: '기업정보', source: 'KIS API', data: '종목 마스터 (섹터, 시총, PER, PBR, ROE)', schedule: '매월 1일 03:00', table: 'stock_universe', status: '수집 중', color: '#047857' },
      { category: '재무제표', source: 'DART API', data: '분기/연간 재무제표 (매출, 영업이익, 당기순이익, EPS)', schedule: '03:30 (공시 확인 후)', table: 'financial_data', status: '수집 중', color: '#047857' },
      { category: '재무제표', source: 'DART API', data: '현금흐름표 (전 종목 배치)', schedule: '1회성 배치 수집', table: 'financial_data', status: '완료', color: '#2563eb' },
      { category: '밸류에이션', source: '네이버금융 스크래핑', data: 'PER, PBR (개별종목 조회 시)', schedule: '요청 시 실시간 + 캐시', table: 'stock_universe (갱신)', status: '수집 중', color: '#047857' },
      { healthKey:'dart_contracts', category: '공시', source: 'DART API', data: '수주공시와 계약 진행 정보', schedule: '매일 08:00·13:00·17:00', table: 'dart_contracts', status: '수집 중', color: '#047857' },
      { healthKey:'short_balance', category: '대차잔고', source: 'KIS/KRX', data: '대차잔고, 공매도 잔고', schedule: '영업일 수집', table: 'short_rank_daily', status: '수집 중', color: '#047857' },
      { category: '해외 주가', source: 'Yahoo Finance', data: '해외 반도체 섹터 종목 주가', schedule: '30분마다 캐시 갱신', table: 'radar_price_cache', status: '수집 중', color: '#047857' },
      { healthKey:'hs_confirmed', category: '수출입 (확정)', source: '관세청 수출입무역통계 (KITA)', data: '품목별 월간 확정 수출입 통계 — 전월 확정치', schedule: '월 1회 확정 (hs_trade_lab 배치)', table: 'customs_monthly_record (hs_trade_lab.db)', status: '자동수집', color: '#047857', freshness: fr.hs_confirmed_latest ? `최신 확정: ${fmtYm(fr.hs_confirmed_latest)}` : null },
      { category: '수출입 (추정)', source: '관세청 10일 단위 잠정치', data: '품목별 10일 단위 수출 잠정 추이 — 당월 추정치', schedule: '10일 단위 (hs_trade_lab 배치)', table: 'trade_series_cache (hs_trade_lab.db)', status: '자동수집', color: '#047857', freshness: fr.hs_estimated_latest ? `최신 추정: ${fmtYm(fr.hs_estimated_latest)}` : null },
      { category: 'Stock Easy', source: 'StockEasy 사이트 파싱', data: '전략 종목 (가상매매)', schedule: '수동 파싱', table: 'peak_holding', status: '수동', color: '#b45309' },
      { healthKey:'employment_wlb', category: '고용현황', source: '근로복지공단 고용보험 API', data: '상장사 사업장별 피보험자수 + 사업장수 (전체 스캔)', schedule: '매일 20:30 변화감지 → 수집 (~14분)', table: 'wlb_monthly (employment.db)', status: '자동수집', color: '#047857', freshness: fr.wlb_collected_at ? `수집: ${fr.wlb_collected_at} · 기준: ${fmtYm(fr.wlb_data_ym)}` : null },
      { healthKey:'telegram', category: '텔레그램', source: 'Telegram API', data: '채널별 종목 언급 수집', schedule: '매일 동기화', table: 'telegram_channels', status: '자동수집', color: '#047857' },
      { healthKey:'etf', category: 'ETF', source: 'KRX', data: 'ETF 편입 종목과 구성 내역', schedule: '영업일 장마감', table: 'etf_inclusion_daily (etf_check.db)', status: '자동수집', color: '#047857' },
      { healthKey:'quant_signals', category: '퀀트', source: '퀀트 엔진', data: '종목별 매수·매도·관찰 시그널', schedule: '매일 07:40', table: 'quant_stock_trade_signal_snapshots', status: '자동수집', color: '#047857' },
      { healthKey:'tenbagger', category: '텐버거', source: '텐버거 엔진', data: '복합 점수와 후보군', schedule: '매일', table: 'tenbagger_results', status: '자동수집', color: '#047857' },
      { healthKey:'consensus', category: '컨센서스', source: '한경 컨센서스', data: '목표가·예상 EPS·Forward 지표', schedule: '매일 04:00', table: 'consensus_targets', status: '자동수집', color: '#047857' },
      { healthKey:'sector_index', category: '섹터분석', source: 'KRX', data: '섹터 지수 추세와 원자재 상관관계', schedule: '영업일 장마감', table: 'sector_index_daily', status: '자동수집', color: '#047857' },
      { category: '섹터분석', source: '블로그 파싱 (Sector_define)', data: '핫 섹터 분석 포스트 + 종목', schedule: '매일 07:00 자동', table: 'sector_posts / sector_stocks (stock.db)', status: '자동수집', color: '#047857' },
    ];

    const DATA_SOURCES = DATA_SOURCE_ROWS.map(row => {
      const health = row.healthKey ? healthByKey[row.healthKey] : null;
      if (!health) return row;
      const meta = healthStyle[health.status] || healthStyle.error;
      const collected = health.collected_at ? ` · 수집 ${String(health.collected_at).slice(0, 16)}` : '';
      const coverage = health.minimum_coverage ? ` · ${health.latest_coverage.toLocaleString()}건` : '';
      return {
        ...row,
        status: meta.label,
        color: meta.color,
        freshness: `기준 ${health.source_as_of || '-'}${collected}${coverage}`,
      };
    });

    const thSt = { padding:'0.55rem 0.7rem', fontSize:'0.72rem', color:'var(--text-secondary)', fontWeight:600, whiteSpace:'nowrap', background:'rgba(0,0,0,0.25)', borderBottom:'1px solid var(--glass-border)', textAlign:'left' };
    const tdSt = { padding:'0.45rem 0.7rem', fontSize:'0.78rem', borderBottom:'1px solid rgba(15,23,42,0.2)', verticalAlign:'top' };

    return (
    <div className="fade-in" style={{ display:'flex', flexDirection:'column', gap:'1.5rem' }}>
      {/* 요약 카드 — 기존 3개 */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '1rem' }}>
        <div className="glass-panel" style={{ padding: '1.2rem' }}>
          <p style={{ color: 'var(--text-secondary)', fontSize:'0.75rem' }}>수집된 기업 수</p>
          <h3 style={{ fontSize: '1.8rem', marginTop:'0.3rem' }}>{sysStats?.stock_count ?? '-'} 개</h3>
        </div>
        <div className="glass-panel" style={{ padding: '1.2rem' }}>
          <p style={{ color: 'var(--text-secondary)', fontSize:'0.75rem' }}>총 주가 데이터</p>
          <h3 style={{ fontSize: '1.8rem', marginTop:'0.3rem' }}>{sysStats?.price_records?.toLocaleString() ?? '-'} 건</h3>
        </div>
        <div className="glass-panel" style={{ padding: '1.2rem' }}>
          <p style={{ color: 'var(--text-secondary)', fontSize:'0.75rem' }}>마지막 업데이트</p>
          <h3 style={{ fontSize: '0.95rem', marginTop:'0.5rem', color:'var(--accent-mint)' }}>{sysStats?.last_update ?? '-'}</h3>
        </div>
      </div>

      {/* 데이터 최신성 카드 */}
      <div className="glass-panel" style={{ padding: '1rem' }}>
        <div style={{ display:'flex', alignItems:'center', gap:'0.5rem', marginBottom:'0.8rem' }}>
          <span style={{ fontSize:'1rem' }}>📡</span>
          <span style={{ fontWeight:700, fontSize:'0.9rem' }}>데이터 최신성</span>
          <span style={{ fontSize:'0.72rem', color:'var(--text-secondary)', marginLeft:'auto' }}>각 소스별 최신 수집 기준일</span>
        </div>
        <div style={{ display:'grid', gridTemplateColumns:'repeat(auto-fill, minmax(200px, 1fr))', gap:'0.6rem' }}>
          {[
            { label:'🇰🇷 주가 (한국)', val: fr.kr_price_latest || '-', color:'#047857' },
            { label:'🇺🇸 주가 (미국)', val: fr.us_price_latest ? `${fr.us_price_latest} (${fr.us_stock_count ?? '-'}종목)` : '-', color:'#2563eb' },
            { label:'📦 수출입 확정치', val: fr.hs_confirmed_latest ? fmtYm(fr.hs_confirmed_latest) : '-', color:'#b45309' },
            { label:'📊 수출입 추정치', val: fr.hs_estimated_latest ? fmtYm(fr.hs_estimated_latest) : '-', color:'#c2410c' },
            { label:'🔁 프로그램 시장', val: fr.program_market_latest || '-', color:'#0284c7' },
            { label:'🔁 프로그램 종목', val: fr.program_stock_latest || '-', color:'#0284c7' },
            { label:'🏭 국민연금 고용현황', val: fr.wlb_collected_at ? `수집: ${fr.wlb_collected_at}` : '-', color:'#7c3aed' },
            { label:'📅 국민연금 기준월', val: fr.wlb_data_ym ? fmtYm(fr.wlb_data_ym) : '-', color:'#7c3aed' },
          ].map(c => (
            <div key={c.label} style={{ background:'rgba(15,23,42,0.03)', borderRadius:'8px', padding:'0.6rem 0.8rem', border:'1px solid rgba(15,23,42,0.2)' }}>
              <div style={{ fontSize:'0.7rem', color:'var(--text-secondary)', marginBottom:'0.2rem' }}>{c.label}</div>
              <div style={{ fontSize:'0.85rem', fontWeight:700, color: c.color }}>{c.val}</div>
            </div>
          ))}
        </div>
      </div>

      {/* 데이터 소스 테이블 */}
      <div className="glass-panel" style={{ padding:0, overflow:'hidden' }}>
        <div style={{ padding:'0.8rem 1rem', borderBottom:'1px solid var(--glass-border)', display:'flex', alignItems:'center', gap:'0.5rem' }}>
          <Database size={16} color="var(--accent-purple)" />
          <span style={{ fontWeight:700, fontSize:'0.9rem' }}>데이터 수집 현황</span>
          <span style={{ fontSize:'0.75rem', color:'var(--text-secondary)', marginLeft:'0.5rem' }}>
            <span style={{color:'#047857'}}>● 정상</span>{'  '}
            <span style={{color:'#b45309'}}>● 부분 수집</span>{'  '}
            <span style={{color:'#dc2626'}}>● 지연/미수집</span>
          </span>
        </div>
        <div style={{ overflowX:'auto' }}>
          <table style={{ width:'100%', borderCollapse:'collapse' }}>
            <thead>
              <tr>
                <th style={thSt}>카테고리</th>
                <th style={thSt}>출처</th>
                <th style={thSt}>수집 데이터</th>
                <th style={thSt}>주기</th>
                <th style={thSt}>최신 기준</th>
                <th style={thSt}>저장 테이블</th>
                <th style={{...thSt, textAlign:'center'}}>상태</th>
              </tr>
            </thead>
            <tbody>
              {DATA_SOURCES.map((row, i) => (
                <tr key={i} onMouseOver={e=>e.currentTarget.style.background='rgba(15,23,42,0.02)'}
                    onMouseOut={e=>e.currentTarget.style.background='transparent'}>
                  <td style={{...tdSt, fontWeight:700, color:'var(--accent-mint)', whiteSpace:'nowrap'}}>{row.category}</td>
                  <td style={{...tdSt, whiteSpace:'nowrap', fontWeight:600}}>{row.source}</td>
                  <td style={{...tdSt, color:'var(--text-secondary)', fontSize:'0.75rem', maxWidth:'260px'}}>{row.data}</td>
                  <td style={{...tdSt, whiteSpace:'nowrap', fontSize:'0.75rem', color:'var(--text-secondary)'}}>{row.schedule}</td>
                  <td style={{...tdSt, fontSize:'0.7rem', color: row.freshness ? '#b45309' : 'rgba(15,23,42,0.88)', whiteSpace:'nowrap'}}>{row.freshness || '-'}</td>
                  <td style={{...tdSt, fontSize:'0.7rem', color:'rgba(15,23,42,0.88)', fontFamily:'monospace'}}>{row.table}</td>
                  <td style={{...tdSt, textAlign:'center'}}>
                    <span style={{ color: row.color, fontSize:'0.75rem', fontWeight:600 }}>● {row.status}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {Array.isArray(sysStats?.stale_collection_items) && sysStats.stale_collection_items.length > 0 && (
        <div className="glass-panel" style={{ padding:'1rem', border:'1px solid rgba(217,119,6,0.25)', background:'rgba(217,119,6,0.06)' }}>
          <div style={{ fontWeight:700, color:'#b45309', fontSize:'0.85rem', marginBottom:'0.5rem' }}>업데이트 지연 점검</div>
          {sysStats.stale_collection_items.map(item => (
            <div key={item.label} style={{ fontSize:'0.76rem', color:'rgba(15,23,42,0.88)', marginBottom:'0.25rem' }}>
              {item.label}: 기준 {item.latest || '-'} · 예상 {item.expected || '-'} · 지연 {item.age_days ?? '-'}
              {item.minimum_coverage ? ` · 커버리지 ${Number(item.coverage || 0).toLocaleString()}/${Number(item.minimum_coverage).toLocaleString()}` : ''}
            </div>
          ))}
        </div>
      )}

      <div className="glass-panel" style={{ padding:0, overflow:'hidden' }}>
        <div style={{ padding:'0.8rem 1rem', borderBottom:'1px solid var(--glass-border)', fontWeight:700, fontSize:'0.9rem' }}>
          최근 수집 실행
        </div>
        <div style={{ overflowX:'auto' }}>
          <table style={{ width:'100%', borderCollapse:'collapse' }}>
            <thead>
              <tr>
                <th style={thSt}>작업</th>
                <th style={thSt}>시작</th>
                <th style={thSt}>실행시간</th>
                <th style={thSt}>상태</th>
                <th style={thSt}>오류·경고</th>
              </tr>
            </thead>
            <tbody>
              {(sysStats?.collection_runs || []).slice(0, 30).map(run => {
                const runColor = run.status === 'success' ? '#047857'
                  : run.status === 'success_with_warning' ? '#b45309'
                  : run.status === 'running' ? '#2563eb' : '#dc2626';
                return (
                  <tr key={run.run_id}>
                    <td style={{...tdSt, fontWeight:700}}>{run.job_name}</td>
                    <td style={{...tdSt, whiteSpace:'nowrap', color:'var(--text-secondary)'}}>{run.started_at || '-'}</td>
                    <td style={{...tdSt, whiteSpace:'nowrap'}}>{run.duration_seconds == null ? '-' : `${Number(run.duration_seconds).toFixed(1)}초`}</td>
                    <td style={{...tdSt, whiteSpace:'nowrap', color:runColor, fontWeight:700}}>● {run.status}</td>
                    <td style={{...tdSt, color:'#b91c1c', fontSize:'0.72rem'}}>{run.error || '-'}</td>
                  </tr>
                );
              })}
              {(!sysStats?.collection_runs || sysStats.collection_runs.length === 0) && (
                <tr><td colSpan={5} style={{...tdSt, textAlign:'center', color:'var(--text-secondary)'}}>기록된 실행이 없습니다.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* DB 경로 */}
      <div className="glass-panel" style={{ padding:'1rem' }}>
        <p style={{ color:'var(--text-secondary)', fontSize:'0.75rem', marginBottom:'0.4rem' }}>메인 DB 경로</p>
        <code style={{ fontSize:'0.9rem', color:'var(--accent-mint)' }}>{sysStats?.db_path || 'stock.db'}</code>
      </div>
    </div>
    );
  };

  // ── 수출경쟁력 ──────────────────────────────────────────────

  // ── 글로벌 경제 인텔리전스 대시보드 ──────────────────────────

  // ── 메인 렌더 ────────────────────────────────────────────────
  const [sidebarOpen, setSidebarOpen] = React.useState(() => window.innerWidth >= 768);

  // MacroDashboard가 항상 최신 App 상태를 읽을 수 있도록 ref에 주입
  _macroState.current = { macroData, isMobile, fetchMacro };

  // StockAnalysis가 항상 최신 App 상태를 읽을 수 있도록 ref에 주입
  _saState.current = {
    selectedStock, chartData, chartDays, activeTab,
    finTable, quarterTable, cfAnnual, cfQuarter,
    cellStatuses,
    finPeriodTab, setFinPeriodTab, cfPeriodTab, setCfPeriodTab,
    summStats, collecting, selectedStockName, watchlist, marketInfo,
    setActiveTab, fetchStockDetail, cfQuarterScrollRef,
    stockChData, setStockChData, stockExtra, setStockExtra,
    stockQualitySignals, setStockQualitySignals,
    stockInsight, setStockInsight,
    stockEstimate, setStockEstimate,
    stockKiwoom, setStockKiwoom,
    companyIntel, setCompanyIntel,
    reportType, setReportType,
    hasOfs, setHasOfs, finQuarterScrollRef,
    shortData, consensus, setConsensus,
    consensusExpanded, setConsensusExpanded,
    consensusMonths, setConsensusMonths,
    stockRs,
    stockExportSignal,
    exportBreakdownOpen, setExportBreakdownOpen,
  };

  const navGroups = React.useMemo(() => moduleNav(module), [module]);
  // 사이드바 섹션 접기/펼치기(+/−). 열림 상태는 모듈별로 localStorage에 기억하고, 현재 화면이 속한 섹션은 항상 펼친다.
  const [navOpen, setNavOpen] = React.useState(() => _lsGet(`sd_nav_open_${module}`, {}));
  const activeSection = React.useMemo(() => navGroups.find((g) => g.items.some((i) => i.key === activeTab))?.label, [navGroups, activeTab]);
  const isSectionOpen = (label) => !!navOpen[label];
  const saveNav = (next) => { _lsSet(`sd_nav_open_${module}`, next); setNavOpen(next); };
  const toggleSection = (label) => saveNav({ ...navOpen, [label]: !navOpen[label] });
  // 다른 화면으로 이동해 새 섹션에 들어가면 그 섹션만 자동으로 펼친다(사용자가 접은 다른 섹션은 그대로).
  React.useEffect(() => {
    if (activeSection) setNavOpen((prev) => { if (prev[activeSection]) return prev; const next = { ...prev, [activeSection]: true }; _lsSet(`sd_nav_open_${module}`, next); return next; });
  }, [activeSection, module]);
  const setAllSections = (open) => saveNav(Object.fromEntries(navGroups.map((g) => [g.label, open])));
  const bottomNav = BOTTOM_NAV_BY_MODULE[module].map((k) => NAV_DEFS[k]).filter(Boolean);
  const pageTitle = TAB_TITLES[activeTab] || NAV_DEFS[activeTab]?.label || '';
  // 종목 검색은 종목 데이터를 쓰는 화면(Info·Lab)에서만 노출
  const showSearch = module !== 'admin' && module !== 'stock-llm';

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100vh', width: '100vw', overflow: 'hidden' }}>
      <AppBar current={module} isAdmin={isAdmin} onLogout={onLogout} showMenu onMenu={() => setSidebarOpen(v => !v)} />
      <div style={{ display: 'flex', flex: 1, minHeight: 0, position: 'relative' }}>
      {/* 사이드바 오버레이 (모바일) */}
      {isMobile && sidebarOpen && module !== 'stock-llm' && (
        <div onClick={()=>setSidebarOpen(false)}
          style={{position:'fixed',inset:0,background:'rgba(15,23,42,0.35)',zIndex:19}}/>
      )}
      {/* stock-llm은 iframe 전체 화면이라 사이드바 불필요(내부에 자체 메뉴가 있어 2개로 보이는 문제) */}
      <aside
        style={{
          width: sidebarOpen?'232px':(isMobile?'0':'0px'),
          minWidth: sidebarOpen?'232px':(isMobile?'0':'0px'),
          background:'var(--surface)',
          borderRight: sidebarOpen?'2px solid var(--line)':'none',
          display: module === 'stock-llm' ? 'none' : 'flex', flexDirection:'column',
          padding: sidebarOpen?'0.75rem 0.5rem':'0',
          transition:'width 0.22s ease,min-width 0.22s ease,padding 0.22s ease',
          overflowX:'hidden', overflowY:'auto', flexShrink:0, zIndex:20,
          // 2026-09-27: 모바일 사이드바 높이가 하단 고정 메뉴(60px, mobile-bottom-nav)를 빼지 않아
          // 맨 아래 섹션(「내 투자」)이 그 뒤에 가려져 있었다 — 눌러도 하단 메뉴의 같은 좌표 버튼이 대신 눌렸다.
          ...(isMobile?{position:'fixed',top:'var(--appbar-h)',left:0,
            height:'calc(100vh - var(--appbar-h) - 60px - env(safe-area-inset-bottom, 0px))',
            boxShadow: sidebarOpen?'4px 0 24px rgba(15,23,42,0.15)':'none'}:{}),
        }}>
        {/* 사이드바 헤더: 현재 모듈 */}
        <div style={{ padding: '0.15rem 0.6rem 0.5rem', whiteSpace: 'nowrap' }}>
          <div style={{ fontSize: '0.95rem', fontWeight: 800, letterSpacing: '-0.01em' }}>{MODULES[module].title}</div>
          <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginTop: 2 }}>{MODULES[module].short}</div>
        </div>
        <nav style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: '0.1rem',
          minHeight: 0, overflowY: 'auto', paddingRight: '0.15rem' }}>
          <div className="nav-tools">
            <button type="button" onClick={() => setAllSections(true)}>모두 펼치기</button><span>·</span><button type="button" onClick={() => setAllSections(false)}>모두 접기</button>
          </div>
          {navGroups.map((group) => {
            const open = isSectionOpen(group.label);
            return (
            <React.Fragment key={group.label}>
              <button type="button" className={`nav-section-toggle${open ? ' open' : ''}`} aria-expanded={open}
                onClick={() => { if (group.locked && !investUnlocked) { askAdminPassword(group.items[0]?.key); return; } toggleSection(group.label); }}>
                <span className="nav-section-icon">{open ? <Minus size={13} /> : <Plus size={13} />}</span>
                <span>{group.label}{group.locked ? (investUnlocked ? ' 🔓' : ' 🔒') : ''}</span><span className="nav-section-count">{group.items.length}</span>
              </button>
              {open && (!group.locked || investUnlocked) && group.items.map((item) => (
                <button key={item.key} onClick={() => {
                  if (LOCKED_TABS.includes(item.key) && !investUnlocked) {
                    askAdminPassword(item.key);
                    if (isMobile) setSidebarOpen(false);
                    return;
                  } else { changeTab(item.key); }
                  if (isMobile) setSidebarOpen(false);
                }}
                  className={`nav-item nav-sub ${activeTab === item.key ? 'active' : ''}`}
                  title={item.label}
                  style={{ justifyContent: 'flex-start', padding: isMobile?'0.6rem 0.7rem 0.6rem 1.9rem':'0.42rem 0.6rem 0.42rem 1.9rem',
                    whiteSpace: 'nowrap', overflow: 'hidden', gap: '0.55rem',
                    minHeight: isMobile?'44px':'auto' }}>
                  <span style={{ flexShrink: 0, display: 'flex' }}>{item.icon}</span>
                  <span style={{ fontSize: isMobile?'0.9rem':'0.85rem' }}>{item.label}</span>
                </button>
              ))}
              {group.locked && investUnlocked && open && (
                <button type="button" className="nav-lock-btn" onClick={async () => { await fetch(API('/api/admin-auth/invest-lock'), { method: 'POST', credentials: 'same-origin' }).catch(() => {}); setInvestUnlocked(false); if (LOCKED_TABS.includes(activeTab)) changeTab('macro'); }}>🔒 지금 잠그기</button>
              )}
            </React.Fragment>
            );
          })}
        </nav>
      </aside>

      {/* Main */}
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden', minWidth: 0 }}>
        <header style={{height: isMobile?'46px':'52px', borderBottom:'2px solid var(--line)', background:'var(--surface)',
          display:'flex',alignItems:'center',justifyContent:'space-between',
          padding: isMobile?'0 0.75rem':'0 1.5rem', flexShrink:0}}>
          <h2 style={{fontSize:isMobile?'0.85rem':'1rem',fontWeight:700,
            overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap',
            maxWidth: isMobile?'130px':'none'}}>{pageTitle}</h2>
          {showSearch && (
          <form onSubmit={handleSearch} style={{position:'relative',width:isMobile?'175px':'300px'}}>
            <input type="text" placeholder={isMobile?'종목 검색...':'종목명/코드 검색...'}
              value={searchQuery}
              onChange={e=>setSearchQuery(e.target.value)}
              onBlur={()=>setTimeout(()=>setShowSearchDrop(false),150)}
              onFocus={()=>{ if(searchResults.length>0) setShowSearchDrop(true); }}
              style={{width:'100%',padding:'0.4rem 0.8rem 0.4rem 2rem',borderRadius:'8px',
                background:'var(--page)',border:'1px solid var(--line)',
                color:'var(--text)',fontSize:'0.85rem',outline:'none'}}/>
            <Search size={14} style={{position:'absolute',left:'0.6rem',top:'50%',
              transform:'translateY(-50%)',color:'var(--text-secondary)'}}/>
            {showSearchDrop && searchResults.length > 0 && (
              <div style={{position:'absolute',top:'calc(100% + 4px)',left:0,right:0,
                background:'#fff',
                border:'1px solid var(--line)',borderRadius:'10px',
                zIndex:100,boxShadow:'0 8px 24px rgba(15,23,42,0.12)',overflow:'hidden'}}>
                {searchResults.map((item, idx) => (
                  <div key={idx}
                    onMouseDown={()=>{ setSearchQuery(item.name); handleSearch(null, item.code); }}
                    style={{padding:'0.6rem 0.9rem',cursor:'pointer',display:'flex',
                      justifyContent:'space-between',alignItems:'center',
                      borderBottom: idx<searchResults.length-1?'1px solid var(--line)':'none',
                      transition:'background 0.1s', minHeight:'44px'}}
                    onMouseOver={e=>e.currentTarget.style.background='var(--primary-soft)'}
                    onMouseOut={e=>e.currentTarget.style.background='transparent'}>
                    <span style={{fontWeight:600,fontSize:'0.85rem'}}>{item.name}</span>
                    <span style={{fontSize:'0.75rem',color:'var(--text-secondary)',
                      fontFamily:'monospace'}}>{item.code}</span>
                  </div>
                ))}
              </div>
            )}
          </form>
          )}
        </header>

        <div id="main-scroll" style={{flex:1, background:'var(--page)',
          padding: isMobile?'0.75rem':'1.5rem',
          paddingBottom: isMobile?'72px':'1.5rem',
          overflowY:'auto'}}>
          {/* [버그 ② 수정] screener / insight 탭 렌더링 연결 */}
          {/* 2026-07-29: React.lazy 전환된 대형 뷰들을 위한 공용 Suspense 경계 —
              한 번에 탭 하나만 보이므로 스위치 전체를 하나의 경계로 감싸는 것으로 충분 */}
          <React.Suspense fallback={<div style={{padding:'2rem', textAlign:'center', color:'var(--text-secondary)'}}>불러오는 중…</div>}>
          {activeTab === 'macro'             && <MacroDashboard />}
          {activeTab === 'market_indicators' && <MarketIndicatorsView onChangeStock={changeStock} onChangeTab={changeTab} />}
          {activeTab === 'market_radar'       && <MarketRadarView />}
          {/*
           * StockAnalysis is intentionally kept as a stable component type so its
           * large subtree is not recreated on every App render.  It has no props,
           * however, so React would otherwise keep the previous closure when the
           * selected stock changes.  Remount on the stock identity to ensure
           * every effect and local cache belongs to the visible selection while
           * tab switches preserve the mounted view's local state.
           */}
          {analysisVisited && (
            <div style={{display: activeTab === 'analysis' ? 'block' : 'none'}}>
              <StockAnalysis key={selectedStock} cellStatuses={cellStatuses} />
            </div>
          )}
          {activeTab === 'surge_drop' && <SurgeDropView changeStock={changeStock} changeTab={changeTab} />}
          {activeTab === 'us_stocks'         && <USStocksView isMobile={isMobile} isAdmin={isAdmin} />}
          {activeTab === 'quant_indicators'  && <QuantMajorIndicatorsView />}
          {activeTab === 'stock_rs'          && <StockAnalysisRsView />}
          {activeTab === 'semiconductor_sector' && (
            <div className="glass-panel fade-in" style={{padding:'0.6rem 0.8rem', height:'calc(100vh - 110px)', overflowY:'auto'}}>
              <SemiconductorView />
            </div>
          )}
          {activeTab === 'detailed_analysis' && <DetailedAnalysisView isMobile={isMobile} />}
          {activeTab === 'signal_impact'   && <SignalImpactView />}
          {activeTab === 'buy_candidates' && investUnlocked && <BuyCandidateView changeStock={changeStock} changeTab={changeTab} />}
          {activeTab === 'watchlist' && <WatchlistView />}
          {activeTab === 'portfolio' && portfolioAuth && <PortfolioView changeStock={changeStock} changeTab={changeTab} collecting={collecting} setCollecting={setCollecting} fetchWatchlist={fetchWatchlist} />}
          {activeTab === 'risk_gate' && <RiskGateMonitorView />}
          {activeTab === 'screener'      && <Screener changeStock={changeStock} changeTab={changeTab} />}
          {activeTab === 'lead_stock_screener' && <LeadStockScreenerView />}
          {activeTab === 'strategy_hub'  && <StrategyHub changeStock={changeStock} changeTab={changeTab} initialHubTab="matrix" />}
          {activeTab === 'strategy_hub_continuous' && <StrategyHub changeStock={changeStock} changeTab={changeTab} initialHubTab="continuous" />}
          {activeTab === 'strategy_hub_desc'       && <StrategyHub changeStock={changeStock} changeTab={changeTab} initialHubTab="desc" />}
          {activeTab === 'strategy_hub_ledger'     && <StrategyHub changeStock={changeStock} changeTab={changeTab} initialHubTab="ledger" />}
          {activeTab === 'strategy_hub_factor'     && <StrategyHub changeStock={changeStock} changeTab={changeTab} initialHubTab="factor" />}
          {activeTab === 'strategy_hub_datalab'    && <StrategyHub changeStock={changeStock} changeTab={changeTab} initialHubTab="data-lab" />}
          {activeTab === 'strategy_hub_research'   && <StrategyHub changeStock={changeStock} changeTab={changeTab} initialHubTab="research" />}
          {activeTab === 'exp_roadmap'             && <ExperimentRoadmapView initialPageTab="roadmap" />}
          {activeTab === 'exp_roadmap_turnaround'  && <ExperimentRoadmapView initialPageTab="turnaround" />}
          {activeTab === 'exp_roadmap_cherry'      && <ExperimentRoadmapView initialPageTab="cherry" />}
          {activeTab === 'exp_roadmap_consensus'   && <ExperimentRoadmapView initialPageTab="consensus" />}
          {activeTab === 'exp_roadmap_hardening'   && <ExperimentRoadmapView initialPageTab="hardening" />}
          {activeTab === 'tenbagger' && <TenbaggerView changeStock={changeStock} changeTab={changeTab} />}
          {activeTab === 'tenbagger_proj' && <TenbaggerProjectView megatrendView={<MegatrendView setActiveTab={setActiveTab} changeStock={changeStock} />} />}
          {activeTab === 'sector_rotation' && <SectorRotationView />}
          {activeTab === 'peer_compare' && <PeerCompareView />}
          {activeTab === 'feedback_board' && <FeedbackBoardView />}
          {activeTab === 'sector_taxonomy' && <SectorTaxonomyView />}
          {activeTab === 'global_foreign_flow' && <GlobalForeignFlowView />}
          {activeTab === 'dart_excel' && <DartExcelView />}
          {activeTab === 'dart_contracts' && <DartContractView changeStock={changeStock} changeTab={changeTab} />}
          {activeTab === 'megatrend' && <MegatrendView setActiveTab={setActiveTab} changeStock={changeStock} />}
          {activeTab === 'company_reports' && <CompanyReportsView />}
          {activeTab === 'energy_outlook' && <EnergyOutlookView changeStock={changeStock} changeTab={setActiveTab} />}
          {activeTab === 'cherry_notes' && <CherryNotesView changeStock={changeStock} changeTab={setActiveTab} />}
          {activeTab === 'gems_daily' && <GemsDailyView />}
          {activeTab === 'trend'     && <PeakView changeStock={changeStock} changeTab={changeTab} />}
          {activeTab === 'reports'   && <SectorReports changeStock={changeStock} setActiveTab={setActiveTab} />}
          {activeTab === 'insight'   && <AIInsight />}
          {activeTab === 'system'    && <SystemStatus />}
          {activeTab === 'export_health' && <ExportHealthView changeStock={changeStock} changeTab={changeTab} />}
          {activeTab === 'telegram'  && <TelegramMentions changeStock={changeStock} changeTab={changeTab} />}
          {activeTab === 'settings'  && <SettingsView />}
          {activeTab === 'backtest'  && <BacktestView defaultViewMode="list" />}
          {activeTab === 'hs_trade2' && <TradeAnalysis2 />}
          {activeTab === 'employment' && <EmploymentView />}
          {activeTab === 'etf_check' && <EtfCheckView />}
          {activeTab === 'hot_sector' && <SectorFollowupView />}
          {LOCKED_TABS.includes(activeTab) && !investUnlocked && (<div className="glass-panel" style={{padding:'2rem', textAlign:'center'}}><b>🔒 내 투자</b><p style={{margin:'0.6rem 0 1rem', color:'var(--text-secondary)'}}>비밀번호를 입력해야 볼 수 있습니다. (매수후보·계좌현황 공통)</p><button type="button" className="adm-btn" onClick={() => askAdminPassword(activeTab)}>비밀번호 입력</button></div>)}
          {activeTab === 'admin_home' && <AdminHome onLogout={onLogout} changeTab={changeTab} />}
          {activeTab === 'system_map' && <AdminSystemMap />}
          {activeTab === 'admin_ki' && <AdminKeyIndicator />}
          {activeTab === 'admin_telegram' && <AdminTelegram />}
          {activeTab === 'llm_console' && <StockLlmView />}
          </React.Suspense>
        </div>
      </div>
      </div>

      {/* 모바일 바텀 내비게이션 */}
      {isMobile && (
        <nav className="mobile-bottom-nav">
          {bottomNav.map(item => (
            <button key={item.key}
              className={`mobile-bottom-nav-item ${activeTab===item.key?'active':''}`}
              onClick={()=>changeTab(item.key)}>
              <span className="bnav-icon" style={{display:'flex'}}>{item.icon}</span>
              <span>{item.label.replace(/[^\p{L}\p{N} ]/gu,'').trim()}</span>
            </button>
          ))}
          <button
            className={`mobile-bottom-nav-item ${sidebarOpen?'active':''}`}
            onClick={()=>setSidebarOpen(v=>!v)}>
            <span className="bnav-icon">☰</span>
            <span>메뉴</span>
          </button>
        </nav>
      )}

      {/* 계좌현황 비밀번호 모달 (window.prompt는 카카오톡 등 모바일 인앱 브라우저에서 미지원 — 재발방지) */}
      {pwPromptOpen && (
        <div
          style={{position:'fixed', inset:0, background:'rgba(0,0,0,0.62)', display:'flex', alignItems:'center', justifyContent:'center', zIndex:2000}}
          onClick={(e) => { if (e.target === e.currentTarget) setPwPromptOpen(false); }}
        >
          <div className="glass-panel" style={{width:'min(320px, 88vw)', padding:'1.3rem'}}>
            <h3 style={{margin:'0 0 0.9rem', fontSize:'0.95rem', fontWeight:800}}>🔒 내 투자 — 비밀번호</h3><p style={{margin:'-0.4rem 0 0.8rem', fontSize:'0.75rem', color:'var(--text-secondary)'}}>매수후보·계좌현황을 함께 여는 비밀번호(관리자 비밀번호)입니다. 30분 동안 유지됩니다.</p>
            <form onSubmit={async (e) => {
              e.preventDefault();
              // 2026-09-26: 비밀번호는 서버가 확인한다(예전엔 브라우저 코드에 하드코딩돼 API를 직접 부르면 보호가 없었음). 성공하면 서버가 12시간 열람 쿠키를 발급한다.
              try {
                const res = await fetch(API('/api/admin-auth/invest-unlock'), {
                  method: 'POST', headers: { 'Content-Type': 'application/json' }, credentials: 'same-origin',
                  body: JSON.stringify({ password: pwPromptValue }),
                });
                if (res.ok) {
                  setPwPromptOpen(false);
                  setInvestUnlocked(true);
                  changeTab(pendingTabRef.current || 'buy_candidates');
                  return;
                }
                setPwPromptMsg(res.status === 429 ? '시도 횟수가 많습니다. 잠시 후 다시 시도하세요.' : res.status === 503 ? '관리자 비밀번호가 아직 설정되지 않았습니다.' : '비밀번호가 틀렸습니다.');
              } catch {
                setPwPromptMsg('서버에 연결할 수 없습니다. 잠시 후 다시 시도하세요.');
              }
              setPwPromptError(true);
              setPwPromptValue('');
            }}>
              <input
                type="password"
                autoFocus
                value={pwPromptValue}
                onChange={(e) => { setPwPromptValue(e.target.value); setPwPromptError(false); }}
                placeholder="비밀번호를 입력하세요"
                style={{width:'100%', boxSizing:'border-box', padding:'0.65rem 0.8rem', borderRadius:'8px',
                  border: pwPromptError ? '1px solid #dc2626' : '1px solid var(--glass-border)',
                  background:'rgba(15,23,42,0.05)', color:'var(--text-primary)', fontSize:'0.9rem'}}
              />
              {pwPromptError && (
                <p style={{margin:'0.5rem 0 0', fontSize:'0.75rem', color:'#dc2626'}}>{pwPromptMsg}</p>
              )}
              <div style={{display:'flex', gap:'0.5rem', marginTop:'1rem'}}>
                <button type="button" onClick={() => setPwPromptOpen(false)}
                  style={{flex:1, background:'transparent', border:'1px solid var(--glass-border)', color:'var(--text-secondary)', borderRadius:'8px', cursor:'pointer', padding:'0.55rem 0'}}>
                  취소
                </button>
                <button type="submit"
                  style={{flex:1, background:'var(--accent-mint)', border:'none', color:'#04201c', fontWeight:700, borderRadius:'8px', cursor:'pointer', padding:'0.55rem 0'}}>
                  확인
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* 로딩 오버레이 */}
      {loading && (
        <div className="loading-overlay">
          <div style={{ textAlign: 'center' }}>
            <div style={{ width: '40px', height: '40px', border: '3px solid rgba(37,99,235,0.2)', borderTop: '3px solid var(--accent-mint)', borderRadius: '50%', animation: 'spin 0.8s linear infinite', margin: '0 auto 1rem' }} />
            <p style={{ color: 'var(--accent-mint)' }}>데이터 로딩 중...</p>
          </div>
        </div>
      )}

      <style>{`
        @keyframes spin { to { transform: rotate(360deg); } }
      `}</style>
    </div>
  );
};

export default App;

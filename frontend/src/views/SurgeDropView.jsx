import React from 'react';

const API = (path) => path;

const pct = (value) => value == null ? '-' : `${Number(value) >= 0 ? '+' : ''}${Number(value).toFixed(1)}%`;
const price = (value) => value == null ? '-' : `${Math.round(Number(value)).toLocaleString('ko-KR')}원`;
const num = (value) => value == null ? '-' : Number(value).toLocaleString('ko-KR', { maximumFractionDigits: 1 });

function Metric({ label, value, tone = 'var(--text-primary)' }) {
  return (
    <div style={{ padding: '0.7rem 0.85rem', border: '1px solid var(--glass-border)', background: 'rgba(15,23,42,0.025)', borderRadius: 7 }}>
      <div style={{ color: 'var(--text-secondary)', fontSize: '0.68rem', marginBottom: '0.25rem' }}>{label}</div>
      <div style={{ color: tone, fontSize: '1.05rem', fontWeight: 800 }}>{value}</div>
    </div>
  );
}

function scoreStyle(score) {
  if (score >= 70) return { color: '#047857', background: 'rgba(5,150,105,0.1)', border: 'rgba(5,150,105,0.3)' };
  if (score >= 50) return { color: '#b45309', background: 'rgba(217,119,6,0.1)', border: 'rgba(217,119,6,0.3)' };
  return { color: '#b91c1c', background: 'rgba(220,38,38,0.08)', border: 'rgba(220,38,38,0.25)' };
}

export default function SurgeDropView({ changeStock, changeTab }) {
  const [lookback, setLookback] = React.useState(120);
  const [minRunup, setMinRunup] = React.useState(40);
  const [minCrash, setMinCrash] = React.useState(10);
  const [asOf, setAsOf] = React.useState('');
  const [start, setStart] = React.useState('');
  const [end, setEnd] = React.useState('');
  const [holdDays, setHoldDays] = React.useState(10);
  const [items, setItems] = React.useState([]);
  const [meta, setMeta] = React.useState(null);
  const [backtest, setBacktest] = React.useState(null);
  const [comparison, setComparison] = React.useState(null);
  const [walkForward, setWalkForward] = React.useState(null);
  const [operational, setOperational] = React.useState(null);
  const [strategyCandidates, setStrategyCandidates] = React.useState(null);
  const [virtualSummary, setVirtualSummary] = React.useState(null);
  const [strategyLoading, setStrategyLoading] = React.useState(false);
  const [virtualAction, setVirtualAction] = React.useState('');
  const [loading, setLoading] = React.useState(false);
  const [backtestLoading, setBacktestLoading] = React.useState(false);
  const [error, setError] = React.useState('');

  const buildParams = React.useCallback((extra = {}) => {
    const params = new URLSearchParams({
      lookback_sessions: String(lookback),
      min_runup_pct: String(minRunup),
      min_crash_pct: String(minCrash),
      ...extra,
    });
    return params;
  }, [lookback, minRunup, minCrash]);

  const loadCandidates = React.useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const params = buildParams(asOf ? { as_of: asOf } : {});
      const response = await fetch(API(`/api/surge-drop/candidates?${params}`));
      const data = await response.json();
      if (!response.ok) throw new Error(data?.detail || '급등주 조회에 실패했습니다.');
      setItems(Array.isArray(data.items) ? data.items : []);
      setMeta(data);
    } catch (e) {
      setError(e.message || '급등주 조회에 실패했습니다.');
      setItems([]);
    } finally {
      setLoading(false);
    }
  }, [asOf, buildParams]);

  const loadStrategyCandidates = React.useCallback(async () => {
    setStrategyLoading(true);
    setError('');
    try {
      const candidateParams = new URLSearchParams({ limit: '30' });
      if (asOf) candidateParams.set('as_of', asOf);
      const [candidateResponse, summaryResponse] = await Promise.all([
        fetch(API(`/api/surge-drop/strategy-candidates?${candidateParams}`)),
        fetch(API('/api/surge-drop/virtual/summary')),
      ]);
      const candidateData = await candidateResponse.json();
      const summaryData = await summaryResponse.json();
      if (!candidateResponse.ok) throw new Error(candidateData?.detail || '전략 후보 조회에 실패했습니다.');
      setStrategyCandidates(candidateData);
      if (summaryResponse.ok) setVirtualSummary(summaryData);
    } catch (e) {
      setError(e.message || '전략 후보 조회에 실패했습니다.');
    } finally {
      setStrategyLoading(false);
    }
  }, [asOf]);

  const registerVirtualSignals = React.useCallback(async () => {
    setVirtualAction('신호 등록 중...');
    setError('');
    try {
      const query = asOf ? `?signal_date=${encodeURIComponent(asOf)}` : '';
      const response = await fetch(API(`/api/surge-drop/virtual/intake${query}`), { method: 'POST' });
      const data = await response.json();
      if (!response.ok) throw new Error(data?.detail || '가상매매 신호 등록에 실패했습니다.');
      setVirtualAction(`${data.registered?.length || 0}개 신호 등록 완료`);
      await loadStrategyCandidates();
    } catch (e) {
      setVirtualAction('');
      setError(e.message || '가상매매 신호 등록에 실패했습니다.');
    }
  }, [asOf, loadStrategyCandidates]);

  const fillVirtualOrders = React.useCallback(async () => {
    setVirtualAction('체결 확인 중...');
    setError('');
    try {
      const query = end ? `?fill_date=${encodeURIComponent(end)}` : '';
      const response = await fetch(API(`/api/surge-drop/virtual/fill${query}`), { method: 'POST' });
      const data = await response.json();
      if (!response.ok) throw new Error(data?.detail || '가상매매 체결에 실패했습니다.');
      setVirtualAction(`매수 ${data.bought || 0}건 · 매도 ${data.sold || 0}건 · 미체결 ${data.unfilled || 0}건`);
      await loadStrategyCandidates();
    } catch (e) {
      setVirtualAction('');
      setError(e.message || '가상매매 체결에 실패했습니다.');
    }
  }, [end, loadStrategyCandidates]);

  const runBacktest = React.useCallback(async () => {
    setBacktestLoading(true);
    setError('');
    try {
      const params = buildParams({ hold_days: String(holdDays) });
      if (start) params.set('start', start);
      if (end) params.set('end', end);
      const compareParams = new URLSearchParams({ hold_days: String(holdDays), min_crash_pct: String(minCrash) });
      if (start) compareParams.set('start', start);
      if (end) compareParams.set('end', end);
      const [response, compareResponse] = await Promise.all([
        fetch(API(`/api/surge-drop/backtest?${params}`)),
        fetch(API(`/api/surge-drop/compare?${compareParams}`)),
      ]);
      const data = await response.json();
      const compareData = await compareResponse.json();
      if (!response.ok) throw new Error(data?.detail || '백테스트에 실패했습니다.');
      if (!compareResponse.ok) throw new Error(compareData?.detail || '전략 비교에 실패했습니다.');
      setBacktest(data);
      setComparison(compareData);
    } catch (e) {
      setError(e.message || '백테스트에 실패했습니다.');
      setBacktest(null);
    } finally {
      setBacktestLoading(false);
    }
  }, [buildParams, end, holdDays, minCrash, start]);

  const runWalkForward = React.useCallback(async () => {
    setBacktestLoading(true);
    setError('');
    try {
      const params = new URLSearchParams({ hold_days: String(holdDays), min_crash_pct: String(minCrash) });
      if (start) params.set('start', start);
      if (end) params.set('end', end);
      const response = await fetch(API(`/api/surge-drop/walk-forward?${params}`));
      const data = await response.json();
      if (!response.ok) throw new Error(data?.detail || '워크포워드 검증에 실패했습니다.');
      setWalkForward(data);
    } catch (e) {
      setError(e.message || '워크포워드 검증에 실패했습니다.');
      setWalkForward(null);
    } finally {
      setBacktestLoading(false);
    }
  }, [end, holdDays, minCrash, start]);

  const runOperational = React.useCallback(async () => {
    setBacktestLoading(true);
    setError('');
    try {
      const params = new URLSearchParams({ hold_days: String(holdDays), round_trip_cost_bps: '50', max_positions: '10' });
      if (start) params.set('start', start);
      if (end) params.set('end', end);
      const response = await fetch(API(`/api/surge-drop/operational?${params}`));
      const data = await response.json();
      if (!response.ok) throw new Error(data?.detail || '운용형 검증에 실패했습니다.');
      setOperational(data);
    } catch (e) {
      setError(e.message || '운용형 검증에 실패했습니다.');
      setOperational(null);
    } finally {
      setBacktestLoading(false);
    }
  }, [end, holdDays, start]);

  // The strategy view is the primary screen. The legacy broad query runs only
  // when the user explicitly requests it, avoiding two full PostgreSQL scans.
  React.useEffect(() => { loadStrategyCandidates(); }, [loadStrategyCandidates]);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
      <section className="glass-panel" style={{ padding: '1.1rem 1.25rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', gap: '1rem', alignItems: 'flex-start', flexWrap: 'wrap' }}>
          <div>
            <h2 style={{ margin: 0, fontSize: '1.15rem' }}>급등주</h2>
            <p style={{ margin: '0.35rem 0 0', color: 'var(--text-secondary)', fontSize: '0.76rem', lineHeight: 1.5 }}>
              최근 상승폭이 컸고 직전 2거래일에 급락한 KOSPI·KOSDAQ 종목을 찾습니다.
              후보 점수는 하락 뒤에도 추세가 살아 있는지를 가격 구조·시장 상대강도·외국인·기관 수급으로 판별합니다.
            </p>
          </div>
          <div style={{ fontSize: '0.7rem', color: 'var(--text-secondary)', textAlign: 'right' }}>
            기준: canonical price · 거래정지·무결성 탈락 행 제외
            {meta?.as_of ? <><br />기준일 {meta.as_of}</> : null}
          </div>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(150px,1fr))', gap: '0.6rem', marginTop: '1rem' }}>
          <label style={{ fontSize: '0.72rem' }}>상승 기간(거래일)
            <select value={lookback} onChange={e => setLookback(Number(e.target.value))} style={{ display: 'block', width: '100%', marginTop: '0.25rem', padding: '0.45rem', borderRadius: 6, border: '1px solid var(--glass-border)', background: '#fff' }}>
              <option value={20}>20일</option><option value={40}>40일</option><option value={60}>60일</option><option value={120}>120일</option><option value={252}>252일</option>
            </select>
          </label>
          <label style={{ fontSize: '0.72rem' }}>최소 상승률(% )
            <input type="number" min="5" max="500" value={minRunup} onChange={e => setMinRunup(Number(e.target.value))} style={{ display: 'block', width: '100%', marginTop: '0.25rem', padding: '0.45rem', borderRadius: 6, border: '1px solid var(--glass-border)' }} />
          </label>
          <label style={{ fontSize: '0.72rem' }}>2일 최소 하락률(% )
            <input type="number" min="3" max="50" value={minCrash} onChange={e => setMinCrash(Number(e.target.value))} style={{ display: 'block', width: '100%', marginTop: '0.25rem', padding: '0.45rem', borderRadius: 6, border: '1px solid var(--glass-border)' }} />
          </label>
          <label style={{ fontSize: '0.72rem' }}>기준일(선택)
            <input type="date" value={asOf} onChange={e => setAsOf(e.target.value)} style={{ display: 'block', width: '100%', marginTop: '0.25rem', padding: '0.42rem', borderRadius: 6, border: '1px solid var(--glass-border)' }} />
          </label>
        </div>
        <div style={{ display: 'flex', gap: '0.5rem', marginTop: '0.8rem', flexWrap: 'wrap' }}>
          <button onClick={loadCandidates} disabled={loading} className="adm-btn" style={{ cursor: loading ? 'wait' : 'pointer' }}>{loading ? '조회 중...' : '급등주 조회'}</button>
          {meta && <span style={{ alignSelf: 'center', color: 'var(--text-secondary)', fontSize: '0.72rem' }}>{meta.count || 0}개 후보 · {meta.quality?.usable_stocks || 0}개 종목 검증</span>}
        </div>
      </section>

      <section className="glass-panel" style={{ padding: '1rem 1.1rem', border: '1px solid rgba(5,150,105,0.35)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', gap: '1rem', alignItems: 'flex-start', flexWrap: 'wrap' }}>
          <div>
            <h3 style={{ margin: 0, fontSize: '0.95rem', color: '#047857' }}>제안 전략 적용 후보</h3>
            <div style={{ marginTop: '0.3rem', color: 'var(--text-secondary)', fontSize: '0.7rem', lineHeight: 1.5 }}>
              카테고리 신호등이 켜진 날에 120일 구조적 상승률 +60%를 확인하고, 조건1(급락 섹터 선방)과 조건2(종목 급락 후 추세 지속)를 OR로 평가합니다. 반도체는 퀀트지표의 세부 바스켓(예: EMS, EDS Test 부품)으로 묶습니다. 신호등은 발굴 경보이며, 개별 종목의 추세·수급·품질 게이트를 통과한 종목만 후보가 됩니다.
            </div>
          </div>
          <div style={{ textAlign: 'right', fontSize: '0.68rem', color: 'var(--text-secondary)' }}>
            전략: {strategyCandidates?.strategy_label || 'jackpot_60'}<br />
            기준일: {strategyCandidates?.as_of || '-'}
          </div>
        </div>
        <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', marginTop: '0.8rem', alignItems: 'center' }}>
          <button onClick={loadStrategyCandidates} disabled={strategyLoading} className="adm-btn">{strategyLoading ? '전략 계산 중...' : '전략 후보 새로고침'}</button>
          <button onClick={registerVirtualSignals} disabled={strategyLoading || !strategyCandidates?.virtual_trading_ready} className="adm-btn">가상매매 신호 등록</button>
          <button onClick={fillVirtualOrders} disabled={strategyLoading} className="adm-btn">다음 거래일 시가 체결</button>
          {virtualAction && <span style={{ fontSize: '0.7rem', color: '#047857' }}>{virtualAction}</span>}
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(145px,1fr))', gap: '0.5rem', marginTop: '0.75rem' }}>
          <Metric label="전략 후보" value={`${strategyCandidates?.count || 0}개`} />
          <Metric label="가상계좌 평가액" value={virtualSummary ? `${Math.round(virtualSummary.mtm_krw || 0).toLocaleString('ko-KR')}원` : '-'} />
          <Metric label="가상계좌 수익률" value={virtualSummary ? pct(virtualSummary.return_pct) : '-'} tone={(virtualSummary?.return_pct || 0) >= 0 ? '#047857' : '#b91c1c'} />
          <Metric label="가격 최신일" value={strategyCandidates?.data_status?.price_latest || '-'} />
          <Metric label="수급 최신일" value={strategyCandidates?.data_status?.investor_flow_latest || '-'} />
          <Metric label="가상매매 가능" value={strategyCandidates?.virtual_trading_ready ? '가능' : '대기'} tone={strategyCandidates?.virtual_trading_ready ? '#047857' : '#b45309'} />
        </div>
        <div style={{ marginTop: '0.55rem', color: 'var(--text-secondary)', fontSize: '0.68rem' }}>
          시장 스트레스: {Object.entries(strategyCandidates?.market_stress || {}).map(([market, value]) => `${market} ${pct(value.market_two_day_pct)} / 기준 ${pct(value.market_stress_threshold_pct)}`).join(' · ') || '계산 중'} · 섹터 급락 그룹 {strategyCandidates?.sector_stress_count ?? '-'}개
        </div>
        <div style={{ marginTop: '0.35rem', color: 'var(--text-secondary)', fontSize: '0.68rem' }}>
          시장 국면: {Object.entries(strategyCandidates?.market_regime || {}).map(([market, value]) => `${market} ${value.regime} · ${value.action}`).join(' · ') || '계산 중'}
        </div>
        <div style={{ marginTop: '0.75rem', overflowX: 'auto' }}>
          <table style={{ width: '100%', minWidth: 760, borderCollapse: 'collapse', fontSize: '0.73rem' }}>
            <thead><tr style={{ borderBottom: '1px solid var(--glass-border)', textAlign: 'right' }}>
              {['종목', '시장', '조건', '급락범위', '지속점수', '카테고리', '카테고리20일', '카테고리대비60일', '하락장방어', '외국인5일', '기관5일', '수급개선'].map((h, i) => <th key={h} style={{ padding: '0.45rem', textAlign: i === 0 ? 'left' : 'right', whiteSpace: 'nowrap' }}>{h}</th>)}
            </tr></thead>
            <tbody>
              {(strategyCandidates?.items || []).map(item => <tr key={`${item.stock_code}-${item.signal_date}`} style={{ borderBottom: '1px solid rgba(15,23,42,0.08)' }}>
                <td style={{ padding: '0.5rem', whiteSpace: 'nowrap' }}><button onClick={() => { changeStock(item.stock_code); changeTab('analysis'); }} style={{ border: 0, background: 'transparent', padding: 0, cursor: 'pointer', color: 'var(--accent-mint)', fontWeight: 800 }}>{item.stock_name}</button><span style={{ marginLeft: '0.35rem', color: 'var(--text-secondary)' }}>{item.stock_code}</span></td>
                <td style={{ padding: '0.5rem', textAlign: 'right' }}>{item.market}</td>
                <td style={{ padding: '0.5rem', textAlign: 'right', whiteSpace: 'nowrap' }}>{item.strategy_branch || '-'}</td>
                <td style={{ padding: '0.5rem', textAlign: 'right', whiteSpace: 'nowrap' }}>{item.stress_scope === 'sector' ? '섹터' : '시장'}</td>
                <td style={{ padding: '0.5rem', textAlign: 'right', fontWeight: 800, color: '#047857' }}>{item.continuation_score}</td>
                <td style={{ padding: '0.5rem', textAlign: 'right' }}>{item.sector_group || item.sector_large || '-'}</td>
                <td style={{ padding: '0.5rem', textAlign: 'right' }}>{pct(item.category_return20_pct)}</td>
                <td style={{ padding: '0.5rem', textAlign: 'right' }}>{pct(item.sector_relative_return60_pct)}</td>
                <td style={{ padding: '0.5rem', textAlign: 'right' }}>{pct(item.sector_relative_downside_resilience_pct)}</td>
                <td style={{ padding: '0.5rem', textAlign: 'right' }}>{item.foreign_flow5_pct_turnover == null ? '-' : `${item.foreign_flow5_pct_turnover.toFixed(2)}%`}</td>
                <td style={{ padding: '0.5rem', textAlign: 'right' }}>{item.institution_flow5_pct_turnover == null ? '-' : `${item.institution_flow5_pct_turnover.toFixed(2)}%`}</td>
                <td style={{ padding: '0.5rem', textAlign: 'right', color: '#047857', fontWeight: 700 }}>{item.flow_ok ? '통과' : '-'}</td>
              </tr>)}
              {!strategyLoading && !(strategyCandidates?.items || []).length && <tr><td colSpan="12" style={{ padding: '1.3rem', textAlign: 'center', color: 'var(--text-secondary)' }}>현재 모든 전략 조건을 통과한 종목이 없습니다.</td></tr>}
            </tbody>
          </table>
        </div>
        <div style={{ marginTop: '0.55rem', color: 'var(--text-secondary)', fontSize: '0.67rem' }}>{strategyCandidates?.note || '전략 후보를 계산 중입니다.'}</div>
      </section>

      {error && <div className="glass-panel" style={{ padding: '0.75rem 1rem', color: '#b91c1c', border: '1px solid rgba(220,38,38,0.3)' }}>{error}</div>}

      <section className="glass-panel" style={{ padding: '0.9rem 1rem', overflowX: 'auto' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: '0.65rem' }}>
          <h3 style={{ margin: 0, fontSize: '0.9rem' }}>기존 조건 조회</h3>
          <span style={{ color: 'var(--text-secondary)', fontSize: '0.7rem' }}>점수 높은 순</span>
        </div>
        <table style={{ width: '100%', minWidth: 980, borderCollapse: 'collapse', fontSize: '0.74rem' }}>
          <thead><tr style={{ borderBottom: '1px solid var(--glass-border)', textAlign: 'right' }}>
            {['종목', '시장', '섹터', '고점일', '현재가', '상승폭', '2일 하락', '고점대비', '섹터20일', '섹터순위', '시장대비60일', '하락장방어', '외국인5일', '기관5일', '수급개선', '지속점수', '판정', '근거'].map((h, i) => <th key={h} style={{ padding: '0.5rem', textAlign: i === 0 || i === 17 ? 'left' : 'right', whiteSpace: 'nowrap' }}>{h}</th>)}
          </tr></thead>
          <tbody>
            {items.map(item => {
              const tone = scoreStyle(item.continuation_score);
              return <tr key={`${item.stock_code}-${item.signal_date}`} style={{ borderBottom: '1px solid rgba(15,23,42,0.08)' }}>
                <td style={{ padding: '0.55rem', whiteSpace: 'nowrap' }}><button onClick={() => { changeStock(item.stock_code); changeTab('analysis'); }} style={{ border: 0, background: 'transparent', padding: 0, cursor: 'pointer', color: 'var(--accent-mint)', fontWeight: 800 }}>{item.stock_name}</button><span style={{ marginLeft: '0.35rem', color: 'var(--text-secondary)' }}>{item.stock_code}</span></td>
                <td style={{ padding: '0.55rem', textAlign: 'right' }}>{item.market}</td>
                <td style={{ padding: '0.55rem', textAlign: 'right', whiteSpace: 'nowrap' }}>{item.sector_large || '-'}</td>
                <td style={{ padding: '0.55rem', textAlign: 'right' }}>{item.peak_date}</td>
                <td style={{ padding: '0.55rem', textAlign: 'right', fontWeight: 700 }}>{price(item.current_price)}</td>
                <td style={{ padding: '0.55rem', textAlign: 'right', color: '#dc2626' }}>{pct(item.lookback_runup_pct)}</td>
                <td style={{ padding: '0.55rem', textAlign: 'right', color: '#2563eb' }}>{pct(item.two_day_crash_pct)}</td>
                <td style={{ padding: '0.55rem', textAlign: 'right' }}>{pct(item.drawdown_from_peak_pct)}</td>
                <td style={{ padding: '0.55rem', textAlign: 'right', color: item.sector_leader ? '#047857' : 'var(--text-secondary)' }}>{pct(item.sector_return20_pct)}</td>
                <td style={{ padding: '0.55rem', textAlign: 'right', color: item.sector_leader ? '#047857' : 'var(--text-secondary)' }}>{item.sector_rank == null ? '-' : `${item.sector_rank}/${item.sector_count}`}</td>
                <td style={{ padding: '0.55rem', textAlign: 'right', color: item.relative_strength_ok ? '#047857' : 'var(--text-secondary)' }}>{pct(item.relative_return60_pct)}</td>
                <td style={{ padding: '0.55rem', textAlign: 'right', color: item.downside_resilience_pct >= 0 ? '#047857' : '#b91c1c' }}>{pct(item.downside_resilience_pct)}</td>
                <td style={{ padding: '0.55rem', textAlign: 'right', color: item.foreign_flow5_pct_turnover > 0 ? '#047857' : '#b91c1c' }}>{item.foreign_flow5_pct_turnover == null ? '-' : `${item.foreign_flow5_pct_turnover.toFixed(2)}%`}</td>
                <td style={{ padding: '0.55rem', textAlign: 'right', color: item.institution_flow5_pct_turnover > 0 ? '#047857' : '#b91c1c' }}>{item.institution_flow5_pct_turnover == null ? '-' : `${item.institution_flow5_pct_turnover.toFixed(2)}%`}</td>
                <td style={{ padding: '0.55rem', textAlign: 'right', color: item.flow_ok ? '#047857' : 'var(--text-secondary)' }}>{item.flow_acceleration_pct_turnover == null ? '-' : `${item.flow_acceleration_pct_turnover >= 0 ? '+' : ''}${item.flow_acceleration_pct_turnover.toFixed(2)}%`}</td>
                <td style={{ padding: '0.55rem', textAlign: 'right' }}><span style={{ display: 'inline-block', minWidth: 38, padding: '0.22rem 0.35rem', borderRadius: 5, textAlign: 'center', color: tone.color, background: tone.background, border: `1px solid ${tone.border}`, fontWeight: 800 }}>{item.continuation_score}</span></td>
                <td style={{ padding: '0.55rem', textAlign: 'right', color: tone.color, whiteSpace: 'nowrap' }}>{item.continuation_label}</td>
                <td style={{ padding: '0.55rem', color: 'var(--text-secondary)', minWidth: 220 }}>{(item.reasons || []).join(' · ') || '-'}</td>
              </tr>;
            })}
            {!loading && items.length === 0 && <tr><td colSpan="18" style={{ padding: '2rem', textAlign: 'center', color: 'var(--text-secondary)' }}>조건에 맞는 종목이 없습니다.</td></tr>}
          </tbody>
        </table>
      </section>

      {comparison?.results?.length > 0 && <section className="glass-panel" style={{ padding: '1rem 1.1rem', overflowX: 'auto' }}>
          <div style={{ marginBottom: '0.65rem' }}>
          <h3 style={{ margin: 0, fontSize: '0.9rem' }}>조건별 전략 비교</h3>
            <div style={{ color: 'var(--text-secondary)', fontSize: '0.7rem', marginTop: '0.25rem' }}>{comparison.period?.start} ~ {comparison.period?.end} · {comparison.hold_days}거래일 보유 · 비용·손절·동시보유 한도 포함</div>
        </div>
        <table style={{ width: '100%', minWidth: 760, borderCollapse: 'collapse', fontSize: '0.74rem' }}>
          <thead><tr style={{ borderBottom: '1px solid var(--glass-border)', textAlign: 'right' }}>
            {['전략', '거래 수', '승률', '평균', '중앙값', '포트폴리오', 'MDD', '상위1건 제외', '집중도'].map((h, i) => <th key={h} style={{ padding: '0.5rem', textAlign: i === 0 ? 'left' : 'right', whiteSpace: 'nowrap' }}>{h}</th>)}
          </tr></thead>
          <tbody>{comparison.results.map(row => <tr key={row.id} style={{ borderBottom: '1px solid rgba(15,23,42,0.08)' }}>
            <td style={{ padding: '0.5rem', fontWeight: 700 }}>{row.label}</td>
            <td style={{ padding: '0.5rem', textAlign: 'right' }}>{num(row.trades)}건</td>
            <td style={{ padding: '0.5rem', textAlign: 'right' }}>{pct(row.win_rate_pct)}</td>
            <td style={{ padding: '0.5rem', textAlign: 'right', color: row.average_return_pct >= 0 ? '#047857' : '#b91c1c', fontWeight: 700 }}>{pct(row.average_return_pct)}</td>
            <td style={{ padding: '0.5rem', textAlign: 'right' }}>{pct(row.median_return_pct)}</td>
            <td style={{ padding: '0.5rem', textAlign: 'right', color: row.portfolio_return_pct >= 0 ? '#047857' : '#b91c1c', fontWeight: 700 }}>{pct(row.portfolio_return_pct)}</td>
            <td style={{ padding: '0.5rem', textAlign: 'right', color: '#b91c1c' }}>{pct(row.portfolio_max_drawdown_pct)}</td>
            <td style={{ padding: '0.5rem', textAlign: 'right' }}>{pct(row.portfolio_return_ex_top1_pct)}</td>
            <td style={{ padding: '0.5rem', textAlign: 'right' }}>{pct(row.top5_positive_share_pct)}</td>
          </tr>)}</tbody>
        </table>
      </section>}

      <section className="glass-panel" style={{ padding: '1rem 1.1rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', gap: '0.8rem', alignItems: 'center', flexWrap: 'wrap' }}>
          <div><h3 style={{ margin: 0, fontSize: '0.9rem' }}>전략 백테스트</h3><div style={{ color: 'var(--text-secondary)', fontSize: '0.7rem', marginTop: '0.25rem' }}>신호일 다음 거래일 진입, 설정한 보유기간 후 종가 청산</div></div>
          <div style={{ display: 'flex', gap: '0.45rem', flexWrap: 'wrap', alignItems: 'end' }}>
            <label style={{ fontSize: '0.68rem' }}>시작일<input type="date" value={start} onChange={e => setStart(e.target.value)} style={{ display: 'block', marginTop: '0.2rem', padding: '0.35rem', borderRadius: 5, border: '1px solid var(--glass-border)' }} /></label>
            <label style={{ fontSize: '0.68rem' }}>종료일<input type="date" value={end} onChange={e => setEnd(e.target.value)} style={{ display: 'block', marginTop: '0.2rem', padding: '0.35rem', borderRadius: 5, border: '1px solid var(--glass-border)' }} /></label>
            <label style={{ fontSize: '0.68rem' }}>보유일<select value={holdDays} onChange={e => setHoldDays(Number(e.target.value))} style={{ display: 'block', marginTop: '0.2rem', padding: '0.4rem', borderRadius: 5, border: '1px solid var(--glass-border)', background: '#fff' }}><option value={5}>5일</option><option value={10}>10일</option><option value={20}>20일</option><option value={60}>60일</option></select></label>
            <button onClick={runBacktest} disabled={backtestLoading} className="adm-btn" style={{ cursor: backtestLoading ? 'wait' : 'pointer' }}>{backtestLoading ? '계산 중...' : '백테스트 실행'}</button>
            <button onClick={runWalkForward} disabled={backtestLoading} className="adm-btn" style={{ cursor: backtestLoading ? 'wait' : 'pointer' }}>{backtestLoading ? '검증 중...' : '워크포워드 검증'}</button>
            <button onClick={runOperational} disabled={backtestLoading} className="adm-btn" style={{ cursor: backtestLoading ? 'wait' : 'pointer' }}>{backtestLoading ? '계산 중...' : '운용형 검증'}</button>
          </div>
        </div>
        {backtest && <>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(125px,1fr))', gap: '0.55rem', marginTop: '0.9rem' }}>
            <Metric label="거래 수" value={`${backtest.trades || 0}건`} />
            <Metric label="승률" value={backtest.win_rate_pct == null ? '-' : `${backtest.win_rate_pct.toFixed(1)}%`} tone="#047857" />
            <Metric label="평균 수익률" value={pct(backtest.average_return_pct)} tone={backtest.average_return_pct >= 0 ? '#047857' : '#b91c1c'} />
            <Metric label="중앙값" value={pct(backtest.median_return_pct)} />
            <Metric label="25~75% 구간" value={`${pct(backtest.p25_return_pct)} ~ ${pct(backtest.p75_return_pct)}`} />
            <Metric label="최악 / 최고" value={`${pct(backtest.worst_return_pct)} / ${pct(backtest.best_return_pct)}`} />
          </div>
          <div style={{ marginTop: '0.65rem', color: 'var(--text-secondary)', fontSize: '0.68rem', lineHeight: 1.5 }}>{backtest.note}</div>
          <div style={{ marginTop: '0.55rem', padding: '0.55rem 0.7rem', borderLeft: '3px solid #047857', background: 'rgba(5,150,105,0.06)', color: 'var(--text-secondary)', fontSize: '0.7rem', lineHeight: 1.5 }}>
            지속 상승 후보(score ≥ 70): {backtest.continuation_candidates || 0}건 · 승률 {backtest.continuation_win_rate_pct == null ? '-' : `${backtest.continuation_win_rate_pct.toFixed(1)}%`} · 평균 {pct(backtest.continuation_average_return_pct)} · 중앙값 {pct(backtest.continuation_median_return_pct)}
          </div>
        </>}
      </section>

      {walkForward?.selected && <section className="glass-panel" style={{ padding: '1rem 1.1rem' }}>
        <h3 style={{ margin: 0, fontSize: '0.9rem' }}>워크포워드 전략 승격 판정</h3>
        <div style={{ marginTop: '0.45rem', color: 'var(--text-secondary)', fontSize: '0.7rem' }}>
          학습 {walkForward.split?.train_start} ~ {walkForward.split?.train_end} · 검증 {walkForward.split?.test_start} ~ {walkForward.split?.test_end}
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(150px,1fr))', gap: '0.55rem', marginTop: '0.75rem' }}>
          <Metric label="선택 전략" value={walkForward.selected.label} />
          <Metric label="검증 상태" value={walkForward.status === 'promotion_candidate' ? '승격 후보' : '연구 후보'} tone={walkForward.status === 'promotion_candidate' ? '#047857' : '#b45309'} />
          <Metric label="검증 승률" value={pct(walkForward.selected.test_metrics?.win_rate_pct)} />
          <Metric label="검증 평균" value={pct(walkForward.selected.test_metrics?.average_return_pct)} />
          <Metric label="검증 중앙값" value={pct(walkForward.selected.test_metrics?.median_return_pct)} />
          <Metric label="검증 최악" value={pct(walkForward.selected.test_metrics?.worst_return_pct)} tone="#b91c1c" />
          <Metric label="검증 포트폴리오" value={pct(walkForward.selected.test_metrics?.portfolio_return_pct)} />
          <Metric label="검증 MDD" value={pct(walkForward.selected.test_metrics?.portfolio_max_drawdown_pct)} tone="#b91c1c" />
          <Metric label="상위 1건 제외" value={pct(walkForward.selected.test_metrics?.portfolio_return_ex_top1_pct)} />
        </div>
        <div style={{ marginTop: '0.6rem', color: 'var(--text-secondary)', fontSize: '0.68rem', lineHeight: 1.5 }}>{walkForward.note}</div>
      </section>}

      {operational && <section className="glass-panel" style={{ padding: '1rem 1.1rem' }}>
        <h3 style={{ margin: 0, fontSize: '0.9rem' }}>운용형 포트폴리오 검증</h3>
        <div style={{ marginTop: '0.35rem', color: 'var(--text-secondary)', fontSize: '0.68rem' }}>카테고리 주도 120일 전략 · 동시보유 10종목 · 왕복비용 50bp · 손절 -8% · 이익 5% 후 추적손절 -15%</div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(145px,1fr))', gap: '0.55rem', marginTop: '0.75rem' }}>
          <Metric label="포트폴리오 수익률" value={pct(operational.portfolio_return_pct)} tone={operational.portfolio_return_pct >= 0 ? '#047857' : '#b91c1c'} />
          <Metric label="포트폴리오 최대낙폭" value={pct(operational.portfolio_max_drawdown_pct)} tone="#b91c1c" />
          <Metric label="실행 거래" value={num(operational.portfolio_executed_trades)} />
          <Metric label="수용 한도 초과" value={num(operational.portfolio_skipped_capacity)} />
          <Metric label="개별 승률" value={pct(operational.win_rate_pct)} />
          <Metric label="개별 중앙값" value={pct(operational.median_return_pct)} />
          <Metric label="상위 5승리 집중도" value={pct(operational.top5_positive_share_pct)} />
          <Metric label="상위 1건 제외 수익" value={pct(operational.portfolio_return_ex_top1_pct)} />
        </div>
        <div style={{ marginTop: '0.6rem', color: 'var(--text-secondary)', fontSize: '0.68rem', lineHeight: 1.5 }}>
          집중도는 전체 수익이 소수의 대박 거래에 의존하는지 확인하는 지표입니다. 상위 거래 제거 후에도 수익이 유지되는지 함께 봅니다.
        </div>
      </section>}
    </div>
  );
}

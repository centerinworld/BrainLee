// 스탁이지 정의 지표 패널 (2026-10-28) — StockAnalysisRsView의 '스탁이지 정의' 탭.
// 데이터: /api/se-metrics/* (scripts/ops/build_stockeasy_metrics.py 하루 1회 16:40 사전계산, stockeasy_metrics.py 정의)
import React, { useEffect, useState } from 'react';

const API = (path) => path;
const SUBTABS = [
  ['rs', '종합 RS'], ['sectors', '섹터 RS'], ['market', '시장신호'], ['breakout', '돌파워치'], ['newhigh', '52주 신고가'], ['etf', 'ETF 신호'],
];
const fmt = (v, d = 1) => (Number.isFinite(v) ? Number(v).toFixed(d) : '-');
const fmtInt = (v) => (Number.isFinite(v) ? Math.round(v).toLocaleString('ko-KR') : '-');
const pct = (v) => (Number.isFinite(v) ? `${v > 0 ? '+' : ''}${Number(v).toFixed(2)}%` : '-');
const th = { textAlign: 'right', padding: '8px 10px', fontSize: 12, color: '#334155', borderBottom: '1px solid #e2e8f0', whiteSpace: 'nowrap' };
const thl = { ...th, textAlign: 'left' };
const td = { textAlign: 'right', padding: '7px 10px', fontSize: 13, borderBottom: '1px solid #f1f5f9', whiteSpace: 'nowrap' };
const tdl = { ...td, textAlign: 'left' };
const card = { background: '#ffffff', border: '1px solid #e2e8f0', borderRadius: 10, padding: 14, marginBottom: 12 };
const rsColor = (v) => (v >= 90 ? '#dc2626' : v >= 80 ? '#ea580c' : v >= 50 ? '#334155' : '#2563eb');
const stateColor = { 돌파성공: '#dc2626', '터치 후 밀림': '#a16207', 임박: '#ea580c', 근접: '#0891b2', 관찰: '#64748b' };

function useFetch(path, deps) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState('');
  useEffect(() => {
    const ctrl = new AbortController();
    setErr('');
    fetch(API(path), { signal: ctrl.signal })
      .then((r) => (r.ok ? r.json() : r.json().then((j) => Promise.reject(new Error(j.detail || r.status)))))
      .then(setData)
      .catch((e) => { if (e.name !== 'AbortError') setErr(String(e.message || e)); });
    return () => ctrl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return [data, err];
}

function Table({ cols, rows, empty = '데이터 없음' }) {
  if (!rows?.length) return <div style={{ color: '#64748b', fontSize: 13, padding: 8 }}>{empty}</div>;
  return (
    <div style={{ overflowX: 'auto' }}>
      <table style={{ width: '100%', borderCollapse: 'collapse' }}>
        <thead><tr>{cols.map((c) => <th key={c.k} style={c.left ? thl : th}>{c.h}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => (
          <tr key={r.stock_code || r.etf_code || r.sector_name || r.date || i}>
            {cols.map((c) => <td key={c.k} style={c.left ? tdl : td}>{c.f ? c.f(r) : r[c.k]}</td>)}
          </tr>))}
        </tbody>
      </table>
    </div>
  );
}

export default function StockeasyMetricsPanel() {
  const [sub, setSub] = useState('rs');
  const [q, setQ] = useState('');
  const [minCap, setMinCap] = useState(1000);  // 초소형주는 가격 오류로 RS 왜곡이 잦아 기본 1,000억 이상
  const [summary, summaryErr] = useFetch('/api/se-metrics/summary', []);
  const [rs] = useFetch(`/api/se-metrics/rs?limit=500&q=${encodeURIComponent(q)}&min_cap=${minCap}`, [q, minCap]);
  const [sectors] = useFetch('/api/se-metrics/sectors', []);
  const [market] = useFetch('/api/se-metrics/market-monitor', []);
  const [breakout] = useFetch('/api/se-metrics/breakout-watch', []);
  const [newhigh] = useFetch(`/api/se-metrics/new-high?min_cap=${minCap}`, [minCap]);
  const [etf] = useFetch('/api/se-metrics/etf-signals', []);
  const rsCell = (k) => (r) => <span style={{ color: rsColor(r[k]), fontWeight: 650 }}>{fmt(r[k], 0)}</span>;

  return (
    <div>
      <section style={card}>
        {summaryErr ? <div style={{ color: '#dc2626' }}>스탁이지 정의 지표 없음: {summaryErr}</div> : !summary ? <div style={{ color: '#2563eb' }}>로딩 중...</div> : (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 18, fontSize: 13, alignItems: 'center' }}>
            <b>기준일 {summary.date}</b>
            {['KOSPI', 'KOSDAQ'].map((ix) => (
              <span key={ix}>{ix} RS <b style={{ color: rsColor(summary.index_rs?.[ix]?.rs) }}>{fmt(summary.index_rs?.[ix]?.rs, 0)}</b>
                {' '}· 1M {fmt(summary.index_rs?.[ix]?.rs_1m, 0)} · 시장 <b style={{ color: summary.ftd?.[ix]?.state === 'UP' ? '#16a34a' : '#dc2626' }}>
                  {summary.ftd?.[ix]?.state === 'UP' ? '상승' : `조정${summary.ftd?.[ix]?.rally_day ? ` (반등 ${summary.ftd[ix].rally_day}일째)` : ''}`}</b>
                {summary.ftd?.[ix]?.state === 'UP' ? ` · 분산일 ${summary.ftd?.[ix]?.dist_count}` : ''}</span>))}
            <span style={{ color: '#64748b' }}>RS = 12개월 분기 수익률(최근 분기 2배 가중) 전 종목 백분위 · 지수 RS 이상이 '강한 종목'</span>
          </div>)}
      </section>

      <div style={{ display: 'flex', gap: 8, marginBottom: 12, flexWrap: 'wrap', alignItems: 'center' }}>
        {SUBTABS.map(([k, label]) => (
          <button key={k} onClick={() => setSub(k)} style={{ border: '1px solid #cbd5e1', borderRadius: 999, padding: '6px 14px', fontSize: 13, cursor: 'pointer',
            background: sub === k ? '#1e293b' : '#ffffff', color: sub === k ? '#ffffff' : '#334155', fontWeight: 650 }}>{label}</button>))}
        {(sub === 'rs' || sub === 'newhigh') && <>
          {sub === 'rs' && <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="종목명/코드" style={{ marginLeft: 10, padding: '6px 10px', border: '1px solid #cbd5e1', borderRadius: 6, fontSize: 13 }} />}
          <select value={minCap} onChange={(e) => setMinCap(Number(e.target.value))} style={{ padding: '6px 8px', border: '1px solid #cbd5e1', borderRadius: 6, fontSize: 13 }}>
            <option value={0}>시총 전체</option><option value={1000}>1,000억 이상</option><option value={10000}>1조 이상</option></select></>}
      </div>

      <section style={card}>
        {sub === 'rs' && <Table rows={rs?.rows} cols={[
          { k: 'stock_name', h: '종목', left: true, f: (r) => <span><b>{r.stock_name}</b> <span style={{ color: '#94a3b8' }}>{r.stock_code}</span></span> },
          { k: 'mid', h: '섹터', left: true, f: (r) => `${r.major || '-'} / ${r.mid || '-'}` },
          { k: 'market', h: '시장', left: true }, { k: 'market_cap', h: '시총(억)', f: (r) => fmtInt(r.market_cap) },
          { k: 'rs', h: 'RS(12M)', f: rsCell('rs') }, { k: 'rs_1m', h: '1M', f: rsCell('rs_1m') }, { k: 'rs_2m', h: '2M', f: rsCell('rs_2m') },
          { k: 'rs_3m', h: '3M', f: rsCell('rs_3m') }, { k: 'rs_6m', h: '6M', f: rsCell('rs_6m') }]} />}
        {sub === 'sectors' && <>
          {[['major', '대섹터'], ['mid', '중섹터']].map(([k, label]) => (
            <div key={k} style={{ marginBottom: 14 }}>
              <div style={{ fontWeight: 700, margin: '4px 0 6px' }}>{label} (시총 가중 수익률을 전 종목 분포에 놓은 RS)</div>
              <Table rows={sectors?.[k]} cols={[
                { k: 'sector_name', h: '섹터', left: true }, { k: 'stock_count', h: '종목 수' },
                { k: 'rs', h: 'RS(12M)', f: rsCell('rs') }, { k: 'rs_1m', h: '1M', f: rsCell('rs_1m') }, { k: 'rs_3m', h: '3M', f: rsCell('rs_3m') },
                { k: 'rs_6m', h: '6M', f: rsCell('rs_6m') }, { k: 'return_1m', h: '1M 수익률', f: (r) => pct(100 * r.return_1m) }]} />
            </div>))}</>}
        {sub === 'market' && <Table rows={[...(market?.rows || [])].reverse()} cols={[
          { k: 'date', h: '일자', left: true },
          { k: '20down_ratio', h: '20일선 아래', f: (r) => `${fmt(100 * r['20down_ratio'])}%` },
          { k: '200down_ratio', h: '200일선 아래', f: (r) => `${fmt(100 * r['200down_ratio'])}%` },
          { k: '52W_High_count', h: '52주 신고가' }, { k: '52W_Low_count', h: '52주 신저가' },
          { k: '52W_Breadth', h: '신고−신저', f: (r) => <span style={{ color: r['52W_Breadth'] >= 0 ? '#dc2626' : '#2563eb' }}>{r['52W_Breadth']}</span> },
          { k: 'ADR(KOSPI)', h: 'ADR 코스피', f: (r) => fmt(r['ADR(KOSPI)']) }, { k: 'ADR(KOSDAQ)', h: 'ADR 코스닥', f: (r) => fmt(r['ADR(KOSDAQ)']) }]} />}
        {sub === 'breakout' && <Table rows={breakout?.rows} empty="오늘 신고가 후보 없음" cols={[
          { k: 'state', h: '상태', left: true, f: (r) => <b style={{ color: stateColor[r.state] }}>{r.state}</b> },
          { k: 'stock_name', h: '종목', left: true, f: (r) => <span><b>{r.stock_name}</b> <span style={{ color: '#94a3b8' }}>{r.stock_code}</span></span> },
          { k: 'gap_pct', h: '고가까지', f: (r) => (r.state === '돌파성공' ? `${fmt(r.gap_pct, 2)}% 돌파` : `${fmt(r.gap_pct, 2)}% 남음`) },
          { k: 'close', h: '현재가 / 52주고가', f: (r) => `${fmtInt(r.close)} / ${fmtInt(r.ref_high)}` },
          { k: 'change_pct', h: '등락률', f: (r) => pct(r.change_pct) }, { k: 'trade_value_eok', h: '거래대금(억)', f: (r) => fmtInt(r.trade_value_eok) },
          { k: 'tv_vs_20d', h: '20평균 대비', f: (r) => `${fmt(r.tv_vs_20d)}배` }, { k: 'atr_pct', h: 'ATR%', f: (r) => fmt(r.atr_pct, 2) },
          { k: 'rs', h: 'RS / 1M', f: (r) => `${fmt(r.rs, 0)} / ${fmt(r.rs_1m, 0)}` }]} />}
        {sub === 'newhigh' && <Table rows={newhigh?.rows} empty="오늘 종가 52주 신고가 없음" cols={[
          { k: 'stock_name', h: '종목', left: true, f: (r) => <span><b>{r.stock_name}</b> <span style={{ color: '#94a3b8' }}>{r.stock_code}</span></span> },
          { k: 'market', h: '시장', left: true }, { k: 'close', h: '종가', f: (r) => fmtInt(r.close) }, { k: 'change_pct', h: '등락률', f: (r) => pct(r.change_pct) },
          { k: 'market_cap', h: '시총(억)', f: (r) => fmtInt(r.market_cap) }, { k: 'trade_value_eok', h: '거래대금(억)', f: (r) => fmtInt(r.trade_value_eok) },
          { k: 'rs', h: 'RS', f: rsCell('rs') }, { k: 'above_prior_high', h: '매물대 위(장중고가 돌파)', f: (r) => (r.above_prior_high ? '예' : '아니오') }]} />}
        {sub === 'etf' && <>
          <div style={{ fontSize: 12, color: '#64748b', marginBottom: 6 }}>포지션 = 종가가 20일선(당일 포함) 위/아래에 연속 머문 일수. 가격이 수집된 ETF만 표시({etf?.count ?? 0}개).</div>
          <Table rows={etf?.rows} cols={[
            { k: 'etf_name', h: 'ETF', left: true, f: (r) => <span><b>{r.etf_name}</b> <span style={{ color: '#94a3b8' }}>{r.etf_code}</span></span> },
            { k: 'change_pct', h: '등락률', f: (r) => pct(r.change_pct) }, { k: 'rs', h: 'RS', f: rsCell('rs') },
            { k: 'signal', h: '포지션', f: (r) => <b style={{ color: r.signal === '유지' ? '#dc2626' : '#2563eb' }}>{r.signal} {r.days}일</b> },
            { k: 'gap_pct', h: '이격률', f: (r) => pct(r.gap_pct) }, { k: 'rs_1m', h: 'RS 1M', f: rsCell('rs_1m') }]} /></>}
      </section>
    </div>
  );
}

/* light-theme-codemod-2026-09-27 */
/* light-theme-codemod-pass2-2026-09-27 */
/* light-theme-codemod-pass3-2026-09-27 */
/* light-theme-codemod-pass4-2026-09-27 */
/* light-theme-codemod-pass5-2026-09-27 */
/* light-theme-codemod-pass6-2026-09-27 */
/* light-theme-codemod-pass7-2026-09-27 */
/**
 * PeerCompareView — 동종기업(유사기업) 비교
 * 2~6개 종목을 골라 자산/매출/밸류에이션/매출구성비를 나란히 비교하고
 * peer 대비 상대적 저평가/고평가를 간단히 판정한다.
 *
 * API: GET /api/peer-compare/compare?codes=290550,094970,054040
 */
import React, { useState, useCallback, useMemo } from 'react';
import { PieChart, Pie, Cell, Tooltip, ResponsiveContainer, Legend, BarChart, Bar, XAxis, YAxis, CartesianGrid, LabelList, ReferenceLine } from 'recharts';
import { API } from '../utils';

const PRESET_GROUPS = [
  { label: 'PCB/전자부품 3사', codes: [
    { code: '290550', name: '디케이티' },
    { code: '094970', name: '제이엠티' },
    { code: '054040', name: '한국컴퓨터' },
  ] },
  { label: '반도체 대형·장비 4사 (컨센서스 풍부)', codes: [
    { code: '005930', name: '삼성전자' },
    { code: '000660', name: 'SK하이닉스' },
    { code: '058470', name: '리노공업' },
    { code: '240810', name: '원익IPS' },
  ] },
];

const PALETTE = ['#4f46e5', '#15803d', '#b45309', '#dc2626', '#0891b2', '#7c3aed', '#db2777', '#4d7c0f', '#334155'];

const card = (style = {}) => ({
  background: 'rgba(248,250,252,0.8)',
  border: '1px solid rgba(51,65,85,0.6)',
  borderRadius: '0.75rem',
  padding: '1rem',
  ...style,
});

const fmtEok = (v) => (v === null || v === undefined) ? '-' : `${Math.round(Number(v)).toLocaleString()}억원`;
const fmtNum = (v, digits = 2) => (v === null || v === undefined) ? '-' : Number(v).toFixed(digits);
const fmtPrice = (v) => (v === null || v === undefined) ? '-' : `${Math.round(Number(v)).toLocaleString()}원`;

const METRIC_LS_KEY = 'peer_compare_metrics_v2';

function fmtMetric(v, unit) {
  if (unit === 'text') return v ? String(v) : '-';
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '-';
  const n = Number(v);
  switch (unit) {
    case 'x': return `${n.toFixed(2)}배`;
    case '%': return `${n.toFixed(1)}%`;
    case '%p': return `${n > 0 ? '+' : ''}${n.toFixed(1)}%p`;
    case '원': return `${Math.round(n).toLocaleString()}원`;
    case '억': return `${Math.round(n).toLocaleString()}억원`;
    case '곳': return `${Math.round(n)}곳`;
    default: return String(n);
  }
}

function median(vals) {
  const a = vals.filter(v => v !== null && v !== undefined && !Number.isNaN(Number(v))).map(Number).sort((x, y) => x - y);
  if (!a.length) return null;
  const m = Math.floor(a.length / 2);
  return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2;
}

function verdictColor(verdict) {
  if (!verdict) return '#1e293b';
  if (verdict.includes('저평가')) return '#15803d';
  if (verdict.includes('고평가')) return '#dc2626';
  return '#b45309';
}

export default function PeerCompareView() {
  const [selected, setSelected] = useState([]); // [{code, name}]
  const [query, setQuery] = useState('');
  const [searchResults, setSearchResults] = useState([]);
  const [searching, setSearching] = useState(false);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  // 비교 지표 선택: null이면 서버 기본값(per/pbr/목표주가 상승여력)을 사용, 사용자가 바꾸면 브라우저에 저장
  const [selMetrics, setSelMetrics] = useState(() => {
    try {
      const v = JSON.parse(localStorage.getItem(METRIC_LS_KEY) || 'null');
      return Array.isArray(v) ? v : null;
    } catch (e) { return null; }
  });
  const [showPicker, setShowPicker] = useState(false);

  const handleSearch = useCallback(async (q) => {
    setQuery(q);
    if (q.trim().length < 1) { setSearchResults([]); return; }
    setSearching(true);
    try {
      const r = await fetch(API(`/api/search?q=${encodeURIComponent(q.trim())}`));
      if (r.ok) {
        const d = await r.json();
        setSearchResults(Array.isArray(d) ? d.slice(0, 8) : []);
      }
    } catch (e) { /* noop */ }
    setSearching(false);
  }, []);

  const addStock = (code, name) => {
    if (selected.some(s => s.code === code)) return;
    if (selected.length >= 6) return;
    setSelected(prev => [...prev, { code, name }]);
    setQuery('');
    setSearchResults([]);
  };

  const removeStock = (code) => {
    setSelected(prev => prev.filter(s => s.code !== code));
  };

  const loadPreset = (group) => {
    setSelected(group.codes);
    setData(null);
    setError(null);
  };

  const runCompare = useCallback(async () => {
    if (selected.length < 2) { setError('종목을 2개 이상 선택해주세요.'); return; }
    setLoading(true);
    setError(null);
    try {
      const codes = selected.map(s => s.code).join(',');
      const r = await fetch(API(`/api/peer-compare/compare?codes=${codes}`));
      const d = await r.json();
      if (!r.ok) {
        setError(d.detail || '비교 데이터를 불러오지 못했습니다.');
        setData(null);
      } else {
        setData(d);
      }
    } catch (e) {
      setError('요청 실패: ' + e.message);
    }
    setLoading(false);
  }, [selected]);

  const companies = data?.companies || [];
  const catalog = data?.metric_catalog || [];
  const activeKeys = useMemo(() => {
    const valid = new Set(catalog.map(m => m.key));
    const base = selMetrics ?? catalog.filter(m => m.default).map(m => m.key);
    return base.filter(k => valid.has(k));
  }, [catalog, selMetrics]);
  const activeMetrics = useMemo(
    () => activeKeys.map(k => catalog.find(m => m.key === k)).filter(Boolean), [activeKeys, catalog]);

  const activeGroups = useMemo(() => {
    const g = new Map();
    activeMetrics.forEach(m => { if (!g.has(m.group)) g.set(m.group, []); g.get(m.group).push(m); });
    return Array.from(g.entries());
  }, [activeMetrics]);
  const chartMetrics = useMemo(() => activeMetrics.filter(m => m.unit !== 'text'), [activeMetrics]);

  const toggleMetric = (key) => {
    const next = activeKeys.includes(key) ? activeKeys.filter(k => k !== key) : [...activeKeys, key];
    setSelMetrics(next);
    try { localStorage.setItem(METRIC_LS_KEY, JSON.stringify(next)); } catch (e) { /* noop */ }
  };
  const resetMetrics = () => {
    setSelMetrics(null);
    try { localStorage.removeItem(METRIC_LS_KEY); } catch (e) { /* noop */ }
  };
  const groupedCatalog = useMemo(() => {
    const g = {};
    catalog.forEach(m => { (g[m.group] = g[m.group] || []).push(m); });
    return g;
  }, [catalog]);

  const metricRows = useMemo(() => ([
    { key: 'market_cap_억', label: '시가총액', fmt: fmtEok },
    { key: 'revenue', label: '매출액(최근연도)', fmt: fmtEok, pick: c => c.latest_annual?.revenue_억 },
    { key: 'operating_profit', label: '영업이익(최근연도)', fmt: fmtEok, pick: c => c.latest_annual?.operating_profit_억 },
    { key: 'net_income', label: '순이익(최근연도)', fmt: fmtEok, pick: c => c.latest_annual?.net_income_억 },
    { key: 'total_assets', label: '자산총계', fmt: fmtEok, pick: c => c.latest_annual?.total_assets_억 },
    { key: 'total_equity', label: '자본총계', fmt: fmtEok, pick: c => c.latest_annual?.total_equity_억 },
    { key: 'current_price', label: '현재가', fmt: fmtPrice },
    { key: 'per', label: 'PER', fmt: v => fmtNum(v, 2) },
    { key: 'pbr', label: 'PBR', fmt: v => fmtNum(v, 2) },
    { key: 'roe', label: 'ROE(%)', fmt: v => fmtNum(v, 1) },
    { key: 'roa', label: 'ROA(%)', fmt: v => fmtNum(v, 1) },
  ]), []);

  // 최근 5개년 매출 추이를 company별 병렬 막대로 그리기 위한 데이터 병합
  const revenueTrendData = useMemo(() => {
    if (!companies.length) return [];
    const yearSet = new Set();
    companies.forEach(c => (c.financial_trend || []).forEach(t => yearSet.add(t.year)));
    const years = Array.from(yearSet).sort();
    return years.map(year => {
      const row = { year: String(year) };
      companies.forEach(c => {
        const t = (c.financial_trend || []).find(x => x.year === year);
        row[c.stock_name] = t ? t.revenue_억 : null;
      });
      return row;
    });
  }, [companies]);

  return (
    <div style={{ maxWidth: 1280, margin: '0 auto', padding: '0 1rem 2rem' }}>
      <div style={{ marginBottom: '1.2rem' }}>
        <h2 style={{ color: '#1e293b', margin: 0, fontSize: '1.2rem', fontWeight: 700 }}>🏢 동종기업 비교</h2>
        <p style={{ color: '#1e293b', fontSize: '0.82rem', margin: '0.25rem 0 0' }}>
          비슷한 사업을 하는 기업들을 나란히 놓고 자산·매출·밸류에이션·매출구성비를 비교합니다.
        </p>
      </div>

      {/* 종목 선택 */}
      <div style={card({ marginBottom: '1rem' })}>
        <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '0.75rem' }}>
          {PRESET_GROUPS.map((g) => (
            <button key={g.label} onClick={() => loadPreset(g)}
              style={{ background: 'rgba(79,70,229,0.15)', border: '1px solid rgba(79,70,229,0.35)', borderRadius: '0.5rem', padding: '0.35rem 0.8rem', color: '#4f46e5', cursor: 'pointer', fontSize: '0.78rem' }}>
              예시: {g.label}
            </button>
          ))}
        </div>

        <div style={{ position: 'relative', marginBottom: '0.75rem' }}>
          <input
            value={query}
            onChange={e => handleSearch(e.target.value)}
            placeholder="종목명 또는 코드 검색 (최대 6개)"
            style={{ width: '100%', background: 'rgba(255,255,255,0.6)', border: '1px solid rgba(51,65,85,0.6)', borderRadius: '0.5rem', padding: '0.55rem 0.8rem', color: '#1e293b', fontSize: '0.85rem', boxSizing: 'border-box' }}
          />
          {searchResults.length > 0 && (
            <div style={{ position: 'absolute', top: '110%', left: 0, right: 0, background: '#f8fafc', border: '1px solid rgba(51,65,85,0.8)', borderRadius: '0.5rem', zIndex: 10, maxHeight: 260, overflowY: 'auto' }}>
              {searchResults.map(r => (
                <div key={r.code} onClick={() => addStock(r.code, r.name)}
                  style={{ padding: '0.5rem 0.8rem', cursor: 'pointer', color: '#1e293b', fontSize: '0.82rem', borderBottom: '1px solid rgba(51,65,85,0.4)' }}
                  onMouseEnter={e => e.currentTarget.style.background = 'rgba(79,70,229,0.15)'}
                  onMouseLeave={e => e.currentTarget.style.background = 'transparent'}>
                  {r.name} <span style={{ color: '#1e293b' }}>({r.code})</span>
                </div>
              ))}
            </div>
          )}
          {searching && <div style={{ position: 'absolute', right: '0.8rem', top: '0.6rem', color: '#1e293b', fontSize: '0.75rem' }}>검색중…</div>}
        </div>

        <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', alignItems: 'center' }}>
          {selected.map(s => (
            <div key={s.code} style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', background: 'rgba(51,65,85,0.5)', borderRadius: '999px', padding: '0.3rem 0.4rem 0.3rem 0.8rem', fontSize: '0.8rem', color: '#1e293b' }}>
              {s.name} <span style={{ color: '#1e293b' }}>({s.code})</span>
              <button onClick={() => removeStock(s.code)}
                style={{ background: 'rgba(220,38,38,0.2)', border: 'none', borderRadius: '999px', width: 20, height: 20, color: '#dc2626', cursor: 'pointer', fontSize: '0.75rem', lineHeight: '20px' }}>×</button>
            </div>
          ))}
          {selected.length === 0 && <span style={{ color: '#1e293b', fontSize: '0.8rem' }}>비교할 종목을 검색해서 추가하세요</span>}
        </div>

        <div style={{ marginTop: '0.9rem', display: 'flex', gap: '0.6rem', alignItems: 'center' }}>
          <button onClick={runCompare} disabled={loading || selected.length < 2}
            style={{ background: selected.length < 2 ? 'rgba(100,116,139,0.2)' : 'rgba(22,163,74,0.2)', border: `1px solid ${selected.length < 2 ? 'rgba(100,116,139,0.4)' : '#15803d'}`, borderRadius: '0.5rem', padding: '0.5rem 1.2rem', color: selected.length < 2 ? '#1e293b' : '#15803d', cursor: selected.length < 2 ? 'not-allowed' : 'pointer', fontSize: '0.85rem', fontWeight: 700 }}>
            {loading ? '비교 중…' : '비교하기'}
          </button>
          {error && <span style={{ color: '#dc2626', fontSize: '0.8rem' }}>{error}</span>}
        </div>
      </div>

      {companies.length > 0 && (
        <>
          {/* 요약 카드 */}
          <div style={{ display: 'grid', gridTemplateColumns: `repeat(${companies.length}, 1fr)`, gap: '0.75rem', marginBottom: '1rem' }}>
            {companies.map((c, i) => (
              <div key={c.stock_code} style={card()}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
                  <div style={{ color: '#1e293b', fontWeight: 800, fontSize: '0.95rem' }}>{c.stock_name}</div>
                  <div style={{ color: '#1e293b', fontSize: '0.72rem' }}>{c.stock_code}</div>
                </div>
                <div style={{ color: '#334155', fontSize: '0.72rem', marginBottom: '0.5rem' }}>{c.market} · {c.sector_mid || c.sector_large}</div>
                <div style={{ color: '#1e293b', fontSize: '1.3rem', fontWeight: 900 }}>{fmtEok(c.market_cap_억)}</div>
                <div style={{ color: '#1e293b', fontSize: '0.72rem', marginBottom: '0.5rem' }}>시가총액 · 현재가 {fmtPrice(c.current_price)}{c.price_date ? ` (${String(c.price_date).slice(0, 10)} 종가)` : ''}</div>
                <div style={{ display: 'flex', gap: '0.6rem', fontSize: '0.78rem', color: '#334155', marginBottom: '0.5rem' }}>
                  <span>PER {fmtNum(c.per)}</span>
                  <span>PBR {fmtNum(c.pbr)}</span>
                  <span>ROE {c.roe === null || c.roe === undefined ? "-" : `${fmtNum(c.roe, 1)}%`}</span>
                </div>
                <div style={{
                  display: 'inline-block', padding: '0.2rem 0.6rem', borderRadius: '999px', fontSize: '0.72rem', fontWeight: 700,
                  background: `${verdictColor(c.valuation_verdict)}22`, color: verdictColor(c.valuation_verdict),
                  border: `1px solid ${verdictColor(c.valuation_verdict)}55`,
                }}>
                  {c.valuation_verdict || '판정 불가'}
                </div>
              </div>
            ))}
          </div>

          {/* 저평가 판정 안내 */}
          <div style={{ ...card(), marginBottom: '1rem', fontSize: '0.78rem', color: '#334155' }}>
            ℹ️ 저평가/고평가 판정은 <b>선택한 종목들 사이의 상대 비교</b>(PER·PBR이 낮고 ROE가 상대적으로 높을수록 저평가 쪽)일 뿐,
            절대적인 투자 판단이나 매수 추천이 아닙니다. 참고용으로만 활용하세요.
          </div>

          {/* 재무 비교 테이블 */}
          <div style={card({ padding: 0, overflow: 'hidden', marginBottom: '1rem' })}>
            <div style={{ padding: '0.85rem 1rem', borderBottom: '1px solid rgba(51,65,85,0.55)', color: '#1e293b', fontWeight: 800 }}>
              재무·밸류에이션 비교
            </div>
            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', minWidth: 480 + companies.length * 140, borderCollapse: 'collapse', fontSize: '0.82rem' }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid rgba(51,65,85,0.5)', background: 'rgba(255,255,255,0.35)' }}>
                    <th style={{ padding: '0.55rem 0.8rem', color: '#334155', fontWeight: 700, textAlign: 'left' }}>지표</th>
                    {companies.map(c => (
                      <th key={c.stock_code} style={{ padding: '0.55rem 0.8rem', color: '#1e293b', fontWeight: 700, textAlign: 'right' }}>{c.stock_name}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {metricRows.map(row => (
                    <tr key={row.key} style={{ borderBottom: '1px solid rgba(51,65,85,0.3)' }}>
                      <td style={{ padding: '0.5rem 0.8rem', color: '#334155' }}>{row.label}</td>
                      {companies.map(c => {
                        const raw = row.pick ? row.pick(c) : c[row.key];
                        return (
                          <td key={c.stock_code} style={{ padding: '0.5rem 0.8rem', color: '#1e293b', textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>
                            {row.fmt(raw)}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* 매출 추이 차트 */}
          <div style={card({ marginBottom: '1rem' })}>
            <div style={{ color: '#1e293b', fontWeight: 800, marginBottom: '0.75rem' }}>연간 매출 추이 (억원)</div>
            <ResponsiveContainer width="100%" height={280}>
              <BarChart data={revenueTrendData}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(51,65,85,0.3)" />
                <XAxis dataKey="year" tick={{ fill: '#334155', fontSize: 12 }} />
                <YAxis tick={{ fill: '#334155', fontSize: 12 }} />
                <Tooltip contentStyle={{ background: '#f8fafc', border: '1px solid rgba(51,65,85,0.8)', borderRadius: '0.5rem' }}
                  formatter={(v) => v === null ? '-' : `${Math.round(v).toLocaleString()}억원`} />
                <Legend wrapperStyle={{ fontSize: '0.78rem' }} />
                {companies.map((c, i) => (
                  <Bar key={c.stock_code} dataKey={c.stock_name} fill={PALETTE[i % PALETTE.length]} radius={[4, 4, 0, 0]} />
                ))}
              </BarChart>
            </ResponsiveContainer>
          </div>

          {/* 매출 구성비 */}
          <div style={card()}>
            <div style={{ color: '#1e293b', fontWeight: 800, marginBottom: '0.25rem' }}>매출 구성비 (품목별)</div>
            <div style={{ color: '#1e293b', fontSize: '0.75rem', marginBottom: '0.75rem' }}>
              DART 사업보고서 '매출 및 수주상황' 기준 · 종목별 최신 사업연도
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: `repeat(${companies.length}, 1fr)`, gap: '1rem' }}>
              {companies.map((c) => (
                <div key={c.stock_code}>
                  <div style={{ textAlign: 'center', color: '#334155', fontSize: '0.8rem', marginBottom: '0.25rem' }}>
                    {c.stock_name} {c.product_mix_year ? `(${c.product_mix_year}년)` : ''}
                  </div>
                  {c.product_mix && c.product_mix.length > 0 ? (
                    <>
                      <ResponsiveContainer width="100%" height={200}>
                        <PieChart>
                          <Pie data={c.product_mix} dataKey="revenue_pct" nameKey="product_name"
                            cx="50%" cy="50%" outerRadius={80} labelLine={false}
                            label={({ revenue_pct }) => revenue_pct >= 5 ? `${revenue_pct}%` : ''}>
                            {c.product_mix.map((_, idx) => (
                              <Cell key={idx} fill={PALETTE[idx % PALETTE.length]} />
                            ))}
                          </Pie>
                          <Tooltip contentStyle={{ background: '#f8fafc', border: '1px solid rgba(51,65,85,0.8)', borderRadius: '0.5rem', fontSize: '0.78rem' }}
                            formatter={(value, name) => [`${value}%`, name]} />
                        </PieChart>
                      </ResponsiveContainer>
                      <div style={{ fontSize: '0.72rem', color: '#334155' }}>
                        {c.product_mix.slice(0, 5).map((p, idx) => (
                          <div key={idx} style={{ display: 'flex', justifyContent: 'space-between', padding: '0.15rem 0' }}>
                            <span style={{ display: 'flex', alignItems: 'center', gap: '0.3rem' }}>
                              <span style={{ width: 8, height: 8, borderRadius: '50%', background: PALETTE[idx % PALETTE.length], display: 'inline-block' }} />
                              {p.product_name}
                            </span>
                            <span>{p.revenue_pct}%</span>
                          </div>
                        ))}
                      </div>
                    </>
                  ) : (
                    <div style={{ textAlign: 'center', color: '#1e293b', fontSize: '0.78rem', padding: '2rem 0' }}>
                      매출구성 데이터 미수집
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
          {/* ── 선택 지표 비교: 표 + 그래프 (기본: 밸류에이션·컨센서스·이익률·성장성/이익증가율) ── */}
          <div style={card({ padding: 0, overflow: 'hidden', marginTop: '1rem' })}>
            <div style={{ padding: '0.85rem 1rem', borderBottom: '1px solid rgba(51,65,85,0.55)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem' }}>
              <div style={{ color: '#1e293b', fontWeight: 800 }}>
                핵심 지표 비교 · 이익률과 성장성
                <span style={{ color: '#334155', fontWeight: 500, fontSize: '0.74rem', marginLeft: '0.5rem' }}>
                  표의 초록=가장 유리, 빨강=가장 불리 (선택 종목 간 상대 비교) · 점선=종목 중앙값
                </span>
              </div>
              <div style={{ display: 'flex', gap: '0.4rem' }}>
                <button onClick={() => setShowPicker(v => !v)}
                  style={{ background: 'rgba(79,70,229,0.12)', border: '1px solid rgba(79,70,229,0.35)', borderRadius: '0.5rem', padding: '0.3rem 0.7rem', color: '#4f46e5', cursor: 'pointer', fontSize: '0.78rem', fontWeight: 700 }}>
                  {showPicker ? '지표 선택 닫기' : '＋ 지표 추가/변경'}
                </button>
                <button onClick={resetMetrics}
                  style={{ background: 'transparent', border: '1px solid rgba(100,116,139,0.5)', borderRadius: '0.5rem', padding: '0.3rem 0.7rem', color: '#334155', cursor: 'pointer', fontSize: '0.78rem' }}>
                  기본값
                </button>
              </div>
            </div>

            {showPicker && (
              <div style={{ padding: '0.8rem 1rem', borderBottom: '1px solid rgba(51,65,85,0.4)', background: 'rgba(255,255,255,0.35)' }}>
                {Object.entries(groupedCatalog).map(([group, items]) => (
                  <div key={group} style={{ marginBottom: '0.5rem' }}>
                    <div style={{ color: '#334155', fontSize: '0.72rem', fontWeight: 700, marginBottom: '0.25rem' }}>{group}</div>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem' }}>
                      {items.map(m => {
                        const on = activeKeys.includes(m.key);
                        return (
                          <button key={m.key} onClick={() => toggleMetric(m.key)} title={m.desc || m.label}
                            style={{ border: `1px solid ${on ? '#4f46e5' : 'rgba(100,116,139,0.5)'}`, background: on ? 'rgba(79,70,229,0.15)' : 'transparent',
                              color: on ? '#4f46e5' : '#334155', borderRadius: '999px', padding: '0.25rem 0.7rem', fontSize: '0.76rem', cursor: 'pointer', fontWeight: on ? 700 : 500 }}>
                            {on ? '✓ ' : ''}{m.label}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                ))}
              </div>
            )}

            {/* 숫자 비교표 (그룹별) */}
            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', minWidth: 420 + companies.length * 130, borderCollapse: 'collapse', fontSize: '0.84rem' }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid rgba(51,65,85,0.5)', background: 'rgba(255,255,255,0.35)' }}>
                    <th style={{ padding: '0.55rem 0.8rem', color: '#334155', fontWeight: 700, textAlign: 'left' }}>지표</th>
                    {companies.map(c => (
                      <th key={c.stock_code} style={{ padding: '0.55rem 0.8rem', color: '#1e293b', fontWeight: 700, textAlign: 'right' }}>{c.stock_name}</th>
                    ))}
                    <th style={{ padding: '0.55rem 0.8rem', color: '#334155', fontWeight: 700, textAlign: 'right' }}>중앙값</th>
                  </tr>
                </thead>
                <tbody>
                  {activeMetrics.length === 0 && (
                    <tr><td colSpan={companies.length + 2} style={{ padding: '1rem', color: '#334155', textAlign: 'center' }}>
                      선택된 지표가 없습니다. "＋ 지표 추가/변경"에서 고르거나 "기본값"을 누르세요.
                    </td></tr>
                  )}
                  {activeGroups.map(([group, items]) => (
                    <React.Fragment key={group}>
                      <tr style={{ background: 'rgba(79,70,229,0.07)' }}>
                        <td colSpan={companies.length + 2} style={{ padding: '0.4rem 0.8rem', color: '#4f46e5', fontWeight: 800, fontSize: '0.78rem' }}>{group}</td>
                      </tr>
                      {items.map(m => {
                        const vals = companies.map(c => c.metrics?.[m.key]);
                        const nums = vals.filter(v => v !== null && v !== undefined && !Number.isNaN(Number(v))).map(Number);
                        const canRank = m.better && m.unit !== 'text' && nums.length >= 2;
                        const best = canRank ? (m.better === 'low' ? Math.min(...nums) : Math.max(...nums)) : null;
                        const worst = canRank ? (m.better === 'low' ? Math.max(...nums) : Math.min(...nums)) : null;
                        return (
                          <tr key={m.key} style={{ borderBottom: '1px solid rgba(51,65,85,0.3)' }}>
                            <td style={{ padding: '0.5rem 0.8rem', color: '#1e293b', fontWeight: 600 }} title={m.desc || ''}>
                              {m.label}
                              {m.desc && <div style={{ color: '#64748b', fontSize: '0.68rem', fontWeight: 400 }}>{m.desc}</div>}
                            </td>
                            {companies.map((c, i) => {
                              const v = vals[i];
                              const num = v === null || v === undefined || m.unit === 'text' ? null : Number(v);
                              const isBest = canRank && num !== null && num === best && best !== worst;
                              const isWorst = canRank && num !== null && num === worst && best !== worst;
                              return (
                                <td key={c.stock_code} style={{
                                  padding: '0.5rem 0.8rem', textAlign: 'right', fontVariantNumeric: 'tabular-nums', fontWeight: isBest || isWorst ? 800 : 500,
                                  color: isBest ? '#15803d' : isWorst ? '#dc2626' : '#1e293b',
                                  background: isBest ? 'rgba(22,163,74,0.10)' : isWorst ? 'rgba(220,38,38,0.08)' : 'transparent',
                                }}>
                                  {fmtMetric(v, m.unit)}
                                </td>
                              );
                            })}
                            <td style={{ padding: '0.5rem 0.8rem', textAlign: 'right', color: '#334155', fontVariantNumeric: 'tabular-nums' }}>
                              {m.unit === 'text' ? '-' : fmtMetric(median(vals), m.unit)}
                            </td>
                          </tr>
                        );
                      })}
                    </React.Fragment>
                  ))}
                </tbody>
              </table>
            </div>

            {/* 지표별 그래프 */}
            {chartMetrics.length > 0 && (
              <div style={{ padding: '1rem', borderTop: '1px solid rgba(51,65,85,0.4)' }}>
                <div style={{ color: '#1e293b', fontWeight: 800, marginBottom: '0.6rem' }}>지표별 그래프</div>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(300px, 1fr))', gap: '0.9rem' }}>
                  {chartMetrics.map(m => {
                    const rows = companies.map((c, i) => ({ name: c.stock_name, value: c.metrics?.[m.key] ?? null, idx: i }));
                    const nums = rows.map(r => r.value).filter(v => v !== null && !Number.isNaN(Number(v))).map(Number);
                    const med = median(nums);
                    return (
                      <div key={m.key} style={{ border: '1px solid rgba(51,65,85,0.35)', borderRadius: '0.6rem', padding: '0.6rem 0.6rem 0.2rem', background: 'rgba(255,255,255,0.5)' }}>
                        <div style={{ color: '#1e293b', fontWeight: 700, fontSize: '0.8rem', marginBottom: '0.2rem' }}>{m.label}</div>
                        {nums.length === 0 ? (
                          <div style={{ color: '#64748b', fontSize: '0.76rem', padding: '2.2rem 0', textAlign: 'center' }}>선택 종목 모두 데이터 없음</div>
                        ) : (
                          <ResponsiveContainer width="100%" height={190}>
                            <BarChart data={rows} margin={{ top: 18, right: 8, left: 0, bottom: 0 }}>
                              <CartesianGrid strokeDasharray="3 3" stroke="rgba(51,65,85,0.25)" />
                              <XAxis dataKey="name" tick={{ fill: '#334155', fontSize: 11 }} interval={0} />
                              <YAxis tick={{ fill: '#334155', fontSize: 11 }} width={46} tickFormatter={(v) => (Math.abs(v) >= 10000 ? `${Math.round(v / 1000)}k` : v)} />
                              <Tooltip contentStyle={{ background: '#f8fafc', border: '1px solid rgba(51,65,85,0.8)', borderRadius: '0.5rem', fontSize: '0.78rem' }}
                                formatter={(v) => [fmtMetric(v, m.unit), m.label]} />
                              {med !== null && <ReferenceLine y={med} stroke="#64748b" strokeDasharray="4 3" />}
                              <ReferenceLine y={0} stroke="#94a3b8" />
                              <Bar dataKey="value" radius={[4, 4, 0, 0]}>
                                {rows.map((r) => <Cell key={r.idx} fill={PALETTE[r.idx % PALETTE.length]} />)}
                                <LabelList dataKey="value" position="top" fontSize={10} fill="#1e293b" formatter={(v) => (v === null || v === undefined ? '' : fmtMetric(v, m.unit))} />
                              </Bar>
                            </BarChart>
                          </ResponsiveContainer>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
            <div style={{ padding: '0.6rem 1rem', color: '#64748b', fontSize: '0.72rem' }}>
              '-'는 해당 종목의 데이터가 없는 경우입니다(예: 최근 90일 증권사 목표주가 없음, KIS 추정실적 미커버, 적자 종목의 PER, 전년 영업이익이 적자인 증가율).
              목표주가 상승여력은 한경컨센서스 최근 90일 증권사별 최신 목표주가 평균 기준이며 투자 권유가 아닙니다.
            </div>
          </div>
        </>
      )}
    </div>
  );
}

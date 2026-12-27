import React from 'react';

const TABS = [
  ['summary', '요약'], ['theses', '가설 이력'], ['kpis', '지표 추이'], ['catalysts', '카탈리스트'],
  ['reports', '애널리스트 리포트'], ['report', '본문'], ['changelog', '갱신 이력'],
];
const statusLabel = { strengthened: '강화', maintained: '유지', weakened: '약화', rejected: '기각', new: '신규' };
const statusColor = { strengthened: '#166534', maintained: '#475569', weakened: '#b45309', rejected: '#b91c1c', new: '#1d4ed8' };
const panelStyle = { border: '1px solid var(--glass-border)', borderRadius: 8, background: 'rgba(255,255,255,0.24)' };
const cell = { padding: '6px 7px', borderBottom: '1px solid var(--glass-border)', verticalAlign: 'top', textAlign: 'left' };

function fmt(value) { return value == null || value === '' ? '-' : String(value); }
function Badge({ children, color = '#64748b' }) { return <span style={{ display: 'inline-block', borderRadius: 999, padding: '2px 7px', fontSize: 10, color, background: `${color}18`, whiteSpace: 'nowrap' }}>{children}</span>; }
function Sparkline({ points }) {
  const values = points.map((p) => Number(p.value)).filter(Number.isFinite);
  if (values.length < 2) return <span>{fmt(points[0]?.value)}</span>;
  const min = Math.min(...values), max = Math.max(...values), span = max - min || 1;
  const path = values.map((v, i) => `${i ? 'L' : 'M'}${(i / (values.length - 1)) * 120},${30 - ((v - min) / span) * 26}`).join(' ');
  return <svg width="125" height="34" viewBox="0 0 125 34" role="img" aria-label="KPI 추이"><path d={path} fill="none" stroke="#2563eb" strokeWidth="2" /><line x1="0" y1="31" x2="120" y2="31" stroke="var(--glass-border)" /></svg>;
}

export default function GemsDossierPanel() {
  const [topics, setTopics] = React.useState([]);
  const [selected, setSelected] = React.useState('');
  const [dossier, setDossier] = React.useState(null);
  const [tab, setTab] = React.useState('summary');
  const [loading, setLoading] = React.useState(true);
  const [detailLoading, setDetailLoading] = React.useState(false);
  const [error, setError] = React.useState('');

  const loadTopics = React.useCallback(async () => {
    setLoading(true); setError('');
    try {
      const response = await fetch('/api/gems/sector-dossier');
      if (!response.ok) throw new Error(`API ${response.status}`);
      const items = [...((await response.json()).topics || [])].sort((a, b) => (b.has_report - a.has_report) || String(b.last_done_at || '').localeCompare(String(a.last_done_at || '')) || String(a.label).localeCompare(String(b.label), 'ko'));
      setTopics(items);
      setSelected((current) => current || items[0]?.topic_key || '');
    } catch (err) { setError(`섹터 보고서를 불러오지 못했습니다: ${err.message}`); }
    finally { setLoading(false); }
  }, []);

  React.useEffect(() => { loadTopics(); }, [loadTopics]);
  React.useEffect(() => {
    if (!selected) { setDossier(null); return; }
    let active = true;
    setDetailLoading(true); setError('');
    fetch(`/api/gems/sector-dossier/${encodeURIComponent(selected)}`)
      .then((response) => { if (!response.ok) throw new Error(`API ${response.status}`); return response.json(); })
      .then((value) => { if (active) setDossier(value); })
      .catch((err) => { if (active) setError(`선택한 보고서를 불러오지 못했습니다: ${err.message}`); })
      .finally(() => { if (active) setDetailLoading(false); });
    return () => { active = false; };
  }, [selected]);

  const copyReport = () => { if (dossier?.latest_report) navigator.clipboard?.writeText(dossier.latest_report); };
  const activeTab = dossier?.linked_data ? [...TABS, ['linked', '연계 데이터']] : TABS;
  const content = () => {
    if (!dossier) return <div style={{ padding: '2rem', color: 'var(--text-secondary)' }}>보고서가 없습니다.</div>;
    if (tab === 'summary') return <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <div style={{ display: 'flex', gap: 9, flexWrap: 'wrap' }}>{[['완료 회차', dossier.header.runs_done], ['실패 회차', dossier.header.runs_failed], ['마지막 갱신', fmt(dossier.header.last_done_at)], ['본문', `${dossier.header.latest_report_chars.toLocaleString()}자`]].map(([label, value]) => <div key={label} style={{ minWidth: 110, padding: '0.65rem 0.8rem', background: 'rgba(15,23,42,0.035)', borderLeft: '3px solid #2563eb' }}><small style={{ color: 'var(--text-secondary)' }}>{label}</small><strong style={{ display: 'block', marginTop: 3 }}>{value}</strong></div>)}</div>
      <section><strong>핵심 가설</strong><div style={{ display: 'grid', gap: 7, marginTop: 7 }}>{(dossier.thesis_history || []).slice(0, 5).map((thesis) => <div key={`${thesis.claim}-${thesis.status}`} style={{ ...panelStyle, padding: 9 }}><div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}><span>{thesis.claim}</span><Badge color={statusColor[thesis.status] || '#64748b'}>{statusLabel[thesis.status] || thesis.status || '미기록'}</Badge></div></div>)}</div></section>
      <section><strong>다가오는 카탈리스트</strong><div style={{ marginTop: 6, display: 'grid', gap: 5 }}>{(dossier.catalysts || []).filter((item) => item.upcoming).slice(0, 5).map((item) => <div key={`${item.date}-${item.event}`}>{item.date} · {item.event}</div>) || <span>예정된 항목이 없습니다.</span>}</div></section>
      <section><strong>기업 포지션</strong><div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 6 }}>{(dossier.companies || []).map((company) => <Badge key={company.name}>{company.name} · {company.stance || '미기록'}</Badge>)}</div></section>
      {(dossier.coverage_notes || []).map((note) => <div key={note} style={{ color: 'var(--text-secondary)', fontSize: 12 }}>※ {note}</div>)}
    </div>;
    if (tab === 'theses') return <div style={{ overflowX: 'auto' }}><table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}><thead><tr><th style={cell}>가설</th><th style={cell}>현재</th><th style={cell}>타임라인</th></tr></thead><tbody>{(dossier.thesis_history || []).map((thesis) => <tr key={thesis.claim}><td style={cell}><strong>{thesis.claim}</strong><div style={{ color: 'var(--text-secondary)' }}>{thesis.stance || ''} · 신뢰도 {fmt(thesis.confidence)}</div></td><td style={cell}><Badge color={statusColor[thesis.status] || '#64748b'}>{statusLabel[thesis.status] || thesis.status}</Badge></td><td style={cell}>{(thesis.timeline || []).map((point) => <div key={`${point.run_id}-${point.date}`}>{point.date || '-'} · {statusLabel[point.status] || point.status} · {point.evidence || '-'}</div>)}</td></tr>)}</tbody></table></div>;
    if (tab === 'kpis') return <div style={{ display: 'grid', gap: 9 }}>{(dossier.kpi_series || []).map((series) => <div key={`${series.name}-${series.unit}`} style={{ ...panelStyle, padding: 10, display: 'grid', gridTemplateColumns: 'minmax(120px, 1fr) 130px auto', alignItems: 'center', gap: 8 }}><div><strong>{series.name}</strong><small style={{ display: 'block', color: 'var(--text-secondary)' }}>{series.unit}</small></div>{series.points.length === 1 ? <strong>{fmt(series.latest?.value)}</strong> : <Sparkline points={series.points} />}<span style={{ fontSize: 12 }}>{series.points.length > 1 ? `${fmt(series.latest?.value)} · ${series.direction || '-'}` : '단일 시점'}</span></div>)}</div>;
    if (tab === 'catalysts') return <div style={{ display: 'grid', gap: 7 }}>{(dossier.catalysts || []).map((item) => <div key={`${item.date}-${item.event}`} style={{ ...panelStyle, padding: 9 }}><Badge color={item.upcoming ? '#166534' : '#64748b'}>{item.upcoming ? '예정' : '경과'}</Badge> <strong>{item.date}</strong> · {item.event}<div style={{ color: 'var(--text-secondary)', fontSize: 12 }}>{item.watch || ''}</div></div>)}</div>;
    if (tab === 'reports') return <div style={{ display: 'grid', gap: 7 }}>{(dossier.analyst_reports || []).map((item) => <div key={item.file_name} style={{ ...panelStyle, padding: 9 }}><strong>{item.file_name}</strong><div style={{ color: 'var(--text-secondary)', fontSize: 11 }}>첫 회차 {item.first_seen_run} · 최근 회차 {item.last_seen_run} · {item.runs_count}회{item.date ? ` · ${item.date}` : ''}</div></div>)}</div>;
    if (tab === 'report') return dossier.latest_report ? <div><div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 8, color: 'var(--text-secondary)', fontSize: 11 }}><span>{dossier.header.latest_report_chars.toLocaleString()}자</span><button type="button" onClick={copyReport} style={{ border: '1px solid var(--glass-border)', background: 'transparent', borderRadius: 5, padding: '4px 8px', cursor: 'pointer' }}>복사</button></div><div style={{ whiteSpace: 'pre-wrap', lineHeight: 1.7, fontSize: 12 }}>{dossier.latest_report}</div></div> : <div style={{ color: 'var(--text-secondary)' }}>기준 길이를 충족한 최신 본문이 없습니다.</div>;
    if (tab === 'changelog') return <div style={{ overflowX: 'auto' }}><table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}><thead><tr><th style={cell}>회차</th><th style={cell}>상태</th><th style={cell}>시간</th><th style={cell}>원문/본문</th><th style={cell}>가설 상태</th></tr></thead><tbody>{(dossier.changelog || []).map((run) => <tr key={run.run_id}><td style={cell}>{run.run_id}</td><td style={cell}>{run.status}</td><td style={cell}>{run.started_at || '-'}<br />{run.finished_at || '-'}</td><td style={cell}>{run.source_count} / {run.report_chars}</td><td style={cell}>{Object.entries(run.status_counts || {}).filter(([, count]) => count).map(([name, count]) => `${statusLabel[name] || name} ${count}`).join(' · ') || '-'}</td></tr>)}</tbody></table></div>;
    return <pre style={{ whiteSpace: 'pre-wrap', fontSize: 11 }}>{JSON.stringify(dossier.linked_data, null, 2)}</pre>;
  };

  return <div className="gems-dossier" style={{ ...panelStyle, padding: 10, minHeight: 420 }}>
    {loading ? <div style={{ padding: '2rem', color: 'var(--text-secondary)' }}>주제 목록을 불러오는 중...</div> : error && !topics.length ? <div role="alert" style={{ color: '#b91c1c', padding: '1rem' }}>{error}</div> : <div className="gems-dossier-layout" style={{ display: 'grid', gridTemplateColumns: 'minmax(180px, 27%) 1fr', gap: 10 }}>
      <aside style={{ ...panelStyle, padding: 7, maxHeight: 'calc(100vh - 300px)', overflowY: 'auto' }}><strong style={{ display: 'block', padding: 7 }}>섹터 주제</strong>{topics.map((topic) => <button key={topic.topic_key} type="button" onClick={() => { setSelected(topic.topic_key); setTab('summary'); }} style={{ display: 'block', textAlign: 'left', width: '100%', border: 0, borderRadius: 6, background: selected === topic.topic_key ? 'rgba(37,99,235,0.12)' : 'transparent', color: 'var(--text-primary)', padding: '8px 7px', cursor: 'pointer' }}><div style={{ fontWeight: 600, fontSize: 12 }}>{topic.label || topic.topic_key}</div><small style={{ color: topic.runs_done ? 'var(--text-secondary)' : '#94a3b8' }}>{topic.runs_done ? `${topic.runs_done}회 · ${topic.last_done_at || '-'}` : '연구 전'}</small></button>)}</aside>
      <section><div style={{ display: 'flex', gap: 5, overflowX: 'auto', borderBottom: '1px solid var(--glass-border)', paddingBottom: 7, marginBottom: 9 }}>{activeTab.map(([key, label]) => <button key={key} type="button" onClick={() => setTab(key)} style={{ flex: '0 0 auto', border: '1px solid var(--glass-border)', background: tab === key ? 'rgba(37,99,235,0.12)' : 'transparent', color: tab === key ? '#2563eb' : 'var(--text-secondary)', borderRadius: 5, padding: '5px 8px', cursor: 'pointer', fontSize: 11 }}>{label}</button>)}</div>{error && <div role="alert" style={{ color: '#b91c1c', fontSize: 12, marginBottom: 7 }}>{error}</div>}{detailLoading ? <div style={{ padding: '2rem', color: 'var(--text-secondary)' }}>보고서를 불러오는 중...</div> : <div style={{ ...panelStyle, padding: 12, maxHeight: 'calc(100vh - 340px)', minHeight: 360, overflowY: 'auto' }}>{content()}</div>}</section>
    </div>}
    <style>{'@media (max-width: 800px) { .gems-dossier-layout { grid-template-columns: 1fr !important; } .gems-dossier aside { max-height: 220px !important; } }'}</style>
  </div>;
}

import React from 'react';
import { RefreshCw, AlertTriangle, CheckCircle2, Clock3 } from 'lucide-react';
import GemsDossierPanel from './GemsDossierPanel';

const statusLabel = {
  analyzed: '분석 완료',
  failed: '실패 · 다음 실행 재시도',
  failed_permanent: '실패 · 영구 제외',
  placeholder: '자리표시자',
  seed_unverified: '검증 전 샘플',
};

function Stat({ label, value, tone }) {
  return <div style={{ minWidth: 110, padding: '0.7rem 0.85rem', borderLeft: `3px solid ${tone}`, background: 'rgba(15,23,42,0.035)' }}>
    <div style={{ fontSize: 11, color: 'var(--text-secondary)' }}>{label}</div>
    <strong style={{ display: 'block', marginTop: 4, fontSize: 20, color: 'var(--text-primary)' }}>{value}</strong>
  </div>;
}

const researchStatus = { done: '완료', running: '진행 중', failed: '실패', login_required: '로그인 확인 실패' };
const thesisTone = { strengthened: '#166534', new: '#1d4ed8', maintained: '#475569', weakened: '#b45309', rejected: '#b91c1c' };

function parseLedger(raw) {
  try { return raw ? JSON.parse(raw) : null; } catch { return null; }
}

function LedgerPanel({ ledger }) {
  const cell = { padding: '4px 6px', borderBottom: '1px solid var(--glass-border)', verticalAlign: 'top' };
  return <div style={{ marginTop: 10, display: 'flex', flexDirection: 'column', gap: 10, fontSize: 12 }}>
    {ledger.summary && <p style={{ margin: 0, lineHeight: 1.6 }}>{ledger.summary}</p>}
    {!!ledger.theses?.length && <div style={{ overflowX: 'auto' }}><table style={{ width: '100%', borderCollapse: 'collapse' }}>
      <thead><tr style={{ textAlign: 'left', color: 'var(--text-secondary)' }}><th style={cell}>가설</th><th style={cell}>상태</th><th style={cell}>근거</th><th style={cell}>기각 조건</th></tr></thead>
      <tbody>{ledger.theses.map((t, i) => <tr key={t.id || i}>
        <td style={cell}><strong>{t.id}</strong> {t.claim}</td>
        <td style={{ ...cell, color: thesisTone[t.status] || 'inherit', whiteSpace: 'nowrap' }}>{t.status}{t.confidence != null ? ` · ${t.confidence}` : ''}</td>
        <td style={cell}>{t.evidence}</td><td style={cell}>{t.falsifier}</td>
      </tr>)}</tbody></table></div>}
    {!!ledger.catalysts?.length && <div><strong>다가오는 확인 일정</strong><ul style={{ margin: '4px 0 0', paddingLeft: 18 }}>{ledger.catalysts.map((c, i) => <li key={i}>{c.date} · {c.event} — {c.watch}</li>)}</ul></div>}
  </div>;
}

export default function GemsDailyView() {
  const [data, setData] = React.useState({ date: '', summary: {}, items: [] });
  const [research, setResearch] = React.useState([]);
  const [mode, setMode] = React.useState('research');
  const [filter, setFilter] = React.useState('all');
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState('');

  const load = React.useCallback(async () => {
    setLoading(true); setError('');
    try {
      const res = await fetch(`/api/gems/daily?status=${filter}&limit=100`);
      if (!res.ok) throw new Error(`API ${res.status}`);
      setData(await res.json());
      const rr = await fetch('/api/gems/research?limit=20');
      if (!rr.ok) throw new Error(`Research API ${rr.status}`);
      setResearch((await rr.json()).items || []);
    } catch (err) {
      setError(`Gemini 결과를 불러오지 못했습니다: ${err.message}`);
    } finally { setLoading(false); }
  }, [filter]);

  React.useEffect(() => { load(); }, [load]);
  const summary = data.summary || {};
  const researchContent = !research.length
    ? <div style={{ padding: '2rem', textAlign: 'center', color: 'var(--text-secondary)' }}>아직 주제별 누적 연구문서가 없습니다. 다음 Deep Research 실행 후 여기에 쌓입니다.</div>
    : <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>{research.map((item) => <article key={item.id} style={{ border: '1px solid var(--glass-border)', borderRadius: 7, padding: '0.9rem 1rem' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}><strong>{item.label || item.topic_key}</strong><span style={{ color: item.status === 'done' ? '#166534' : '#b91c1c', fontSize: 11 }}>{researchStatus[item.status] || item.status} · 원문 {item.source_count}개{item.prompt_version ? ` · ${item.prompt_version}` : ''}</span></div>
      {item.error && <p style={{ color: '#b91c1c', fontSize: 12 }}>{item.error}</p>}
      {parseLedger(item.ledger_json) && <LedgerPanel ledger={parseLedger(item.ledger_json)} />}
      {item.report_text && <details open={!item.ledger_json} style={{ marginTop: 10 }}><summary style={{ cursor: 'pointer', fontSize: 12 }}>연구 보고서 전문 ({item.report_text.length.toLocaleString()}자)</summary><div style={{ whiteSpace: 'pre-wrap', lineHeight: 1.65, marginTop: 8, fontSize: 12 }}>{item.report_text}</div></details>}
      <div style={{ color: 'var(--text-secondary)', fontSize: 10, marginTop: 8 }}>{item.started_at || '-'} ~ {item.finished_at || '-'}</div>
    </article>)}</div>;
  const dailyContent = loading
    ? <div style={{ padding: '2rem', textAlign: 'center', color: 'var(--text-secondary)' }}>결과를 불러오는 중...</div>
    : !data.items?.length
      ? <div style={{ padding: '2rem', textAlign: 'center', color: 'var(--text-secondary)' }}>오늘 기록이 없습니다.</div>
      : <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>{data.items.map((item) => {
        const failed = item.status === 'failed' || item.status === 'failed_permanent';
        return <article key={item.id} style={{ border: `1px solid ${failed ? 'rgba(220,38,38,0.25)' : 'var(--glass-border)'}`, background: 'rgba(255,255,255,0.3)', borderRadius: 7, padding: '0.85rem 1rem' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 7, minWidth: 0 }}>
              {failed ? <AlertTriangle size={16} color="#dc2626" /> : <CheckCircle2 size={16} color="#15803d" />}
              <strong style={{ overflowWrap: 'anywhere' }}>{item.target_name || '미분류'}</strong>
              <span style={{ color: 'var(--text-secondary)', fontSize: 11, overflowWrap: 'anywhere' }}>{item.source_file_name}</span>
            </div>
            <span style={{ fontSize: 11, color: failed ? '#b91c1c' : '#166534' }}>{statusLabel[item.status] || item.status}</span>
          </div>
          {failed ? <p style={{ margin: '0.65rem 0 0', color: '#991b1b', fontSize: 12, overflowWrap: 'anywhere' }}>{item.error || '원인 기록 없음'}</p> :
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 10, marginTop: 10, fontSize: 12, lineHeight: 1.55 }}>
              <div><b>요약</b><div style={{ whiteSpace: 'pre-wrap', color: 'var(--text-secondary)' }}>{item.key_insights_summary || '없음'}</div></div>
              <div><b>성장 전망</b><div style={{ whiteSpace: 'pre-wrap', color: 'var(--text-secondary)' }}>{item.growth_2026_2027 || '없음'}</div></div>
              <div><b>강세·약세</b><div style={{ whiteSpace: 'pre-wrap', color: 'var(--text-secondary)' }}>{item.bull_vs_bear || '없음'}</div></div>
            </div>}
          <div style={{ display: 'flex', gap: 12, marginTop: 9, color: 'var(--text-secondary)', fontSize: 10 }}>
            <span>{item.account_used || '계정 미기록'}</span><span><Clock3 size={11} style={{ verticalAlign: '-2px' }} /> {item.learned_at || '-'}</span><span>{item.prompt_version || '-'}</span>
          </div>
        </article>;
      })}</div>;

  return <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem', maxWidth: 1180 }}>
    <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
      <div>
        <h2 style={{ margin: 0, fontSize: '1.15rem' }}>Gemini 누적 투자 리서치</h2>
        <p style={{ margin: '0.35rem 0 0', color: 'var(--text-secondary)', fontSize: 12 }}>
          여러 애널리스트 리포트와 최신 뉴스·공시를 주제별로 비교해 누적한 연구문서입니다. 단건 PDF 요약은 보조 자료로만 표시합니다.
        </p>
      </div>
      <button type="button" onClick={load} title="새로고침" aria-label="새로고침" disabled={loading}
        style={{ display: 'inline-flex', alignItems: 'center', gap: 6, border: '1px solid var(--glass-border)', background: 'transparent', color: 'var(--text-primary)', padding: '0.45rem 0.65rem', borderRadius: 6, cursor: 'pointer' }}>
        <RefreshCw size={15} /> 새로고침
      </button>
    </div>

    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
      <Stat label="오늘 전체" value={summary.total ?? 0} tone="#64748b" />
      <Stat label="분석 완료" value={summary.analyzed ?? 0} tone="#15803d" />
      <Stat label="실패" value={summary.failed ?? 0} tone="#dc2626" />
      <Stat label="자리표시자" value={summary.placeholder ?? 0} tone="#b45309" />
    </div>

    <div style={{ display: 'flex', gap: 8 }}>
      <button type="button" onClick={() => setMode('research')} style={{ border: '1px solid var(--glass-border)', background: mode === 'research' ? 'rgba(37,99,235,0.12)' : 'transparent', color: mode === 'research' ? '#2563eb' : 'var(--text-secondary)', borderRadius: 6, padding: '0.4rem 0.7rem', cursor: 'pointer', fontSize: 12 }}>주제별 누적 연구</button>
      <button type="button" onClick={() => setMode('daily')} style={{ border: '1px solid var(--glass-border)', background: mode === 'daily' ? 'rgba(37,99,235,0.12)' : 'transparent', color: mode === 'daily' ? '#2563eb' : 'var(--text-secondary)', borderRadius: 6, padding: '0.4rem 0.7rem', cursor: 'pointer', fontSize: 12 }}>단건 분석 로그</button>
      <button type="button" onClick={() => setMode('dossier')} style={{ border: '1px solid var(--glass-border)', background: mode === 'dossier' ? 'rgba(37,99,235,0.12)' : 'transparent', color: mode === 'dossier' ? '#2563eb' : 'var(--text-secondary)', borderRadius: 6, padding: '0.4rem 0.7rem', cursor: 'pointer', fontSize: 12 }}>섹터 종합 보고서</button>
    </div>

    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
      <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>표시:</span>
      {['all', 'analyzed', 'failed'].map((value) => <button key={value} type="button" onClick={() => setFilter(value)}
        style={{ border: '1px solid var(--glass-border)', background: filter === value ? 'rgba(37,99,235,0.12)' : 'transparent', color: filter === value ? '#2563eb' : 'var(--text-secondary)', borderRadius: 6, padding: '0.35rem 0.6rem', cursor: 'pointer', fontSize: 12 }}>
        {value === 'all' ? '전체' : value === 'analyzed' ? '완료' : '실패'}
      </button>)}
      {data.date && <span style={{ marginLeft: 'auto', fontSize: 11, color: 'var(--text-secondary)' }}>{data.date}</span>}
    </div>

    {error && <div role="alert" style={{ color: '#b91c1c', padding: '0.7rem', border: '1px solid rgba(185,28,28,0.25)', background: 'rgba(185,28,28,0.06)', borderRadius: 6 }}>{error}</div>}
    {mode === 'research' ? researchContent : mode === 'daily' ? dailyContent : <GemsDossierPanel />}
  </div>;
}


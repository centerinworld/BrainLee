/**
 * FeedbackBoardView — 사이트 개선 요청 게시판 (2026-11-21)
 * 외부 사용자가 Stock Info / Key Indicator / Stock Lab 중 사이트와 페이지를 골라 개선 요청을 남기고,
 * 접수대기 → 진행중 → 완료 상태를 확인한다. 관리자 로그인 상태에서는 상태를 직접 바꿀 수 있다.
 *
 * API: GET/POST /api/feedback, GET /api/feedback/summary, PATCH /api/feedback/{id}(관리자)
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { API } from '../utils';
import { MODULES } from '../hub/modules';
import { TAB_LABELS, KEY_INDICATOR_PAGES } from '../hub/tabLabels';

const SITES = [
  { key: 'info', label: 'Stock Info' },
  { key: 'indicator', label: 'Key Indicator' },
  { key: 'lab', label: 'Stock Lab' },
];
const SITE_LABEL = Object.fromEntries(SITES.map((s) => [s.key, s.label]));
const STATUS = {
  received: { label: '접수대기', color: '#b45309', bg: 'rgba(180,83,9,0.12)' },
  in_progress: { label: '진행중', color: '#1d4ed8', bg: 'rgba(29,78,216,0.12)' },
  done: { label: '완료', color: '#15803d', bg: 'rgba(21,128,61,0.12)' },
};

const card = (style = {}) => ({
  background: 'rgba(248,250,252,0.8)', border: '1px solid rgba(51,65,85,0.45)', borderRadius: '0.75rem', padding: '1rem', ...style,
});
const input = {
  width: '100%', boxSizing: 'border-box', background: 'rgba(255,255,255,0.8)', border: '1px solid rgba(51,65,85,0.5)',
  borderRadius: '0.5rem', padding: '0.5rem 0.7rem', color: '#1e293b', fontSize: '0.85rem',
};

/** 사이트별 페이지 선택 목록: Stock Info/Lab 은 메뉴 정의(modules.js) 순서 그대로, Key Indicator 는 고정 목록 */
export function pagesFor(site) {
  if (site === 'indicator') return KEY_INDICATOR_PAGES;
  const mod = MODULES[site];
  if (!mod) return [];
  const out = [];
  const seen = new Set();
  mod.sections.forEach((sec) => sec.tabs.forEach((k) => {
    if (seen.has(k) || k === 'feedback_board') return;
    seen.add(k);
    out.push({ key: k, label: TAB_LABELS[k] || k, group: sec.label });
  }));
  return out;
}

export default function FeedbackBoardView() {
  const [site, setSite] = useState('info');
  const [pageKey, setPageKey] = useState('');
  const [form, setForm] = useState({ title: '', body: '', nickname: '', contact: '', website: '' });
  const [items, setItems] = useState([]);
  const [counts, setCounts] = useState({ received: 0, in_progress: 0, done: 0 });
  const [statusFilter, setStatusFilter] = useState('');
  const [siteFilter, setSiteFilter] = useState('');
  const [msg, setMsg] = useState(null);       // {ok, text}
  const [busy, setBusy] = useState(false);
  const [isAdmin, setIsAdmin] = useState(false);
  const [editing, setEditing] = useState({}); // id -> resolution 입력 중 텍스트

  const pages = useMemo(() => pagesFor(site), [site]);
  const pageLabel = pages.find((p) => p.key === pageKey)?.label || '';
  const grouped = useMemo(() => {
    const g = new Map();
    pages.forEach((p) => { const k = p.group || ''; if (!g.has(k)) g.set(k, []); g.get(k).push(p); });
    return Array.from(g.entries());
  }, [pages]);

  const load = useCallback(async () => {
    const q = new URLSearchParams();
    if (statusFilter) q.set('status', statusFilter);
    if (siteFilter) q.set('module', siteFilter);
    try {
      const [l, s] = await Promise.all([
        fetch(API(`/api/feedback?${q}`)).then((r) => (r.ok ? r.json() : { items: [] })),
        fetch(API('/api/feedback/summary')).then((r) => (r.ok ? r.json() : null)),
      ]);
      setItems(Array.isArray(l?.items) ? l.items : []);
      if (s?.counts) setCounts(s.counts);
    } catch { /* 네트워크 오류는 다음 새로고침에서 복구 */ }
  }, [statusFilter, siteFilter]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    fetch('/api/admin-auth/status', { credentials: 'same-origin' }).then((r) => (r.ok ? r.json() : null))
      .then((d) => setIsAdmin(!!d?.authenticated)).catch(() => setIsAdmin(false));
  }, []);

  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    if (!pageKey) { setMsg({ ok: false, text: '개선이 필요한 페이지를 선택하세요.' }); return; }
    setBusy(true); setMsg(null);
    try {
      const r = await fetch(API('/api/feedback'), {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ module: site, page_key: pageKey, page_label: pageLabel, ...form }),
      });
      const d = await r.json().catch(() => ({}));
      if (r.ok) {
        setMsg({ ok: true, text: '접수되었습니다. 처리 상태는 아래 목록에서 확인할 수 있습니다.' });
        setForm({ title: '', body: '', nickname: '', contact: '', website: '' });
        setPageKey('');
        await load();
      } else {
        const detail = typeof d.detail === 'string' ? d.detail : '접수하지 못했습니다. 입력 내용을 확인하세요.';
        setMsg({ ok: false, text: detail });
      }
    } catch { setMsg({ ok: false, text: '서버에 연결할 수 없습니다.' }); }
    setBusy(false);
  };

  const patch = async (id, body) => {
    try {
      const r = await fetch(API(`/api/feedback/${id}`), {
        method: 'PATCH', headers: { 'Content-Type': 'application/json' }, credentials: 'same-origin', body: JSON.stringify(body),
      });
      if (r.ok) { setEditing((p) => { const n = { ...p }; delete n[id]; return n; }); await load(); return; }
      setMsg({ ok: false, text: r.status === 401 ? '상태 변경은 관리자 로그인이 필요합니다.' : '상태를 바꾸지 못했습니다.' });
    } catch { setMsg({ ok: false, text: '서버에 연결할 수 없습니다.' }); }
  };
  const changeStatus = (id, status) => patch(id, editing[id] !== undefined ? { status, resolution: editing[id] } : { status });
  const saveNote = (id) => patch(id, { resolution: editing[id] ?? '' });

  const chip = (active, color) => ({
    border: `1px solid ${active ? color : 'rgba(100,116,139,0.5)'}`, background: active ? `${color}22` : 'transparent',
    color: active ? color : '#334155', borderRadius: '999px', padding: '0.28rem 0.8rem', fontSize: '0.78rem',
    cursor: 'pointer', fontWeight: active ? 800 : 500,
  });

  return (
    <div style={{ maxWidth: 1000, margin: '0 auto', padding: '0 1rem 2rem' }}>
      <div style={{ marginBottom: '1rem' }}>
        <h2 style={{ color: '#1e293b', margin: 0, fontSize: '1.2rem', fontWeight: 700 }}>📮 개선 요청 게시판</h2>
        <p style={{ color: '#334155', fontSize: '0.82rem', margin: '0.25rem 0 0' }}>
          Stock Info · Key Indicator · Stock Lab 의 불편한 점이나 바라는 기능을 남겨 주세요. 접수된 요청은
          <b> 접수대기 → 진행중 → 완료</b>로 처리 상태가 표시됩니다.
        </p>
      </div>

      {/* 접수 폼 */}
      <form onSubmit={submit} style={card({ marginBottom: '1rem' })}>
        <div style={{ color: '#1e293b', fontWeight: 800, marginBottom: '0.6rem' }}>개선 요청 남기기</div>
        <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap', marginBottom: '0.6rem' }}>
          {SITES.map((s) => (
            <button type="button" key={s.key} onClick={() => { setSite(s.key); setPageKey(''); }} style={chip(site === s.key, '#4f46e5')}>{s.label}</button>
          ))}
        </div>
        <select value={pageKey} onChange={(e) => setPageKey(e.target.value)} style={{ ...input, marginBottom: '0.6rem' }} aria-label="개선할 페이지">
          <option value="">{SITE_LABEL[site]} — 개선이 필요한 페이지 선택</option>
          {grouped.map(([group, list]) => (
            group
              ? <optgroup key={group} label={group}>{list.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}</optgroup>
              : list.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)
          ))}
        </select>
        <input value={form.title} maxLength={100} onChange={(e) => setForm({ ...form, title: e.target.value })}
          placeholder="제목 (예: 차트에 이동평균선을 추가해 주세요)" style={{ ...input, marginBottom: '0.6rem' }} aria-label="제목" />
        <textarea value={form.body} maxLength={2000} rows={5} onChange={(e) => setForm({ ...form, body: e.target.value })}
          placeholder="어떤 점이 불편한지, 어떻게 바뀌면 좋을지 자세히 적어 주세요." style={{ ...input, marginBottom: '0.6rem', resize: 'vertical' }} aria-label="내용" />
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '0.6rem', marginBottom: '0.6rem' }}>
          <input value={form.nickname} maxLength={30} onChange={(e) => setForm({ ...form, nickname: e.target.value })} placeholder="닉네임 (선택)" style={input} aria-label="닉네임" />
          <input value={form.contact} maxLength={100} onChange={(e) => setForm({ ...form, contact: e.target.value })} placeholder="답변받을 연락처 (선택, 공개되지 않음)" style={input} aria-label="연락처" />
        </div>
        {/* 스팸 봇용 숨김 입력 — 사람은 보지도 채우지도 않는다 */}
        <input value={form.website} onChange={(e) => setForm({ ...form, website: e.target.value })} tabIndex={-1} autoComplete="off"
          aria-hidden="true" style={{ position: 'absolute', left: '-9999px', width: 1, height: 1, opacity: 0 }} />
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.7rem', flexWrap: 'wrap' }}>
          <button type="submit" disabled={busy}
            style={{ background: 'rgba(22,163,74,0.18)', border: '1px solid #15803d', borderRadius: '0.5rem', padding: '0.5rem 1.2rem', color: '#15803d', fontWeight: 800, cursor: busy ? 'default' : 'pointer' }}>
            {busy ? '접수 중…' : '접수하기'}
          </button>
          {msg && <span style={{ color: msg.ok ? '#15803d' : '#dc2626', fontSize: '0.82rem' }}>{msg.text}</span>}
        </div>
      </form>

      {/* 상태 요약 + 필터 */}
      <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap', alignItems: 'center', marginBottom: '0.7rem' }}>
        <button type="button" onClick={() => setStatusFilter('')} style={chip(statusFilter === '', '#334155')}>
          전체 {counts.received + counts.in_progress + counts.done}
        </button>
        {Object.entries(STATUS).map(([k, v]) => (
          <button type="button" key={k} onClick={() => setStatusFilter(statusFilter === k ? '' : k)} style={chip(statusFilter === k, v.color)}>
            {v.label} {counts[k] ?? 0}
          </button>
        ))}
        <span style={{ flex: 1 }} />
        <select value={siteFilter} onChange={(e) => setSiteFilter(e.target.value)} style={{ ...input, width: 'auto' }} aria-label="사이트 필터">
          <option value="">모든 사이트</option>
          {SITES.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
        </select>
      </div>

      {/* 목록 */}
      {items.length === 0 && <div style={card({ textAlign: 'center', color: '#64748b' })}>아직 접수된 요청이 없습니다.</div>}
      {items.map((it) => {
        const st = STATUS[it.status] || STATUS.received;
        return (
          <div key={it.id} style={card({ marginBottom: '0.7rem' })}>
            <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center', flexWrap: 'wrap', marginBottom: '0.3rem' }}>
              <span style={{ background: st.bg, color: st.color, border: `1px solid ${st.color}55`, borderRadius: '999px', padding: '0.1rem 0.6rem', fontSize: '0.74rem', fontWeight: 800 }}>{st.label}</span>
              <span style={{ color: '#4f46e5', fontSize: '0.76rem', fontWeight: 700 }}>
                {SITE_LABEL[it.module] || it.module}{it.page_label ? ` › ${it.page_label}` : ''}
              </span>
              <span style={{ color: '#94a3b8', fontSize: '0.72rem', marginLeft: 'auto' }}>#{it.id} · {it.nickname} · {it.created_at}</span>
            </div>
            <div style={{ color: '#1e293b', fontWeight: 800 }}>{it.title}</div>
            <div style={{ color: '#334155', fontSize: '0.84rem', whiteSpace: 'pre-wrap', marginTop: '0.25rem' }}>{it.body}</div>
            {it.resolution && (
              <div style={{ marginTop: '0.5rem', padding: '0.5rem 0.7rem', background: 'rgba(21,128,61,0.08)', borderLeft: '3px solid #15803d', borderRadius: '0.3rem', color: '#14532d', fontSize: '0.82rem', whiteSpace: 'pre-wrap' }}>
                <b>처리 내용{it.completed_at ? ` (${it.completed_at})` : ''}</b>{'\n'}{it.resolution}
              </div>
            )}
            {isAdmin && (
              <div style={{ marginTop: '0.6rem', display: 'flex', gap: '0.4rem', flexWrap: 'wrap', alignItems: 'center' }}>
                <input value={editing[it.id] ?? ''} maxLength={3000} placeholder="처리 내용(공개됨, 선택)" onChange={(e) => setEditing({ ...editing, [it.id]: e.target.value })}
                  style={{ ...input, flex: 1, minWidth: 200 }} aria-label="처리 내용" />
                <button type="button" disabled={editing[it.id] === undefined} onClick={() => saveNote(it.id)}
                  style={{ ...chip(false, '#334155'), opacity: editing[it.id] === undefined ? 0.5 : 1 }}>내용만 저장</button>
                {Object.entries(STATUS).map(([k, v]) => (
                  <button type="button" key={k} disabled={it.status === k} onClick={() => changeStatus(it.id, k)}
                    style={{ ...chip(it.status === k, v.color), opacity: it.status === k ? 0.5 : 1 }}>{v.label}</button>
                ))}
              </div>
            )}
          </div>
        );
      })}
      <div style={{ color: '#64748b', fontSize: '0.72rem', marginTop: '0.6rem' }}>
        제목·내용·닉네임은 목록에 공개됩니다. 연락처는 공개되지 않으며 개인정보·비밀번호는 적지 마세요.
      </div>
    </div>
  );
}

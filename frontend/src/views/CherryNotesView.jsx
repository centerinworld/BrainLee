/**
 * CherryNotesView — 체리형부 채널 정리 노트 (2026-10-17, 관리자 전용 API)
 * 대화방 9곳 원문을 '글 묶음'(이어 올린 글·답장을 한 문맥으로) 단위로 읽고,
 * 반도체는 세부 업종(프로브카드·소켓·OSAT·테스트장비·전공정·소재·기판·클린룸·니치메모리·전력·HBM 패키징)별로
 * 업종 구조·체리형부 분석 포인트·회사별 특징을 사람이 정리했다(research_outputs/cherry_notes/curated_semi.json).
 * 그 외 업종은 자동 분류 집계. 종목명 → 공용 종목 분석 창(CompanyDrawer), 근거 → 글 묶음 전문.
 * API: /api/cherry-notes/summary · /threads · /thread
 */
import React, { useEffect, useMemo, useState } from 'react';
import { API } from '../utils';
import CompanyDrawer from './CompanyDrawer';

const card = (style = {}) => ({
  background: 'var(--surface)', border: '1px solid var(--line)', borderRadius: 'var(--radius)',
  boxShadow: 'var(--shadow-sm)', padding: '1rem 1.1rem', marginBottom: '0.9rem', ...style,
});
const H2 = ({ children, sub }) => (
  <div style={{ margin: '0 0 0.7rem' }}>
    <div style={{ fontSize: '17px', fontWeight: 800 }}>{children}</div>
    {sub && <div style={{ fontSize: '12.5px', color: 'var(--text-muted)', marginTop: 3, lineHeight: 1.55 }}>{sub}</div>}
  </div>
);
const chipBtn = (active) => ({
  fontSize: '12px', padding: '4px 10px', borderRadius: 999, cursor: 'pointer', margin: '0 6px 6px 0',
  border: `1px solid ${active ? 'var(--primary)' : 'var(--line)'}`, background: active ? 'var(--primary-soft)' : 'var(--surface)',
  color: active ? 'var(--primary)' : 'var(--text)', fontWeight: active ? 700 : 400,
});
const linkBtn = { border: 'none', background: 'none', color: 'var(--primary)', cursor: 'pointer', padding: 0, fontSize: 'inherit', textAlign: 'left' };

function RefList({ items, onOpen }) {
  if (!items?.length) return null;
  return (
    <div style={{ marginTop: 6 }}>
      {items.map((r) => (
        <div key={r.key} style={{ fontSize: '11.8px', color: 'var(--text-muted)', lineHeight: 1.5 }}>
          ▸ <button style={linkBtn} onClick={() => onOpen(r.key)}>{r.date} · 글 {r.n_posts}개</button> — {r.title.slice(0, 70)}{r.title.length > 70 ? '…' : ''}
        </div>
      ))}
    </div>
  );
}

function ThreadModal({ tkey, onClose }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState('');
  useEffect(() => {
    fetch(API(`/api/cherry-notes/thread?key=${encodeURIComponent(tkey)}`), { silentAuth: true })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`)))).then(setD).catch((e) => setErr(String(e.message || e)));
  }, [tkey]);
  return (
    <div onClick={onClose} style={{ position: 'fixed', inset: 0, background: 'rgba(15,23,42,0.35)', zIndex: 1001, display: 'flex', justifyContent: 'center', alignItems: 'flex-start', padding: '4vh 12px' }}>
      <div onClick={(e) => e.stopPropagation()} style={{ width: 'min(860px, 100%)', maxHeight: '92vh', overflowY: 'auto', background: 'var(--surface)', borderRadius: 12, padding: '1rem 1.2rem', boxShadow: 'var(--shadow-md)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
          <div style={{ fontSize: '13px', color: 'var(--text-muted)' }}>{d ? `${d.channel} · ${d.start_at?.slice(0, 16)} ~ ${d.end_at?.slice(11, 16)} · 글 ${d.n_posts}개 묶음` : '불러오는 중…'}
            {d?.url && <> · <a href={d.url} target="_blank" rel="noreferrer" style={{ color: 'var(--primary)' }}>텔레그램에서 열기</a></>}</div>
          <button onClick={onClose} style={{ border: '1px solid var(--line)', background: 'var(--surface)', borderRadius: 8, padding: '3px 10px', cursor: 'pointer' }}>닫기 ✕</button>
        </div>
        {err && <div style={{ color: 'var(--danger)', marginTop: 8 }}>불러오기 실패: {err}</div>}
        {d && <div style={{ marginTop: 10, fontSize: '13.2px', lineHeight: 1.75, whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{d.text}</div>}
      </div>
    </div>
  );
}


const STANCE = { 긍정: ['#b91c1c', '#fee2e2'], 부정: ['#1d4ed8', '#dbeafe'], 중립: ['#475569', '#e2e8f0'], 관찰: ['#9a3412', '#ffedd5'] };
const Stance = ({ v }) => { const m = STANCE[v] || STANCE['중립']; return <span style={{ fontSize: '10.5px', fontWeight: 800, color: m[0], background: m[1], borderRadius: 4, padding: '1px 6px', marginRight: 6 }}>{v || '-'}</span>; };
const Stars = ({ n }) => <span style={{ color: '#d97706', fontSize: '11px' }}>{'★'.repeat(n || 0)}</span>;

function Timeline({ code, onThread }) {
  const [d, setD] = useState(null);
  const [all, setAll] = useState(false);
  useEffect(() => { fetch(API(`/api/cherry-notes/company/${code}/timeline?limit=200`), { silentAuth: true }).then((r) => (r.ok ? r.json() : null)).then(setD).catch(() => setD(null)); }, [code]);
  if (!d) return <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: 8 }}>체리형부 판단 타임라인 불러오는 중…</div>;
  if (!d.ready) return <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: 8 }}>정독 노트를 만드는 중이다(완료되면 이곳에 이 회사에 대한 판단 변화가 시간순으로 나온다).</div>;
  if (!d.items.length) return <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: 8 }}>정독 노트에서 이 회사를 다룬 글을 찾지 못했다.</div>;
  const items = all ? d.items : d.items.filter((x) => x.importance >= 3).slice(0, 15);
  return (
    <div style={{ marginTop: 10, border: '1px solid var(--line)', borderRadius: 10, padding: '8px 10px' }}>
      <div style={{ fontSize: '12.5px', fontWeight: 800, marginBottom: 4 }}>체리형부 판단 타임라인 (정독 노트 {d.items.length}건, 최신순)</div>
      {items.map((x) => (
        <div key={x.key} style={{ borderTop: '1px solid var(--line)', padding: '6px 0', fontSize: '12.5px', lineHeight: 1.6 }}>
          <div><b>{x.date}</b> <Stance v={x.stance} /><Stars n={x.importance} /> <span style={{ color: 'var(--text-muted)', fontSize: '11px' }}>{x.type} · {x.source}</span>
            {' '}<button style={linkBtn} onClick={() => onThread(x.key)}>원문</button></div>
          {(x.claims || []).map((c) => <div key={c}>· {c}</div>)}
          {x.insights?.length > 0 && <div style={{ color: '#0f766e' }}>{x.insights.slice(0, 3).map((i) => <div key={i}>▸ {i}</div>)}</div>}
        </div>
      ))}
      {!all && d.items.length > items.length && <button style={{ ...linkBtn, fontSize: '12px' }} onClick={() => setAll(true)}>중요도 낮은 글까지 전부 보기({d.items.length})</button>}
    </div>
  );
}

function InsightBrowser({ taxonomy, onThread }) {
  const [sector, setSector] = useState('');
  const [imp, setImp] = useState(4);
  const [q, setQ] = useState('');
  const [qi, setQi] = useState('');
  const [d, setD] = useState(null);
  useEffect(() => {
    const p = new URLSearchParams({ min_importance: String(imp), limit: '80' });
    if (sector) p.set('sector', sector);
    if (q) p.set('q', q);
    setD(null);
    fetch(API(`/api/cherry-notes/insights?${p}`), { silentAuth: true }).then((r) => (r.ok ? r.json() : null)).then(setD).catch(() => setD({ items: [] }));
  }, [sector, imp, q]);
  const keys = [...taxonomy.map((t) => t.key), 'semi_niche_mem', 'semi_front', 'semi_infra', 'us_stock', 'method', 'other', '반도체'];
  const label = (k) => (taxonomy.find((t) => t.key === k)?.label || ({ semi_niche_mem: '레거시 메모리', semi_front: '전공정 장비·부품', semi_infra: '클린룸·인프라', us_stock: '미국 주식', method: '투자방법론', other: '기타', 반도체: '반도체(여러 세부업종 종합)' })[k] || k);
  return (
    <div style={card()}>
      <H2 sub="정독 노트에서 중요도가 높은 묶음의 요약·체리형부 판단을 업종별로 모았다(전 업종). ★ = 중요도(5 = 독창적 심층 분석).">전 업종 정독 인사이트</H2>
      {d && !d.ready && <div style={{ fontSize: '12.5px', color: 'var(--text-muted)' }}>정독 노트를 만드는 중이다.</div>}
      <div style={{ marginBottom: 6 }}>
        <button style={chipBtn(!sector)} onClick={() => setSector('')}>전체</button>
        {keys.filter((k) => !d?.sector_counts || d.sector_counts[k]).map((k) => (
          <button key={k} style={chipBtn(sector === k)} onClick={() => setSector(k)}>{label(k).split('(')[0]}{d?.sector_counts?.[k] ? ` ${d.sector_counts[k]}` : ''}</button>
        ))}
      </div>
      <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', marginBottom: 6, fontSize: '12.5px' }}>
        중요도 <select value={imp} onChange={(e) => setImp(Number(e.target.value))} style={{ padding: '4px 6px', borderRadius: 6, border: '1px solid var(--line)' }}>
          {[5, 4, 3, 2].map((n) => <option key={n} value={n}>{'★'.repeat(n)} 이상</option>)}</select>
        <form onSubmit={(e) => { e.preventDefault(); setQ(qi.trim()); }} style={{ display: 'flex', gap: 6 }}>
          <input value={qi} onChange={(e) => setQi(e.target.value)} placeholder="인사이트 검색" style={{ padding: '5px 8px', borderRadius: 8, border: '1px solid var(--line)', minWidth: 200 }} />
          <button type="submit" style={chipBtn(false)}>검색</button></form>
      </div>
      {!d && <div style={{ fontSize: '12.5px', color: 'var(--text-muted)' }}>불러오는 중…</div>}
      {d?.items?.map((x) => (
        <div key={x.key} style={{ borderTop: '1px solid var(--line)', padding: '8px 0', fontSize: '12.8px', lineHeight: 1.6 }}>
          <div><b>{x.date}</b> <Stars n={x.importance} /> <span style={{ color: 'var(--text-muted)', fontSize: '11px' }}>{x.type} · {x.source} · {(x.sectors || []).map(label).join(', ')}</span>{' '}<button style={linkBtn} onClick={() => onThread(x.key)}>원문</button></div>
          <div>{x.summary}</div>
          {x.insights?.length > 0 && <ul style={{ margin: '2px 0 0', paddingLeft: '1.1rem', color: '#0f766e' }}>{x.insights.map((i) => <li key={i}>{i}</li>)}</ul>}
          {x.numbers?.length > 0 && <div style={{ color: 'var(--text-muted)', fontSize: '11.8px' }}>{x.numbers.join(' · ')}</div>}
        </div>
      ))}
    </div>
  );
}

const List = ({ title, items, color }) => (items?.length ? (
  <div style={{ marginTop: 4 }}><div style={{ fontSize: '12px', fontWeight: 700, color }}>{title}</div>
    <ul style={{ margin: '2px 0 0', paddingLeft: '1.1rem', fontSize: '12.6px', lineHeight: 1.6 }}>{items.map((x) => <li key={x}>{x}</li>)}</ul></div>) : null);

function CompanyCard({ co, onCompany, onThread }) {
  const [open, setOpen] = useState(false);
  const s = co.stats;
  return (
    <div style={{ border: '1px solid var(--line)', borderRadius: 10, padding: '10px 12px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 6, alignItems: 'baseline' }}>
        <button style={{ ...linkBtn, fontSize: '15px', fontWeight: 800 }} onClick={() => onCompany(co.code)} title="종목 분석 창 열기">{co.name} <span style={{ fontSize: '11.5px', color: 'var(--text-muted)', fontWeight: 400 }}>{co.code}</span></button>
        {s && <span style={{ fontSize: '11px', color: 'var(--text-muted)', whiteSpace: 'nowrap' }}>주제로 다룬 묶음 {s.main_threads} · 최근 {String(s.last_at || '').slice(0, 10)}</span>}
      </div>
      <div style={{ fontSize: '12.8px', fontWeight: 600, margin: '3px 0 2px' }}>{co.role}</div>
      <List title="특징" items={co.features} color="var(--text)" />
      <List title="체리형부 분석 포인트" items={co.points} color="#0f766e" />
      <List title="리스크·주의" items={co.risks} color="#b45309" />
      {co.ref_items?.length > 0 && (
        <button style={{ ...linkBtn, fontSize: '12px', marginTop: 4 }} onClick={() => setOpen(!open)}>{open ? '근거 글 접기' : `근거 글 ${co.ref_items.length}개 보기`}</button>
      )}
      {open && <RefList items={co.ref_items} onOpen={onThread} />}
    </div>
  );
}

function ThreadBrowser({ taxonomy, preset, onThread, onCompany }) {
  const [cat, setCat] = useState(preset?.category || '');
  const [company, setCompany] = useState(preset?.company || '');
  const [q, setQ] = useState('');
  const [qInput, setQInput] = useState('');
  const [data, setData] = useState(null);
  useEffect(() => { if (preset) { setCat(preset.category || ''); setCompany(preset.company || ''); } }, [preset]);
  useEffect(() => {
    const p = new URLSearchParams({ limit: '40' });
    if (cat) p.set('category', cat);
    if (company) p.set('company', company);
    if (q) p.set('q', q);
    setData(null);
    fetch(API(`/api/cherry-notes/threads?${p}`), { silentAuth: true }).then((r) => (r.ok ? r.json() : null)).then(setData).catch(() => setData({ threads: [] }));
  }, [cat, company, q]);
  return (
    <div style={card()}>
      <H2 sub="최신순. 업종을 고르거나 단어로 찾는다. 회사 카드의 '이 회사 글 모두 보기'를 누르면 여기로 걸러진다.">원문 글 묶음 찾아보기</H2>
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 8 }}>
        <select value={cat} onChange={(e) => setCat(e.target.value)} style={{ padding: '5px 8px', borderRadius: 8, border: '1px solid var(--line)' }}>
          <option value="">업종 전체</option>
          {taxonomy.map((t) => <option key={t.key} value={t.key}>{t.group} · {t.label}</option>)}
        </select>
        <form onSubmit={(e) => { e.preventDefault(); setQ(qInput.trim()); }} style={{ display: 'flex', gap: 6 }}>
          <input value={qInput} onChange={(e) => setQInput(e.target.value)} placeholder="단어 검색(예: 프로브카드, 가동률)" style={{ padding: '5px 8px', borderRadius: 8, border: '1px solid var(--line)', minWidth: 220 }} />
          <button type="submit" style={chipBtn(false)}>검색</button>
        </form>
        {company && <button style={chipBtn(true)} onClick={() => setCompany('')}>회사 필터 {company} ✕</button>}
      </div>
      {!data && <div style={{ fontSize: '12.5px', color: 'var(--text-muted)' }}>불러오는 중…</div>}
      {data?.threads?.length === 0 && <div style={{ fontSize: '12.5px', color: 'var(--text-muted)' }}>결과 없음</div>}
      {data?.threads?.map((t) => (
        <div key={t.key} style={{ borderTop: '1px solid var(--line)', padding: '8px 0' }}>
          <div style={{ fontSize: '11.5px', color: 'var(--text-muted)' }}>
            {t.date} · {t.channel} · 글 {t.n_posts}개{t.category ? ` · ${t.category}` : ''} · <button style={linkBtn} onClick={() => onThread(t.key)}>전문 보기</button>
          </div>
          <div style={{ fontSize: '12.6px', lineHeight: 1.55, whiteSpace: 'pre-wrap', wordBreak: 'break-word', maxHeight: 120, overflow: 'hidden' }}>{t.excerpt}</div>
        </div>
      ))}
    </div>
  );
}

export default function CherryNotesView({ changeStock, changeTab }) {
  const [s, setS] = useState(null);
  const [err, setErr] = useState('');
  const [catKey, setCatKey] = useState(null);
  const [drawer, setDrawer] = useState(null);
  const [thread, setThread] = useState(null);
  const [preset, setPreset] = useState(null);
  useEffect(() => {
    fetch(API('/api/cherry-notes/summary'), { silentAuth: true })
      .then((r) => {
        if (r.status === 401 || r.status === 403) throw new Error('관리자 로그인이 필요합니다(유료 구독 채널 내용이라 관리자 전용).');
        return r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`));
      })
      .then((d) => { setS(d); setCatKey(d.categories?.[0]?.key || null); })
      .catch((e) => setErr(String(e.message || e)));
  }, []);
  const cat = useMemo(() => s?.categories?.find((c) => c.key === catKey), [s, catKey]);
  const names = useMemo(() => {
    const m = {};
    s?.categories?.forEach((c) => c.companies.forEach((co) => { m[co.code] = co.name; }));
    s?.auto_categories?.forEach((c) => c.companies.forEach((co) => { m[co.code] = co.name; }));
    return m;
  }, [s]);
  const showCompanyThreads = (code) => { setPreset({ company: code, category: '', t: Date.now() }); setDrawer(null);
    setTimeout(() => document.getElementById('cherry-browser')?.scrollIntoView({ behavior: 'smooth' }), 50); };

  if (err) return (
    <div style={card()}>
      <div style={{ color: 'var(--danger)', fontWeight: 700 }}>{err}</div>
      <div style={{ fontSize: '13px', marginTop: 6 }}>관리자 화면에서 로그인한 뒤 이 메뉴를 다시 열어 주세요. <a href="/admin" style={{ color: 'var(--primary)' }}>관리자 로그인으로 가기 →</a></div>
    </div>
  );
  if (!s) return <div style={card({ color: 'var(--text-muted)' })}>불러오는 중…</div>;

  return (
    <div style={{ maxWidth: 1180, margin: '0 auto', padding: '0.25rem 0 2rem' }}>
      <div style={card({ background: 'var(--primary-soft)', borderColor: 'var(--primary)' })}>
        <div style={{ fontSize: '21px', fontWeight: 800 }}>체리형부 노트 — 반도체 세부 업종별 특징·분석 포인트</div>
        <div style={{ fontSize: '13px', color: 'var(--text-muted)', marginTop: 6, lineHeight: 1.65 }}>
          체리형부 대화방 {s.sources.length}곳의 원문 {s.posts_total.toLocaleString()}건을 <b>이어 올린 글·답장까지 한 문맥으로 묶은 {s.threads_total.toLocaleString()}개 글 묶음</b>으로 읽고 정리했다
          ({s.sources.map((x) => x.from).sort()[0]} ~ {s.sources.map((x) => x.to).sort().slice(-1)[0]}). 원문은 매일 08:50 이어받는다.
          <br />반도체는 사람이 읽고 정리한 노트({s.as_of} 기준), 다른 업종은 자동 분류 집계다. 회사 이름을 누르면 종목 분석 창, '근거 글'을 누르면 원문 묶음 전문이 열린다.
          <br /><b>관리자 전용</b>(유료 구독 내용). 체리형부 글은 매번 "매수·매도 권유 아님"을 밝힌다 — 이 정리도 투자 권유가 아니다.
        </div>
      </div>

      <div style={card()}>
        <H2 sub="여러 글에 반복해서 나오는 체리형부의 투자 관점. 업종·종목 판단은 모두 이 틀 위에서 나온다.">체리형부의 핵심 관점</H2>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: 10 }}>
          {s.themes.map((t) => (
            <div key={t.title} style={{ border: '1px solid var(--line)', borderRadius: 10, padding: '10px 12px' }}>
              <div style={{ fontSize: '14px', fontWeight: 800, marginBottom: 4 }}>{t.title}</div>
              <div style={{ fontSize: '12.8px', lineHeight: 1.65 }}>{t.body}</div>
              <RefList items={t.ref_items} onOpen={setThread} />
            </div>
          ))}
        </div>
      </div>

      <div style={card()}>
        <H2 sub="반도체가 만들어지는 순서대로(웨이퍼 검사 → 칩 검사 → 외주 테스트 → 장비 → 소재·기판 → 공장 인프라) 세부 업종을 나눴다. 업종을 누르면 아래에 상세가 열린다.">반도체 세부 업종 지도</H2>
        <div>{s.categories.map((c) => (
          <button key={c.key} style={chipBtn(c.key === catKey)} onClick={() => setCatKey(c.key)}>{c.label.split('(')[0]} · {c.companies.length}</button>
        ))}</div>
        {cat && (
          <div style={{ marginTop: 8 }}>
            <div style={{ fontSize: '18px', fontWeight: 800 }}>{cat.label}</div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: 10, marginTop: 8 }}>
              <div style={{ border: '1px solid var(--line)', borderRadius: 10, padding: '10px 12px', background: 'var(--page)' }}>
                <div style={{ fontSize: '12.5px', fontWeight: 800 }}>이게 뭐 하는 업종인가</div>
                <div style={{ fontSize: '12.8px', lineHeight: 1.65 }}>{cat.what}</div>
                <div style={{ fontSize: '12.5px', fontWeight: 800, marginTop: 6 }}>산업 구조·플레이어</div>
                <div style={{ fontSize: '12.8px', lineHeight: 1.65 }}>{cat.structure}</div>
              </div>
              <div style={{ border: '1px solid var(--line)', borderRadius: 10, padding: '10px 12px' }}>
                <div style={{ fontSize: '12.5px', fontWeight: 800, color: '#0f766e' }}>체리형부가 보는 분석 포인트</div>
                <ul style={{ margin: '2px 0 0', paddingLeft: '1.1rem', fontSize: '12.8px', lineHeight: 1.65 }}>{cat.points.map((p) => <li key={p}>{p}</li>)}</ul>
                {cat.watch?.length > 0 && (<>
                  <div style={{ fontSize: '12.5px', fontWeight: 800, marginTop: 6 }}>확인할 지표</div>
                  <ul style={{ margin: '2px 0 0', paddingLeft: '1.1rem', fontSize: '12.6px', lineHeight: 1.6 }}>{cat.watch.map((p) => <li key={p}>{p}</li>)}</ul>
                </>)}
                <button style={{ ...linkBtn, fontSize: '12px', marginTop: 6 }} onClick={() => { setPreset({ category: cat.key, company: '', t: Date.now() }); setTimeout(() => document.getElementById('cherry-browser')?.scrollIntoView({ behavior: 'smooth' }), 50); }}>이 업종 원문 글 모두 보기 ↓</button>
              </div>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: 10, marginTop: 10 }}>
              {cat.companies.map((co) => <CompanyCard key={co.code} co={co} onCompany={setDrawer} onThread={setThread} />)}
            </div>
          </div>
        )}
      </div>

      <div style={card()}>
        <H2 sub="반도체 외 업종은 아직 사람이 읽고 정리하지 않았다. 글 묶음의 주제(가장 많이 언급된 회사)와 업종 키워드로 자동 분류한 결과다 — 회사를 누르면 종목 분석 창, 업종 이름을 누르면 원문 글 목록.">다른 업종(자동 분류)</H2>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: 10 }}>
          {s.auto_categories.filter((a) => a.threads > 0).map((a) => (
            <div key={a.key} style={{ border: '1px solid var(--line)', borderRadius: 10, padding: '8px 12px' }}>
              <button style={{ ...linkBtn, fontSize: '14px', fontWeight: 800 }} onClick={() => { setPreset({ category: a.key, company: '', t: Date.now() }); setTimeout(() => document.getElementById('cherry-browser')?.scrollIntoView({ behavior: 'smooth' }), 50); }}>{a.label}</button>
              <span style={{ fontSize: '11.5px', color: 'var(--text-muted)' }}> · 글 묶음 {a.threads}</span>
              <div style={{ marginTop: 4, fontSize: '12.5px', lineHeight: 1.8 }}>
                {a.companies.map((c) => (
                  <button key={c.code} style={{ ...chipBtn(false), padding: '2px 8px', fontSize: '11.8px' }} onClick={() => setDrawer(c.code)} title={`주제로 다룬 묶음 ${c.main_threads} · 최근 ${c.last_at}`}>{c.name} {c.main_threads}</button>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>

      <InsightBrowser taxonomy={s.taxonomy} onThread={setThread} />

      <div id="cherry-browser"><ThreadBrowser taxonomy={s.taxonomy} preset={preset} onThread={setThread} onCompany={setDrawer} /></div>

      <div style={card({ fontSize: '12px', color: 'var(--text-muted)', lineHeight: 1.65 })}>
        <b style={{ color: 'var(--text)' }}>읽는 법·한계</b><br />
        · 글 묶음: 같은 대화방에서 10분 안에 이어 올린 글(회사 이름이 없거나 '또한·따라서…'로 이어지는 글)과 답장을 한 문맥으로 묶었다. 다른 회사를 새로 다루면 새 묶음.<br />
        · 회사 인식은 국내 상장사 이름 기준(일반 단어와 겹치는 이름·'하이브리드'의 '하이브' 같은 접두어 오탐은 제외). 미국 종목은 집계하지 않았다.<br />
        · 반도체 노트의 숫자는 체리형부 글에 인용된 시점 값이다. 최신 숫자는 종목 분석 창(국내종목 화면과 같은 API)에서 확인.<br />
        · 원문 출처: {s.sources.map((x) => `${x.channel}(${x.posts.toLocaleString()})`).join(' · ')}
      </div>

      {drawer && (
        <CompanyDrawer code={drawer} names={names} onClose={() => setDrawer(null)} changeStock={changeStock} changeTab={changeTab}
          extra={<><Timeline code={drawer} onThread={setThread} /><button onClick={() => showCompanyThreads(drawer)} style={{ marginTop: 10, width: '100%', padding: '8px', borderRadius: 10, border: '1px solid var(--primary)', background: 'var(--primary-soft)', color: 'var(--primary)', fontWeight: 700, cursor: 'pointer' }}>체리형부가 이 회사를 주제로 쓴 글 모두 보기</button></>} />
      )}
      {thread && <ThreadModal tkey={thread} onClose={() => setThread(null)} />}
    </div>
  );
}

/**
 * CompanyDrawer — 종목 분석 창(공용, 2026-10-17 EnergyOutlookView에서 분리)
 * 종목코드(국내 6자리)·티커(미국)를 받아 /api/energy-outlook/company/{code}로 기업 소개·시총·밸류·실적·사업 구성·1년 주가를 보여주고,
 * 국내종목/미국주식 상세 화면으로 이동하는 버튼을 단다. 사용: 에너지 투자 가이드, 체리형부 노트.
 */
import React, { useEffect, useState } from 'react';
import { API } from '../utils';

const UP = 'var(--danger)';
const DOWN = '#2563eb';
const pctColor = (v) => (v === null || v === undefined ? 'var(--text-muted)' : v > 0 ? UP : v < 0 ? DOWN : 'var(--text)');
const fmtNum = (v, d = 2) => (v === null || v === undefined ? '-' : Number(v).toLocaleString(undefined, { maximumFractionDigits: d }));
const fmtEok = (v) => (v === null || v === undefined ? '-' : Math.abs(v) >= 10000 ? `${(v / 10000).toFixed(2)}조` : `${Math.round(v).toLocaleString()}억`);
const fmtUsd = (v) => (v === null || v === undefined ? '-' : Math.abs(v) >= 1e9 ? `$${(v / 1e9).toFixed(2)}B` : Math.abs(v) >= 1e6 ? `$${(v / 1e6).toFixed(0)}M` : `$${fmtNum(v)}`);
const table = { width: '100%', borderCollapse: 'collapse', fontSize: '12.5px' };
const th = { textAlign: 'left', padding: '6px 8px', borderBottom: '2px solid var(--line-strong)', whiteSpace: 'nowrap' };
const td = { padding: '6px 8px', borderBottom: '1px solid var(--line)', verticalAlign: 'top' };
const Tag = ({ kind }) => {
  const m = { ch: ['채널 의견', '#0f766e', '#ccfbf1'], me: ['정리자 해석', '#7c3aed', '#ede9fe'] }[kind];
  return <span style={{ fontSize: '10.5px', fontWeight: 700, color: m[1], background: m[2], borderRadius: 4, padding: '1px 6px', marginRight: 6, whiteSpace: 'nowrap' }}>{m[0]}</span>;
};

function Spark({ data }) {
  data = (data || []).filter((d) => d.close !== null && d.close !== undefined && !Number.isNaN(d.close));
  if (data.length < 2) return null;
  const w = 520, h = 90, ys = data.map((d) => d.close);
  const lo = Math.min(...ys), hi = Math.max(...ys), rng = hi - lo || 1;
  const pts = data.map((d, i) => `${(i / (data.length - 1)) * w},${h - ((d.close - lo) / rng) * (h - 8) - 4}`).join(' ');
  const up = ys[ys.length - 1] >= ys[0];
  return (
    <svg viewBox={`0 0 ${w} ${h}`} style={{ width: '100%', height: 90 }} preserveAspectRatio="none" aria-label="1년 주가">
      <polyline fill="none" stroke={up ? UP : DOWN} strokeWidth="2" points={pts} />
    </svg>
  );
}

function Bars({ rows, label, value }) {
  const max = Math.max(...rows.map((r) => Math.abs(value(r)) || 0), 1);
  return rows.map((r, i) => (
    <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: '12px', margin: '3px 0' }}>
      <div style={{ width: 150, flexShrink: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={label(r)}>{label(r)}</div>
      <div style={{ flex: 1, background: 'var(--page)', borderRadius: 4, height: 12 }}>
        <div style={{ width: `${(Math.abs(value(r)) / max) * 100}%`, background: 'var(--primary)', height: 12, borderRadius: 4 }} />
      </div>
      <div style={{ width: 52, textAlign: 'right' }}>{fmtNum(value(r), 1)}%</div>
    </div>
  ));
}

export default function CompanyDrawer({ code, onClose, changeStock, changeTab, names = {}, extra = null }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState('');
  const [showOv, setShowOv] = useState(false);
  useEffect(() => {
    setD(null); setErr(''); setShowOv(false);
    fetch(API(`/api/energy-outlook/company/${code}`))
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then(setD).catch((e) => setErr(String(e.message || e)));
  }, [code]);
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);
  const kr = d?.market === 'KR';
  const money = kr ? fmtEok : fmtUsd;
  const openFull = () => {
    if (kr) { changeStock?.(d.code); changeTab?.('analysis'); }
    else { try { localStorage.setItem('sd_us_open', JSON.stringify({ t: d.code, at: Date.now() })); } catch {} changeTab?.('us_stocks'); }
  };
  const box = { border: '1px solid var(--line)', borderRadius: 10, padding: '8px 10px' };
  return (
    <div onClick={onClose} style={{ position: 'fixed', inset: 0, background: 'rgba(15,23,42,0.35)', zIndex: 1000, display: 'flex', justifyContent: 'flex-end' }}>
      <div onClick={(e) => e.stopPropagation()} role="dialog" aria-label="종목 분석"
        style={{ width: 'min(760px, 100vw)', height: '100%', overflowY: 'auto', background: 'var(--surface)', padding: '1rem 1.1rem 2rem', boxShadow: 'var(--shadow-md)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8 }}>
          <div>
            <div style={{ fontSize: '20px', fontWeight: 800 }}>{d?.name || names[code] || code} <span style={{ fontSize: '13px', color: 'var(--text-muted)' }}>{code}</span></div>
            {d && <div style={{ fontSize: '12px', color: 'var(--text-muted)' }}>{[d.exchange, d.sector, d.bucket && `테마 묶음: ${d.bucket}`].filter(Boolean).join(' · ')}</div>}
          </div>
          <button onClick={onClose} style={{ border: '1px solid var(--line)', background: 'var(--surface)', borderRadius: 8, padding: '4px 10px', cursor: 'pointer' }}>닫기 ✕</button>
        </div>
        {err && <div style={{ color: 'var(--danger)', marginTop: 10 }}>불러오기 실패: {err}</div>}
        {!d && !err && <div style={{ color: 'var(--text-muted)', marginTop: 10 }}>분석 자료를 모으는 중… (처음 열 때 5~10초)</div>}
        {d && (
          <>
            {d.note && (
              <div style={{ ...box, background: 'var(--primary-soft)', borderColor: 'var(--primary)', marginTop: 10 }}>
                <div style={{ fontSize: '12px', fontWeight: 800, marginBottom: 4 }}><Tag kind="me" />쉬운 설명 {d.note.ch && <Tag kind="ch" />}</div>
                <div style={{ fontSize: '13px', lineHeight: 1.65 }}><b>무엇을 하나</b> — {d.note.what}</div>
                <div style={{ fontSize: '13px', lineHeight: 1.65 }}><b>왜 이 테마에서 나오나</b> — {d.note.why}</div>
                <div style={{ fontSize: '13px', lineHeight: 1.65 }}><b>틀리면 어디서 다치나</b> — {d.note.risk}</div>
              </div>
            )}

            {extra}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))', gap: 6, marginTop: 10 }}>
              {[
                ['시가총액', kr ? fmtEok(d.market_cap_억) : fmtUsd(d.market_cap_usd)],
                ['PER', fmtNum(d.valuation?.per, 1)], [kr ? 'PER(최근 4분기)' : 'PBR', kr ? fmtNum(d.valuation?.ttm_per, 1) : fmtNum(d.valuation?.pbr, 2)],
                [kr ? 'PBR' : 'ROE', kr ? fmtNum(d.valuation?.pbr, 2) : (d.valuation?.roe != null ? `${fmtNum(d.valuation.roe, 1)}%` : '-')],
                ['52주 최고 / 최저', `${fmtNum(d.valuation?.high52, 0)} / ${fmtNum(d.valuation?.low52, 0)}`],
                kr ? ['증권사 평균 목표가', d.consensus?.avg_target ? `${fmtNum(d.consensus.avg_target, 0)}원 (${d.consensus.count}건)` : '-']
                   : ['다음 실적 발표', d.next_earnings || '-'],
              ].map(([k, v]) => (
                <div key={k} style={box}><div style={{ fontSize: '11px', color: 'var(--text-muted)' }}>{k}</div><div style={{ fontSize: '15px', fontWeight: 800 }}>{v}</div></div>
              ))}
            </div>
            {kr && d.valuation?.major_holder && <div style={{ fontSize: '11.5px', color: 'var(--text-muted)', marginTop: 4 }}>최대주주: {d.valuation.major_holder}</div>}

            <div style={{ ...box, marginTop: 10 }}>
              <div style={{ fontSize: '12px', fontWeight: 700 }}>최근 1년 주가</div>
              <Spark data={d.chart} />
            </div>

            <div style={{ ...box, marginTop: 10 }}>
              <div style={{ fontSize: '12px', fontWeight: 700, marginBottom: 4 }}>회사 소개 (원문) {d.overview?.fiscal_year && <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>— DART {d.overview.fiscal_year} 사업보고서 「사업의 개요」</span>}{!kr && d.overview && <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>— 영문(yfinance)</span>}</div>
              {d.overview ? (
                <>
                  <div style={{ fontSize: '12.8px', lineHeight: 1.7, whiteSpace: 'pre-wrap' }}>{showOv ? d.overview.text : `${d.overview.text.slice(0, 380)}${d.overview.text.length > 380 ? '…' : ''}`}</div>
                  {d.overview.text.length > 380 && <button onClick={() => setShowOv(!showOv)} style={{ marginTop: 4, fontSize: '12px', border: 'none', background: 'none', color: 'var(--primary)', cursor: 'pointer', padding: 0 }}>{showOv ? '접기' : '더 보기'}</button>}
                  {d.overview.url && <a href={d.overview.url} target="_blank" rel="noreferrer" style={{ marginLeft: 10, fontSize: '12px', color: 'var(--primary)' }}>원문 보기</a>}
                </>
              ) : <div style={{ fontSize: '12.5px', color: 'var(--text-muted)' }}>이 사이트에 저장된 원문 설명이 없다. 위 '쉬운 설명'을 참고.</div>}
            </div>

            <div style={{ ...box, marginTop: 10, overflowX: 'auto' }}>
              <div style={{ fontSize: '12px', fontWeight: 700, marginBottom: 4 }}>실적 — 연간 {kr ? '(연결, 억원)' : '(USD)'}</div>
              <table style={table}>
                <thead><tr><th style={th}>기간</th><th style={{ ...th, textAlign: 'right' }}>매출</th><th style={{ ...th, textAlign: 'right' }}>영업이익</th><th style={{ ...th, textAlign: 'right' }}>순이익</th><th style={{ ...th, textAlign: 'right' }}>영업이익률</th></tr></thead>
                <tbody>{[...d.annual].reverse().map((r) => (
                  <tr key={r.period}><td style={td}>{r.period}</td><td style={{ ...td, textAlign: 'right' }}>{money(r.revenue)}</td>
                    <td style={{ ...td, textAlign: 'right', color: pctColor(r.op_profit) }}>{money(r.op_profit)}</td>
                    <td style={{ ...td, textAlign: 'right', color: pctColor(r.net_income) }}>{money(r.net_income)}</td>
                    <td style={{ ...td, textAlign: 'right' }}>{r.opm != null ? `${fmtNum(r.opm, 1)}%` : '-'}</td></tr>
                ))}</tbody>
              </table>
              {d.quarters?.length > 0 && (
                <>
                  <div style={{ fontSize: '12px', fontWeight: 700, margin: '10px 0 4px' }}>실적 — 최근 분기 (전쟁 전후 변화를 보는 곳)</div>
                  <table style={table}>
                    <thead><tr><th style={th}>분기</th><th style={{ ...th, textAlign: 'right' }}>매출</th><th style={{ ...th, textAlign: 'right' }}>영업이익</th><th style={{ ...th, textAlign: 'right' }}>순이익</th><th style={{ ...th, textAlign: 'right' }}>영업이익률</th></tr></thead>
                    <tbody>{[...d.quarters].reverse().map((r) => (
                      <tr key={r.period}><td style={td}>{r.period}</td><td style={{ ...td, textAlign: 'right' }}>{money(r.revenue)}</td>
                        <td style={{ ...td, textAlign: 'right', color: pctColor(r.op_profit) }}>{money(r.op_profit)}</td>
                        <td style={{ ...td, textAlign: 'right', color: pctColor(r.net_income) }}>{money(r.net_income)}</td>
                        <td style={{ ...td, textAlign: 'right' }}>{r.opm != null ? `${fmtNum(r.opm, 1)}%` : '-'}</td></tr>
                    ))}</tbody>
                  </table>
                </>
              )}
            </div>

            {kr && (d.segments?.length > 0 || d.products?.length > 0) && (
              <div style={{ ...box, marginTop: 10 }}>
                <div style={{ fontSize: '12px', fontWeight: 700, marginBottom: 4 }}>사업 포트폴리오 — 무엇으로 돈을 버나</div>
                {d.segments?.length > 0 && (<><div style={{ fontSize: '11.5px', color: 'var(--text-muted)' }}>사업부문별 매출 비중 ({d.segment_year}년, 부문 간 거래 포함 총액 기준 — 내부거래 제거 전)</div>
                  <Bars rows={d.segments} label={(r) => r.segment} value={(r) => r.pct} /></>)}
                {d.products?.length > 0 && (<><div style={{ fontSize: '11.5px', color: 'var(--text-muted)', marginTop: 6 }}>제품별 매출 비중 ({d.product_year}년)</div>
                  <Bars rows={d.products} label={(r) => String(r.product || '').replace(/^제품 및 상품\s*/, '')} value={(r) => r.pct} /></>)}
                {d.geography?.overseas_pct != null && <div style={{ fontSize: '12px', marginTop: 6 }}>해외 매출 비중 {fmtNum(d.geography.overseas_pct, 1)}% ({d.geography.year}년)</div>}
                {d.dividend?.dps != null && <div style={{ fontSize: '12px' }}>배당 주당 {fmtNum(d.dividend.dps, 0)}원 · 배당성향 {fmtNum(d.dividend.payout_pct, 1)}% ({d.dividend.year}년)</div>}
              </div>
            )}
            {kr && d.segment_note && !(d.products?.length > 0) && <div style={{ fontSize: '11.5px', color: 'var(--text-muted)', marginTop: 6 }}>사업부문: {d.segment_note}</div>}

            {kr && d.recent_reports?.length > 0 && (
              <div style={{ ...box, marginTop: 10 }}>
                <div style={{ fontSize: '12px', fontWeight: 700, marginBottom: 4 }}>최근 증권사 리포트 (매수 {d.consensus?.buy_count ?? '-'} · 보유 {d.consensus?.hold_count ?? '-'})</div>
                {d.recent_reports.map((r, i) => (
                  <div key={i} style={{ fontSize: '12px', padding: '3px 0', borderTop: i ? '1px solid var(--line)' : 'none' }}>
                    {r.date} · {r.firm} · {r.opinion || '-'} · 목표 {r.target ? `${fmtNum(r.target, 0)}원` : '-'} — {r.title}
                  </div>
                ))}
              </div>
            )}
            {!kr && d.analyst && (
              <div style={{ ...box, marginTop: 10, fontSize: '12.5px' }}>
                애널리스트 의견: 적극매수 {d.analyst.strongBuy ?? 0} · 매수 {d.analyst.buy ?? 0} · 보유 {d.analyst.hold ?? 0} · 매도 {(d.analyst.sell ?? 0) + (d.analyst.strongSell ?? 0)}
                {d.valuation?.system_label && <div style={{ color: 'var(--text-muted)', marginTop: 2 }}>사이트 추세 판정: {d.valuation.system_label}</div>}
              </div>
            )}

            <button onClick={openFull} style={{ marginTop: 14, width: '100%', padding: '10px', borderRadius: 10, border: 'none', cursor: 'pointer', background: 'var(--primary)', color: '#fff', fontWeight: 800, fontSize: '14px' }}>
              {d.full_page?.label} → (차트·수급·재무 전체)
            </button>
            <div style={{ fontSize: '11px', color: 'var(--text-muted)', marginTop: 6 }}>숫자는 {kr ? '국내종목 화면과 같은 API(연결 재무, 억원)' : '미국주식 화면과 같은 API'}에서 가져온다. 투자 권유가 아니다.</div>
          </>
        )}
      </div>
    </div>
  );
}


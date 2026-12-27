import React from 'react';

const STATUS_LABEL = {
  confirmed: '확정', verified: '확정', explained_exception: '설명된 예외',
  unverifiable: '검증 불가', unverified: '검증 불가', unclassified: '미분류',
  investigating: '원인 조사', cause_investigation: '원인 조사',
  '확정': '확정', '설명된 예외': '설명된 예외', '검증 불가': '검증 불가', '미분류': '미분류', '원인 조사': '원인 조사',
};
const STATUS_STYLE = {
  '확정': ['#047857', 'rgba(5,150,105,0.12)'], '설명된 예외': ['#b45309', 'rgba(217,119,6,0.13)'],
  '검증 불가': ['#b91c1c', 'rgba(220,38,38,0.1)'], '미분류': ['#64748b', 'rgba(100,116,139,0.12)'],
  '원인 조사': ['#7c3aed', 'rgba(124,58,237,0.1)'], '미제공': ['#64748b', 'rgba(100,116,139,0.08)'],
};
const evidence = (row, metric, fallback) => {
  const rawStatus = row?.[`${metric}_status`] ?? row?.status ?? row?.validation_status ?? row?.verification_status;
  const status = STATUS_LABEL[String(rawStatus || '').toLowerCase()] || STATUS_LABEL[rawStatus] || '미제공';
  const denominator = row?.[`${metric}_n`] ?? row?.[`${metric}_count`] ?? row?.n ?? row?.sample_n ?? fallback;
  return { status, denominator: denominator == null ? null : denominator };
};

export function EvidenceBadge({ row, metric, denominator, status }) {
  const item = evidence(row, metric, denominator);
  const label = status ? (STATUS_LABEL[String(status).toLowerCase()] || status) : item.status;
  const [color, background] = STATUS_STYLE[label] || STATUS_STYLE['미제공'];
  return <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.25rem', marginLeft: '0.3rem', fontSize: '0.58rem', whiteSpace: 'nowrap' }}>
    <span style={{ padding: '0.08rem 0.32rem', borderRadius: '999px', color, background, border: `1px solid ${color}55`, fontWeight: 800 }}>{label}</span>
    <span style={{ color: 'var(--text-secondary)' }}>{item.denominator == null ? '분모 미제공' : `분모 n=${Number(item.denominator).toLocaleString()}`}</span>
  </span>;
}

export function MetricValue({ row, metric, value, digits = 3, denominator, status, suffix = '' }) {
  const display = value == null || Number.isNaN(Number(value)) ? '미제공' : Number(value).toFixed(digits);
  return <span>{display}{suffix}<EvidenceBadge row={row} metric={metric} denominator={denominator} status={status} /></span>;
}

/* light-theme-codemod-2026-09-27 */
/* light-theme-codemod-pass2-2026-09-27 */
/* light-theme-codemod-pass3-2026-09-27 */
/* light-theme-codemod-pass4-2026-09-27 */
/* light-theme-codemod-pass5-2026-09-27 */
/* light-theme-codemod-pass6-2026-09-27 */
/* light-theme-codemod-pass7-2026-09-27 */
import React from 'react';
import {
  ResponsiveContainer,
  LineChart,
  ComposedChart,
  Area,
  Bar,
  Line,
  LabelList,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ReferenceLine,
} from 'recharts';

const SEMI_REF_DATES_STORAGE_KEY = 'sd_semiconductor_ref_dates';
const isRefDate = (value) => /^\d{4}-\d{2}-\d{2}$/.test(String(value || ''));

const withHistoryBreaks = (points, gaps, valueKeys) => {
  const gapByFrom = new Map((gaps || []).map(gap => [gap.from, gap]));
  const out = [];
  (points || []).forEach(point => {
    out.push(point);
    const gap = gapByFrom.get(point.date);
    if (gap) {
      out.push({date: `${gap.from}–${gap.to}`, ...Object.fromEntries(valueKeys.map(key => [key, null]))});
    }
  });
  return out;
};

const rangeDays = { '3M': 92, '1Y': 365, '2Y': 730, 'ALL': null };

const rangeHistory = (history, range) => {
  const days = rangeDays[range];
  if (!days || !history?.length) return history || [];
  const latest = new Date(history[history.length - 1].date);
  const cutoff = new Date(latest);
  cutoff.setDate(cutoff.getDate() - days);
  return history.filter(point => new Date(point.date) >= cutoff);
};

const MemoryPriceSparkline = ({ row, color, range }) => {
  const ownPoints = Number(row?.observation_count ?? row?.history_points ?? 0);
  if (ownPoints < 5) {
    return <div style={{minWidth:'220px', color:'#64748b', fontSize:'0.68rem'}}>이력 누적 중 ({ownPoints}개)</div>;
  }
  const points = rangeHistory(row?.history || [], range).filter(point => point.value != null);
  if (!points.length) return <div style={{minWidth:'220px', color:'#64748b', fontSize:'0.68rem'}}>이력 누적 중 ({ownPoints}개)</div>;
  const width = row?.representative ? 220 : 160;
  const height = row?.representative ? 56 : 40;
  const pad = {left: 2, right: 2, top: 4, bottom: row?.representative ? 15 : 3};
  const values = points.map(point => Number(point.value));
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || Math.max(Math.abs(max) * 0.02, 1);
  const x = index => pad.left + (points.length === 1 ? 0 : index * (width - pad.left - pad.right) / (points.length - 1));
  const y = value => pad.top + (max - Number(value)) * (height - pad.top - pad.bottom) / span;
  const dateGapDays = (a, b) => (new Date(b).getTime() - new Date(a).getTime()) / 86400000;
  const paths = points.slice(1).map((point, index) => {
    const previous = points[index];
    const dash = dateGapDays(previous.date, point.date) > 31 ? '5 4' : undefined;
    return <line key={`${previous.date}-${point.date}`} x1={x(index)} y1={y(previous.value)} x2={x(index + 1)} y2={y(point.value)} stroke={color} strokeWidth="2" strokeDasharray={dash} />;
  });
  return (
    <div style={{width, height, minWidth:width}} aria-label={`${row.item} 자체 관측 이력`}>
      <svg width={width} height={height} role="img" aria-label={`${row.item} 가격 추이`}>
        {paths}
        {points.map((point, index) => <circle key={`${point.date}-${index}`} cx={x(index)} cy={y(point.value)} r="2" fill={color} />)}
        {row?.representative && <>
          <text x={pad.left} y={height - 2} fontSize="8" fill="#64748b" textAnchor="start">{points[0].date}</text>
          <text x={width - pad.right} y={height - 2} fontSize="8" fill="#64748b" textAnchor="end">{points[points.length - 1].date}</text>
        </>}
      </svg>
    </div>
  );
};

const MemoryPriceTable = ({ title, rows, color }) => {
  const [range, setRange] = React.useState('1Y');
  return (
  <div style={{flex:'1 1 520px', minWidth:0, border:'1px solid rgba(100,116,139,0.2)', borderRadius:'10px', background:'rgba(255,255,255,0.8)', padding:'0.55rem'}}>
    <div style={{display:'flex', justifyContent:'space-between', alignItems:'center', gap:'0.4rem', flexWrap:'wrap'}}>
      <h4 style={{margin:'0 0 0.35rem', fontSize:'0.84rem', color:'#1e293b'}}>{title}</h4>
      <div style={{display:'flex', gap:'0.2rem', marginBottom:'0.35rem'}}>
        {Object.keys(rangeDays).map(option => <button key={option} onClick={() => setRange(option)} style={{padding:'0.16rem 0.35rem', borderRadius:'5px', border:range === option ? '1px solid #2563eb' : '1px solid rgba(100,116,139,0.3)', background:range === option ? 'rgba(37,99,235,0.12)' : '#fff', color:range === option ? '#1d4ed8' : '#475569', fontSize:'0.62rem', cursor:'pointer'}}>{option}</button>)}
      </div>
    </div>
    <div style={{overflowX:'auto'}}>
      <table style={{width:'100%', minWidth:'700px', borderCollapse:'collapse', fontSize:'0.74rem'}}>
        <thead>
          <tr>
            {['항목','최근가(USD)','등락','일중 저가–고가','가격 추이'].map(h => (
              <th key={h} style={{padding:'0.32rem 0.38rem', textAlign:h === '항목' ? 'left' : 'right', borderBottom:'1px solid rgba(100,116,139,0.25)', color:'#334155', whiteSpace:'nowrap'}}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map(row => {
            const change = row.change_pct == null ? null : Number(row.change_pct);
            const changeColor = change > 0 ? '#dc2626' : change < 0 ? '#2563eb' : '#64748b';
            const changeText = change == null ? '-' : `${change > 0 ? '▲' : change < 0 ? '▼' : '—'} ${Math.abs(change).toFixed(2)}%`;
            return (
              <tr key={`${row.market}-${row.item}`}>
                <td style={{padding:'0.35rem 0.38rem', borderBottom:'1px solid rgba(100,116,139,0.12)', fontWeight:700, color:'#1e293b'}}>{row.item}<div style={{fontSize:'0.61rem', color:'#b45309', fontWeight:500}}>{Number(row.max_gap_days || 0) > 0 ? `최장 ${row.max_gap_days}일 공백` : '공백 없음'}</div></td>
                <td style={{padding:'0.35rem 0.38rem', borderBottom:'1px solid rgba(100,116,139,0.12)', textAlign:'right', fontVariantNumeric:'tabular-nums'}}>{row.price == null ? '-' : Number(row.price).toFixed(3)}</td>
                <td style={{padding:'0.35rem 0.38rem', borderBottom:'1px solid rgba(100,116,139,0.12)', textAlign:'right', color:changeColor, fontWeight:800}}>{changeText}</td>
                <td style={{padding:'0.35rem 0.38rem', borderBottom:'1px solid rgba(100,116,139,0.12)', textAlign:'right', whiteSpace:'nowrap'}}>{row.low == null || row.high == null ? '-' : `${Number(row.low).toFixed(3)}–${Number(row.high).toFixed(3)}`}</td>
                <td style={{padding:'0.1rem 0.38rem', borderBottom:'1px solid rgba(100,116,139,0.12)'}}><MemoryPriceSparkline row={row} color={color} range={range} /></td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {!rows.length && <div style={{padding:'0.65rem', color:'#64748b'}}>아직 수집된 현물 스냅샷이 없습니다.</div>}
    </div>
  </div>
  );
};

const MemoryExportProxyCard = ({ data }) => {
  const series = [
    {label:'DRAM 수출단가', points:data?.dram_export_unit || [], color:'#2563eb'},
    {label:'반도체 수출단가', points:data?.memory_export_unit || [], color:'#059669'},
  ].filter(series => series.points.length);
  if (!series.length) return null;
  return (
    <div style={{marginTop:'0.7rem', padding:'0.55rem 0.65rem', border:'1px solid rgba(100,116,139,0.22)', borderRadius:'9px', background:'rgba(248,250,252,0.9)'}}>
      <h4 style={{margin:'0 0 0.15rem', fontSize:'0.82rem', color:'#334155'}}>반도체 수출단가 추이 (대리지표, 월간)</h4>
      <div style={{fontSize:'0.66rem', color:'#64748b', marginBottom:'0.35rem'}}>개별 메모리 품목의 현물 가격이 아니며, sparse 이력 행에는 사용하지 않습니다.</div>
      <div style={{display:'flex', gap:'0.8rem', flexWrap:'wrap'}}>
        {series.map(item => <div key={item.label} style={{display:'flex', alignItems:'center', gap:'0.35rem'}}>
          <span style={{fontSize:'0.68rem', color:'#475569', whiteSpace:'nowrap'}}>{item.label}</span>
          <div style={{width:'145px', height:'34px'}}><ResponsiveContainer width="100%" height="100%"><LineChart data={item.points}><Line dataKey="value" type="monotone" stroke={item.color} strokeWidth={2} dot={false} isAnimationActive={false} /></LineChart></ResponsiveContainer></div>
        </div>)}
      </div>
    </div>
  );
};

const MemoryPricePanel = ({ data }) => {
  const dram = data?.dram || [];
  const nand = data?.nand || [];
  const representative = [...dram, ...nand].filter(row => row.representative).sort((a, b) => (a.representative_order ?? 999) - (b.representative_order ?? 999));
  const otherDram = dram.filter(row => !row.representative);
  const otherNand = nand.filter(row => !row.representative);
  const maxGap = Math.max(0, ...[...dram, ...nand].map(row => Number(row.max_gap_days || 0)));
  return (
    <section style={{marginBottom:'0.9rem', padding:'0.75rem 0.8rem', borderRadius:'10px', background:'rgba(2,132,199,0.05)', border:'1px solid rgba(2,132,199,0.22)'}}>
      <div style={{display:'flex', justifyContent:'space-between', gap:'0.5rem', flexWrap:'wrap', alignItems:'baseline', marginBottom:'0.35rem'}}>
        <h3 style={{margin:0, fontSize:'0.95rem', color:'#0f172a'}}>메모리 가격 (DRAM / NAND)</h3>
        <span style={{fontSize:'0.68rem', color:'#475569'}}>기준일 {data?.as_of || '-'} · TrendForce DRAMeXchange spot</span>
      </div>
      <div style={{fontSize:'0.7rem', color:'#475569', lineHeight:1.5, marginBottom:'0.55rem'}}>
        {data?.note || '현물 가격은 일별 스냅샷으로 누적됩니다.'}
        {data?.history_note && <><br /><span style={{color:'#b45309'}}>※ {data.history_note}</span></>}
        {maxGap > 7 && <><br /><span style={{color:'#b45309'}}>※ 차트에 {maxGap}일 공백이 있습니다. Wayback에서 확인된 날짜만 표시합니다.</span></>}
      </div>
      <h4 style={{margin:'0.25rem 0 0.4rem', fontSize:'0.86rem', color:'#1e293b'}}>데이터센터·서버 대표 품목</h4>
      <div style={{display:'flex', gap:'0.7rem', flexWrap:'wrap'}}>
        <MemoryPriceTable title="DRAM 대표" rows={representative.filter(row => row.market === 'dram')} color="#2563eb" />
        <MemoryPriceTable title="NAND 대표" rows={representative.filter(row => row.market === 'nand')} color="#059669" />
      </div>
      <DataCenterMemoryPricePanel data={data?.datacenter} />
      {(otherDram.length || otherNand.length) > 0 && <details style={{marginTop:'0.7rem'}}>
        <summary style={{cursor:'pointer', fontWeight:800, color:'#334155', fontSize:'0.86rem'}}>기타 품목 (이력 누적 중)</summary>
        <div style={{display:'flex', gap:'0.7rem', flexWrap:'wrap', marginTop:'0.45rem'}}>
          <MemoryPriceTable title="DRAM 기타" rows={otherDram} color="#2563eb" />
          <MemoryPriceTable title="NAND 기타" rows={otherNand} color="#059669" />
        </div>
      </details>}
      <MemoryExportProxyCard data={data?.proxy} />
    </section>
  );
};

const DataCenterPriceSparkline = ({ product }) => {
  const rawPoints = (product?.series || []).map(point => ({
    date: point.date,
    observed: point.kind === 'observed' ? point.value : null,
    reported: point.kind === 'reported' ? point.value : null,
    forecast: point.kind === 'forecast' ? point.value : null,
    estimated: point.kind === 'estimated' ? point.value : null,
    estimateLow: point.kind === 'estimated' ? point.estimate_low ?? null : null,
    estimateBand: point.kind === 'estimated' && point.estimate_high != null && point.estimate_low != null
      ? point.estimate_high - point.estimate_low
      : null,
  }));
  const points = withHistoryBreaks(rawPoints, product?.history_gaps,
    ['observed', 'reported', 'forecast', 'estimated', 'estimateLow', 'estimateBand']);
  return (
    <div style={{display:'flex', flexDirection:'column', gap:'0.18rem', minWidth:'225px'}}>
      <div style={{width:'220px', height:'58px'}}>
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={points} margin={{top:3, right:3, bottom:2, left:3}}>
            <XAxis dataKey="date" hide />
            <YAxis hide domain={['auto', 'auto']} />
            <CartesianGrid vertical={false} stroke="rgba(100,116,139,0.12)" />
            <Tooltip
              formatter={(value, name) => [value == null ? '-' : Number(value).toFixed(2), name]}
              labelFormatter={label => label}
            />
            <Area dataKey="estimateLow" stackId="estimateBand" stroke="none" fill="transparent" isAnimationActive={false} legendType="none" />
            <Area dataKey="estimateBand" stackId="estimateBand" stroke="none" fill="rgba(124,58,237,0.18)" isAnimationActive={false} legendType="none" />
            <Line dataKey="observed" name="observed" type="monotone" stroke="#2563eb" strokeWidth={2} dot={false} connectNulls={false} isAnimationActive={false} />
            <Line dataKey="reported" name="reported" type="monotone" stroke="transparent" strokeWidth={0} dot={{r:3, fill:'#d97706', stroke:'#fff', strokeWidth:1}} connectNulls={false} isAnimationActive={false} />
            <Line dataKey="forecast" name="forecast" type="monotone" stroke="#d97706" strokeWidth={1.5} strokeDasharray="3 3" dot={{r:3, fill:'#d97706', stroke:'#fff', strokeWidth:1}} connectNulls={false} isAnimationActive={false} />
            <Line dataKey="estimated" name="estimate" type="monotone" stroke="#7c3aed" strokeWidth={2} strokeDasharray="5 4" dot={false} connectNulls={false} isAnimationActive={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <div style={{display:'flex', gap:'0.45rem', fontSize:'0.61rem', color:'#475569', whiteSpace:'nowrap'}}>
        <span><i style={{display:'inline-block', width:'17px', borderTop:'2px solid #2563eb', marginRight:'3px', verticalAlign:'middle'}} />observed</span>
        <span><i style={{display:'inline-block', width:'7px', height:'7px', borderRadius:'50%', background:'#d97706', marginRight:'3px', verticalAlign:'middle'}} />reported</span>
        <span><i style={{display:'inline-block', width:'17px', borderTop:'2px dotted #d97706', marginRight:'3px', verticalAlign:'middle'}} />forecast</span>
        <span><i style={{display:'inline-block', width:'17px', borderTop:'2px dashed #7c3aed', marginRight:'3px', verticalAlign:'middle'}} />estimate</span>
      </div>
    </div>
  );
};

const DataCenterPriceTable = ({ products }) => (
  <div style={{marginTop:'0.75rem', border:'1px solid rgba(124,58,237,0.22)', borderRadius:'10px', background:'rgba(255,255,255,0.82)', padding:'0.55rem'}}>
    <div style={{display:'flex', justifyContent:'space-between', gap:'0.5rem', flexWrap:'wrap', alignItems:'baseline'}}>
      <h4 style={{margin:'0 0 0.18rem', fontSize:'0.86rem', color:'#1e293b'}}>데이터센터 대표 제품</h4>
      <span style={{fontSize:'0.64rem', color:'#64748b'}}>관측 이력 + 검증된 보고값/전망 + 제한된 추정</span>
    </div>
    <div style={{overflowX:'auto'}}>
      <table style={{width:'100%', minWidth:'900px', borderCollapse:'collapse', fontSize:'0.74rem'}}>
        <thead><tr>{['제품','최근가','변화','가격 추이','자료/주의'].map((h, i) => <th key={h} style={{padding:'0.32rem 0.38rem', textAlign:i === 0 || i === 4 ? 'left' : 'right', borderBottom:'1px solid rgba(100,116,139,0.25)', color:'#334155', whiteSpace:'nowrap'}}>{h}</th>)}</tr></thead>
        <tbody>
          {(products || []).map(product => {
            const change = product.change_pct == null ? null : Number(product.change_pct);
            const changeColor = change > 0 ? '#dc2626' : change < 0 ? '#2563eb' : '#64748b';
            const latestKind = product.latest_kind === 'observed' ? 'observed' : product.latest_kind === 'reported' ? 'reported' : product.latest_kind === 'forecast' ? 'forecast' : '-';
            const latestKindLabel = product.latest_kind === 'observed' ? '관측값' : product.latest_kind === 'reported' || product.latest_kind === 'settled' ? '보고값' : latestKind;
            const quarterLabel = (date) => {
              if (!date) return '-';
              const match = String(date).match(/^(\d{4})-(\d{2})/);
              if (!match) return date;
              return `${match[1].slice(2)}Q${Math.ceil(Number(match[2]) / 3)}`;
            };
            return (
              <tr key={product.product}>
                <td style={{padding:'0.4rem 0.38rem', borderBottom:'1px solid rgba(100,116,139,0.12)', fontWeight:800, color:'#1e293b'}}>
                  {product.label}<div style={{fontSize:'0.61rem', color:'#64748b', fontWeight:500}}>{product.unit} · {latestKindLabel}{product.latest_date ? ` · ${product.latest_date}` : ''}</div>
                </td>
                <td style={{padding:'0.4rem 0.38rem', borderBottom:'1px solid rgba(100,116,139,0.12)', textAlign:'right', fontVariantNumeric:'tabular-nums'}}>{product.latest == null ? '-' : Number(product.latest).toLocaleString('en-US', {maximumFractionDigits:3})}</td>
                <td style={{padding:'0.4rem 0.38rem', borderBottom:'1px solid rgba(100,116,139,0.12)', textAlign:'right', color:changeColor, fontWeight:800}}>
                  <div>{change == null ? '-' : `${change > 0 ? '▲' : change < 0 ? '▼' : '—'} ${Math.abs(change).toFixed(2)}%`}</div>
                  {(product.forecasts || []).map(forecast => <div key={`${forecast.date}-${forecast.value}`} style={{fontSize:'0.62rem', color:'#b45309', fontWeight:500, whiteSpace:'nowrap'}}>전망 {quarterLabel(forecast.date)}: ≈{Number(forecast.value).toLocaleString('en-US')} (출처: {forecast.source_name || '-'})</div>)}
                </td>
                <td style={{padding:'0.18rem 0.38rem', borderBottom:'1px solid rgba(100,116,139,0.12)'}}><DataCenterPriceSparkline product={product} /></td>
                <td style={{padding:'0.4rem 0.38rem', borderBottom:'1px solid rgba(100,116,139,0.12)', color:'#475569', maxWidth:'330px', whiteSpace:'normal', lineHeight:1.35}}>
                  <div>{(product.source_links || []).map((source, index) => <React.Fragment key={source.url}>{index > 0 && ' · '}<a href={source.url} target="_blank" rel="noreferrer">{source.name}</a></React.Fragment>)}</div>
                  {!product.source_links?.length && <div>{product.source_caption}</div>}
                  {product.conflict_note && <div style={{color:'#b45309', marginTop:'0.12rem'}}>⚠ {product.conflict_note}</div>}
                  <div style={{color:'#b45309', marginTop:'0.12rem'}}>{product.sparse_history ? `sparse history · ${product.history_gap_count} gap${product.history_gap_count === 1 ? '' : 's'}` : (product.history_note || product.estimate_note)}</div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {!(products || []).length && <div style={{padding:'0.65rem', color:'#64748b'}}>Wayback 관측값 또는 reference seed 대기 중입니다.</div>}
    </div>
  </div>
);

const DataCenterMemoryPricePanel = ({ data }) => (
  <section style={{marginBottom:'0.9rem', padding:'0.75rem 0.8rem', borderRadius:'10px', background:'rgba(124,58,237,0.045)', border:'1px solid rgba(124,58,237,0.22)'}}>
    <div style={{display:'flex', justifyContent:'space-between', gap:'0.5rem', flexWrap:'wrap', alignItems:'baseline'}}>
      <h3 style={{margin:0, fontSize:'0.95rem', color:'#0f172a'}}>데이터센터 메모리 가격 추이</h3>
      <span style={{fontSize:'0.68rem', color:'#475569'}}>기준일 {data?.as_of || '-'} · {data?.note || 'TrendForce / Wayback'}</span>
    </div>
    <div style={{fontSize:'0.7rem', color:'#475569', lineHeight:1.5, marginTop:'0.3rem'}}>
        observed는 원문 스냅샷, reported는 출처 검증 보고값, forecast는 출처가 있는 전망, estimate는 보고값 사이 보간 또는 출처가 명시된 forecast band입니다. 서버 DDR5 RDIMM 64GB 계약가는 2025년 4분기 출처가 서로 달라 $450와 약 $719 수준이 충돌합니다. NAND는 enterprise SSD 무료 시계열이 없어 TLC wafer proxy로 표시합니다.
    </div>
    <DataCenterPriceTable products={data?.products || []} />
  </section>
);

const SemiconductorView = React.memo(() => {
  const [data, setData]       = React.useState(null);
  const [memoryPrices, setMemoryPrices] = React.useState(null);
  const [loading, setLoading] = React.useState(true);
  const [sortKey, setSortKey] = React.useState('sort_order');
  const [sortDir, setSortDir] = React.useState('asc');
  const [filterLv1, setFilterLv1] = React.useState('ALL');
  const [search, setSearch]   = React.useState('');
  const _cy = new Date().getFullYear();
  const defaultRefDates = React.useMemo(() => [`${_cy}-01-02`, `${_cy - 1}-08-01`, `${_cy - 1}-04-02`], [_cy]);
  const initialRefDates = React.useMemo(() => {
    if (typeof window === 'undefined') return defaultRefDates;
    try {
      const url = new URL(window.location.href);
      const urlDates = [1, 2, 3].map((idx) => url.searchParams.get(`semi_ref${idx}`));
      if (urlDates.every(isRefDate)) return urlDates;
      const saved = JSON.parse(window.localStorage.getItem(SEMI_REF_DATES_STORAGE_KEY) || '[]');
      return Array.isArray(saved) && saved.length === 3 && saved.every(isRefDate)
        ? saved
        : defaultRefDates;
    } catch {
      return defaultRefDates;
    }
  }, [defaultRefDates]);
  const [ref1, setRef1] = React.useState(() => initialRefDates[0] || defaultRefDates[0]);
  const [ref2, setRef2] = React.useState(() => initialRefDates[1] || defaultRefDates[1]);
  const [ref3, setRef3] = React.useState(() => initialRefDates[2] || defaultRefDates[2]);
  const [tab, setTab] = React.useState('lights'); // lights | megatrend | details | summary | performance
  const [megatrend, setMegatrend] = React.useState(null);
  const [megatrendLoading, setMegatrendLoading] = React.useState(false);
  const [sumStart, setSumStart] = React.useState(`${_cy - 1}-04-02`);
  const [sumEnd, setSumEnd] = React.useState('');
  const [summary, setSummary] = React.useState(null);
  const [summaryError, setSummaryError] = React.useState('');
  const [annualRows, setAnnualRows] = React.useState([]);
  const [quarterRows, setQuarterRows] = React.useState([]);
  const [finLoading, setFinLoading] = React.useState(false);
  const [finDetail, setFinDetail] = React.useState(null);
  const [pickedCategory, setPickedCategory] = React.useState('');
  const [pickedCode, setPickedCode] = React.useState('');
  const [histData, setHistData] = React.useState(null);
  const [histTab, setHistTab] = React.useState('annual');
  const histTableRef = React.useRef(null);
  const loadDebounceRef = React.useRef(null);
  const saveRefDates = React.useCallback((dates) => {
    if (typeof window === 'undefined' || !Array.isArray(dates) || !dates.every(isRefDate)) return;
    try {
      window.localStorage.setItem(SEMI_REF_DATES_STORAGE_KEY, JSON.stringify(dates));
      const url = new URL(window.location.href);
      dates.forEach((date, idx) => url.searchParams.set(`semi_ref${idx + 1}`, date));
      window.history.replaceState(null, '', `${url.pathname}${url.search}${url.hash}`);
    } catch { /* 의도적으로 무시 */ }
  }, []);

  const loadData = React.useCallback((r1, r2, r3) => {
    setLoading(true);
    const params = new URLSearchParams({ ref1: r1, ref2: r2, ref3: r3 });
    fetch(`/api/market-radar/semiconductor/valuestream?${params.toString()}`, { cache: 'no-store' })
      .then(r => r.json())
      .then(d => {
        setData(d);
        if (Array.isArray(d?.ref_dates) && d.ref_dates.length === 3) {
          const nextRefs = [d.ref_dates[0] || r1, d.ref_dates[1] || r2, d.ref_dates[2] || r3];
          setRef1(nextRefs[0]);
          setRef2(nextRefs[1]);
          setRef3(nextRefs[2]);
          saveRefDates(nextRefs);
        } else {
          saveRefDates([r1, r2, r3]);
        }
        setLoading(false);
      })
      .catch(() => setLoading(false));
  }, [saveRefDates]);

  React.useEffect(() => {
    saveRefDates([ref1, ref2, ref3]);
  }, [ref1, ref2, ref3, saveRefDates]);

  React.useEffect(() => {
    loadData(ref1, ref2, ref3);
    // 기준일 input은 입력 중 자동 새로고침하지 않고, 적용 버튼에서만 재조회한다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loadData]);

  const applyRefDates = React.useCallback(() => {
    if (loadDebounceRef.current) clearTimeout(loadDebounceRef.current);
    loadData(ref1, ref2, ref3);
  }, [loadData, ref1, ref2, ref3]);

  React.useEffect(() => {
    fetch('/api/semiconductor/memory-prices')
      .then(r => r.ok ? r.json() : null)
      .then(setMemoryPrices)
      .catch(() => setMemoryPrices(null));
  }, []);

  React.useEffect(() => {
    if (tab !== 'megatrend' || megatrend) return;
    setMegatrendLoading(true);
    fetch('/api/market-radar/semiconductor/megatrend', { cache: 'no-store' })
      .then(r => r.json())
      .then(d => { setMegatrend(d); setMegatrendLoading(false); })
      .catch(() => setMegatrendLoading(false));
  }, [tab, megatrend]);

  const loadSummary = React.useCallback(() => {
    setSummaryError('');
    const params = new URLSearchParams();
    if (sumStart) params.set('start_date', sumStart);
    if (sumEnd) params.set('end_date', sumEnd);
    fetch(`/api/market-radar/semiconductor/summary?${params.toString()}`)
      .then(r => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then(d => {
        setSummary(d);
        if (!sumEnd && d?.end_date) setSumEnd(d.end_date);
      })
      .catch(() => {
        setSummaryError('종합현황 데이터를 불러오지 못했습니다. 잠시 후 다시 시도해주세요.');
        setSummary({ rows: [], summary: null });
      });
  }, [sumStart, sumEnd]);

  React.useEffect(() => {
    if (tab === 'summary') loadSummary();
  }, [tab, loadSummary]);

  React.useEffect(() => {
    if (tab !== 'performance') return;
    if (annualRows.length || quarterRows.length) return;
    setFinLoading(true);
    Promise.allSettled([
      fetch('/api/market-radar/semiconductor/financials?type=annual').then(r => r.ok ? r.json() : []),
      fetch('/api/market-radar/semiconductor/financials?type=quarterly').then(r => r.ok ? r.json() : []),
    ]).then(([a, q]) => {
      setAnnualRows(Array.isArray(a.value) ? a.value : []);
      setQuarterRows(Array.isArray(q.value) ? q.value : []);
    }).finally(() => setFinLoading(false));
  }, [tab, annualRows.length, quarterRows.length]);

  const refDates = data?.ref_dates || [];
  const rows     = data?.rows || [];

  const categoryList = React.useMemo(() => {
    const s = new Set(rows.map(r => r.lv1).filter(Boolean));
    return Array.from(s);
  }, [rows]);
  React.useEffect(() => {
    if (!categoryList.length) return;
    if (!pickedCategory || !categoryList.includes(pickedCategory)) {
      setPickedCategory(categoryList[0]);
    }
  }, [categoryList, pickedCategory]);

  const categoryStocks = React.useMemo(
    () => rows.filter(r => (r.lv1 || '') === pickedCategory),
    [rows, pickedCategory],
  );
  React.useEffect(() => {
    if (!categoryStocks.length) return;
    const exists = categoryStocks.some(r => r.stock_code === pickedCode);
    if (!pickedCode || !exists) setPickedCode(categoryStocks[0].stock_code);
  }, [categoryStocks, pickedCode]);
  const pickedRow = React.useMemo(
    () => categoryStocks.find(r => r.stock_code === pickedCode) || null,
    [categoryStocks, pickedCode],
  );

  // financial-detail + financial-history 병렬 패치
  React.useEffect(() => {
    if (!pickedCode) { setFinDetail(null); setHistData(null); return; }
    const sc = encodeURIComponent(pickedCode);
    Promise.allSettled([
      fetch(`/api/market-radar/semiconductor/financial-detail?stock_code=${sc}`).then(r => r.ok ? r.json() : null),
      fetch(`/api/market-radar/semiconductor/financial-history?stock_code=${sc}`).then(r => r.ok ? r.json() : null),
    ]).then(([det, hist]) => {
      const d = det.value;
      const h = hist.value;
      setFinDetail(d?.ok ? d : null);
      setHistData(h?.ok ? h : null);
    });
  }, [pickedCode]);

  // 재무이력표: 데이터/탭 변경 시 스크롤을 오른쪽 끝(최신)으로
  React.useEffect(() => {
    if (histTableRef.current) {
      histTableRef.current.scrollLeft = histTableRef.current.scrollWidth;
    }
  }, [histData, histTab]);

  // LV1 카테고리 목록
  const lv1List = React.useMemo(() => {
    const s = new Set(rows.map(r => r.lv1).filter(Boolean));
    return ['ALL', ...Array.from(s)];
  }, [rows]);

  // 정렬 핸들러
  const handleSort = (key) => {
    if (sortKey === key) setSortDir(d => d === 'asc' ? 'desc' : 'asc');
    else { setSortKey(key); setSortDir('asc'); }
  };
  const sortInd = (key) => sortKey === key ? (sortDir === 'asc' ? ' ↑' : ' ↓') : '';

  // 필터 + 정렬
  const sortedRows = React.useMemo(() => {
    let filtered = rows;
    if (filterLv1 !== 'ALL') filtered = filtered.filter(r => r.lv1 === filterLv1);
    if (search.trim())       filtered = filtered.filter(r =>
      (r.company_name||'').includes(search) || (r.lv1||'').includes(search) ||
      (r.main_business||'').includes(search)
    );
    return [...filtered].sort((a, b) => {
      let va = a[sortKey], vb = b[sortKey];
      if (sortKey.startsWith('__ref_')) {
        const rd = sortKey.replace('__ref_', '');
        va = a?.ref_chgs?.[rd];
        vb = b?.ref_chgs?.[rd];
      }
      if (va == null && vb == null) return 0;
      if (va == null) return 1;
      if (vb == null) return -1;
      const res = typeof va === 'string' ? va.localeCompare(vb) : va - vb;
      return sortDir === 'asc' ? res : -res;
    });
  }, [rows, filterLv1, search, sortKey, sortDir]);

  // 색상 헬퍼
  const chgColor = (v) => v == null ? '#888' : v > 0 ? '#dc2626' : v < 0 ? '#2563eb' : '#888';
  const fmtPct = (v) => v == null ? '-' : (v > 0 ? '+' : '') + Math.round(v).toLocaleString('ko-KR') + '%';
  const fmtPrc = (v) => v == null ? '-' : Math.round(v).toLocaleString('ko-KR');
  const fmtMkt = (v) => v == null ? '-' : (v >= 10000 ? Math.round(v/10000).toLocaleString('ko-KR')+'조' : Math.round(v).toLocaleString('ko-KR')+'억');
  const fmtEok = (v) => v == null ? '-' : Math.round(v).toLocaleString('ko-KR') + '억';
  const fmt1 = (v) => v == null ? '-' : Number(v).toLocaleString('ko-KR', {minimumFractionDigits:1, maximumFractionDigits:1});
  const perfBadge = (v) => {
    const out = v === 'outperform';
    return (
      <span style={{
        display:'inline-block', padding:'2px 8px', borderRadius:'999px',
        border:`1px solid ${out ? 'rgba(5,150,105,0.5)' : 'rgba(220,38,38,0.5)'}`,
        background: out ? 'rgba(5,150,105,0.15)' : 'rgba(220,38,38,0.15)',
        color: out ? '#047857' : '#dc2626', fontWeight:700, fontSize:'0.72rem'
      }}>
        {out ? '🟢 아웃퍼폼' : '🔴 언더퍼폼'}
      </span>
    );
  };

  const formatRefLabel = (d) => {
    const [y, m, day] = (d || '').split('-');
    if (!y || !m || !day) return `${d || ''} 대비`;
    return `'${y.slice(2)}.${m}.${day}일 대비`;
  };

  const groupMeta = React.useMemo(() => {
    const meta = [];
    let i = 0;
    while (i < sortedRows.length) {
      const lv1 = sortedRows[i].lv1 || '-';
      let j = i + 1;
      while (j < sortedRows.length && (sortedRows[j].lv1 || '-') === lv1) j++;
      meta.push({ start: i, end: j - 1, rowSpan: j - i, lv1 });
      i = j;
    }
    const firstIndexMap = new Map();
    meta.forEach(g => firstIndexMap.set(g.start, g));
    return { firstIndexMap };
  }, [sortedRows]);

  // 카테고리별 신호등 현황 — 2026-07-19 신규(사용자 지시: "일일이 보지 않으면 안 보이는" 카테고리
  // 단위 등락 다이버전스를 자동으로 요약). refDates[0]이 가장 최근 기준일(단기 등락).
  const categoryLights = React.useMemo(() => {
    if (!rows.length || !refDates.length) return { cats: [], overallAvg: {} };
    const overallAvg = {};
    refDates.forEach(rd => {
      const vals = rows.map(r => r.ref_chgs?.[rd]).filter(v => v != null);
      overallAvg[rd] = vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null;
    });
    const byCat = {};
    rows.forEach(r => {
      const cat = r.lv1 || '기타';
      if (!byCat[cat]) byCat[cat] = { count: 0, refs: {}, names: [] };
      byCat[cat].count += 1;
      byCat[cat].names.push({ name: r.company_name, chg: r.ref_chgs?.[refDates[0]] });
      refDates.forEach(rd => {
        const v = r.ref_chgs?.[rd];
        if (v != null) {
          (byCat[cat].refs[rd] || (byCat[cat].refs[rd] = [])).push(v);
        }
      });
    });
    const cats = Object.entries(byCat).map(([cat, v]) => {
      const avgByRef = {};
      refDates.forEach(rd => {
        const arr = v.refs[rd] || [];
        avgByRef[rd] = arr.length ? arr.reduce((a, b) => a + b, 0) / arr.length : null;
      });
      const primary = avgByRef[refDates[0]];
      const overall = overallAvg[refDates[0]];
      // 신호등: 카테고리 평균 등락 기준(초록=상승/노랑=보합/빨강=하락)
      const light = primary == null ? '⚪' : primary >= 5 ? '🟢' : primary <= -5 ? '🔴' : '🟡';
      // 다이버전스: 시장 전체와 방향이 반대이면서 격차가 15%p 이상
      const diverging = primary != null && overall != null &&
        Math.sign(primary) !== 0 && Math.sign(overall) !== 0 &&
        Math.sign(primary) !== Math.sign(overall) && Math.abs(primary - overall) >= 15;
      const topMover = v.names.filter(n => n.chg != null).sort((a, b) => (b.chg || 0) - (a.chg || 0))[0];
      return { category: cat, count: v.count, avgByRef, light, diverging, topMover };
    });
    cats.sort((a, b) => (b.avgByRef[refDates[0]] ?? -999) - (a.avgByRef[refDates[0]] ?? -999));
    return { cats, overallAvg };
  }, [rows, refDates]);

  const thSt = {
    padding: '0.55rem 0.6rem', textAlign: 'right',
    color: '#0e7490', fontWeight: 800, fontSize: '0.74rem',
    background: '#f4f6fb',
    backgroundImage: 'linear-gradient(180deg, #1e3a5f 0%, #f4f6fb 100%)',
    borderBottom: '2px solid rgba(34,211,238,0.72)',
    borderTop: '1px solid rgba(125,211,252,0.18)',
    boxShadow: '0 6px 14px rgba(0,0,0,0.32)',
    whiteSpace: 'nowrap', cursor: 'pointer', userSelect: 'none',
    position: 'sticky', top: 0, zIndex: 120,
    backgroundClip: 'padding-box',
  };
  const tdSt = {
    padding: '0.38rem 0.6rem', fontSize: '0.78rem',
    borderBottom: '1px solid rgba(15,23,42,0.2)',
    color: 'rgba(15,23,42,0.88)',
    whiteSpace: 'nowrap',
  };

  // LV1 그룹 색상
  const LV1_COLORS = {
    '종합': '#4f46e5', '제조': '#8b5cf6', '설계': '#7c3aed', '공정설계': '#9333ea',
    '클린룸': '#0891b2', '전공정 장비': '#0284c7', '전공정 원료/소재': '#0284c7',
    '전공정 부품': '#0284c7', 'OSAT': '#b45309', '기판': '#b45309',
    '후공정 장비': '#047857', '후공정 소재/부품': '#047857',
    'EDS Test 부품': '#dc2626', '테스트소켓': '#b91c1c',
    '반도체+로봇(이송)': '#c2410c', 'EMS': '#c2410c',
    '반도체 유동': '#65a30d', '기타': '#d1d5db', '확인중': '#374151',
  };

  const parsePeriodOrder = (label, quarterly = false) => {
    if (!label) return -1;
    if (!quarterly) {
      const y = Number(String(label).replace(/[^\d]/g, ''));
      return Number.isFinite(y) ? y : -1;
    }
    const m = String(label).match(/(\d+)\.(\d)Q/i);
    if (!m) return -1;
    return Number(m[1]) * 10 + Number(m[2]);
  };
  const buildSeries = (finRows, stockName, quarterly = false) => {
    const rev = finRows.find(r => r.name === stockName && r.type === 'revenue');
    const prof = finRows.find(r => r.name === stockName && r.type === 'profit');
    const keys = Array.from(new Set([
      ...Object.keys(rev?.data || {}),
      ...Object.keys(prof?.data || {}),
    ])).sort((a, b) => parsePeriodOrder(a, quarterly) - parsePeriodOrder(b, quarterly));
    return keys.map(k => ({
      period: k,
      revenue: rev?.data?.[k] ?? null,
      profit: prof?.data?.[k] ?? null,
    })).filter(r => r.revenue != null || r.profit != null);
  };
  const annualSeries = React.useMemo(() => {
    const base = pickedRow ? buildSeries(annualRows, pickedRow.company_name, false) : [];
    return base.map(r => ({
      ...r,
      margin_pct: (r.revenue != null && r.revenue !== 0 && r.profit != null) ? Number((r.profit / r.revenue * 100).toFixed(1)) : null,
    }));
  }, [annualRows, pickedRow]);
  const quarterSeries = React.useMemo(() => {
    const base = pickedRow ? buildSeries(quarterRows, pickedRow.company_name, true) : [];
    return base.map(r => ({
      ...r,
      margin_pct: (r.revenue != null && r.revenue !== 0 && r.profit != null) ? Number((r.profit / r.revenue * 100).toFixed(1)) : null,
    }));
  }, [quarterRows, pickedRow]);
  const latestAnnual = annualSeries.length ? annualSeries[annualSeries.length - 1] : null;
  const quarterSeriesSimple = React.useMemo(() => quarterSeries.slice(-12), [quarterSeries]);
  const latestQuarter = quarterSeriesSimple.length ? quarterSeriesSimple[quarterSeriesSimple.length - 1] : null;

  // 연간/분기 차트 도메인 — 두 축의 0을 같은 수직 위치로 정렬
  const _calcChartDomains = (series) => {
    if (!series.length) return null;
    const maxRev = Math.max(...series.map(r => r.revenue || 0), 1);
    const margins = series.map(r => r.margin_pct).filter(v => v != null && isFinite(v));
    if (!margins.length) return null;
    const opmMin = Math.min(...margins) - 5;
    const opmMax = Math.max(Math.max(...margins) + 5, 5);
    const leftMin = opmMin < 0 && opmMax > 0
      ? -(maxRev * Math.abs(opmMin) / opmMax)
      : 0;
    return { leftMin: Math.floor(leftMin), leftMax: Math.ceil(maxRev * 1.1), opmMin: Math.floor(opmMin), opmMax: Math.ceil(opmMax) };
  };
  const annualChartDomains  = React.useMemo(() => _calcChartDomains(annualSeries),      [annualSeries]);
  const quarterChartDomains = React.useMemo(() => _calcChartDomains(quarterSeriesSimple), [quarterSeriesSimple]);
  const summaryView = React.useMemo(() => {
    if (summary?.rows?.length || summary?.summary) return summary;
    if (!rows.length) return { rows: [], summary: null };
    const startKey = refDates.find(d => d === sumStart) || refDates[0];
    const by = new Map();
    rows.forEach(r => {
      const key = r.lv1 || '기타';
      if (!by.has(key)) by.set(key, { sector:key, stock_count:0, up_count:0, psr_sum:0, psr_n:0, chg_sum:0, chg_n:0 });
      const g = by.get(key);
      g.stock_count += 1;
      if ((r.day_change_pct || 0) > 0) g.up_count += 1;
      if (r.psr != null) { g.psr_sum += Number(r.psr); g.psr_n += 1; }
      const c = r.ref_chgs?.[startKey];
      if (c != null) { g.chg_sum += Number(c); g.chg_n += 1; }
    });
    const outRows = Array.from(by.values()).map((g, i) => ({
      no: i + 1,
      sector: g.sector,
      avg_change_pct: g.chg_n ? Math.round((g.chg_sum / g.chg_n) * 100) / 100 : null,
      stock_count: g.stock_count,
      up_count: g.up_count,
      up_ratio_pct: g.stock_count ? Math.round((g.up_count / g.stock_count) * 1000) / 10 : 0,
      avg_psr: g.psr_n ? Math.round((g.psr_sum / g.psr_n) * 100) / 100 : null,
      vs_kospi: 'underperform',
      vs_nasdaq: 'underperform',
    }));
    const total = outRows.reduce((a, r) => ({
      stock_count: a.stock_count + (r.stock_count || 0),
      up_count: a.up_count + (r.up_count || 0),
      avg_change_sum: a.avg_change_sum + ((r.avg_change_pct || 0) * (r.stock_count || 0)),
      avg_psr_sum: a.avg_psr_sum + ((r.avg_psr || 0) * (r.stock_count || 0)),
    }), { stock_count:0, up_count:0, avg_change_sum:0, avg_psr_sum:0 });
    return {
      summary: {
        avg_change_pct: total.stock_count ? Math.round((total.avg_change_sum / total.stock_count) * 100) / 100 : null,
        stock_count: total.stock_count,
        up_count: total.up_count,
        up_ratio_pct: total.stock_count ? Math.round((total.up_count / total.stock_count) * 1000) / 10 : 0,
        avg_psr: total.stock_count ? Math.round((total.avg_psr_sum / total.stock_count) * 100) / 100 : null,
        vs_kospi: 'underperform',
        vs_nasdaq: 'underperform',
      },
      rows: outRows,
      kospi_change_pct: null,
      nasdaq_change_pct: null,
    };
  }, [summary, rows, refDates, sumStart]);

  // 종합현황 표시값: 오늘 기준(전일 대비) 섹터 평균 변동률/상승종목수
  const summaryDisplay = React.useMemo(() => {
    const by = new Map();
    rows.forEach(r => {
      const key = r.lv1 || '기타';
      if (!by.has(key)) by.set(key, {
        sector: key, stock_count: 0, up_count: 0, day_sum: 0, day_n: 0,
        psr_sum: 0, psr_n: 0, pbr_sum: 0, pbr_n: 0, per_sum: 0, per_n: 0,
      });
      const g = by.get(key);
      g.stock_count += 1;
      const day = r.day_change_pct;
      if (day != null) {
        g.day_sum += Number(day);
        g.day_n += 1;
        if (Number(day) > 0) g.up_count += 1;
      }
      if (r.psr != null) {
        g.psr_sum += Number(r.psr);
        g.psr_n += 1;
      }
      if (r.pbr != null) {
        g.pbr_sum += Number(r.pbr);
        g.pbr_n += 1;
      }
      if (r.per != null) {
        g.per_sum += Number(r.per);
        g.per_n += 1;
      }
    });
    const rowsToday = Array.from(by.values()).map((g, i) => {
      const apiRow = (summaryView?.rows || []).find(x => x.sector === g.sector);
      return {
        no: i + 1,
        sector: g.sector,
        avg_change_pct: g.day_n ? Number((g.day_sum / g.day_n).toFixed(2)) : null,
        stock_count: g.stock_count,
        up_count: g.up_count,
        up_ratio_pct: g.stock_count ? Number(((g.up_count / g.stock_count) * 100).toFixed(1)) : 0,
        avg_psr: g.psr_n ? Number((g.psr_sum / g.psr_n).toFixed(1)) : null,
        avg_pbr: g.pbr_n ? Number((g.pbr_sum / g.pbr_n).toFixed(1)) : null,
        avg_per: g.per_n ? Number((g.per_sum / g.per_n).toFixed(1)) : null,
        vs_kospi: apiRow?.vs_kospi || 'underperform',
        vs_nasdaq: apiRow?.vs_nasdaq || 'underperform',
      };
    }).sort((a,b)=>a.sector.localeCompare(b.sector,'ko'));

    const total = rowsToday.reduce((a, r) => ({
      stock_count: a.stock_count + r.stock_count,
      up_count: a.up_count + r.up_count,
      day_sum: a.day_sum + ((r.avg_change_pct || 0) * r.stock_count),
      psr_sum: a.psr_sum + ((r.avg_psr || 0) * r.stock_count),
      pbr_sum: a.pbr_sum + ((r.avg_pbr || 0) * r.stock_count),
      per_sum: a.per_sum + ((r.avg_per || 0) * r.stock_count),
    }), {stock_count:0, up_count:0, day_sum:0, psr_sum:0, pbr_sum:0, per_sum:0});

    return {
      summary: {
        avg_change_pct: total.stock_count ? Number((total.day_sum / total.stock_count).toFixed(2)) : null,
        stock_count: total.stock_count,
        up_count: total.up_count,
        up_ratio_pct: total.stock_count ? Number(((total.up_count / total.stock_count) * 100).toFixed(1)) : 0,
        avg_psr: total.stock_count ? Number((total.psr_sum / total.stock_count).toFixed(1)) : null,
        avg_pbr: total.stock_count ? Number((total.pbr_sum / total.stock_count).toFixed(1)) : null,
        avg_per: total.stock_count ? Number((total.per_sum / total.stock_count).toFixed(1)) : null,
        vs_kospi: summaryView?.summary?.vs_kospi || 'underperform',
        vs_nasdaq: summaryView?.summary?.vs_nasdaq || 'underperform',
      },
      rows: rowsToday,
      kospi_change_pct: summaryView?.kospi_change_pct ?? null,
      nasdaq_change_pct: summaryView?.nasdaq_change_pct ?? null,
    };
  }, [rows, summaryView]);

  return (
    <div style={{padding: '0 0.2rem'}}>
      {/* 헤더 */}
      <div style={{
        position: 'sticky', top: 0, zIndex: 40,
        background: 'rgba(255,255,255,0.97)', backdropFilter: 'blur(14px)',
        padding: '0.6rem 0.2rem 0.5rem', marginBottom: '0',
        borderBottom: '1px solid rgba(37,99,235,0.18)',
      }}>
        <div style={{display:'flex', alignItems:'center', gap:'0.8rem', flexWrap:'wrap'}}>
          <h2 style={{margin:0, fontSize:'1rem', fontWeight:700, color:'var(--text-primary)'}}>
            🔬 반도체 밸류스트림 전종목
          </h2>
          <button onClick={() => setTab('lights')} style={{padding:'4px 10px', borderRadius:'8px', border: tab==='lights'?'1px solid #0891b2':'1px solid rgba(100,116,139,0.35)', background: tab==='lights'?'rgba(34,211,238,0.14)':'rgba(15,23,42,0.04)', color: tab==='lights'?'#0891b2':'#1e293b', fontWeight:700, cursor:'pointer'}}>🚦카테고리 신호등</button>
          <button onClick={() => setTab('megatrend')} style={{padding:'4px 10px', borderRadius:'8px', border: tab==='megatrend'?'1px solid #db2777':'1px solid rgba(100,116,139,0.35)', background: tab==='megatrend'?'rgba(244,114,182,0.14)':'rgba(15,23,42,0.04)', color: tab==='megatrend'?'#f9a8d4':'#1e293b', fontWeight:700, cursor:'pointer'}}>🚀메가트렌드 탐지</button>
          <button onClick={() => setTab('details')} style={{padding:'4px 10px', borderRadius:'8px', border: tab==='details'?'1px solid #0891b2':'1px solid rgba(100,116,139,0.35)', background: tab==='details'?'rgba(34,211,238,0.14)':'rgba(15,23,42,0.04)', color: tab==='details'?'#0891b2':'#1e293b', fontWeight:700, cursor:'pointer'}}>전종목</button>
          <button onClick={() => setTab('summary')} style={{padding:'4px 10px', borderRadius:'8px', border: tab==='summary'?'1px solid #0891b2':'1px solid rgba(100,116,139,0.35)', background: tab==='summary'?'rgba(34,211,238,0.14)':'rgba(15,23,42,0.04)', color: tab==='summary'?'#0891b2':'#1e293b', fontWeight:700, cursor:'pointer'}}>종합현황</button>
          <button onClick={() => setTab('performance')} style={{padding:'4px 10px', borderRadius:'8px', border: tab==='performance'?'1px solid #0891b2':'1px solid rgba(100,116,139,0.35)', background: tab==='performance'?'rgba(34,211,238,0.14)':'rgba(15,23,42,0.04)', color: tab==='performance'?'#0891b2':'#1e293b', fontWeight:700, cursor:'pointer'}}>종목실적</button>
          {data && tab==='details' && (
            <span style={{fontSize:'0.75rem', color:'#2563eb'}}>
              {sortedRows.length}/{rows.length}종목
            </span>
          )}
          {data?.as_of_date && tab==='details' && (
            <span style={{fontSize:'0.72rem', color:'#1e293b'}}>
              가격 기준일 {data.as_of_date}
              {data.price_basis === 'realtime'
                ? ` · 실시간 ${Number(data.realtime_price_count || 0).toLocaleString('ko-KR')}종목`
                : ' · 완전 적재일 기준'}
            </span>
          )}
          {/* 검색 */}
          <input
            value={search} onChange={e => setSearch(e.target.value)}
            placeholder="기업명 / 업종 검색..."
            style={{
              padding: '0.3rem 0.7rem', borderRadius: '6px',
              background: 'rgba(15,23,42,0.07)', border: '1px solid rgba(15,23,42,0.2)',
              color: 'var(--text-primary)', fontSize: '0.78rem', width: '160px',
            }}
          />
          {/* LV1 필터 */}
          <select
            value={filterLv1} onChange={e => setFilterLv1(e.target.value)}
            style={{
              padding:'0.28rem 0.5rem', borderRadius:'6px', fontSize:'0.74rem', cursor:'pointer',
              background:'rgba(255,255,255,0.9)', border:'1px solid rgba(15,23,42,0.2)',
              color:'#1e293b', maxWidth:'160px',
            }}
          >
            {lv1List.map(l => <option key={l} value={l}>{l === 'ALL' ? '전체 카테고리' : l}</option>)}
          </select>
        </div>
      </div>

      {loading ? (
        <div style={{padding:'3rem', textAlign:'center', color:'rgba(15,23,42,0.88)'}}>
          로딩 중...
        </div>
      ) : tab === 'lights' ? (
        <div style={{padding:'0.8rem 0.4rem'}}>
          <div style={{fontSize:'0.76rem', color:'rgba(15,23,42,0.88)', marginBottom:'0.8rem', lineHeight:1.5}}>
            🚦 각 카테고리(공정 단계)의 {refDates[0] ? formatRefLabel(refDates[0]) : ''} 평균 등락을 신호등으로 요약합니다.
            <b style={{color:'#b45309'}}> 🔥 다이버전스</b> 배지는 반도체 전체 평균(
            <span style={{color: chgColor(categoryLights.overallAvg[refDates[0]])}}>{fmtPct(categoryLights.overallAvg[refDates[0]])}</span>
            )과 반대 방향으로 15%p 이상 벌어진 카테고리 — "전체는 하락하는데 이 카테고리만 오른다" 같은 흐름을 자동으로 잡아냅니다.
          </div>
          <div style={{display:'grid', gridTemplateColumns:'repeat(auto-fill, minmax(260px, 1fr))', gap:'0.7rem'}}>
            {categoryLights.cats.map(c => (
              <div key={c.category} onClick={() => { setFilterLv1(c.category); setTab('details'); }}
                style={{
                  cursor:'pointer', padding:'0.7rem 0.8rem', borderRadius:'10px',
                  background: c.diverging ? 'rgba(217,119,6,0.08)' : 'rgba(15,23,42,0.03)',
                  border: c.diverging ? '1px solid rgba(217,119,6,0.5)' : '1px solid rgba(15,23,42,0.08)',
                }}>
                <div style={{display:'flex', alignItems:'center', justifyContent:'space-between', marginBottom:'0.35rem'}}>
                  <span style={{display:'flex', alignItems:'center', gap:'0.4rem'}}>
                    <span style={{fontSize:'1.1rem'}}>{c.light}</span>
                    <span style={{
                      fontSize:'0.78rem', fontWeight:800,
                      color: LV1_COLORS[c.category] || '#334155',
                    }}>{c.category}</span>
                  </span>
                  <span style={{fontSize:'0.68rem', color:'rgba(15,23,42,0.88)'}}>{c.count}종목</span>
                </div>
                {c.diverging && (
                  <div style={{fontSize:'0.68rem', color:'#b45309', fontWeight:700, marginBottom:'0.3rem'}}>
                    🔥 시장과 반대로 {c.avgByRef[refDates[0]] > 0 ? '나홀로 상승' : '나홀로 하락'} 중
                  </div>
                )}
                <div style={{display:'flex', gap:'0.6rem', flexWrap:'wrap'}}>
                  {refDates.map(rd => (
                    <div key={rd} style={{fontSize:'0.68rem', color:'rgba(15,23,42,0.88)'}}>
                      {formatRefLabel(rd).replace(' 대비','')}
                      <div style={{fontSize:'0.82rem', fontWeight:700, color: chgColor(c.avgByRef[rd])}}>
                        {fmtPct(c.avgByRef[rd])}
                      </div>
                    </div>
                  ))}
                </div>
                {c.topMover && c.topMover.name && (
                  <div style={{fontSize:'0.66rem', color:'rgba(15,23,42,0.88)', marginTop:'0.4rem'}}>
                    최고 상승: {c.topMover.name} <span style={{color: chgColor(c.topMover.chg)}}>{fmtPct(c.topMover.chg)}</span>
                  </div>
                )}
              </div>
            ))}
          </div>
          <div style={{marginTop:'1rem'}}><MemoryPricePanel data={memoryPrices} /></div>
        </div>
      ) : tab === 'megatrend' ? (
        <div style={{padding:'0.8rem 0.4rem'}}>
          {megatrendLoading || !megatrend ? (
            <div style={{padding:'2rem', textAlign:'center', color:'rgba(15,23,42,0.88)'}}>로딩 중...</div>
          ) : (
            <>
              <div style={{
                fontSize:'0.76rem', color:'rgba(15,23,42,0.88)', marginBottom:'0.9rem', lineHeight:1.6,
                padding:'0.7rem 0.9rem', borderRadius:'8px',
                background:'rgba(244,114,182,0.06)', border:'1px solid rgba(244,114,182,0.25)',
              }}>
                <b style={{color:'#be185d'}}>조건: 6개월 수익률 +100%↑ &amp; 52주 고점 대비 -15% 이내</b>
                {' '}— 지금 이 조건에 해당하는 종목을 빠짐없이 노출하는 <b>스크리너</b>입니다.
                <div style={{marginTop:'0.4rem', color:'rgba(15,23,42,0.88)'}}>
                  ⚠️ 검증 결과(walk-forward, n=232건): 여기 뜬 종목의 <b>개별 승률은 19~31%</b>로 낮고,
                  중앙값 12개월 forward 수익률은 마이너스입니다 — "이미 급등"만으로는 다음 승자를 골라낼 수 없다는
                  기존 연구(avoid_overheat)와 일치합니다. 단, <b>-20% 손절 + 승자는 무제한 보유</b>를 전제로 한
                  분산 바스켓 접근에서는 건당 기대값이 학습(+12.1%)·검증(+6.9%) 양쪽에서 플러스로 확인됐습니다.
                  <b style={{color:'#b45309'}}> 개별 종목 매수 확신용이 아니라, 분산 투자 + 엄격한 손절 규율 전제하에서만 참고하세요.</b>
                </div>
              </div>
              <div style={{fontSize:'0.75rem', color:'rgba(15,23,42,0.88)', marginBottom:'0.6rem'}}>
                {megatrend.count}개 종목 해당
              </div>
              <div style={{overflowX:'auto'}}>
                <table style={{width:'100%', borderCollapse:'collapse', fontSize:'0.8rem'}}>
                  <thead>
                    <tr style={{borderBottom:'1px solid rgba(15,23,42,0.2)', color:'rgba(15,23,42,0.88)'}}>
                      <th style={{textAlign:'left', padding:'0.4rem 0.6rem'}}>종목</th>
                      <th style={{textAlign:'left', padding:'0.4rem 0.6rem'}}>카테고리</th>
                      <th style={{textAlign:'right', padding:'0.4rem 0.6rem'}}>6개월 수익률</th>
                      <th style={{textAlign:'right', padding:'0.4rem 0.6rem'}}>52주고점 대비</th>
                      <th style={{textAlign:'right', padding:'0.4rem 0.6rem'}}>현재가</th>
                      <th style={{textAlign:'right', padding:'0.4rem 0.6rem'}}>기준일</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(megatrend.results || []).map(r => (
                      <tr key={r.stock_code} style={{borderBottom:'1px solid rgba(15,23,42,0.2)'}}>
                        <td style={{padding:'0.4rem 0.6rem', color:'var(--text-primary)', fontWeight:600}}>{r.stock_name}</td>
                        <td style={{padding:'0.4rem 0.6rem', color: LV1_COLORS[r.lv1] || '#334155'}}>
                          {r.lv1}{r.lv1_concurrent_count >= 3 ? ` (동반 ${r.lv1_concurrent_count})` : ''}
                        </td>
                        <td style={{padding:'0.4rem 0.6rem', textAlign:'right', color:'#15803d', fontWeight:700}}>+{r.ret_6m_pct}%</td>
                        <td style={{padding:'0.4rem 0.6rem', textAlign:'right', color:'rgba(15,23,42,0.88)'}}>{r.dist_from_52w_high_pct}%</td>
                        <td style={{padding:'0.4rem 0.6rem', textAlign:'right', color:'#1e293b'}}>{Number(r.current_price).toLocaleString('ko-KR')}</td>
                        <td style={{padding:'0.4rem 0.6rem', textAlign:'right', color:'rgba(15,23,42,0.88)', fontSize:'0.72rem'}}>{r.as_of_date}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
      ) : tab === 'details' ? (
        <div style={{
          overflowX:'auto',
          overflowY:'auto',
          maxHeight:'calc(100vh - 220px)',
          position:'relative',
          '--sticky-table-top':'0px',
          '--table-scroll-max-height':'calc(100vh - 220px)',
          scrollbarGutter:'stable',
        }}>
          <table style={{width:'100%', borderCollapse:'separate', borderSpacing:0, fontSize:'0.78rem'}}>
            <thead style={{position:'sticky', top:0, zIndex:120}}>
              <tr>
                <th style={{...thSt, textAlign:'center', width:'32px'}} onClick={() => handleSort('sort_order')}>#</th>
                <th style={{...thSt, textAlign:'left', minWidth:'90px'}}>카테고리</th>
                <th style={{...thSt, textAlign:'left', minWidth:'100px'}} onClick={() => handleSort('company_name')}>기업명{sortInd('company_name')}</th>
                <th style={{...thSt, textAlign:'left', maxWidth:'200px', borderRight:'1px solid rgba(100,116,139,0.35)'}}>주요사업</th>
                <th style={{...thSt, textAlign:'right'}} onClick={() => handleSort('price')}>현재가{sortInd('price')}</th>
                <th style={{...thSt, textAlign:'right', borderRight:'1px solid rgba(100,116,139,0.35)'}} onClick={() => handleSort('market_cap')}>시총{sortInd('market_cap')}</th>
                <th style={{...thSt, textAlign:'right'}} onClick={() => handleSort('etf_amount')}>ETF편입금액(시총비중){sortInd('etf_amount')}</th>
                <th style={{...thSt, textAlign:'right', borderLeft:'1px solid rgba(100,116,139,0.35)'}} onClick={() => handleSort('pbr')}>PBR{sortInd('pbr')}</th>
                <th style={{...thSt, textAlign:'right'}} onClick={() => handleSort('per')}>PER{sortInd('per')}</th>
                <th style={{...thSt, textAlign:'right', borderRight:'1px solid rgba(100,116,139,0.35)'}} onClick={() => handleSort('psr')}>PSR{sortInd('psr')}</th>
                {refDates.map(rd => (
                  <th key={rd} style={{...thSt, textAlign:'right'}} onClick={() => handleSort(`__ref_${rd}`)}>
                    {formatRefLabel(rd)}{sortInd(`__ref_${rd}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {sortedRows.map((r, idx) => {
                return (
                  <tr key={r.stock_code || idx}
                      onMouseOver={e => e.currentTarget.style.background='rgba(15,23,42,0.04)'}
                      onMouseOut={e  => e.currentTarget.style.background='transparent'}>
                    <td style={{...tdSt, textAlign:'center', color:'rgba(15,23,42,0.88)', fontSize:'0.7rem'}}>
                      {r.sort_order}
                    </td>
                    {/* LV1 배지 */}
                    {groupMeta.firstIndexMap.get(idx) && (
                      <td rowSpan={groupMeta.firstIndexMap.get(idx).rowSpan} style={{...tdSt, textAlign:'left', verticalAlign:'top'}}>
                        <span style={{
                          display:'inline-block', padding:'0.1rem 0.4rem', borderRadius:'4px',
                          fontSize:'0.68rem', fontWeight:600, whiteSpace:'nowrap',
                          color: LV1_COLORS[r.lv1] || '#334155',
                          background: `${LV1_COLORS[r.lv1] || '#334155'}18`,
                          border: `1px solid ${LV1_COLORS[r.lv1] || '#334155'}40`,
                        }}>
                          {r.lv1 || '-'}
                        </span>
                      </td>
                    )}
                    {/* 기업명 (tooltip: 고객·주요업) */}
                    <td style={{...tdSt, textAlign:'left', fontWeight:600}}
                        title={[r.customers && `고객: ${r.customers}`, r.main_business].filter(Boolean).join('\n')}>
                      <div style={{display:'flex', alignItems:'center', gap:'4px'}}>
                        <span style={{cursor: r.main_business ? 'help' : 'default'}}>{r.company_name}</span>
                      </div>
                      {r.main_business && (
                        <div style={{fontSize:'0.65rem', color:'rgba(15,23,42,0.88)', marginTop:'1px',
                          maxWidth:'130px', overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap'}}>
                          {r.main_business}
                        </div>
                      )}
                    </td>
                    {/* 주요사업 (짧게) */}
                    <td style={{...tdSt, textAlign:'left', color:'rgba(15,23,42,0.88)', maxWidth:'180px', borderRight:'1px solid rgba(100,116,139,0.25)',
                      overflow:'hidden', textOverflow:'ellipsis'}}>
                      {r.customers || '-'}
                    </td>
                    {/* 가격/시총/밸류 */}
                    <td style={{...tdSt, textAlign:'right', fontFamily:'monospace', fontWeight:600}}>
                      {fmtPrc(r.price)} <span style={{color: chgColor(r.day_change_pct)}}>({fmtPct(r.day_change_pct)})</span>
                    </td>
                    <td style={{...tdSt, textAlign:'right', color:'#334155', borderRight:'1px solid rgba(100,116,139,0.25)'}}>
                      {fmtMkt(r.market_cap)}
                    </td>
                    <td style={{...tdSt, textAlign:'right'}}>
                      {r.etf_amount ? `${fmtEok(r.etf_amount)} (${fmtPct(r.etf_ratio_pct)})` : '-'}
                    </td>
                    <td style={{...tdSt, textAlign:'right'}}>
                      {fmt1(r.pbr)}
                    </td>
                    <td style={{...tdSt, textAlign:'right'}}>
                      {fmt1(r.per)}
                    </td>
                    <td style={{...tdSt, textAlign:'right', borderRight:'1px solid rgba(100,116,139,0.25)'}}>
                      {fmt1(r.psr)}
                    </td>
                    {/* 기준일 가격 + 변동률 */}
                    {refDates.map(rd => (
                      <td key={rd} style={{...tdSt, textAlign:'right', fontFamily:'monospace', fontWeight:600,
                        color: chgColor(r.ref_chgs?.[rd])}}>
                        {fmtPrc(r.ref_prices?.[rd])} ({fmtPct(r.ref_chgs?.[rd])})
                      </td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>

          {/* 기준일 수정 — 테이블 최하단 */}
          <div style={{
            marginTop: '1rem', padding: '0.7rem 1rem',
            background: 'rgba(248,250,252,0.6)', borderRadius: '8px',
            border: '1px solid rgba(15,23,42,0.2)',
            fontSize: '0.74rem', color: 'rgba(15,23,42,0.88)',
            display: 'flex', gap: '1.5rem', flexWrap: 'wrap',
          }}>
            <span style={{fontWeight:600, color:'rgba(15,23,42,0.88)'}}>📅 기준일</span>
            <label style={{display:'flex', alignItems:'center', gap:'6px'}}>기준1:
              <input type="date" value={ref1} onChange={e => setRef1(e.target.value)} style={{background:'#ffffff', color:'#1e293b', border:'1px solid rgba(100,116,139,0.3)', borderRadius:'6px', padding:'2px 6px'}} />
            </label>
            <label style={{display:'flex', alignItems:'center', gap:'6px'}}>기준2:
              <input type="date" value={ref2} onChange={e => setRef2(e.target.value)} style={{background:'#ffffff', color:'#1e293b', border:'1px solid rgba(100,116,139,0.3)', borderRadius:'6px', padding:'2px 6px'}} />
            </label>
            <label style={{display:'flex', alignItems:'center', gap:'6px'}}>기준3:
              <input type="date" value={ref3} onChange={e => setRef3(e.target.value)} style={{background:'#ffffff', color:'#1e293b', border:'1px solid rgba(100,116,139,0.3)', borderRadius:'6px', padding:'2px 6px'}} />
            </label>
            <button onClick={applyRefDates} style={{padding:'4px 10px', borderRadius:'6px', border:'1px solid rgba(37,99,235,0.45)', background:'rgba(37,99,235,0.18)', color:'#2563eb', cursor:'pointer'}}>적용</button>
            <span style={{color:'rgba(15,23,42,0.88)'}}>
              변동률 = (현재가 − 기준일가) / 기준일가 × 100
            </span>
          </div>
        </div>
      ) : tab === 'summary' ? (
        <div style={{padding:'0.5rem 0.1rem'}}>
          {summaryError && (
            <div style={{marginBottom:'0.55rem', color:'#dc2626', fontSize:'0.78rem'}}>{summaryError}</div>
          )}
          <div style={{fontSize:'0.75rem', color:'#2563eb', marginBottom:'10px'}}>
            코스피 {summaryDisplay.kospi_change_pct != null ? `${summaryDisplay.kospi_change_pct}%` : '-'} · 나스닥 {summaryDisplay.nasdaq_change_pct != null ? `${summaryDisplay.nasdaq_change_pct}%` : '-'}
          </div>
          <div style={{overflowX:'auto'}}>
            <table style={{width:'100%', borderCollapse:'collapse', fontSize:'0.8rem', minWidth:'1180px'}}>
              <thead>
                <tr>
                  {['No','섹터','주가 변동률(%)','종목 수','상승 종목 수','PBR평균','PER평균','PSR평균','코스피 대비','나스닥 대비'].map((h)=>(
                    <th key={h} style={{padding:'8px', border:'1px solid rgba(100,116,139,0.35)', background:'rgba(255,255,255,0.95)', color:'#1e293b', fontWeight:700, textAlign:'center'}}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {summaryDisplay?.summary && (
                  <tr style={{background:'rgba(22,163,74,0.08)', cursor:'pointer'}}
                      onClick={() => { setTab('details'); setFilterLv1('ALL'); }}>
                    <td style={{padding:'8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'center', fontWeight:700}}>1</td>
                    <td style={{padding:'8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'center', fontWeight:700}}>전체</td>
                    <td style={{padding:'8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right', color:chgColor(summaryDisplay.summary.avg_change_pct), fontWeight:700}}>{summaryDisplay.summary.avg_change_pct != null ? `${summaryDisplay.summary.avg_change_pct}%` : '-'}</td>
                    <td style={{padding:'8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right'}}>{summaryDisplay.summary.stock_count?.toLocaleString('ko-KR') || '-'}</td>
                    <td style={{padding:'8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right'}}>{summaryDisplay.summary.up_count?.toLocaleString('ko-KR') || 0} ({summaryDisplay.summary.up_ratio_pct || 0}%)</td>
                    <td style={{padding:'8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right'}}>{summaryDisplay.summary.avg_pbr != null ? summaryDisplay.summary.avg_pbr.toLocaleString('ko-KR') : '-'}</td>
                    <td style={{padding:'8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right'}}>{summaryDisplay.summary.avg_per != null ? summaryDisplay.summary.avg_per.toLocaleString('ko-KR') : '-'}</td>
                    <td style={{padding:'8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right'}}>{summaryDisplay.summary.avg_psr != null ? summaryDisplay.summary.avg_psr.toLocaleString('ko-KR') : '-'}</td>
                    <td style={{padding:'8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'center'}}>{perfBadge(summaryDisplay.summary.vs_kospi)}</td>
                    <td style={{padding:'8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'center'}}>{perfBadge(summaryDisplay.summary.vs_nasdaq)}</td>
                  </tr>
                )}
                {(summaryDisplay?.rows || []).map((r, i) => (
                  <tr key={r.sector} style={{cursor:'pointer'}}
                      onClick={() => { setTab('details'); setFilterLv1(r.sector || 'ALL'); }}>
                    <td style={{padding:'8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'center'}}>{i+2}</td>
                    <td style={{padding:'8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'center', fontWeight:600}}>{r.sector}</td>
                    <td style={{padding:'8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right', color:chgColor(r.avg_change_pct), fontWeight:700}}>{r.avg_change_pct != null ? `${r.avg_change_pct}%` : '-'}</td>
                    <td style={{padding:'8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right'}}>{r.stock_count?.toLocaleString('ko-KR') || '-'}</td>
                    <td style={{padding:'8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right'}}>{r.up_count?.toLocaleString('ko-KR') || 0} ({r.up_ratio_pct || 0}%)</td>
                    <td style={{padding:'8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right'}}>{r.avg_pbr != null ? r.avg_pbr.toLocaleString('ko-KR') : '-'}</td>
                    <td style={{padding:'8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right'}}>{r.avg_per != null ? r.avg_per.toLocaleString('ko-KR') : '-'}</td>
                    <td style={{padding:'8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right'}}>{r.avg_psr != null ? r.avg_psr.toLocaleString('ko-KR') : '-'}</td>
                    <td style={{padding:'8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'center'}}>{perfBadge(r.vs_kospi)}</td>
                    <td style={{padding:'8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'center'}}>{perfBadge(r.vs_nasdaq)}</td>
                  </tr>
                ))}
                {(!summaryDisplay?.summary && (!summaryDisplay?.rows || summaryDisplay.rows.length === 0)) && (
                  <tr>
                    <td colSpan={10} style={{padding:'14px', textAlign:'center', color:'rgba(15,23,42,0.88)', border:'1px solid rgba(100,116,139,0.25)'}}>
                      표시할 종합현황 데이터가 없습니다.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
          <div style={{display:'flex', alignItems:'center', gap:'10px', flexWrap:'wrap', marginTop:'16px'}}>
            <label style={{color:'#1e293b', fontSize:'0.8rem'}}>시작일
              <input type="date" value={sumStart} onChange={e=>setSumStart(e.target.value)} style={{marginLeft:'6px', background:'#ffffff', color:'#1e293b', border:'1px solid rgba(100,116,139,0.35)', borderRadius:'6px', padding:'2px 6px'}} />
            </label>
            <label style={{color:'#1e293b', fontSize:'0.8rem'}}>종료일
              <input type="date" value={sumEnd} onChange={e=>setSumEnd(e.target.value)} style={{marginLeft:'6px', background:'#ffffff', color:'#1e293b', border:'1px solid rgba(100,116,139,0.35)', borderRadius:'6px', padding:'2px 6px'}} />
            </label>
            <button onClick={loadSummary} style={{padding:'4px 10px', borderRadius:'6px', border:'1px solid rgba(37,99,235,0.45)', background:'rgba(37,99,235,0.18)', color:'#2563eb', cursor:'pointer'}}>적용</button>
            <span style={{fontSize:'0.74rem', color:'#1e293b'}}>시작일/종료일은 코스피·나스닥 대비(언더/아웃퍼폼) 판정 기준입니다.</span>
          </div>
        </div>
      ) : (
        <div style={{padding:'0.5rem 0.1rem', display:'flex', flexDirection:'column', gap:'0.8rem'}}>
          <div style={{display:'flex', alignItems:'center', justifyContent:'flex-start', gap:'0.7rem', flexWrap:'wrap'}}>
            <div style={{display:'flex', gap:'0.4rem', alignItems:'center', flexWrap:'wrap'}}>
              <span style={{fontSize:'0.8rem', color:'#1e293b', fontWeight:700}}>카테고리</span>
              {categoryList.map(cat => (
                <button key={cat} onClick={() => setPickedCategory(cat)}
                  style={{
                    padding:'3px 9px', borderRadius:'999px', cursor:'pointer',
                    border: pickedCategory===cat?'1px solid #0891b2':'1px solid rgba(100,116,139,0.35)',
                    background: pickedCategory===cat?'rgba(34,211,238,0.15)':'rgba(15,23,42,0.04)',
                    color: pickedCategory===cat?'#0891b2':'#1e293b', fontWeight:700, fontSize:'0.72rem',
                  }}>{cat}</button>
              ))}
            </div>
            <div style={{display:'flex', alignItems:'center', gap:'0.5rem'}}>
              <span style={{fontSize:'0.8rem', color:'#1e293b', fontWeight:700}}>기업</span>
              <select value={pickedCode} onChange={e => setPickedCode(e.target.value)}
                style={{padding:'0.35rem 0.55rem', borderRadius:'8px', background:'rgba(255,255,255,0.9)', border:'1px solid rgba(100,116,139,0.35)', color:'#1e293b'}}>
                {categoryStocks.map(r => (
                  <option key={r.stock_code} value={r.stock_code}>{r.company_name} ({r.stock_code})</option>
                ))}
              </select>
            </div>
          </div>

          {finLoading ? (
            <div style={{padding:'1.6rem', textAlign:'center', color:'rgba(15,23,42,0.88)'}}>실적 데이터 로딩 중...</div>
          ) : (
            <>
              <div style={{display:'grid', gridTemplateColumns:'repeat(auto-fit,minmax(360px,1fr))', gap:'0.8rem'}}>
                <div style={{border:'1px solid rgba(100,116,139,0.2)', borderRadius:'10px', background:'rgba(255,255,255,0.8)', padding:'0.6rem'}}>
                  <h4 style={{margin:'0 0 0.4rem', fontSize:'0.84rem'}}>연간 실적 (매출: 막대 / 이익: 선)</h4>
                  <div style={{height:'260px'}}>
                    <ResponsiveContainer width="100%" height="100%">
                      <ComposedChart data={annualSeries}>
                        <CartesianGrid strokeDasharray="3 3" stroke="rgba(100,116,139,0.2)" />
                        <XAxis dataKey="period" tick={{fill:'#1e293b', fontSize:11}} />
                        <YAxis yAxisId="l" tick={{fill:'#334155', fontSize:11}}
                          domain={annualChartDomains ? [annualChartDomains.leftMin, annualChartDomains.leftMax] : [0, 'auto']} />
                        <YAxis yAxisId="r" orientation="right" tick={{fill:'#334155', fontSize:11}} tickFormatter={(v)=>`${v}%`}
                          domain={annualChartDomains ? [annualChartDomains.opmMin, annualChartDomains.opmMax] : ['auto', 'auto']} />
                        <ReferenceLine yAxisId="l" y={0} stroke="rgba(15,23,42,0.35)" strokeDasharray="4 2" />
                        <Tooltip formatter={(v, n)=> n==='이익률(%)' ? `${v}%` : Number(v).toLocaleString('ko-KR')} />
                        <Legend />
                        <Bar yAxisId="l" dataKey="revenue" fill="#0891b2" radius={[4,4,0,0]}>
                          <LabelList dataKey="revenue" position="top" formatter={(v)=>v==null?'':Number(v).toLocaleString('ko-KR')} style={{fill:'#0284c7', fontSize:10}} />
                        </Bar>
                        <Line yAxisId="r" type="monotone" dataKey="margin_pct" name="이익률(%)" stroke="#e11d48" strokeWidth={2}>
                          <LabelList dataKey="margin_pct" position="top" formatter={(v)=>v==null?'':`${v}%`} style={{fill:'#be123c', fontSize:10}} />
                        </Line>
                      </ComposedChart>
                    </ResponsiveContainer>
                  </div>
                </div>
                <div style={{border:'1px solid rgba(100,116,139,0.2)', borderRadius:'10px', background:'rgba(255,255,255,0.8)', padding:'0.6rem'}}>
                  <h4 style={{margin:'0 0 0.4rem', fontSize:'0.84rem'}}>분기 실적 (매출: 막대 / 이익: 선)</h4>
                  <div style={{height:'260px'}}>
                    <ResponsiveContainer width="100%" height="100%">
                      <ComposedChart data={quarterSeriesSimple}>
                        <CartesianGrid strokeDasharray="3 3" stroke="rgba(100,116,139,0.2)" />
                        <XAxis dataKey="period" tick={{fill:'#1e293b', fontSize:11}} />
                        <YAxis yAxisId="l" tick={{fill:'#334155', fontSize:11}}
                          domain={quarterChartDomains ? [quarterChartDomains.leftMin, quarterChartDomains.leftMax] : [0, 'auto']} />
                        <YAxis yAxisId="r" orientation="right" tick={{fill:'#334155', fontSize:11}} tickFormatter={(v)=>`${v}%`}
                          domain={quarterChartDomains ? [quarterChartDomains.opmMin, quarterChartDomains.opmMax] : ['auto', 'auto']} />
                        <ReferenceLine yAxisId="l" y={0} stroke="rgba(15,23,42,0.35)" strokeDasharray="4 2" />
                        <Tooltip formatter={(v, n)=> n==='이익률(%)' ? `${v}%` : Number(v).toLocaleString('ko-KR')} />
                        <Legend />
                        <Bar yAxisId="l" dataKey="revenue" fill="#0284c7" radius={[4,4,0,0]}>
                          <LabelList dataKey="revenue" position="top" formatter={(v)=>v==null?'':Number(v).toLocaleString('ko-KR')} style={{fill:'#0284c7', fontSize:9}} />
                        </Bar>
                        <Line yAxisId="r" type="monotone" dataKey="margin_pct" name="이익률(%)" stroke="#c2410c" strokeWidth={2} dot={false} />
                      </ComposedChart>
                    </ResponsiveContainer>
                  </div>
                  <div style={{fontSize:'0.72rem', color:'#1e293b', marginTop:'0.35rem'}}>최근 12개 분기만 표시</div>
                </div>
              </div>

              <div style={{overflowX:'auto'}}>
                <table style={{width:'100%', borderCollapse:'collapse', fontSize:'0.8rem', minWidth:'760px'}}>
                  <thead>
                    <tr>
                      <th style={{padding:'8px', border:'1px solid rgba(100,116,139,0.35)', background:'rgba(255,255,255,0.95)', color:'#1e293b'}}>항목</th>
                      <th style={{padding:'8px', border:'1px solid rgba(100,116,139,0.35)', background:'rgba(255,255,255,0.95)', color:'#1e293b'}}>값</th>
                      <th style={{padding:'8px', border:'1px solid rgba(100,116,139,0.35)', background:'rgba(255,255,255,0.95)', color:'#1e293b'}}>항목</th>
                      <th style={{padding:'8px', border:'1px solid rgba(100,116,139,0.35)', background:'rgba(255,255,255,0.95)', color:'#1e293b'}}>값</th>
                    </tr>
                  </thead>
                  <tbody>
                    {[
                      ['기업명', pickedRow?.company_name || '-', '카테고리', `${pickedRow?.lv1 || '-'} / ${pickedRow?.lv2 || '-'}`],
                      ['현재가(등락)', pickedRow ? `${fmtPrc(pickedRow.price)} (${fmtPct(pickedRow.day_change_pct)})` : '-', '시가총액', pickedRow ? fmtMkt(pickedRow.market_cap) : '-'],
                      ['PBR / PER / PSR', pickedRow ? `${fmt1(pickedRow.pbr)} / ${fmt1(pickedRow.per)} / ${fmt1(pickedRow.psr)}` : '-', 'ETF편입금액', pickedRow?.etf_amount ? `${fmtEok(pickedRow.etf_amount)} (${fmtPct(pickedRow.etf_ratio_pct)})` : '-'],
                      ['연간 최신(매출/이익)', latestAnnual ? `${fmtEok(latestAnnual.revenue)} / ${fmtEok(latestAnnual.profit)}` : '-', '분기 최신(매출/이익)', latestQuarter ? `${fmtEok(latestQuarter.revenue)} / ${fmtEok(latestQuarter.profit)}` : '-'],
                      ['주요 고객', pickedRow?.customers || '-', '주요 사업', pickedRow?.main_business || '-'],
                      ['TTM 매출(억)', finDetail?.ttm?.revenue != null ? fmtEok(finDetail.ttm.revenue) : '-', 'TTM 순이익(억)', finDetail?.ttm?.net_income != null ? fmtEok(finDetail.ttm.net_income) : '-'],
                      ['EPS(원)', finDetail?.eps != null ? Math.round(finDetail.eps).toLocaleString('ko-KR') : '-', 'TTM PER', finDetail?.per_ttm != null ? `${finDetail.per_ttm}배` : '-'],
                      ['CapEx(억)', (() => { const v = finDetail?.cashflow?.cfs?.capex ?? finDetail?.cashflow?.ofs?.capex; return v != null ? fmtEok(v) : '-'; })(), '감가상각비(억)', (() => { const v = finDetail?.cashflow?.cfs?.depreciation ?? finDetail?.cashflow?.ofs?.depreciation; return v != null ? fmtEok(v) : '-'; })()],
                      [`매입재료비(억)${finDetail?.material_purchase?.year ? ' ' + finDetail.material_purchase.year : ''}`, finDetail?.material_purchase?.amount_uk != null ? fmtEok(finDetail.material_purchase.amount_uk) : '-', `수주잔고(억)${finDetail?.order_backlog?.period ? ' ' + finDetail.order_backlog.period : ''}`, finDetail?.order_backlog?.amount_uk != null ? fmtEok(finDetail.order_backlog.amount_uk) : '-'],
                    ].map((r, i) => (
                      <tr key={i}>
                        <td style={{padding:'7px 8px', border:'1px solid rgba(100,116,139,0.25)', background:'rgba(79,70,229,0.12)', color:'#6366f1', fontWeight:700}}>{r[0]}</td>
                        <td style={{padding:'7px 8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right', fontWeight:600}}>{r[1]}</td>
                        <td style={{padding:'7px 8px', border:'1px solid rgba(100,116,139,0.25)', background:'rgba(79,70,229,0.12)', color:'#6366f1', fontWeight:700}}>{r[2]}</td>
                        <td style={{padding:'7px 8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right', fontWeight:600}}>{r[3]}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div style={{overflowX:'auto'}}>
                <table style={{width:'100%', borderCollapse:'collapse', fontSize:'0.78rem', minWidth:'980px'}}>
                  <thead>
                    <tr>
                      <th style={{padding:'8px', border:'1px solid rgba(100,116,139,0.35)', background:'rgba(255,255,255,0.95)', color:'#1e293b'}}>구분</th>
                      <th style={{padding:'8px', border:'1px solid rgba(100,116,139,0.35)', background:'rgba(255,255,255,0.95)', color:'#1e293b'}}>기준연도</th>
                      <th style={{padding:'8px', border:'1px solid rgba(100,116,139,0.35)', background:'rgba(255,255,255,0.95)', color:'#1e293b'}}>매출</th>
                      <th style={{padding:'8px', border:'1px solid rgba(100,116,139,0.35)', background:'rgba(255,255,255,0.95)', color:'#1e293b'}}>영업이익</th>
                      <th style={{padding:'8px', border:'1px solid rgba(100,116,139,0.35)', background:'rgba(255,255,255,0.95)', color:'#1e293b'}}>순이익</th>
                      <th style={{padding:'8px', border:'1px solid rgba(100,116,139,0.35)', background:'rgba(255,255,255,0.95)', color:'#1e293b'}}>자산</th>
                      <th style={{padding:'8px', border:'1px solid rgba(100,116,139,0.35)', background:'rgba(255,255,255,0.95)', color:'#1e293b'}}>부채</th>
                      <th style={{padding:'8px', border:'1px solid rgba(100,116,139,0.35)', background:'rgba(255,255,255,0.95)', color:'#1e293b'}}>자본</th>
                    </tr>
                  </thead>
                  <tbody>
                    {[
                      ['연결(CFS)', finDetail?.financial?.cfs],
                      ['별도(OFS)', finDetail?.financial?.ofs],
                    ].map(([lbl, d]) => (
                      <tr key={lbl}>
                        <td style={{padding:'7px 8px', border:'1px solid rgba(100,116,139,0.25)', background:'rgba(79,70,229,0.12)', color:'#6366f1', fontWeight:700}}>{lbl}</td>
                        <td style={{padding:'7px 8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right'}}>{d?.year ?? '-'}</td>
                        <td style={{padding:'7px 8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right'}}>{d?.revenue != null ? fmtEok(d.revenue) : '-'}</td>
                        <td style={{padding:'7px 8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right'}}>{d?.operating_profit != null ? fmtEok(d.operating_profit) : '-'}</td>
                        <td style={{padding:'7px 8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right'}}>{d?.net_income != null ? fmtEok(d.net_income) : '-'}</td>
                        <td style={{padding:'7px 8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right'}}>{d?.total_assets != null ? fmtEok(d.total_assets) : '-'}</td>
                        <td style={{padding:'7px 8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right'}}>{d?.total_liabilities != null ? fmtEok(d.total_liabilities) : '-'}</td>
                        <td style={{padding:'7px 8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right'}}>{d?.total_equity != null ? fmtEok(d.total_equity) : '-'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div style={{overflowX:'auto'}}>
                <table style={{width:'100%', borderCollapse:'collapse', fontSize:'0.78rem', minWidth:'980px'}}>
                  <thead>
                    <tr>
                      <th style={{padding:'8px', border:'1px solid rgba(100,116,139,0.35)', background:'rgba(255,255,255,0.95)', color:'#1e293b'}}>현금흐름 구분</th>
                      <th style={{padding:'8px', border:'1px solid rgba(100,116,139,0.35)', background:'rgba(255,255,255,0.95)', color:'#1e293b'}}>기준연도</th>
                      <th style={{padding:'8px', border:'1px solid rgba(100,116,139,0.35)', background:'rgba(255,255,255,0.95)', color:'#1e293b'}}>영업CF</th>
                      <th style={{padding:'8px', border:'1px solid rgba(100,116,139,0.35)', background:'rgba(255,255,255,0.95)', color:'#1e293b'}}>투자CF</th>
                      <th style={{padding:'8px', border:'1px solid rgba(100,116,139,0.35)', background:'rgba(255,255,255,0.95)', color:'#1e293b'}}>재무CF</th>
                      <th style={{padding:'8px', border:'1px solid rgba(100,116,139,0.35)', background:'rgba(255,255,255,0.95)', color:'#1e293b'}}>CAPEX</th>
                      <th style={{padding:'8px', border:'1px solid rgba(100,116,139,0.35)', background:'rgba(255,255,255,0.95)', color:'#1e293b'}}>FCF(영업-CAPEX)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {[
                      ['연결(CFS)', finDetail?.cashflow?.cfs],
                      ['별도(OFS)', finDetail?.cashflow?.ofs],
                    ].map(([lbl, d]) => (
                      <tr key={lbl}>
                        <td style={{padding:'7px 8px', border:'1px solid rgba(100,116,139,0.25)', background:'rgba(5,150,105,0.12)', color:'#047857', fontWeight:700}}>{lbl}</td>
                        <td style={{padding:'7px 8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right'}}>{d?.year ?? '-'}</td>
                        <td style={{padding:'7px 8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right'}}>{d?.operating_cf != null ? fmtEok(d.operating_cf) : '-'}</td>
                        <td style={{padding:'7px 8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right'}}>{d?.investing_cf != null ? fmtEok(d.investing_cf) : '-'}</td>
                        <td style={{padding:'7px 8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right'}}>{d?.financing_cf != null ? fmtEok(d.financing_cf) : '-'}</td>
                        <td style={{padding:'7px 8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right'}}>{d?.capex != null ? fmtEok(d.capex) : '-'}</td>
                        <td style={{padding:'7px 8px', border:'1px solid rgba(100,116,139,0.25)', textAlign:'right'}}>{d?.free_cf != null ? fmtEok(d.free_cf) : '-'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* ── 재무 이력 종합표 ───────────────────────────────────── */}
              {histData && (() => {
                const fmtN = (v) => v == null ? '-' : v.toLocaleString('ko-KR');
                const numClr = (v) => v == null ? '#1e293b' : v >= 0 ? '#15803d' : '#e11d48';
                const pctClr = (v) => v == null ? '#1e293b' : v >= 10 ? '#15803d' : v >= 0 ? '#a16207' : '#e11d48';

                const periodKey = (r) => (Number(r?.year || 0) * 10) + Number(r?.quarter || 0);

                // 연간: 오래된→최신(왼쪽→오른쪽), TTM은 맨 오른쪽
                const annCols = [
                  ...[...(histData.annual || [])].sort((a, b) => Number(a?.year || 0) - Number(b?.year || 0)).map(r => ({
                    key: String(r.year), label: String(r.year), data: r, isTtm: false,
                  })),
                  ...(histData.ttm ? [{ key: 'ttm', label: 'TTM', data: histData.ttm, isTtm: true }] : []),
                ];

                // 분기: 오래된→최신(왼쪽→오른쪽)
                const qtrCols = [...(histData.quarterly || [])].sort((a, b) => periodKey(a) - periodKey(b)).map(r => ({
                  key: `${r.year}Q${r.quarter}`, label: r.period, data: r, isTtm: false,
                }));

                const ANN_ROWS = [
                  { label: '매출(억)',    fn: r => fmtN(r.revenue),           clr: () => '#0284c7' },
                  { label: '영업이익(억)',fn: r => fmtN(r.operating_profit),  clr: r => numClr(r.operating_profit) },
                  { label: '영업이익률', fn: r => r.opm != null ? `${r.opm}%` : '-', clr: r => pctClr(r.opm) },
                  { label: '순이익(억)', fn: r => fmtN(r.net_income),        clr: r => numClr(r.net_income) },
                  { label: 'EPS(원)',    fn: r => fmtN(r.eps),               clr: () => '#1e293b' },
                  { label: '영업CF(억)', fn: r => fmtN(r.operating_cf),      clr: r => numClr(r.operating_cf) },
                  { label: 'CapEx(억)',  fn: r => fmtN(r.capex),             clr: () => '#b45309' },
                  { label: '감가상각(억)',fn: r => fmtN(r.depreciation),     clr: () => '#1e293b' },
                  { label: '자유CF(억)', fn: r => fmtN(r.free_cf),           clr: r => numClr(r.free_cf) },
                  { label: '매입재료비(억)', fn: r => fmtN(r.material_purchase), clr: () => '#1e293b' },
                ];
                const QTR_ROWS = [
                  { label: '매출(억)',    fn: r => fmtN(r.revenue),           clr: () => '#0284c7' },
                  { label: '영업이익(억)',fn: r => fmtN(r.operating_profit),  clr: r => numClr(r.operating_profit) },
                  { label: '영업이익률', fn: r => r.opm != null ? `${r.opm}%` : '-', clr: r => pctClr(r.opm) },
                  { label: '순이익(억)', fn: r => fmtN(r.net_income),        clr: r => numClr(r.net_income) },
                  { label: 'EPS(원)',    fn: r => fmtN(r.eps),               clr: () => '#1e293b' },
                  { label: 'CapEx(억)',  fn: r => fmtN(r.capex),             clr: () => '#b45309' },
                  { label: '감가상각(억)',fn: r => fmtN(r.depreciation),     clr: () => '#1e293b' },
                  { label: '자유CF(억)', fn: r => fmtN(r.free_cf),           clr: r => numClr(r.free_cf) },
                  { label: '수주잔고(억)',fn: r => fmtN(r.order_backlog),    clr: () => '#a5f3fc' },
                ];
                const cols = histTab === 'annual' ? annCols : qtrCols;
                const rowDefs = histTab === 'annual' ? ANN_ROWS : QTR_ROWS;
                const thBg = 'rgba(255,255,255,0.95)';
                const lbStyle = {
                  padding:'6px 8px', border:'1px solid rgba(100,116,139,0.25)',
                  background:'rgba(79,70,229,0.12)', color:'#6366f1',
                  fontWeight:700, whiteSpace:'nowrap', textAlign:'left',
                };
                return (
                  <div style={{marginTop:'1.4rem'}}>
                    <div style={{display:'flex', alignItems:'center', gap:'0.6rem', marginBottom:'0.6rem'}}>
                      <h4 style={{margin:0, fontSize:'0.88rem', color:'#1e293b'}}>재무 이력 종합표</h4>
                      <div style={{display:'flex', gap:'0.3rem'}}>
                        {[['annual','연간'],['quarterly','분기']].map(([v,lbl]) => (
                          <button key={v} onClick={() => setHistTab(v)}
                            style={{
                              padding:'3px 10px', fontSize:'0.76rem', borderRadius:'5px',
                              border:'1px solid rgba(100,116,139,0.4)', cursor:'pointer',
                              background: histTab===v ? 'rgba(2,132,199,0.22)' : 'transparent',
                              color: histTab===v ? '#0284c7' : '#334155',
                            }}>
                            {lbl}
                          </button>
                        ))}
                      </div>
                    </div>
                    <div ref={histTableRef} style={{overflowX:'auto'}}>
                      <table style={{width:'100%', borderCollapse:'collapse', fontSize:'0.77rem'}}>
                        <thead>
                          <tr>
                            <th style={{padding:'7px 8px', border:'1px solid rgba(100,116,139,0.35)', background:thBg, color:'#1e293b', textAlign:'left', minWidth:'88px'}}>항목</th>
                            {cols.map(c => (
                              <th key={c.key} style={{
                                padding:'7px 6px', border:'1px solid rgba(100,116,139,0.35)',
                                background: c.isTtm ? 'rgba(2,132,199,0.18)' : thBg,
                                color: c.isTtm ? '#0284c7' : '#334155',
                                minWidth:'70px', textAlign:'right',
                              }}>
                                {c.label}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {rowDefs.map((row) => (
                            <tr key={row.label}>
                              <td style={lbStyle}>{row.label}</td>
                              {cols.map(c => {
                                const val = row.fn(c.data);
                                const color = row.clr(c.data);
                                return (
                                  <td key={c.key} style={{
                                    padding:'6px 7px',
                                    border:'1px solid rgba(100,116,139,0.25)',
                                    textAlign:'right',
                                    color: color,
                                    background: c.isTtm ? 'rgba(2,132,199,0.06)' : undefined,
                                    fontWeight: c.isTtm ? 600 : undefined,
                                  }}>
                                    {val}
                                  </td>
                                );
                              })}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    <div style={{fontSize:'0.7rem', color:'#1e293b', marginTop:'0.3rem'}}>
                      {histTab === 'annual'
                        ? '연결(CFS) 기준 · 최근 8년 · TTM=최근4분기합산 · 단위: 억원/원'
                        : '연결(CFS) 기준 · 최근 16분기 · 단위: 억원/원'}
                    </div>
                  </div>
                );
              })()}

            </>
          )}
        </div>
      )}
    </div>
  );
});

export default SemiconductorView;

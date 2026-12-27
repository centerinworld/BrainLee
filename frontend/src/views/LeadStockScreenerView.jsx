import React from 'react';
import { Plus, Trash2, Search, RefreshCw } from 'lucide-react';

const FIELDS = [
  ['rolling4_fcf_margin_pct', '4Q FCF 마진(%)', 'number'],
  ['rolling4_free_cf', '4Q FCF(원)', 'number'],
  ['rolling4_operating_cf', '4Q 영업CF(원)', 'number'],
  ['rolling4_revenue', '4Q 매출(원)', 'number'],
  ['rolling4_ocf_positive_quarters', '최근 4Q OCF 양수 분기수', 'number'],
  ['fcf_yoy_pct', 'FCF YoY(%)', 'number'],
  ['ocf_margin_pct', '최근 OCF 마진(%)', 'number'],
  ['free_cf', '최근 FCF(원)', 'number'],
  ['capex', '최근 CAPEX(원)', 'number'],
  ['signal_score', '현금전환 신호점수', 'number'],
  ['risk_score', '위험점수', 'number'],
  ['sector_large', '대분류', 'text'],
  ['market', '시장', 'text'],
  ['quality_flag', '품질플래그', 'text'],
  ['revenue_mismatch_suspect', 'CFS/OFS 매출 불일치 의심', 'boolean'],
];
const OPS = [['gte','이상'],['gt','초과'],['lte','이하'],['lt','미만'],['eq','같음'],['neq','다름'],['contains','포함'],['is_not_null','값 있음'],['is_null','값 없음']];
const DEFAULT_RULES = [
  { field:'rolling4_free_cf', op:'gt', value:0 },
  { field:'rolling4_operating_cf', op:'gt', value:0 },
  { field:'rolling4_ocf_positive_quarters', op:'gte', value:3 },
  { field:'rolling4_fcf_margin_pct', op:'gte', value:5 },
];
const PAGE_SIZE = 300;
const fmt = (v) => v == null ? '-' : Number(v).toLocaleString('ko-KR', { maximumFractionDigits:2 });
const fmtMoney = (v) => v == null ? '-' : `${(Number(v)/1e8).toLocaleString('ko-KR',{maximumFractionDigits:0})}억`;

export default function LeadStockScreenerView() {
  const [rules, setRules] = React.useState(DEFAULT_RULES);
  const [join, setJoin] = React.useState('AND');
  const [fsDiv, setFsDiv] = React.useState('CFS');
  const [rows, setRows] = React.useState([]);
  const [meta, setMeta] = React.useState(null);
  const [loading, setLoading] = React.useState(false);
  const lastQuery = React.useRef(null);  // '더 보기'는 현재 결과를 만든 조건 그대로 이어서 조회
  const fetchPage = React.useCallback(async (query, offset) => {
    setLoading(true);
    try {
      const r = await fetch('/api/cash-conversion-signals/screen', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({ ...query, limit:PAGE_SIZE, offset }) });
      const d = await r.json();
      if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : '조회 실패');
      setRows(v => offset ? [...v, ...(d.signals || [])] : (d.signals || [])); setMeta({...d, error:null, retryOffset:null});
    } catch (e) {
      setMeta(v => ({...(v || {}), error:e.message, retryOffset:offset}));
      if (!offset) setRows([]);
    }
    finally { setLoading(false); }
  }, []);
  const run = React.useCallback(() => {
    lastQuery.current = { rules, join, fs_div:fsDiv };
    fetchPage(lastQuery.current, 0);
  }, [rules, join, fsDiv, fetchPage]);
  const loadMore = () => lastQuery.current && fetchPage(lastQuery.current, meta?.retryOffset ?? rows.length);
  React.useEffect(() => { run(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const addRule = () => setRules(v => [...v, { field:'rolling4_fcf_margin_pct', op:'gte', value:5 }]);
  const updateRule = (i, key, value) => setRules(v => v.map((r, idx) => idx===i ? {...r, [key]: value} : r));
  const changeField = (i, field) => setRules(v => v.map((r, idx) => idx===i ? {...r, field, op: FIELDS.find(f=>f[0]===field)?.[2]==='text' ? 'contains' : 'gte', value: FIELDS.find(f=>f[0]===field)?.[2]==='boolean' ? 0 : ''} : r));
  return <div style={{padding:'1rem', maxWidth:1500, margin:'0 auto'}}>
    <div className="glass-panel" style={{padding:'1rem', marginBottom:'0.8rem'}}>
      <div style={{fontSize:'1.1rem',fontWeight:900}}>2027년 초 주도주 조건 스크리너</div>
      <div style={{fontSize:'0.75rem',color:'var(--text-secondary)',marginTop:'.35rem'}}>낮은 CAPEX 부담·지속 FCF·매출 성장 조건을 직접 조합해 최신 분기 기준 후보를 조회합니다.</div>
      <div style={{display:'flex',gap:'.6rem',alignItems:'center',flexWrap:'wrap',marginTop:'.8rem'}}>
        <span style={{fontSize:'.75rem',fontWeight:800}}>조건 결합</span>
        <select value={join} onChange={e=>setJoin(e.target.value)}><option>AND</option><option>OR</option></select>
        <span style={{fontSize:'.75rem',fontWeight:800}}>재무 기준</span>
        <select value={fsDiv} onChange={e=>setFsDiv(e.target.value)}><option value="CFS">연결(CFS)</option><option value="OFS">별도(OFS)</option><option value="ALL">전체</option></select>
        <button onClick={addRule} style={{marginLeft:'auto'}}><Plus size={14}/> 조건 추가</button>
        <button onClick={run} disabled={loading} style={{background:'#2563eb',color:'#fff'}}>{loading?<RefreshCw className="screener-spin" size={14}/>:<Search size={14}/>} 조회</button>
      </div>
    </div>
    <div className="glass-panel" style={{padding:'.8rem', marginBottom:'.8rem'}}>
      {rules.map((r,i) => <div key={i} style={{display:'flex',gap:'.45rem',alignItems:'center',marginBottom:'.45rem',flexWrap:'wrap'}}>
        <span style={{width:38,fontSize:'.7rem',color:'var(--text-secondary)'}}>조건 {i+1}</span>
        <select value={r.field} onChange={e=>changeField(i,e.target.value)}>{FIELDS.map(f=><option key={f[0]} value={f[0]}>{f[1]}</option>)}</select>
        <select value={r.op} onChange={e=>updateRule(i,'op',e.target.value)}>{OPS.map(o=><option key={o[0]} value={o[0]}>{o[1]}</option>)}</select>
        {!['is_null','is_not_null'].includes(r.op) && (FIELDS.find(f=>f[0]===r.field)?.[2] === 'boolean'
          ? <select value={String(r.value ?? 0)} onChange={e=>updateRule(i,'value',Number(e.target.value))} style={{minWidth:130}}><option value="1">예</option><option value="0">아니오</option></select>
          : <input value={r.value ?? ''} placeholder="값 입력" type={FIELDS.find(f=>f[0]===r.field)?.[2]==='number'?'number':'text'} onChange={e=>updateRule(i,'value',e.target.value)} style={{minWidth:130}} />)}
        <button aria-label="조건 삭제" onClick={()=>setRules(v=>v.filter((_,idx)=>idx!==i))} style={{padding:'.3rem',color:'#b91c1c'}}><Trash2 size={14}/></button>
      </div>)}
      <div style={{fontSize:'.68rem',color:'var(--text-secondary)'}}>AND는 모든 조건을 만족하는 종목, OR는 하나라도 만족하는 종목입니다. 금융업은 일반기업과 FCF 해석이 다를 수 있습니다.</div>
    </div>
    {meta?.error && <div className="glass-panel" style={{padding:'.8rem',color:'#b91c1c'}}>{meta.error}</div>}
    <div className="glass-panel" style={{padding:'.8rem',overflowX:'auto'}}>
      <div style={{fontSize:'.8rem',fontWeight:800,marginBottom:'.5rem'}}>조회 결과 {rows.length.toLocaleString()}{meta?.has_more ? '+' : ''}개{meta?.fs_div === 'ALL' ? '행' : ''} <span style={{fontSize:'.68rem',fontWeight:400,color:'var(--text-secondary)'}}>· 4Q FCF 마진 높은 순</span> {meta?.fs_div === 'ALL' && <span style={{fontSize:'.68rem',fontWeight:400,color:'var(--text-secondary)'}}>· CFS/OFS를 각각 최신행으로 표시</span>}</div>
      <table className="premium-table" style={{width:'100%',minWidth:1050}}><thead><tr><th>코드</th><th>기업</th><th>시장</th><th>분류</th><th>최근 분기</th><th>4Q 매출</th><th>4Q 영업CF</th><th>4Q FCF</th><th>FCF 마진</th><th>FCF YoY</th><th>OCF+Q</th><th>품질</th><th>신호</th></tr></thead>
        <tbody>{rows.map((r,i)=><tr key={`${r.stock_code}-${r.fs_div}-${i}`}><td>{r.stock_code}</td><td style={{fontWeight:800}}>{r.stock_name || '-'}</td><td>{r.market || '-'}</td><td>{r.sector_large || '-'}</td><td>{r.fiscal_year}Q{r.fiscal_quarter} · {r.fs_div}</td><td>{fmtMoney(r.rolling4_revenue)}</td><td>{fmtMoney(r.rolling4_operating_cf)}</td><td>{fmtMoney(r.rolling4_free_cf)}</td><td>{fmt(r.rolling4_fcf_margin_pct)}%</td><td>{fmt(r.fcf_yoy_pct)}%</td><td>{r.rolling4_ocf_positive_quarters ?? '-'}/4</td><td>{r.revenue_mismatch_suspect ? 'CFS/OFS 불일치 의심 · ' : ''}{r.quality_flag || '-'}</td><td>{r.signal_label || '-'}</td></tr>)}</tbody>
      </table>{!loading && rows.length===0 && <div style={{padding:'1rem',textAlign:'center',color:'var(--text-secondary)'}}>조건을 만족하는 종목이 없습니다.</div>}
      {meta?.error && meta?.retryOffset != null && <div style={{display:'flex',justifyContent:'center',marginTop:'.7rem'}}><button onClick={loadMore} disabled={loading}>{loading?<RefreshCw className="screener-spin" size={14}/>:<RefreshCw size={14}/>} 더 보기 재시도</button></div>}
      {!meta?.error && meta?.has_more && <div style={{display:'flex',justifyContent:'center',marginTop:'.7rem'}}><button onClick={loadMore} disabled={loading}>{loading?<RefreshCw className="screener-spin" size={14}/>:null} 더 보기 ({PAGE_SIZE}개씩)</button></div>}
    </div>
  </div>;
}

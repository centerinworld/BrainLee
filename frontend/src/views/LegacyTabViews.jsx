import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import {
  AreaChart, Area, ComposedChart, Bar, Cell, LineChart, Line,
  XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer as RechartsResponsiveContainer, Legend, ReferenceLine
} from 'recharts';
import {
  TrendingUp, Search, Cpu, Activity,
  LayoutDashboard, Database, Globe, BarChart3,
  Star, StarOff, Trash2, Plus, Minus, Eye, FileText, Target,
  Newspaper, Send, FlaskConical, Ship, Wallet, Settings, Server, Users
} from 'lucide-react';
import { API, fmtKrw, isKRMarketOpen, isUSMarketOpen, _lsGet, _lsSet } from '../utils.js';

const ResponsiveContainer = (props) => (
  <RechartsResponsiveContainer
    minWidth={0}
    minHeight={1}
    initialDimension={{ width: 1, height: 1 }}
    {...props}
  />
);
const useIsMobile = () => {
  const [isMobile, setIsMobile] = useState(window.innerWidth < 768);
  useEffect(() => {
    const fn = () => setIsMobile(window.innerWidth < 768);
    window.addEventListener('resize', fn);
    return () => window.removeEventListener('resize', fn);
  }, []);
  return isMobile;
};
const EmploymentYearlyView = React.lazy(() => import('../EmploymentYearlyView'));
const NpsTrendView = React.lazy(() => import('../NpsTrendView'));

  const SignalSettings = () => {
    const [configs, setConfigs] = React.useState([]);
    const [editId,  setEditId]  = React.useState(null);
    const [editForm,setEditForm]= React.useState({});
    const [adding,  setAdding]  = React.useState(false);
    const [newForm, setNewForm] = React.useState({
      scope:'stock', label:'', description:'', logic_type:'manual', params:'{}',
    });
    const [manualVals, setManualVals] = React.useState({});

    const load = () => fetch(API('/api/signals/config'))
      .then(r=>r.ok?r.json():[]).then(setConfigs).catch(()=>{});

    React.useEffect(() => { load(); }, []);

    const SCOPE_LABEL = { market:'종합현황', stock:'개별종목' };
    const LOGIC_LABEL = {
      supply_trend:'수급추세', threshold:'임계값', ma_trend:'이평선추세',
      ma_position:'이평선위치', financial:'재무', price_position:'주가위치', manual:'수동입력',
    };
    const SIG_EMOJI = { green:'🟢', yellow:'🟡', red:'🔴' };

    const saveEdit = async () => {
      await fetch(API(`/api/signals/config/${editId}`), {
        method:'PUT', headers:{'Content-Type':'application/json'},
        body: JSON.stringify(editForm),
      });
      setEditId(null); load();
    };

    const toggleActive = async (id, current) => {
      await fetch(API(`/api/signals/config/${id}`), {
        method:'PUT', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({is_active: current ? 0 : 1}),
      });
      load();
    };

    const deleteConfig = async (id) => {
      await fetch(API(`/api/signals/config/${id}`), { method:'DELETE' });
      load();
    };

    const addConfig = async () => {
      await fetch(API('/api/signals/config'), {
        method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify(newForm),
      });
      setAdding(false);
      setNewForm({scope:'stock',label:'',description:'',logic_type:'manual',params:'{}'});
      load();
    };

    const setManual = async (id, sig, val, desc) => {
      await fetch(API(`/api/signals/manual/${id}`), {
        method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({signal:sig, value:parseFloat(val)||0, description:desc}),
      });
    };

    const inputS = {
      padding:'0.3rem 0.5rem', borderRadius:'5px', fontSize:'0.8rem',
      background:'rgba(15,23,42,0.07)', border:'1px solid var(--glass-border)',
      color:'var(--text-primary)',
    };

    const marketCfgs = configs.filter(c=>c.scope==='market');
    const stockCfgs  = configs.filter(c=>c.scope==='stock');

    const renderGroup = (title, cfgs) => (
      <div className="glass-panel" style={{padding:'1rem',marginBottom:'0.75rem'}}>
        <div style={{display:'flex',justifyContent:'space-between',alignItems:'center',marginBottom:'0.75rem'}}>
          <h4 style={{fontSize:'0.85rem',fontWeight:700,color:'var(--accent-mint)'}}>{title}</h4>
        </div>
        <div style={{display:'flex',flexDirection:'column',gap:'0.4rem'}}>
          {cfgs.map(c => editId === c.id ? (
            <div key={c.id} style={{padding:'0.6rem',borderRadius:'6px',background:'rgba(37,99,235,0.05)',border:'1px solid rgba(37,99,235,0.2)'}}>
              <div style={{display:'grid',gridTemplateColumns:'1fr 1fr',gap:'0.4rem',marginBottom:'0.4rem'}}>
                <input value={editForm.label||''} onChange={e=>setEditForm(p=>({...p,label:e.target.value}))}
                  placeholder="표시명" style={inputS}/>
                <input value={editForm.description||''} onChange={e=>setEditForm(p=>({...p,description:e.target.value}))}
                  placeholder="설명" style={inputS}/>
              </div>
              <input value={editForm.params||''} onChange={e=>setEditForm(p=>({...p,params:e.target.value}))}
                placeholder='파라미터 JSON (예: {"days":5})' style={{...inputS,width:'100%',marginBottom:'0.4rem'}}/>
              {c.logic_type === 'manual' && (
                <div style={{display:'flex',gap:'0.4rem',marginBottom:'0.4rem',alignItems:'center'}}>
                  <span style={{fontSize:'0.75rem',color:'var(--text-secondary)'}}>수동값:</span>
                  <input value={manualVals[c.id]?.val||''} onChange={e=>setManualVals(p=>({...p,[c.id]:{...p[c.id],val:e.target.value}}))}
                    placeholder="값" style={{...inputS,width:'80px'}}/>
                  <input value={manualVals[c.id]?.desc||''} onChange={e=>setManualVals(p=>({...p,[c.id]:{...p[c.id],desc:e.target.value}}))}
                    placeholder="설명" style={{...inputS,flex:1}}/>
                  {['green','yellow','red'].map(s=>(
                    <button key={s} onClick={()=>setManual(c.id,s,manualVals[c.id]?.val||0,manualVals[c.id]?.desc||'')}
                      style={{padding:'0.2rem 0.5rem',borderRadius:'4px',cursor:'pointer',fontSize:'0.75rem',
                        background:'rgba(15,23,42,0.05)',border:'1px solid var(--glass-border)',color:'var(--text-primary)'}}>
                      {SIG_EMOJI[s]}
                    </button>
                  ))}
                </div>
              )}
              <div style={{display:'flex',gap:'0.4rem'}}>
                <button onClick={saveEdit} style={{padding:'0.25rem 0.7rem',borderRadius:'5px',background:'var(--accent-mint)',border:'none',color:'#000',cursor:'pointer',fontSize:'0.75rem',fontWeight:700}}>저장</button>
                <button onClick={()=>setEditId(null)} style={{padding:'0.25rem 0.7rem',borderRadius:'5px',background:'transparent',border:'1px solid var(--glass-border)',color:'var(--text-secondary)',cursor:'pointer',fontSize:'0.75rem'}}>취소</button>
              </div>
            </div>
          ) : (
            <div key={c.id} style={{display:'flex',alignItems:'center',gap:'0.5rem',padding:'0.4rem 0.6rem',borderRadius:'6px',background:'rgba(15,23,42,0.03)',border:'1px solid var(--glass-border)',opacity:c.is_active?1:0.45}}>
              <span style={{fontSize:'0.78rem',fontWeight:600,flex:1}}>{c.label}</span>
              <span style={{fontSize:'0.68rem',color:'var(--text-secondary)',padding:'0.1rem 0.4rem',background:'rgba(15,23,42,0.05)',borderRadius:'4px'}}>{LOGIC_LABEL[c.logic_type]||c.logic_type}</span>
              <span style={{fontSize:'0.68rem',color:'var(--text-secondary)',maxWidth:'160px',overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap'}}>{c.description}</span>
              <button onClick={()=>{setEditId(c.id);setEditForm({label:c.label,description:c.description,params:c.params,is_active:c.is_active?1:0});}}
                style={{padding:'0.15rem 0.5rem',borderRadius:'4px',background:'rgba(37,99,235,0.1)',border:'1px solid rgba(37,99,235,0.3)',color:'var(--accent-mint)',cursor:'pointer',fontSize:'0.7rem'}}>수정</button>
              <button onClick={()=>toggleActive(c.id,c.is_active)}
                style={{padding:'0.15rem 0.5rem',borderRadius:'4px',background:c.is_active?'rgba(217,119,6,0.1)':'rgba(15,23,42,0.05)',border:'1px solid rgba(15,23,42,0.2)',color:c.is_active?'#b45309':'#1e293b',cursor:'pointer',fontSize:'0.7rem'}}>
                {c.is_active?'활성':'비활성'}
              </button>
              <button onClick={()=>deleteConfig(c.id)}
                style={{padding:'0.15rem 0.5rem',borderRadius:'4px',background:'rgba(220,38,38,0.1)',border:'1px solid rgba(220,38,38,0.3)',color:'#dc2626',cursor:'pointer',fontSize:'0.7rem'}}>삭제</button>
            </div>
          ))}
        </div>
      </div>
    );

    return (
      <div className="glass-panel" style={{padding:'1.2rem'}}>
        <div style={{display:'flex',justifyContent:'space-between',alignItems:'center',marginBottom:'1rem'}}>
          <h3 style={{fontSize:'0.9rem',fontWeight:700,color:'var(--accent-purple)',display:'flex',alignItems:'center',gap:'0.5rem'}}>
            📊 시그널 보드 설정
          </h3>
          <button onClick={()=>setAdding(v=>!v)}
            style={{padding:'0.3rem 0.8rem',borderRadius:'6px',background:'rgba(124,58,237,0.15)',border:'1px solid rgba(124,58,237,0.4)',color:'var(--accent-purple)',cursor:'pointer',fontSize:'0.8rem',fontWeight:600}}>
            + 시그널 추가
          </button>
        </div>

        {adding && (
          <div style={{padding:'0.8rem',borderRadius:'8px',background:'rgba(124,58,237,0.05)',border:'1px solid rgba(124,58,237,0.2)',marginBottom:'0.75rem'}}>
            <div style={{display:'grid',gridTemplateColumns:'1fr 1fr 1fr',gap:'0.4rem',marginBottom:'0.4rem'}}>
              <select value={newForm.scope} onChange={e=>setNewForm(p=>({...p,scope:e.target.value}))}
                style={{...inputS}}>
                <option value="market">종합현황</option>
                <option value="stock">개별종목</option>
              </select>
              <input value={newForm.label} onChange={e=>setNewForm(p=>({...p,label:e.target.value}))}
                placeholder="표시명" style={inputS}/>
              <select value={newForm.logic_type} onChange={e=>setNewForm(p=>({...p,logic_type:e.target.value}))}
                style={inputS}>
                <option value="manual">수동입력</option>
                <option value="threshold">임계값</option>
                <option value="supply_trend">수급추세</option>
                <option value="ma_trend">이평선추세</option>
                <option value="financial">재무</option>
              </select>
            </div>
            <input value={newForm.description} onChange={e=>setNewForm(p=>({...p,description:e.target.value}))}
              placeholder="설명" style={{...inputS,width:'100%',marginBottom:'0.4rem'}}/>
            <input value={newForm.params} onChange={e=>setNewForm(p=>({...p,params:e.target.value}))}
              placeholder='파라미터 JSON' style={{...inputS,width:'100%',marginBottom:'0.4rem'}}/>
            <div style={{display:'flex',gap:'0.4rem'}}>
              <button onClick={addConfig} style={{padding:'0.3rem 0.8rem',borderRadius:'5px',background:'var(--accent-purple)',border:'none',color:'#fff',cursor:'pointer',fontSize:'0.78rem',fontWeight:700}}>추가</button>
              <button onClick={()=>setAdding(false)} style={{padding:'0.3rem 0.8rem',borderRadius:'5px',background:'transparent',border:'1px solid var(--glass-border)',color:'var(--text-secondary)',cursor:'pointer',fontSize:'0.78rem'}}>취소</button>
            </div>
          </div>
        )}

        {renderGroup('📊 종합현황 시그널', marketCfgs)}
        {renderGroup('🔍 개별종목 시그널', stockCfgs)}

        <p style={{fontSize:'0.7rem',color:'rgba(15,23,42,0.88)',marginTop:'0.5rem'}}>
          🟢 매수/보유 &nbsp; 🟡 관망/주의 &nbsp; 🔴 매도/회피 &nbsp;
          수동입력 시그널은 수정 버튼 클릭 후 값 입력
        </p>
      </div>
    );
  };



// ── SettingsView (module-level: App 재렌더와 무관하게 안정적인 컴포넌트 identity 유지) ──
  const SettingsView = () => {
    const [cfg] = React.useState({
      price_interval:  60,    // 주가 수집 주기 (초)
      supply_interval: 300,   // 수급 수집 주기 (초)
      supply_after_close: 1800, // 장마감 후 수급 주기 (초)
      kis_enabled:     true,
      naver_enabled:   true,
      dart_enabled:    true,
    });
    const [sysInfo, setSysInfo] = React.useState(null);
    const [portfolioLocked, setPortfolioLocked] = React.useState(false);

    React.useEffect(() => {
      fetch(API('/api/realtime/prices'))
        .then(r => {
          if (r.status === 401 || r.status === 403) {
            setPortfolioLocked(true);
            return null;
          }
          if (!r.ok) throw new Error(`HTTP ${r.status}`);
          return r.json();
        })
        .then(d => { if (d) { setSysInfo(d); setPortfolioLocked(false); } })
        .catch(() => { setSysInfo(null); });
    }, []);

    const fmtSec = (s) => s >= 3600 ? (s/3600).toFixed(0)+'시간' : s >= 60 ? (s/60).toFixed(0)+'분' : s+'초';

    const sources = [
      { key:'kis_enabled',   name:'KIS API',    desc:'체결내역·주가 실시간', color:'#a16207' },
      { key:'naver_enabled', name:'네이버 금융', desc:'수급·시장정보·종목정보', color:'#047857' },
      { key:'dart_enabled',  name:'DART',        desc:'재무제표 (자정 배치)', color:'#2563eb' },
    ];

    const intervals = [
      { key:'price_interval',       label:'주가 수집 주기',      unit:'초', min:30,  max:300 },
      { key:'supply_interval',      label:'장중 수급 주기',      unit:'초', min:60,  max:600 },
      { key:'supply_after_close',   label:'장마감 후 수급 주기', unit:'초', min:600, max:3600 },
    ];

    return (
      <div className="fade-in" style={{ display:'flex', flexDirection:'column', gap:'1.2rem', maxWidth:'800px' }}>
        <div className="section-title">
          <Database size={20} color="var(--accent-purple)" />
          <h2>시스템 설정</h2>
        </div>

        {/* 데이터 소스 */}
        <div className="glass-panel" style={{ padding:'1.2rem' }}>
          <h3 style={{ fontSize:'0.9rem', fontWeight:700, marginBottom:'1rem', color:'var(--text-secondary)' }}>데이터 소스</h3>
          <div style={{ display:'flex', flexDirection:'column', gap:'0.8rem' }}>
            {sources.map(s => (
              <div key={s.key} style={{ display:'flex', alignItems:'center', justifyContent:'space-between',
                padding:'0.8rem 1rem', borderRadius:'8px', background:'rgba(15,23,42,0.03)',
                border:'1px solid var(--glass-border)' }}>
                <div>
                  <span style={{ fontWeight:700, color:s.color }}>{s.name}</span>
                  <span style={{ fontSize:'0.75rem', color:'var(--text-secondary)', marginLeft:'0.8rem' }}>{s.desc}</span>
                </div>
                <button disabled title="백엔드 설정 API 연결 전까지 읽기 전용" style={{
                  width:'44px', height:'24px', borderRadius:'12px', border:'none', cursor:'not-allowed',
                  background: cfg[s.key] ? 'var(--accent-mint)' : 'rgba(15,23,42,0.15)',
                  transition:'background 0.2s', position:'relative',
                }}>
                  <div style={{ position:'absolute', top:'3px', left: cfg[s.key]?'23px':'3px',
                    width:'18px', height:'18px', borderRadius:'50%', background:'white', transition:'left 0.2s' }}/>
                </button>
              </div>
            ))}
          </div>
        </div>

        {/* 수집 주기 */}
        <div className="glass-panel" style={{ padding:'1.2rem' }}>
          <h3 style={{ fontSize:'0.9rem', fontWeight:700, marginBottom:'1rem', color:'var(--text-secondary)' }}>데이터 수집 주기</h3>
          <div style={{ display:'flex', flexDirection:'column', gap:'1rem' }}>
            {intervals.map(iv => (
              <div key={iv.key} style={{ display:'grid', gridTemplateColumns:'1fr auto auto', alignItems:'center', gap:'1rem' }}>
                <div>
                  <p style={{ fontWeight:600, fontSize:'0.85rem' }}>{iv.label}</p>
                  <p style={{ fontSize:'0.72rem', color:'var(--text-secondary)' }}>현재: {fmtSec(cfg[iv.key])}</p>
                </div>
                <input type="range" min={iv.min} max={iv.max} step={iv.min}
                  value={cfg[iv.key]} disabled title="백엔드 설정 API 연결 전까지 읽기 전용"
                  style={{ width:'160px', accentColor:'var(--accent-mint)', cursor:'not-allowed', opacity:0.55 }}/>
                <span style={{ fontSize:'0.8rem', color:'var(--accent-mint)', minWidth:'50px', textAlign:'right' }}>
                  {fmtSec(cfg[iv.key])}
                </span>
              </div>
            ))}
          </div>
        </div>

        {/* 시스템 현황 요약 */}
        <div className="glass-panel" style={{ padding:'1.2rem' }}>
          <h3 style={{ fontSize:'0.9rem', fontWeight:700, marginBottom:'1rem', color:'var(--text-secondary)' }}>시스템 현황</h3>
          <div style={{ display:'grid', gridTemplateColumns:'repeat(3,1fr)', gap:'0.75rem' }}>
            {[
              { label:'백엔드',    val:'FastAPI (Python 3.11)', color:'var(--accent-mint)' },
              { label:'데이터베이스', val:'SQLite',             color:'#2563eb' },
              { label:'외부 접속', val:'stock.leanguy.cloud',   color:'#7c3aed' },
              { label:'장 상태',   val: isKRMarketOpen() ? '장중' : '장마감', color:'inherit' },
              { label:'주가 수집', val:`${cfg.price_interval}초 주기`, color:'inherit' },
              { label:'수급 수집', val:`${fmtSec(cfg.supply_interval)} 주기`, color:'inherit' },
            ].map(item => (
              <div key={item.label} style={{ padding:'0.8rem', borderRadius:'8px', background:'rgba(15,23,42,0.03)', border:'1px solid var(--glass-border)' }}>
                <p style={{ fontSize:'0.7rem', color:'var(--text-secondary)', marginBottom:'0.3rem' }}>{item.label}</p>
                <p style={{ fontSize:'0.85rem', fontWeight:600, color:item.color }}>{item.val}</p>
              </div>
            ))}
          </div>
        </div>

        {portfolioLocked && (
          <div className="glass-panel" style={{ padding:'1rem', color:'var(--text-secondary)', fontSize:'0.8rem' }}>
            🔒 로그인 후 표시 (내 투자 연동 데이터)
          </div>
        )}

        <div style={{ padding:'0.65rem 0.85rem', borderRadius:6, background:'rgba(217,119,6,0.08)',
          border:'1px solid rgba(217,119,6,0.25)', color:'#b45309', fontSize:'0.72rem', lineHeight:1.55 }}>
          현재 설정 화면은 읽기 전용입니다. 실제 스케줄러 설정 API가 연결되기 전에는 데이터 소스와 수집 주기를 변경하거나 저장할 수 없습니다.
        </div>
        {/* 추세추종 필터 파라미터 */}
        <div className="glass-panel" style={{ padding:'1.2rem' }}>
          <h3 style={{ fontSize:'0.9rem', fontWeight:700, marginBottom:'1rem', color:'var(--text-secondary)',
            display:'flex', alignItems:'center', gap:'0.5rem' }}>
            <TrendingUp size={16} color="var(--accent-mint)"/> 추세추종 필터 파라미터 (미너비니 3단계)
          </h3>
          <div style={{ display:'flex', flexDirection:'column', gap:'0.5rem' }}>
            {[
              { stage:'[1단계] 유동성',    params:[
                  { label:'시가총액 최소',      value:'1,000억 이상',    desc:'잡주·소형주 제외' },
                  { label:'거래대금 최소',      value:'5일 평균 100억↑', desc:'volume×close 기준' },
              ]},
              { stage:'[2단계] 추세 템플릿', params:[
                  { label:'MA120/200 조건',   value:'현재가 > MA120, MA200', desc:'장기 추세 위' },
                  { label:'장기 정배열',       value:'MA120 > MA200',   desc:'골든크로스 확인' },
                  { label:'신고가 근접',       value:'52주 고점 -20% 이내', desc:'매물대 없는 구간' },
                  { label:'단기 정배열',       value:'현재가>MA5>MA20>MA60', desc:'완전정배열 필수(부분 허용)' },
              ]},
              { stage:'[3단계] 진입 트리거', params:[
                  { label:'RSI(14) 최소',     value:'60 이상 (필수)',   desc:'상승 모멘텀 확인' },
                  { label:'거래량 폭발 기준', value:'20일 평균 × 2.0배', desc:'+3점, 1.5배=+2점' },
                  { label:'BB 스퀴즈',        value:'밴드폭 최소 × 1.5 이내 + BB 상단 돌파', desc:'+3점' },
              ]},
              { stage:'등급 임계점',         params:[
                  { label:'강력매수',         value:'점수 ≥ 20점',     desc:'' },
                  { label:'매수',             value:'점수 ≥ 14점',     desc:'' },
                  { label:'관심',             value:'점수 ≥ 10점',     desc:'' },
              ]},
            ].map(group => (
              <div key={group.stage} style={{ padding:'0.75rem', borderRadius:'8px',
                background:'rgba(15,23,42,0.02)', border:'1px solid var(--glass-border)' }}>
                <p style={{ fontSize:'0.78rem', fontWeight:700, color:'var(--accent-mint)', marginBottom:'0.5rem' }}>
                  {group.stage}
                </p>
                <div style={{ display:'grid', gridTemplateColumns:'repeat(auto-fill,minmax(260px,1fr))', gap:'0.3rem 1rem' }}>
                  {group.params.map(p => (
                    <div key={p.label} style={{ display:'flex', alignItems:'baseline', gap:'0.4rem' }}>
                      <span style={{ fontSize:'0.72rem', color:'rgba(15,23,42,0.88)', minWidth:'120px' }}>{p.label}</span>
                      <span style={{ fontSize:'0.72rem', color:'rgba(15,23,42,0.88)', fontWeight:600 }}>{p.value}</span>
                      {p.desc && <span style={{ fontSize:'0.65rem', color:'rgba(15,23,42,0.88)' }}>({p.desc})</span>}
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>

        <TelegramSettings />
        <SignalSettings />
      </div>
    );
  };

// ── AnnualEmploymentByReportView (module-level: App 재렌더와 무관하게 안정적인 컴포넌트 identity 유지) ──
  const AnnualEmploymentByReportView = () => {
    // ── 연간 고용인원 추이 탭 (사업보고서 기준) ──
    const [annualQ, setAnnualQ]           = React.useState('');
    const [annualResults, setAnnualResults] = React.useState([]);
    const [annualLoading, setAnnualLoading] = React.useState(false);
    const [selectedCompany, setSelectedCompany] = React.useState(null);
    const [years, setYears]               = React.useState('3');
    const [topRows, setTopRows]           = React.useState([]);
    const [topLoading, setTopLoading]     = React.useState(true);
    const [topSort, setTopSort]           = React.useState('latest');
    const [topShowAll, setTopShowAll]     = React.useState(false);
    const [topSearch, setTopSearch]       = React.useState('');
    const [empBaseYear, setEmpBaseYear]   = React.useState(null);

    React.useEffect(() => {
      setTopLoading(true);
      setTopShowAll(false);
      fetch(`/api/employment-v2/annual-top?sort_by=${topSort}`)
        .then(r => r.json())
        .then(d => {
          setTopRows(d.rows || []);
          if (d.base_year) setEmpBaseYear(d.base_year);
          setTopLoading(false);
        })
        .catch(() => setTopLoading(false));
    }, [topSort]);

    const searchAnnual = async () => {
      if (!annualQ.trim()) return;
      setAnnualLoading(true);
      try {
        const d = await fetch(`/api/employment-v2/annual-trend?q=${encodeURIComponent(annualQ)}`).then(r => r.json());
        setAnnualResults(d.results || []);
        if (d.results?.length === 1) setSelectedCompany(d.results[0]);
        else setSelectedCompany(null);
      } catch {
        setAnnualResults([]);
        setSelectedCompany(null);
      } finally {
        setAnnualLoading(false);
      }
    };

    const loadAnnualCompany = async (stockCode, stockName) => {
      setAnnualQ(stockName || stockCode);
      setAnnualLoading(true);
      try {
        const d = await fetch(`/api/employment-v2/annual-trend?q=${encodeURIComponent(stockCode)}`).then(r => r.json());
        const company = (d.results || []).find(r => r.stock_code === stockCode) || d.results?.[0] || null;
        setAnnualResults(company ? [company] : []);
        setSelectedCompany(company);
      } catch {
        setAnnualResults([]);
        setSelectedCompany(null);
      } finally {
        setAnnualLoading(false);
      }
    };

    const filterHistory = (history) => {
      if (!history) return [];
      const baseYear = empBaseYear || new Date().getFullYear() - 1;
      const cutYear = years === '1' ? String(baseYear) : years === '2' ? String(baseYear - 1) : String(baseYear - 2);
      return history.filter(h => h.ym >= cutYear);
    };

    const fmtWc = (n) => n != null ? n.toLocaleString('ko-KR') + '명' : '-';
    const diffColor2 = (v) => v > 0 ? '#dc2626' : v < 0 ? '#2563eb' : 'rgba(15,23,42,0.4)';
    const fmtDiff2 = (v) => v != null ? (v > 0 ? '+' : '') + v.toLocaleString('ko-KR') : '-';

    return (
      <div className="fade-in" style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
        <div className="glass-panel" style={{ padding: '0.7rem 1.2rem', display: 'flex', gap: '1.5rem', flexWrap: 'wrap', fontSize: '0.78rem', alignItems: 'center' }}>
          <span>📊 기업별 고용인원 연간 추이 — <strong style={{color:'#047857'}}>사업보고서</strong> 기준 ({empBaseYear ? `${empBaseYear-2}~${empBaseYear}년 연말 기준` : '연말 기준'})</span>
          <span style={{color:'var(--text-secondary)'}}>• 직접 고용인원만 집계 (자회사 제외)</span>
          <span style={{color:'var(--text-secondary)'}}>• 482개 상장기업 대상</span>
          <span style={{color:'#b45309', marginLeft:'auto'}}>⚠️ 국민연금과 다른 기준의 사업보고서 데이터</span>
        </div>

        <div className="glass-panel" style={{ padding: '1rem 1.2rem' }}>
          <div style={{ display:'flex', alignItems:'center', gap:'0.5rem', flexWrap:'wrap' }}>
            <span style={{ fontWeight:700, color:'var(--text-primary)', fontSize:'0.88rem' }}>기업별 장기 고용 범위 조회</span>
            <input value={annualQ} onChange={e => setAnnualQ(e.target.value)} onKeyDown={e => e.key === 'Enter' && searchAnnual()}
              placeholder="종목명 또는 코드"
              style={{ padding:'0.32rem 0.65rem', borderRadius:'6px', background:'rgba(15,23,42,0.07)', border:'1px solid rgba(15,23,42,0.2)', color:'var(--text-primary)', fontSize:'0.78rem', width:'170px' }} />
            <button onClick={searchAnnual} style={{ padding:'0.32rem 0.8rem', borderRadius:'6px', border:'1px solid rgba(37,99,235,0.5)', background:'rgba(37,99,235,0.16)', color:'#2563eb', cursor:'pointer' }}>조회</button>
            {annualLoading && <span style={{ fontSize:'0.72rem', color:'rgba(15,23,42,0.88)' }}>불러오는 중...</span>}
          </div>

          {annualResults.length > 1 && (
            <div style={{ display:'flex', gap:'0.35rem', flexWrap:'wrap', marginTop:'0.7rem' }}>
              {annualResults.map(company => (
                <button key={company.stock_code} onClick={() => setSelectedCompany(company)} style={{ padding:'0.25rem 0.6rem', borderRadius:'5px', border:'1px solid rgba(15,23,42,0.2)', background:'rgba(15,23,42,0.05)', color:'var(--text-primary)', cursor:'pointer' }}>
                  {company.stock_name} ({company.stock_code})
                </button>
              ))}
            </div>
          )}

          {selectedCompany && (
            <div style={{ marginTop:'0.85rem' }}>
              <div style={{ padding:'0.65rem 0.8rem', borderRadius:'7px', background:'rgba(217,119,6,0.08)', border:'1px solid rgba(217,119,6,0.28)' }}>
                <div style={{ fontSize:'0.78rem', color:'#b45309', fontWeight:700 }}>{selectedCompany.employment_scope?.label || '사업장·피보험자 기준'}</div>
                <div style={{ marginTop:'0.2rem', fontSize:'0.72rem', lineHeight:1.5, color:'rgba(15,23,42,0.88)' }}>{selectedCompany.employment_scope?.note}</div>
              </div>
              <div style={{ display:'grid', gridTemplateColumns:'repeat(auto-fit,minmax(320px,1fr))', gap:'0.75rem', marginTop:'0.75rem' }}>
                <div style={{ padding:'0.75rem', borderRadius:'8px', background:'rgba(37,99,235,0.06)', border:'1px solid rgba(37,99,235,0.2)' }}>
                  <div style={{ fontSize:'0.76rem', fontWeight:700, color:'#2563eb', marginBottom:'0.5rem' }}>사업보고서 직접고용</div>
                  <div style={{ display:'flex', gap:'0.65rem', flexWrap:'wrap' }}>
                    {(selectedCompany.history || []).slice(-6).map(row => <span key={row.ym} style={{ fontSize:'0.72rem' }}><span style={{ color:'rgba(15,23,42,0.88)' }}>{row.ym}</span> {fmtWc(row.worker_count)}</span>)}
                    {!selectedCompany.history?.length && <span style={{ color:'rgba(15,23,42,0.88)', fontSize:'0.72rem' }}>자료 없음</span>}
                  </div>
                </div>
                <div style={{ padding:'0.75rem', borderRadius:'8px', background:'rgba(5,150,105,0.06)', border:'1px solid rgba(5,150,105,0.2)' }}>
                  <div style={{ fontSize:'0.76rem', fontWeight:700, color:'#047857', marginBottom:'0.5rem' }}>공식 고용보험 피보험자 장기 이력</div>
                  <div style={{ display:'flex', gap:'0.65rem', flexWrap:'wrap', maxHeight:'120px', overflowY:'auto' }}>
                    {(selectedCompany.official_history || []).map(row => (
                      <span key={row.year} title={`사업장 ${row.workplace_count?.toLocaleString('ko-KR') || '-'}개 · 연결 ${row.match_quality}`} style={{ fontSize:'0.72rem' }}>
                        <span style={{ color:'rgba(15,23,42,0.88)' }}>{row.year}</span> {fmtWc(row.worker_count)}
                        {row.match_quality !== 'exact_biz_no' && <sup style={{ color:'#b45309', marginLeft:'2px' }}>*</sup>}
                      </span>
                    ))}
                    {!selectedCompany.official_history?.length && <span style={{ color:'rgba(15,23,42,0.88)', fontSize:'0.72rem' }}>자료 없음</span>}
                  </div>
                  <div style={{ marginTop:'0.5rem', fontSize:'0.65rem', color:'rgba(15,23,42,0.88)' }}>* 교차표 연결 자료. 연결 방식 표시이며 무효 처리가 아닙니다.</div>
                </div>
              </div>
            </div>
          )}
        </div>

        <div className="glass-panel" style={{ overflow: 'hidden' }}>
          <div style={{ padding: '0.8rem 1.2rem', borderBottom: '1px solid rgba(15,23,42,0.2)', display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
            <span style={{ fontWeight: 600, color: 'var(--text-primary)', fontSize: '0.88rem' }}>📋 전체 기업 연간 인원 현황 (사업보고서 기준, 2025-12)</span>
            <input placeholder="종목명 검색..." value={topSearch} onChange={e => { setTopSearch(e.target.value); setTopShowAll(false); }}
              style={{ padding:'0.22rem 0.6rem', borderRadius:'5px', background:'rgba(15,23,42,0.07)', border:'1px solid rgba(15,23,42,0.2)', color:'var(--text-primary)', fontSize:'0.78rem', width:'140px' }} />
            <div style={{ marginLeft: 'auto', display: 'flex', gap: '0.3rem' }}>
              {[['latest','최신인원순'],['growth','1년 증가순'],['name','이름순']].map(([k,l]) => (
                <button key={k} onClick={() => setTopSort(k)} style={{
                  padding: '0.22rem 0.6rem', borderRadius: '5px', fontSize: '0.75rem', cursor: 'pointer',
                  fontWeight: topSort === k ? 700 : 400,
                  background: topSort === k ? 'rgba(37,99,235,0.15)' : 'transparent',
                  color: topSort === k ? '#2563eb' : 'rgba(15,23,42,0.88)',
                  border: `1px solid ${topSort === k ? '#2563eb' : 'rgba(15,23,42,0.15)'}`,
                }}>{l}</button>
              ))}
            </div>
          </div>
          {topLoading ? (
            <div style={{ padding: '2rem', textAlign: 'center', color: 'rgba(15,23,42,0.88)' }}>로딩 중...</div>
          ) : (() => {
            const filteredTop = topSearch
              ? topRows.filter(r => r.stock_name?.includes(topSearch) || r.stock_code?.includes(topSearch))
              : topRows;
            const visibleTop = topShowAll ? filteredTop : filteredTop.slice(0, 15);
            return (
            <div style={{ overflowX: 'auto', overflowY: 'clip' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.81rem' }}>
                <thead>
                  <tr>
                    {(() => {
                      const by = empBaseYear || 2025;
                      return ['#','종목명','섹터',`${by}년말`,`${by-1}년말`,`${by-2}년말`,'1년 증감','2년 증감'];
                    })().map((h,i) => (
                      <th key={i} style={{
                        padding: '0.55rem 0.8rem', textAlign: i <= 2 ? 'left' : 'right',
                        color: '#1e293b', borderBottom: '2px solid rgba(37,99,235,0.5)',
                        fontWeight: 600, background: 'rgba(30,58,138,0.4)',
                        whiteSpace: 'nowrap', position: 'sticky', top: 0, zIndex: 5,
                      }}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {visibleTop.map((r, i) => (
                    <tr key={r.stock_code} style={{ cursor: 'pointer', transition: 'background 0.12s' }}
                      onClick={() => loadAnnualCompany(r.stock_code, r.stock_name)}
                      onMouseOver={e => e.currentTarget.style.background = 'rgba(15,23,42,0.04)'}
                      onMouseOut={e => e.currentTarget.style.background = 'transparent'}>
                      <td style={{ padding:'0.45rem 0.8rem', borderBottom:'1px solid rgba(15,23,42,0.2)', textAlign:'center', color:'rgba(15,23,42,0.88)', fontSize:'0.73rem' }}>{i+1}</td>
                      <td style={{ padding:'0.45rem 0.8rem', borderBottom:'1px solid rgba(15,23,42,0.2)', fontWeight:600 }}>
                        {r.market && <span style={{ fontSize:'0.6rem', padding:'0.08rem 0.3rem', borderRadius:'3px', marginRight:'0.3rem',
                          background: (r.market==='유가증권'||r.market==='KOSPI') ? 'rgba(37,99,235,0.18)' : 'rgba(5,150,105,0.18)',
                          color: (r.market==='유가증권'||r.market==='KOSPI') ? '#2563eb' : '#047857',
                          border: `1px solid ${(r.market==='유가증권'||r.market==='KOSPI') ? 'rgba(37,99,235,0.3)' : 'rgba(5,150,105,0.3)'}`
                        }}>{(r.market==='유가증권')?'KOSPI':(r.market==='코스닥')?'KOSDAQ':r.market}</span>}
                        {r.stock_name}
                      </td>
                      <td style={{ padding:'0.45rem 0.8rem', borderBottom:'1px solid rgba(15,23,42,0.2)', color:'rgba(15,23,42,0.88)', fontSize:'0.74rem' }}>{r.sector||'-'}</td>
                      <td style={{ padding:'0.45rem 0.8rem', borderBottom:'1px solid rgba(15,23,42,0.2)', textAlign:'right', fontWeight:700, color:'#047857' }}>{fmtWc(r.cnt_base)}</td>
                      <td style={{ padding:'0.45rem 0.8rem', borderBottom:'1px solid rgba(15,23,42,0.2)', textAlign:'right', color:'rgba(15,23,42,0.88)' }}>{fmtWc(r.cnt_1y_ago)}</td>
                      <td style={{ padding:'0.45rem 0.8rem', borderBottom:'1px solid rgba(15,23,42,0.2)', textAlign:'right', color:'rgba(15,23,42,0.88)', fontSize:'0.78rem' }}>{fmtWc(r.cnt_2y_ago)}</td>
                      <td style={{ padding:'0.45rem 0.8rem', borderBottom:'1px solid rgba(15,23,42,0.2)', textAlign:'right', fontWeight:600, color:diffColor2(r.diff_1y) }}>{fmtDiff2(r.diff_1y)}</td>
                      <td style={{ padding:'0.45rem 0.8rem', borderBottom:'1px solid rgba(15,23,42,0.2)', textAlign:'right', fontSize:'0.78rem', color:diffColor2(r.diff_2y) }}>{fmtDiff2(r.diff_2y)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!topShowAll && filteredTop.length > 15 && (
                <div style={{ padding:'0.8rem', textAlign:'center', borderTop:'1px solid rgba(15,23,42,0.2)' }}>
                  <button onClick={() => setTopShowAll(true)} style={{ padding:'0.35rem 1.2rem', borderRadius:'7px', fontSize:'0.8rem', cursor:'pointer', background:'rgba(15,23,42,0.07)', color:'rgba(15,23,42,0.88)', border:'1px solid rgba(15,23,42,0.2)' }}>
                    전체 보기 ({filteredTop.length - 15}개 더)
                  </button>
                </div>
              )}
            </div>
            );
          })()}
          <div style={{ padding:'0.5rem 1rem', borderTop:'1px solid rgba(15,23,42,0.2)', fontSize:'0.67rem', color:'rgba(15,23,42,0.88)' }}>
            📋 사업보고서 기준 직접 고용인원 · 행 클릭 시 추이 차트 표시
          </div>
        </div>
      </div>
    );
  };

// ── EmploymentView (module-level: App 재렌더와 무관하게 안정적인 컴포넌트 identity 유지) ──
  const EmploymentView = () => {
    const [empTab, setEmpTab] = React.useState('company');

    return (
      <div className="fade-in" style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
        <div className="glass-panel" style={{ padding: '0.8rem 1.4rem', display: 'flex', alignItems: 'center', gap: '0.5rem', overflowX: 'auto', flexShrink: 0 }}>
          {[['company','🏭 국민연금 현황'],['nps_trend','👥 기업별 국민연금'],['company_chart','📈 기업별 그래프'],['nps','📋 사업보고서 인원']].map(([k, lbl]) => (
            <button key={k} onClick={() => setEmpTab(k)} style={{
              padding: '0.35rem 0.9rem', borderRadius: '7px', fontSize: '0.82rem', cursor: 'pointer',
              fontWeight: empTab === k ? 700 : 500,
              border: `1px solid ${empTab===k ? 'var(--accent-mint)' : 'var(--glass-border)'}`,
              background: empTab === k ? 'rgba(37,99,235,0.15)' : 'transparent',
              color: empTab === k ? 'var(--accent-mint)' : 'var(--text-secondary)',
            }}>{lbl}</button>
          ))}
        </div>

        <div className="glass-panel" style={{
          padding: '0.75rem 1rem',
          border: '1px solid rgba(217,119,6,0.35)',
          background: 'rgba(217,119,6,0.08)',
          fontSize: '0.76rem',
          lineHeight: 1.55,
          color: 'rgba(15,23,42,0.88)'
        }}>
          <div style={{ fontWeight: 700, color: '#b45309', marginBottom: '0.22rem' }}>고용정보 해석 한계점</div>
          <div>1) 사업보고서 인원은 연말 직접고용 기준이며, WLB/NPS는 사업장·피보험자 기준으로 집계되어 모수가 다를 수 있습니다.</div>
          <div>2) NPS는 월별 취득/상실(증감) 흐름 데이터로, 절대 인원 1:1 비교 지표가 아닙니다.</div>
          <div>3) 보험/건설/유통 등 일부 업종은 특고·사업장 구조 영향으로 괴리가 크게 발생할 수 있어 추세 중심으로 해석해야 합니다.</div>
        </div>

        {empTab === 'company' && <EmploymentYearlyView />}
        {empTab === 'nps_trend' && <NpsTrendView />}
        {empTab === 'company_chart' && <CompanyChartView />}
        {empTab === 'nps' && <AnnualEmploymentByReportView />}

      </div>
    );
  };

// ── USInsightView (module-level: App 재렌더와 무관하게 안정적인 컴포넌트 identity 유지) ──
  const USInsightView = () => {
    const [tab, setTab] = React.useState('screener');
    const [rows, setRows] = React.useState([]);
    const [loading, setLoading] = React.useState(false);
    const [integrity, setIntegrity] = React.useState([]);

    const load = React.useCallback(async () => {
      setLoading(true);
      try {
        const endpoint = tab === 'screener'
          ? '/api/us/screener?limit=200&min_score=50'
          : tab === 'sector'
          ? '/api/us/sectors'
          : tab === 'longterm'
          ? '/api/us/long-term-picks?limit=200'
          : '/api/us/new-opportunities?limit=200';
        const r = await fetch(API(endpoint));
        const d = r.ok ? await r.json() : [];
        setRows(Array.isArray(d) ? d : []);
      } catch {
        setRows([]);
      } finally {
        setLoading(false);
      }
    }, [tab]);

    const runIntegrity = async () => {
      setLoading(true);
      try {
        await fetch(API('/api/us/integrity/run?limit=25'), { method: 'POST' });
        const r = await fetch(API('/api/us/integrity/latest?limit=30'));
        const d = r.ok ? await r.json() : [];
        setIntegrity(Array.isArray(d) ? d : []);
      } catch {
        setIntegrity([]);
      } finally {
        setLoading(false);
      }
    };

    React.useEffect(() => { load(); }, [load]);
    React.useEffect(() => {
      fetch(API('/api/us/integrity/latest?limit=20'))
        .then(r => r.ok ? r.json() : [])
        .then(d => setIntegrity(Array.isArray(d) ? d : []))
        .catch(() => {});
    }, []);

    const num = (v, d=2) => (v == null || Number.isNaN(Number(v))) ? '-' : Number(Number(v).toFixed(d)).toLocaleString('en-US');
    const pct = (v) => (v == null || Number.isNaN(Number(v))) ? '-' : `${Number(v) >= 0 ? '+' : ''}${Number(v).toFixed(2)}%`;
    const mcap = (v) => {
      const n = Number(v||0);
      if (!n) return '-';
      if (n >= 1e12) return `$${Number((n/1e12).toFixed(2)).toLocaleString('en-US')}T`;
      if (n >= 1e9) return `$${Number((n/1e9).toFixed(2)).toLocaleString('en-US')}B`;
      return `$${n.toLocaleString('en-US')}`;
    };

    return (
      <div className="fade-in" style={{display:'flex', flexDirection:'column', gap:'1rem'}}>
        <div className="glass-panel" style={{padding:'0.8rem', display:'flex', gap:'0.4rem', alignItems:'center', flexWrap:'wrap'}}>
          {[['screener','Stock Screener'],['sector','Sector Dashboard'],['longterm','Long-Term Picks'],['newopp','New Opportunities']].map(([k,l])=>(
            <button key={k} onClick={()=>setTab(k)} style={{
              padding:'0.28rem 0.75rem', borderRadius:'6px', border:'1px solid rgba(15,23,42,0.2)',
              background: tab===k ? 'rgba(37,99,235,0.18)' : 'rgba(15,23,42,0.04)',
              color: tab===k ? '#2563eb' : 'var(--text-secondary)', cursor:'pointer', fontSize:'0.74rem', fontWeight:600
            }}>{l}</button>
          ))}
          <button onClick={runIntegrity} style={{marginLeft:'auto', padding:'0.28rem 0.75rem', borderRadius:'6px', border:'1px solid rgba(37,99,235,0.35)', background:'rgba(37,99,235,0.12)', color:'#2563eb', cursor:'pointer', fontSize:'0.74rem'}}>무결성 테스트 실행</button>
          <button onClick={load} style={{padding:'0.28rem 0.75rem', borderRadius:'6px', border:'1px solid rgba(15,23,42,0.2)', background:'rgba(15,23,42,0.06)', color:'var(--text-primary)', cursor:'pointer', fontSize:'0.74rem'}}>새로고침</button>
        </div>

        <div className="glass-panel" style={{padding:'0.75rem', overflowX:'auto'}}>
          <div style={{fontSize:'0.86rem', fontWeight:700, marginBottom:'0.45rem'}}>
            {tab==='screener' && 'Screener 결과'}
            {tab==='sector' && 'Sector Dashboard'}
            {tab==='longterm' && 'Long-Term Picks'}
            {tab==='newopp' && 'New Opportunities'}
          </div>
          {loading ? (
            <div style={{padding:'1rem', color:'var(--text-secondary)', fontSize:'0.8rem'}}>로딩 중...</div>
          ) : (
            <table style={{width:'100%', borderCollapse:'collapse', minWidth:'1100px'}}>
              <thead>
                <tr style={{borderBottom:'1px solid var(--glass-border)', color:'var(--text-secondary)', fontSize:'0.73rem'}}>
                  {tab==='sector' ? (
                    <>
                      <th style={{textAlign:'left', padding:'0.45rem'}}>Sector</th>
                      <th style={{textAlign:'right', padding:'0.45rem'}}>Count</th>
                      <th style={{textAlign:'right', padding:'0.45rem'}}>1M</th>
                      <th style={{textAlign:'right', padding:'0.45rem'}}>3M</th>
                      <th style={{textAlign:'right', padding:'0.45rem'}}>6M</th>
                      <th style={{textAlign:'right', padding:'0.45rem'}}>1Y</th>
                      <th style={{textAlign:'right', padding:'0.45rem'}}>Avg PER</th>
                      <th style={{textAlign:'right', padding:'0.45rem'}}>Rev Growth</th>
                      <th style={{textAlign:'right', padding:'0.45rem'}}>Op Margin</th>
                      <th style={{textAlign:'right', padding:'0.45rem'}}>200MA 비율</th>
                      <th style={{textAlign:'right', padding:'0.45rem'}}>Sector Score</th>
                    </>
                  ) : (
                    <>
                      <th style={{textAlign:'left', padding:'0.45rem'}}>Ticker</th>
                      <th style={{textAlign:'left', padding:'0.45rem'}}>Sector</th>
                      <th style={{textAlign:'right', padding:'0.45rem'}}>MCap</th>
                      <th style={{textAlign:'right', padding:'0.45rem'}}>1M</th>
                      <th style={{textAlign:'right', padding:'0.45rem'}}>3M</th>
                      <th style={{textAlign:'right', padding:'0.45rem'}}>6M</th>
                      <th style={{textAlign:'right', padding:'0.45rem'}}>1Y</th>
                      <th style={{textAlign:'right', padding:'0.45rem'}}>Rev YoY</th>
                      <th style={{textAlign:'right', padding:'0.45rem'}}>OPM</th>
                      <th style={{textAlign:'right', padding:'0.45rem'}}>ROE</th>
                      <th style={{textAlign:'right', padding:'0.45rem'}}>PER</th>
                      <th style={{textAlign:'right', padding:'0.45rem'}}>FCF Yield</th>
                      {tab!=='screener' && <th style={{textAlign:'left', padding:'0.45rem'}}>Type/Style</th>}
                      <th style={{textAlign:'right', padding:'0.45rem'}}>Score</th>
                    </>
                  )}
                </tr>
              </thead>
              <tbody>
                {rows.slice(0,200).map((r, i) => (
                  <tr key={`${r.ticker||r.sector}_${i}`} style={{borderBottom:'1px solid rgba(15,23,42,0.2)'}}>
                    {tab==='sector' ? (
                      <>
                        <td style={{padding:'0.45rem', fontWeight:600}}>{r.sector}</td>
                        <td style={{padding:'0.45rem', textAlign:'right'}}>{r.count}</td>
                        <td style={{padding:'0.45rem', textAlign:'right'}}>{pct(r.ret_1m)}</td>
                        <td style={{padding:'0.45rem', textAlign:'right'}}>{pct(r.ret_3m)}</td>
                        <td style={{padding:'0.45rem', textAlign:'right'}}>{pct(r.ret_6m)}</td>
                        <td style={{padding:'0.45rem', textAlign:'right'}}>{pct(r.ret_1y)}</td>
                        <td style={{padding:'0.45rem', textAlign:'right'}}>{num(r.avg_per,2)}</td>
                        <td style={{padding:'0.45rem', textAlign:'right'}}>{pct(r.avg_revenue_growth)}</td>
                        <td style={{padding:'0.45rem', textAlign:'right'}}>{pct(r.avg_op_margin)}</td>
                        <td style={{padding:'0.45rem', textAlign:'right'}}>{pct(r.above_200ma_ratio)}</td>
                        <td style={{padding:'0.45rem', textAlign:'right', fontWeight:700}}>{num(r.sector_score,1)}</td>
                      </>
                    ) : (
                      <>
                        <td style={{padding:'0.45rem', fontWeight:600}}>{r.ticker}</td>
                        <td style={{padding:'0.45rem'}}>{r.sector || '-'}</td>
                        <td style={{padding:'0.45rem', textAlign:'right'}}>{mcap(r.market_cap)}</td>
                        <td style={{padding:'0.45rem', textAlign:'right'}}>{pct(r.return_1m)}</td>
                        <td style={{padding:'0.45rem', textAlign:'right'}}>{pct(r.return_3m)}</td>
                        <td style={{padding:'0.45rem', textAlign:'right'}}>{pct(r.return_6m)}</td>
                        <td style={{padding:'0.45rem', textAlign:'right'}}>{pct(r.return_1y)}</td>
                        <td style={{padding:'0.45rem', textAlign:'right'}}>{pct(r.revenue_growth_yoy)}</td>
                        <td style={{padding:'0.45rem', textAlign:'right'}}>{pct(r.op_margin)}</td>
                        <td style={{padding:'0.45rem', textAlign:'right'}}>{pct(r.roe)}</td>
                        <td style={{padding:'0.45rem', textAlign:'right'}}>{num(r.per,2)}</td>
                        <td style={{padding:'0.45rem', textAlign:'right'}}>{pct(r.fcf_yield)}</td>
                        {tab!=='screener' && <td style={{padding:'0.45rem'}}>{r.style || r.opportunity_type || '-'}</td>}
                        <td style={{padding:'0.45rem', textAlign:'right', fontWeight:700}}>{num(r.total_score,1)}</td>
                      </>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        <div className="glass-panel" style={{padding:'0.75rem', overflowX:'auto'}}>
          <div style={{fontSize:'0.82rem', fontWeight:700, marginBottom:'0.4rem'}}>외부 데이터 무결성 테스트 (Yahoo vs Stooq)</div>
          <table style={{width:'100%', borderCollapse:'collapse', minWidth:'760px'}}>
            <thead>
              <tr style={{borderBottom:'1px solid var(--glass-border)', color:'var(--text-secondary)', fontSize:'0.72rem'}}>
                <th style={{textAlign:'left', padding:'0.45rem'}}>Run At</th>
                <th style={{textAlign:'left', padding:'0.45rem'}}>Ticker</th>
                <th style={{textAlign:'right', padding:'0.45rem'}}>Yahoo</th>
                <th style={{textAlign:'right', padding:'0.45rem'}}>External</th>
                <th style={{textAlign:'right', padding:'0.45rem'}}>Diff%</th>
                <th style={{textAlign:'left', padding:'0.45rem'}}>결과</th>
              </tr>
            </thead>
            <tbody>
              {integrity.slice(0,30).map((r, i)=>(
                <tr key={`${r.id||i}`} style={{borderBottom:'1px solid rgba(15,23,42,0.2)'}}>
                  <td style={{padding:'0.45rem'}}>{r.run_at}</td>
                  <td style={{padding:'0.45rem', fontWeight:600}}>{r.ticker}</td>
                  <td style={{padding:'0.45rem', textAlign:'right'}}>{num(r.yahoo_price,3)}</td>
                  <td style={{padding:'0.45rem', textAlign:'right'}}>{num(r.external_price,3)}</td>
                  <td style={{padding:'0.45rem', textAlign:'right'}}>{num(r.pct_diff,3)}%</td>
                  <td style={{padding:'0.45rem', color:r.passed? '#15803d':'#dc2626'}}>{r.passed ? 'PASS' : 'CHECK'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  };

// ── TradeAnalysis2 (module-level: App 재렌더와 무관하게 안정적인 컴포넌트 identity 유지) ──
  const TradeAnalysis2 = () => {
    const HS_API = (path) => `/hs${path}`;
    const isMobile = useIsMobile();
    const fmt  = (v) => v == null ? '-' : Math.round(v).toLocaleString('ko-KR');
    const fmtB = (v) => v == null ? '-' : `$${(v/1e9).toFixed(2)}B`;
    const fmtM = (v) => v == null ? '-' : `$${(v/1e6).toFixed(2)}M`;
    const fmtAxis = (v) => {
      if (v == null) return '-';
      if (v >= 1e9) return `$${(v / 1e9).toFixed(1)}B`;
      if (v >= 1e6) return `$${(v / 1e6).toFixed(0)}M`;
      if (v >= 1e3) return `$${(v / 1e3).toFixed(0)}K`;
      return `$${Math.round(v)}`;
    };
    const fmtKg = (v) => {
      if (v == null) return '-';
      if (v >= 1e6) return `${(v / 1e6).toFixed(2)}M kg`;
      if (v >= 1e3) return `${(v / 1e3).toFixed(1)}K kg`;
      return `${Math.round(v)} kg`;
    };
    const pct  = (v) => v == null ? <span style={{color:'rgba(15,23,42,0.88)'}}>-</span>
                       : <span style={{color: v > 0 ? '#dc2626' : v < 0 ? '#2563eb' : 'rgba(15,23,42,0.88)', fontWeight:600}}>
                           {v > 0 ? '+' : ''}{v.toFixed(1)}%
                         </span>;
    const formatCompositionLabel = (sectorNames, hsNames) => {
      const sectorParts = String(sectorNames || '')
        .split(',')
        .map((v) => v.trim())
        .filter(Boolean);
      if (sectorParts.length > 0) return sectorParts.join(' / ');
      return String(hsNames || '')
        .split(',')
        .map((v) => v.trim())
        .filter(Boolean)
        .join(' / ');
    };

    const [mainTab, setMainTab]          = React.useState('sector'); // 'sector' | 'company'

    const [sectors, setSectors]         = React.useState([]);
    const [selSector, setSelSector]     = React.useState(null);
    const [companies, setCompanies]     = React.useState([]);
    const [selCompany, setSelCompany]   = React.useState(null);
    const [compTrend, setCompTrend]     = React.useState(null);
    const [sectorHs, setSectorHs]       = React.useState(null);
    const [sectorQuantContext, setSectorQuantContext] = React.useState(null);
    const [sectorTab, setSectorTab]     = React.useState('trend');
    const [sectorHsLoading, setSectorHsLoading] = React.useState(false);
    const [sectorPeriod, setSectorPeriod] = React.useState('');
	    const [companyHs, setCompanyHs]     = React.useState(null);
	    const [companyQuantContext, setCompanyQuantContext] = React.useState(null);
    const [companyHsLoading, setCompanyHsLoading] = React.useState(false);
    const [companyPeriod, setCompanyPeriod] = React.useState('');
    const [months, setMonths]           = React.useState(24);
    const [loading, setLoading]         = React.useState(false);
    const [compLoading, setCompLoading] = React.useState(false);
    const [error, setError]             = React.useState('');
    const [tradeTriggers, setTradeTriggers] = React.useState(null);

    // 기업별 탭 전용 상태
    const [allCompanies, setAllCompanies]     = React.useState([]);
    const [allCompLoading, setAllCompLoading] = React.useState(false);
    const [allCompError, setAllCompError]     = React.useState('');
    const [allCompSearch, setAllCompSearch]   = React.useState('');
    const [allCompMonths, setAllCompMonths]   = React.useState(24);
    const [allCompSector, setAllCompSector]   = React.useState('all');
    const [selAllComp, setSelAllComp]         = React.useState(null);
    const [allCompTrend, setAllCompTrend]     = React.useState(null);
    const [allCompTrendLoading, setAllCompTrendLoading] = React.useState(false);
    const [allCompHs, setAllCompHs]           = React.useState(null);
    const [allCompHsLoading, setAllCompHsLoading] = React.useState(false);
    const [allCompHsPeriod, setAllCompHsPeriod] = React.useState('');
    // AbortController ref — 빠른 기업 전환 시 이전 요청 취소 (경합 방지)
    const allCompTrendAbortRef = React.useRef(null);

    // ── HS코드 → 기업 매핑 관리 도구 (2026-08-23 신규) ──
    // BreakdownTable의 HS 행을 클릭하면 해당 HS코드를 공유하는 기업 목록을 펼쳐 보여주고,
    // 잘못 분류된 기업을 다른 HS코드로 이동하거나 삭제할 수 있게 한다.
    const [expandedHs, setExpandedHs]     = React.useState(null); // hs_code
    const [hsMgmtData, setHsMgmtData]     = React.useState(null);
    const [hsMgmtLoading, setHsMgmtLoading] = React.useState(false);
    const [hsMgmtError, setHsMgmtError]   = React.useState('');
    const [editingMappingId, setEditingMappingId] = React.useState(null);
    const [editForm, setEditForm]         = React.useState(null);
    const [mgmtBusy, setMgmtBusy]         = React.useState(false);

    const loadHsMgmt = async (hsCode, sectorKey) => {
      setHsMgmtLoading(true); setHsMgmtError('');
      try {
        const qs = sectorKey ? `?sector_key=${encodeURIComponent(sectorKey)}` : '';
        const r = await fetch(HS_API(`/api/analysis2/hs/${hsCode}/companies${qs}`));
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        setHsMgmtData(await r.json());
      } catch (e) {
        setHsMgmtError('기업 목록을 불러오지 못했습니다: ' + e.message);
        setHsMgmtData(null);
      } finally {
        setHsMgmtLoading(false);
      }
    };

    const toggleHsRow = (hsCode, sectorKey) => {
      setEditingMappingId(null); setEditForm(null); setHsMgmtError('');
      if (expandedHs === hsCode) { setExpandedHs(null); setHsMgmtData(null); return; }
      setExpandedHs(hsCode);
      setHsMgmtData(null);
      loadHsMgmt(hsCode, sectorKey);
    };

    const refreshAfterMappingChange = (hsCode, sectorKey) => {
      // 서버가 캐시를 이미 동기적으로 재계산했으므로 즉시 재조회해도 값이 반영됨
      loadHsMgmt(hsCode, sectorKey);
      if (sectorKey) loadSectorHs(sectorKey, sectorPeriod);
      if (selCompany) loadCompanyHs(selCompany, sectorKey, companyPeriod);
      if (selAllComp) loadAllCompHs(selAllComp, allCompHsPeriod);
    };

    const startEditMapping = (company) => {
      setEditingMappingId(company.id);
      setEditForm({
        hs_code: company.__hsCode,
        hs_name: company.hs_name || hsMgmtData?.hs_info?.hs_name || '',
        sector_name: company.sector_name || '',
        mapping_status: company.mapping_status,
        note: company.note || '',
      });
    };

    const saveEditMapping = async (company, sectorKey) => {
      if (!editForm) return;
      setMgmtBusy(true); setHsMgmtError('');
      try {
        const r = await fetch(HS_API(`/api/mappings/${company.id}`), {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(editForm),
        });
        if (!r.ok) {
          const d = await r.json().catch(() => ({}));
          throw new Error(d.detail || `HTTP ${r.status}`);
        }
        setEditingMappingId(null); setEditForm(null);
        const movedHsCode = editForm.hs_code || company.__hsCode;
        // HS코드 자체를 바꿨다면 원래 코드의 관리 패널을 닫고 결과 반영만 상위에 전파
        if (movedHsCode !== company.__hsCode) {
          setExpandedHs(null); setHsMgmtData(null);
          if (sectorKey) loadSectorHs(sectorKey, sectorPeriod);
          if (selCompany) loadCompanyHs(selCompany, sectorKey, companyPeriod);
          if (selAllComp) loadAllCompHs(selAllComp, allCompHsPeriod);
        } else {
          refreshAfterMappingChange(company.__hsCode, sectorKey);
        }
      } catch (e) {
        setHsMgmtError('저장 실패: ' + e.message);
      } finally {
        setMgmtBusy(false);
      }
    };

    const deleteCompanyMapping = async (company, sectorKey) => {
      if (!window.confirm(`${company.stock_name}(${company.stock_code})을(를) HS ${company.__hsCode} 매핑에서 삭제하시겠습니까?\n(다른 섹터/HS코드에서 이 기업이 잘못 나타나고 있을 때 사용하세요)`)) return;
      setMgmtBusy(true); setHsMgmtError('');
      try {
        const r = await fetch(HS_API(`/api/mappings/${company.id}`), { method: 'DELETE' });
        if (!r.ok) {
          const d = await r.json().catch(() => ({}));
          throw new Error(d.detail || `HTTP ${r.status}`);
        }
        refreshAfterMappingChange(company.__hsCode, sectorKey);
      } catch (e) {
        setHsMgmtError('삭제 실패: ' + e.message);
      } finally {
        setMgmtBusy(false);
      }
    };

    const excludeHsFromSector = async (hsCode, sectorKey) => {
      const sm = hsMgmtData?.current_sector_map;
      if (!sm) return;
      if (!window.confirm(`HS ${hsCode} 코드 자체를 이 섹터에서 제외하시겠습니까?\n(개별 기업이 아니라 이 HS코드 전체가 이 섹터와 무관하다고 판단될 때 사용하세요)`)) return;
      setMgmtBusy(true); setHsMgmtError('');
      try {
        const r = await fetch(HS_API(`/api/sector-mappings/${sm.id}`), { method: 'DELETE' });
        if (!r.ok) {
          const d = await r.json().catch(() => ({}));
          throw new Error(d.detail || `HTTP ${r.status}`);
        }
        setExpandedHs(null); setHsMgmtData(null);
        loadSectorHs(sectorKey, sectorPeriod);
      } catch (e) {
        setHsMgmtError('제외 실패: ' + e.message);
      } finally {
        setMgmtBusy(false);
      }
    };

    // 섹터 데이터 로드
    const loadSectors = async () => {
      setLoading(true); setError('');
      try {
        const r = await fetch(HS_API(`/api/analysis2/sectors?months=${months}`));
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        const d = await r.json();
        setSectors(d);
        if (d.length > 0) setSelSector((prev) => prev && d.find((x) => x.sector_key === prev.sector_key) ? d.find((x) => x.sector_key === prev.sector_key) : d[0]);
      } catch(e) { setError('섹터 데이터 로드 실패: ' + e.message); }
      finally { setLoading(false); }
    };

    const loadTradeTriggers = async () => {
      try {
        const r = await fetch(HS_API('/api/analysis2/trade-triggers'));
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        setTradeTriggers(await r.json());
      } catch {
        setTradeTriggers(null);
      }
    };

    // 섹터 선택 → 기업 목록 로드
    const loadCompanies = async (sectorKey) => {
      setSelCompany(null); setCompTrend(null); setCompanies([]); setCompanyHs(null); setCompanyPeriod('');
      try {
        const r = await fetch(HS_API(`/api/analysis2/sector/${sectorKey}/companies`));
        const d = await r.json();
        // latest_period가 없는 기업 필터링 (데이터 없음)
        const filtered = d.filter(c => c.latest_period != null);
        setCompanies(filtered);
        if (filtered.length > 0) {
          setSelCompany(filtered[0].stock_code);
          loadCompanyTrend(filtered[0].stock_code, sectorKey);
        }
      } catch { /* 의도적으로 무시 */ }
    };

    const loadSectorHs = async (sectorKey, periodYm = '') => {
      setSectorHsLoading(true);
      try {
        const qs = new URLSearchParams();
        if (periodYm) qs.set('period_ym', periodYm);
        const r = await fetch(HS_API(`/api/analysis2/sector/${sectorKey}/hs-breakdown?${qs.toString()}`));
        const d = await r.json();
        setSectorHs(d);
        setSectorPeriod(d?.period_ym || '');
      } catch {
        setSectorHs(null);
      } finally {
        setSectorHsLoading(false);
      }
    };

    const loadSectorQuantContext = async (sectorKey) => {
      if (!sectorKey) return;
      setSectorQuantContext(null);
      try {
        const r = await fetch(API(`/api/quant-major-indicators/hs-sector-context/${sectorKey}`));
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        setSectorQuantContext(await r.json());
      } catch {
        setSectorQuantContext(null);
      }
    };

    const loadCompanyQuantContext = async (stockCode) => {
      if (!stockCode) return;
      setCompanyQuantContext(null);
      try {
        const r = await fetch(API(`/api/quant-major-indicators/stock-context/${stockCode}?limit=20`));
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        setCompanyQuantContext(await r.json());
      } catch {
        setCompanyQuantContext(null);
      }
    };

    // 기업 추세 로드
	    const loadCompanyTrend = async (stockCode, sectorKey = selSector?.sector_key) => {
	      setSelCompany(stockCode); setCompLoading(true);
	      loadCompanyQuantContext(stockCode);
      try {
        const qs = new URLSearchParams({ months: String(months) });
        if (sectorKey) qs.set('sector_key', sectorKey);
        const r = await fetch(HS_API(`/api/analysis2/company/${stockCode}/trend?${qs.toString()}`));
        const d = await r.json();
        setCompTrend(d);
        loadCompanyHs(stockCode, sectorKey, d?.latest_period || '');
      } catch { /* 의도적으로 무시 */ }
      finally { setCompLoading(false); }
    };

    const loadCompanyHs = async (stockCode, sectorKey = selSector?.sector_key, periodYm = '') => {
      if (!stockCode || !sectorKey) return;
      setCompanyHsLoading(true);
      try {
        const qs = new URLSearchParams({ sector_key: sectorKey });
        if (periodYm) qs.set('period_ym', periodYm);
        const r = await fetch(HS_API(`/api/analysis2/company/${stockCode}/hs-breakdown?${qs.toString()}`));
        const d = await r.json();
        setCompanyHs(d);
        setCompanyPeriod(d?.period_ym || '');
      } catch {
        setCompanyHs(null);
      } finally {
        setCompanyHsLoading(false);
      }
    };

    // 기업별 탭: 전체 기업 목록 로드
    const loadAllCompanies = async (m = allCompMonths) => {
      setAllCompLoading(true); setAllCompError('');
      try {
        const r = await fetch(HS_API(`/api/analysis2/companies?months=${m}`));
        if (!r.ok) throw new Error(`서버 오류 HTTP ${r.status}`);
        const d = await r.json();
        setAllCompanies(d);
        if (d.length > 0 && !selAllComp) {
          setSelAllComp(d[0].stock_code);
          loadAllCompTrend(d[0].stock_code, m);
        }
      } catch(e) {
        if (e.name !== 'AbortError') setAllCompError('기업 목록 로드 실패: ' + e.message);
      } finally { setAllCompLoading(false); }
    };

	    const loadAllCompTrend = async (stockCode, m = allCompMonths) => {
      // 이전 요청 취소 (빠른 기업 전환 시 경합 방지)
      if (allCompTrendAbortRef.current) allCompTrendAbortRef.current.abort();
      const ctrl = new AbortController();
      allCompTrendAbortRef.current = ctrl;

	      setSelAllComp(stockCode);
	      loadCompanyQuantContext(stockCode);
      setAllCompTrendLoading(true);
      setAllCompHs(null); setAllCompHsPeriod('');
      try {
        const r = await fetch(HS_API(`/api/analysis2/company/${stockCode}/trend?months=${m}`), { signal: ctrl.signal });
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        const d = await r.json();
        setAllCompTrend(d);
        if (d?.latest_period) loadAllCompHs(stockCode, d.latest_period);
      } catch(e) {
        if (e.name !== 'AbortError') console.error('기업 트렌드 로드 실패', e);
      } finally {
        if (!ctrl.signal.aborted) setAllCompTrendLoading(false);
      }
    };

	    const loadAllCompHs = async (stockCode, periodYm = '') => {
      setAllCompHsLoading(true);
      try {
        const qs = new URLSearchParams();
        qs.set('months', String(allCompMonths));
        if (periodYm) qs.set('period_ym', periodYm);
        const r = await fetch(HS_API(`/api/analysis2/company/${stockCode}/by-product?${qs.toString()}`));
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        const d = await r.json();
        setAllCompHs(d);
        setAllCompHsPeriod(d?.period_ym || periodYm);
      } catch(e) {
        if (e.name !== 'AbortError') console.error('기업 HS 로드 실패', e);
        setAllCompHs(null);
      } finally { setAllCompHsLoading(false); }
    };

    React.useEffect(() => { loadSectors(); }, [months]);
    React.useEffect(() => { loadTradeTriggers(); }, []);
    React.useEffect(() => {
      if (selSector) {
        setSectorTab('trend');
        setSectorPeriod('');
        loadCompanies(selSector.sector_key);
        loadSectorHs(selSector.sector_key);
        loadSectorQuantContext(selSector.sector_key);
      }
    }, [selSector, months]);
    React.useEffect(() => {
      if (mainTab === 'company' && allCompanies.length === 0) {
        loadAllCompanies(allCompMonths);
      }
    }, [mainTab]);

    const TabButton = ({ active, onClick, children }) => (
      <button
        onClick={onClick}
        style={{
          padding:'0.35rem 0.8rem',
          borderRadius:'999px',
          fontSize:'0.76rem',
          cursor:'pointer',
          fontWeight: active ? 700 : 500,
          border: active ? '1px solid rgba(124,58,237,0.45)' : '1px solid var(--glass-border)',
          background: active ? 'rgba(124,58,237,0.14)' : 'rgba(15,23,42,0.04)',
          color: active ? 'var(--accent-purple)' : 'var(--text-secondary)',
        }}
      >
        {children}
      </button>
    );

    const TradeTriggerPanel = () => {
      if (!tradeTriggers) return null;
      const columns = [
        ['buy_candidates', '매수 후보', '#047857'],
        ['reduce_reviews', '비중 축소 검토', '#dc2626'],
        ['watchlist', '관찰', '#b45309'],
      ];
      const selectTrigger = (trigger) => {
        const sector = sectors.find((item) => item.sector_key === trigger.sector_key);
        if (sector) setSelSector(sector);
        setMainTab('sector');
        loadCompanyTrend(trigger.stock_code, trigger.sector_key);
      };
      return (
        <div className="glass-panel" style={{overflow:'clip', border:'1px solid rgba(37,99,235,0.24)'}}>
          <div style={{padding:'0.8rem 1rem', borderBottom:'1px solid var(--glass-border)', display:'flex', alignItems:'baseline', gap:'0.6rem', flexWrap:'wrap'}}>
            <strong style={{fontSize:'0.92rem', color:'#0d9488'}}>수출입 매매 트리거</strong>
            <span style={{fontSize:'0.7rem', color:'var(--text-secondary)'}}>{tradeTriggers.methodology}</span>
            <button onClick={loadTradeTriggers} style={{marginLeft:'auto', padding:'0.2rem 0.48rem', borderRadius:5, cursor:'pointer', border:'1px solid var(--glass-border)', background:'rgba(15,23,42,0.04)', color:'var(--text-secondary)', fontSize:'0.68rem'}}>새로고침</button>
          </div>
          <div style={{display:'grid', gridTemplateColumns:isMobile ? '1fr' : 'repeat(3, minmax(0, 1fr))', gap:'0.6rem', padding:'0.7rem'}}>
            {columns.map(([key, title, color]) => {
              const items = tradeTriggers[key] || [];
              return (
                <div key={key} style={{borderRadius:8, border:`1px solid ${color}35`, background:'rgba(15,23,42,0.025)', overflow:'hidden'}}>
                  <div style={{padding:'0.45rem 0.6rem', color, fontSize:'0.78rem', fontWeight:800, borderBottom:'1px solid rgba(15,23,42,0.2)'}}>{title} {items.length}</div>
                  {items.slice(0, 5).map((item) => (
                    <button key={`${item.sector_key}-${item.stock_code}`} onClick={() => selectTrigger(item)} title={item.action_note}
                      style={{display:'block', width:'100%', textAlign:'left', padding:'0.5rem 0.6rem', cursor:'pointer', color:'inherit', background:'transparent', border:'none', borderBottom:'1px solid rgba(15,23,42,0.2)'}}>
                      <div style={{display:'flex', justifyContent:'space-between', gap:'0.4rem', alignItems:'baseline'}}>
                        <span style={{fontSize:'0.76rem', fontWeight:750}}>{item.stock_name}</span>
                        <span style={{fontSize:'0.66rem', color}}>점수 {item.score}</span>
                      </div>
                      <div style={{fontSize:'0.64rem', color:'var(--text-secondary)', marginTop:2, overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap'}}>{item.sector_label} · {(item.reasons || []).join(' / ') || '추가 확인 필요'}</div>
                      <div style={{fontSize:'0.61rem', marginTop:3, color:item.mapping_status === 'exact' ? '#15803d' : '#b45309'}}>{item.mapping_status === 'exact' ? '확정 HS 매핑' : `${item.mapping_status} 매핑: 매매 근거로 단독 사용 금지`}</div>
                    </button>
                  ))}
                  {!items.length && <div style={{padding:'0.75rem 0.6rem', fontSize:'0.68rem', color:'var(--text-secondary)'}}>현재 조건 충족 종목 없음</div>}
                </div>
              );
            })}
          </div>
          <div style={{padding:'0 0.8rem 0.7rem', fontSize:'0.66rem', color:'var(--text-secondary)'}}>매수 후보는 HS 수요의 선행 확인용입니다. 가격 추세, 실적 추정치, 밸류에이션, 공시 리스크를 별도로 통과해야 합니다.</div>
        </div>
      );
    };

	    const BreakdownTable = ({ items, type = 'sector', exposureResolver = null, sectorKey = null, onChanged = null }) => {
      if (!items || items.length === 0) {
        return (
          <div style={{padding:'2rem', textAlign:'center', color:'var(--text-secondary)'}}>
            선택한 {type === 'company-import' ? '기업의 수입' : type === 'company-export' ? '기업의 수출' : '섹터'} HS 구성 데이터가 이 기간에 없습니다. 기간(24·36개월)을 바꾸거나 다른 항목을 선택해 보세요.
          </div>
        );
      }
      const statusBadge = (status) => (
        <span style={{
          fontSize:'0.68rem', padding:'0.14rem 0.45rem', borderRadius:'999px',
          background:
            status === 'exact' ? 'rgba(5,150,105,0.14)' :
            status === 'composite' ? 'rgba(202,138,4,0.14)' :
            'rgba(220,38,38,0.14)',
          color:
            status === 'exact' ? '#047857' :
            status === 'composite' ? '#a16207' :
            '#dc2626',
          border:'1px solid rgba(15,23,42,0.2)'
        }}>
          {status}
        </span>
      );
      const expandedItem = items.find((it) => it.hs_code === expandedHs);
      return (
        <div>
          <div style={{overflowX:'auto', overflowY:'visible'}}>
            <table className="premium-table" style={{minWidth:'1120px'}}>
              <thead>
                <tr>
                  <th>HS 코드</th>
                  <th>구분</th>
                  <th>품목명</th>
                  <th>매핑 상태</th>
	                  {exposureResolver && <th style={{textAlign:'right'}}>매출 연관 비중</th>}
                  <th style={{textAlign:'right'}}>수출액</th>
                  <th style={{textAlign:'right'}}>수출 비중</th>
                  <th style={{textAlign:'right'}}>수출중량</th>
                  <th style={{textAlign:'right'}}>수입액</th>
                  <th style={{textAlign:'right'}}>수입 비중</th>
                  <th style={{textAlign:'right'}}>수입중량</th>
                </tr>
              </thead>
              <tbody>
	                {items.map((item) => {
	                  const exposure = exposureResolver ? exposureResolver(item.hs_code) : null;
	                  const rowKey = `${type}-${item.flow_type || 'export'}-${item.hs_code}`;
	                  const isOpen = expandedHs === item.hs_code;
	                  return (
                  <tr
                    key={rowKey}
                    onClick={() => toggleHsRow(item.hs_code, sectorKey)}
                    title="클릭하면 이 HS코드를 공유하는 기업 목록을 확인/수정할 수 있습니다"
                    style={{cursor:'pointer', background: isOpen ? 'rgba(124,58,237,0.1)' : undefined}}
                  >
                    <td style={{fontFamily:'monospace', fontWeight:700}}>
                      <span style={{marginRight:'0.3rem', color:'var(--accent-purple)', display:'inline-block', width:'0.8em'}}>{isOpen ? '▾' : '▸'}</span>
                      {item.hs_code}
                    </td>
                    <td>
                      <span style={{
                        fontSize:'0.68rem',
                        padding:'0.14rem 0.45rem',
                        borderRadius:'999px',
                        background: item.flow_type === 'import' ? 'rgba(37,99,235,0.14)' : 'rgba(220,38,38,0.14)',
                        color: item.flow_type === 'import' ? '#2563eb' : '#b91c1c',
                        border:'1px solid rgba(15,23,42,0.2)'
                      }}>
                        {item.flow_type === 'import' ? '수입' : '수출'}
                      </span>
                    </td>
	                    {exposureResolver && (
	                      <td style={{textAlign:'right'}} title={exposure?.exposure_basis || ''}>
	                        {exposure?.revenue_exposure_pct != null
	                          ? <span style={{color:'#047857',fontWeight:750}}>연관 사업부 {Number(exposure.revenue_exposure_pct).toFixed(1)}%</span>
	                          : <span style={{color:'var(--text-secondary)'}}>제품별 미공시</span>}
	                      </td>
	                    )}
                    <td style={{maxWidth:'320px'}}>{item.hs_name}</td>
                    <td>{statusBadge(item.mapping_status)}</td>
                    <td style={{textAlign:'right', fontWeight:700}}>{fmt(item.export_val)}</td>
                    <td style={{textAlign:'right', color:'#a16207'}}>{item.export_share == null ? '-' : `${item.export_share.toFixed(2)}%`}</td>
                    <td style={{textAlign:'right'}}>{fmt(item.export_kg)}</td>
                    <td style={{textAlign:'right', color:'#2563eb'}}>{fmt(item.import_val)}</td>
                    <td style={{textAlign:'right', color:'#2563eb'}}>{item.import_share == null ? '-' : `${item.import_share.toFixed(2)}%`}</td>
                    <td style={{textAlign:'right', color:'rgba(15,23,42,0.88)'}}>{fmt(item.import_kg)}</td>
	                  </tr>
	                  );
	                })}
              </tbody>
            </table>
          </div>
          {expandedItem && (
            <div style={{borderTop:'1px solid var(--glass-border)', background:'rgba(0,0,0,0.18)'}}>
              <HsMappingPanel hsCode={expandedItem.hs_code} sectorKey={sectorKey} onChanged={() => { onChanged && onChanged(); refreshAfterMappingChange(expandedItem.hs_code, sectorKey); }} />
            </div>
          )}
        </div>
      );
    };

    // HS코드 클릭 시 펼쳐지는 기업 매핑 관리 패널 — 기업 이동/삭제, HS코드 자체의 섹터 제외
    const HsMappingPanel = ({ hsCode, sectorKey }) => {
      const d = hsMgmtData;
      const loadingThis = hsMgmtLoading && expandedHs === hsCode;
      if (loadingThis) {
        return <div style={{padding:'1rem 1.2rem', color:'var(--text-secondary)', fontSize:'0.82rem'}}>기업 목록을 불러오는 중...</div>;
      }
      if (!d || expandedHs !== hsCode) return null;
      const companies = d.companies || [];
      return (
        <div style={{padding:'0.9rem 1.2rem'}}>
          <div style={{display:'flex', justifyContent:'space-between', alignItems:'flex-start', flexWrap:'wrap', gap:'0.6rem', marginBottom:'0.7rem'}}>
            <div>
              <div style={{fontSize:'0.85rem', fontWeight:700, color:'var(--text-primary)'}}>{d.hs_info?.hs_name || hsCode} <span style={{fontFamily:'monospace', color:'var(--text-secondary)', fontWeight:400}}>({hsCode})</span></div>
              <div style={{fontSize:'0.7rem', color:'var(--text-secondary)', marginTop:'0.2rem', display:'flex', gap:'0.35rem', flexWrap:'wrap'}}>
                {(d.sector_maps || []).map((sm) => (
                  <span key={sm.id} style={{
                    padding:'0.08rem 0.4rem', borderRadius:'999px',
                    background: sm.sector_key === sectorKey ? 'rgba(124,58,237,0.18)' : 'rgba(15,23,42,0.05)',
                    border: sm.sector_key === sectorKey ? '1px solid rgba(124,58,237,0.4)' : '1px solid var(--glass-border)'
                  }}>
                    {sm.sector_label || sm.sector_key} · {sm.mapping_status}
                  </span>
                ))}
              </div>
            </div>
            {sectorKey && d.current_sector_map && (
              <button
                disabled={mgmtBusy}
                onClick={() => excludeHsFromSector(hsCode, sectorKey)}
                style={{
                  padding:'0.3rem 0.7rem', borderRadius:'999px', fontSize:'0.72rem', cursor: mgmtBusy ? 'default' : 'pointer',
                  background:'rgba(220,38,38,0.12)', border:'1px solid rgba(220,38,38,0.35)', color:'#b91c1c', whiteSpace:'nowrap',
                  opacity: mgmtBusy ? 0.5 : 1,
                }}
                title="개별 기업이 아니라 이 HS코드 전체가 현재 섹터와 무관하다고 판단될 때 사용"
              >
                ❌ 이 섹터에서 HS코드 제외
              </button>
            )}
          </div>

          {hsMgmtError && (
            <div style={{fontSize:'0.75rem', color:'#dc2626', marginBottom:'0.6rem'}}>{hsMgmtError}</div>
          )}
          {mgmtBusy && (
            <div style={{fontSize:'0.72rem', color:'#b45309', marginBottom:'0.6rem'}}>처리 중... (구성표 재계산에 최대 1분 정도 걸릴 수 있습니다)</div>
          )}

          {companies.length === 0 ? (
            <div style={{fontSize:'0.78rem', color:'var(--text-secondary)'}}>이 HS코드에 매핑된 기업이 없습니다.</div>
          ) : (
            <div style={{display:'flex', flexDirection:'column', gap:'0.4rem'}}>
              {companies.map((c) => {
                const rowCompany = { ...c, __hsCode: hsCode };
                const editing = editingMappingId === c.id;
                return (
                  <div key={c.id} style={{
                    border:'1px solid var(--glass-border)', borderRadius:'8px', padding:'0.5rem 0.7rem',
                    background:'rgba(15,23,42,0.02)'
                  }}>
                    <div style={{display:'flex', alignItems:'center', justifyContent:'space-between', flexWrap:'wrap', gap:'0.5rem'}}>
                      <div style={{display:'flex', alignItems:'center', gap:'0.5rem', flexWrap:'wrap'}}>
                        <span style={{fontWeight:700, color:'var(--text-primary)', fontSize:'0.84rem'}}>{c.stock_name}</span>
                        <span style={{fontSize:'0.72rem', color:'var(--text-secondary)'}}>({c.stock_code})</span>
                        {statusBadgeStandalone(c.mapping_status)}
                        {c.market_share_label && <span style={{fontSize:'0.7rem', color:'var(--text-secondary)'}}>점유율 {c.market_share_label}</span>}
                        {c.sector_name && <span style={{fontSize:'0.7rem', color:'var(--text-secondary)'}}>· {c.sector_name}</span>}
                      </div>
                      <div style={{display:'flex', gap:'0.4rem'}}>
                        <button disabled={mgmtBusy} onClick={() => startEditMapping(rowCompany)}
                          style={{padding:'0.2rem 0.55rem', borderRadius:'6px', fontSize:'0.7rem', cursor: mgmtBusy ? 'default' : 'pointer',
                            background:'rgba(37,99,235,0.12)', border:'1px solid rgba(37,99,235,0.35)', color:'#2563eb', opacity: mgmtBusy ? 0.5 : 1}}>
                          ✏️ 이동/수정
                        </button>
                        <button disabled={mgmtBusy} onClick={() => deleteCompanyMapping(rowCompany, sectorKey)}
                          style={{padding:'0.2rem 0.55rem', borderRadius:'6px', fontSize:'0.7rem', cursor: mgmtBusy ? 'default' : 'pointer',
                            background:'rgba(220,38,38,0.1)', border:'1px solid rgba(220,38,38,0.3)', color:'#b91c1c', opacity: mgmtBusy ? 0.5 : 1}}>
                          🗑 삭제
                        </button>
                      </div>
                    </div>
                    {c.note && !editing && (
                      <div style={{fontSize:'0.68rem', color:'var(--text-secondary)', marginTop:'0.25rem', lineHeight:1.4}}>{c.note}</div>
                    )}
                    {editing && editForm && (
                      <div style={{marginTop:'0.55rem', padding:'0.6rem', borderRadius:'6px', background:'rgba(124,58,237,0.05)', border:'1px solid rgba(124,58,237,0.2)'}}>
                        <div style={{display:'grid', gridTemplateColumns: isMobile ? '1fr' : '1fr 1fr', gap:'0.5rem'}}>
                          <label style={{fontSize:'0.68rem', color:'var(--text-secondary)'}}>
                            HS 코드 (다른 코드로 이동)
                            <input value={editForm.hs_code} onChange={(e) => setEditForm({...editForm, hs_code: e.target.value.trim()})}
                              style={{width:'100%', marginTop:'0.2rem', padding:'0.3rem 0.5rem', borderRadius:'5px', fontFamily:'monospace',
                                background:'rgba(15,23,42,0.06)', border:'1px solid var(--glass-border)', color:'var(--text-primary)', fontSize:'0.78rem'}} />
                          </label>
                          <label style={{fontSize:'0.68rem', color:'var(--text-secondary)'}}>
                            매핑 상태
                            <select value={editForm.mapping_status} onChange={(e) => setEditForm({...editForm, mapping_status: e.target.value})}
                              style={{width:'100%', marginTop:'0.2rem', padding:'0.3rem 0.5rem', borderRadius:'5px',
                                background:'rgba(15,23,42,0.06)', border:'1px solid var(--glass-border)', color:'var(--text-primary)', fontSize:'0.78rem'}}>
                              <option value="exact" style={{background:'#ffffff'}}>exact</option>
                              <option value="composite" style={{background:'#ffffff'}}>composite</option>
                              <option value="provisional" style={{background:'#ffffff'}}>provisional</option>
                            </select>
                          </label>
                          <label style={{fontSize:'0.68rem', color:'var(--text-secondary)', gridColumn: isMobile ? 'auto' : '1 / -1'}}>
                            섹터/구성 표기
                            <input value={editForm.sector_name} onChange={(e) => setEditForm({...editForm, sector_name: e.target.value})}
                              style={{width:'100%', marginTop:'0.2rem', padding:'0.3rem 0.5rem', borderRadius:'5px',
                                background:'rgba(15,23,42,0.06)', border:'1px solid var(--glass-border)', color:'var(--text-primary)', fontSize:'0.78rem'}} />
                          </label>
                          <label style={{fontSize:'0.68rem', color:'var(--text-secondary)', gridColumn: isMobile ? 'auto' : '1 / -1'}}>
                            비고
                            <textarea value={editForm.note} onChange={(e) => setEditForm({...editForm, note: e.target.value})} rows={2}
                              style={{width:'100%', marginTop:'0.2rem', padding:'0.3rem 0.5rem', borderRadius:'5px', resize:'vertical',
                                background:'rgba(15,23,42,0.06)', border:'1px solid var(--glass-border)', color:'var(--text-primary)', fontSize:'0.76rem', fontFamily:'inherit'}} />
                          </label>
                        </div>
                        <div style={{display:'flex', gap:'0.4rem', marginTop:'0.5rem', justifyContent:'flex-end'}}>
                          <button disabled={mgmtBusy} onClick={() => { setEditingMappingId(null); setEditForm(null); }}
                            style={{padding:'0.25rem 0.7rem', borderRadius:'6px', fontSize:'0.72rem', cursor:'pointer',
                              background:'rgba(15,23,42,0.04)', border:'1px solid var(--glass-border)', color:'var(--text-secondary)'}}>
                            취소
                          </button>
                          <button disabled={mgmtBusy} onClick={() => saveEditMapping(rowCompany, sectorKey)}
                            style={{padding:'0.25rem 0.7rem', borderRadius:'6px', fontSize:'0.72rem', cursor: mgmtBusy ? 'default' : 'pointer',
                              background:'rgba(5,150,105,0.15)', border:'1px solid rgba(5,150,105,0.4)', color:'#047857', opacity: mgmtBusy ? 0.6 : 1}}>
                            {mgmtBusy ? '저장 중...' : '저장'}
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      );
    };

    const statusBadgeStandalone = (status) => (
      <span style={{
        fontSize:'0.66rem', padding:'0.1rem 0.4rem', borderRadius:'999px',
        background:
          status === 'exact' ? 'rgba(5,150,105,0.14)' :
          status === 'composite' ? 'rgba(202,138,4,0.14)' :
          'rgba(220,38,38,0.14)',
        color:
          status === 'exact' ? '#047857' :
          status === 'composite' ? '#a16207' :
          '#dc2626',
        border:'1px solid rgba(15,23,42,0.2)'
      }}>
        {status}
      </span>
    );

    // 미니 바 차트 렌더러
    const SparkBar = ({ monthly, color = '#7c3aed' }) => {
      if (!monthly || monthly.length === 0) return <span style={{color:'rgba(15,23,42,0.88)'}}>-</span>;
      const vals = monthly.map(m => m.export_val);
      const max = Math.max(...vals) || 1;
      const show = vals.slice(-12);
      const smax = Math.max(...show) || 1;
      return (
        <div style={{display:'flex', alignItems:'flex-end', gap:'1px', height:'28px', padding:'2px 0'}}>
          {show.map((v, i) => (
            <div key={i} style={{
              width: '6px', borderRadius: '2px 2px 0 0',
              background: i === show.length-1 ? '#b45309' : color,
              height: `${Math.max(3, (v / smax) * 24)}px`,
              opacity: 0.7 + i * 0.025,
            }} />
          ))}
        </div>
      );
    };

    const SectorChart = ({ sector }) => {
      if (!sector || !sector.monthly || sector.monthly.length === 0) {
        return (
          <div style={{padding:'2.5rem', textAlign:'center', color:'rgba(15,23,42,0.88)'}}>
            섹터 데이터를 선택하면 추세 차트가 표시됩니다.
          </div>
        );
      }
      const monthly = sector.monthly.slice(-24);
      const exports = monthly.map((m) => m.export_val || 0);
      const maxExport = Math.max(...exports, 1);
      const unitPrices = monthly.map((m) => (m.export_kg ? (m.export_val / m.export_kg) : null));
      const validUnitPrices = unitPrices.filter((v) => v != null);
      const maxUnitPrice = Math.max(...(validUnitPrices.length ? validUnitPrices : [1]));
      const minUnitPrice = Math.min(...(validUnitPrices.length ? validUnitPrices : [0]));

      const SemiconductorSubgroups = () => {
        const groups = sector.sector_key === 'semiconductors' ? (sector.subgroups || []) : [];
        if (!groups.length) return null;
        const deviceGroup = groups.find((group) => group.key === 'devices');
        const supportsDirectChipGrowth = (sector.export_yoy ?? 0) > 0 && (deviceGroup?.export_yoy ?? 0) > 0;
        return (
          <div style={{padding:'0.9rem 1rem', borderRadius:'12px', border:'1px solid rgba(37,99,235,0.28)', background:'linear-gradient(135deg, rgba(37,99,235,0.09), rgba(37,99,235,0.05))'}}>
            <div style={{display:'flex', alignItems:'baseline', gap:'0.55rem', flexWrap:'wrap', marginBottom:'0.7rem'}}>
              <span style={{fontSize:'0.9rem', fontWeight:800, color:'#0d9488'}}>반도체 밸류체인 분해</span>
              <span style={{fontSize:'0.72rem', color:'var(--text-secondary)'}}>총합 증감률만으로 메모리 사이클을 판단하지 않습니다.</span>
            </div>
            <div style={{display:'grid', gridTemplateColumns:isMobile ? '1fr' : 'repeat(5, minmax(0, 1fr))', gap:'0.55rem'}}>
              {groups.map((group) => (
                <div key={group.key} style={{padding:'0.65rem', borderRadius:'8px', background:'rgba(255,255,255,0.4)', border:'1px solid rgba(15,23,42,0.2)'}} title={group.description}>
                  <div style={{fontSize:'0.72rem', color:'#047857', fontWeight:700}}>{group.label}</div>
                  <div style={{fontSize:'0.94rem', color:'var(--text-primary)', fontWeight:800, marginTop:'0.28rem'}}>{fmtB(group.export_latest)}</div>
                  <div style={{fontSize:'0.68rem', color:'var(--text-secondary)', marginTop:'0.22rem'}}>비중 {group.latest_share == null ? '-' : `${group.latest_share.toFixed(1)}%`}</div>
                  <div style={{display:'flex', justifyContent:'space-between', gap:'0.35rem', marginTop:'0.35rem', fontSize:'0.7rem'}}>
                    <span style={{color:'var(--text-secondary)'}}>MoM</span>{pct(group.export_mom)}
                  </div>
                  <div style={{display:'flex', justifyContent:'space-between', gap:'0.35rem', marginTop:'0.18rem', fontSize:'0.7rem'}}>
                    <span style={{color:'var(--text-secondary)'}}>YoY</span>{pct(group.export_yoy)}
                  </div>
                </div>
              ))}
            </div>
            {supportsDirectChipGrowth && (
              <div style={{marginTop:'0.65rem', padding:'0.55rem 0.65rem', borderRadius:'8px', background:'rgba(5,150,105,0.13)', border:'1px solid rgba(5,150,105,0.35)', color:'#047857', fontSize:'0.75rem', lineHeight:1.55}}>
                <b>해석 기준</b> · 밸류체인 총합과 메모리·시스템 IC가 모두 전년 동월 대비 증가한 경우, 전월 증감은 월간 변동으로 보고 “반도체 수출 하락”으로 단정하지 않습니다.
              </div>
            )}
            <div style={{fontSize:'0.7rem', lineHeight:1.45, color:'var(--text-secondary)', marginTop:'0.65rem'}}>
              삼성전자·SK하이닉스 실적과 직접 비교할 때는 <strong style={{color:'#047857'}}>메모리·시스템 IC</strong>를 우선 보고, SSD·장비·소재·OLED/PCB/MLCC는 별도 수요·투자 사이클로 해석합니다.
            </div>
          </div>
        );
      };

      return (
        <div style={{display:'flex', flexDirection:'column', gap:'1rem'}}>
          <div style={{display:'grid', gridTemplateColumns:isMobile ? '1fr 1fr' : 'repeat(6, minmax(0, 1fr))', gap:'0.75rem'}}>
            <div className="glass-panel" style={{padding:'0.8rem 1rem'}}>
              <p style={{fontSize:'0.68rem', color:'var(--text-secondary)'}}>선택 섹터</p>
              <p style={{fontSize:'0.95rem', fontWeight:800}}>{sector.label}</p>
            </div>
            <div className="glass-panel" style={{padding:'0.8rem 1rem'}}>
              <p style={{fontSize:'0.68rem', color:'var(--text-secondary)'}}>최신 수출액</p>
              <button
                onClick={() => {
                  setSectorTab('hs');
                  loadSectorHs(sector.sector_key, sector.latest_period || '');
                }}
                style={{fontSize:'0.95rem', fontWeight:800, color:'#7c3aed', background:'transparent', border:'none', padding:0, cursor:'pointer'}}
                title="클릭하면 최신 수출액의 HS 구성표를 확인합니다"
              >
                {fmtB(sector.export_latest)}
              </button>
            </div>
            <div className="glass-panel" style={{padding:'0.8rem 1rem'}}>
              <p style={{fontSize:'0.68rem', color:'var(--text-secondary)'}}>수출 전월 대비</p>
              <p style={{fontSize:'0.95rem', fontWeight:800}}>{pct(sector.export_mom)}</p>
            </div>
            <div className="glass-panel" style={{padding:'0.8rem 1rem'}}>
              <p style={{fontSize:'0.68rem', color:'var(--text-secondary)'}}>수출 전년 동월</p>
              <p style={{fontSize:'0.95rem', fontWeight:800}}>{pct(sector.export_yoy)}</p>
            </div>
            <div className="glass-panel" style={{padding:'0.8rem 1rem'}}>
              <p style={{fontSize:'0.68rem', color:'var(--text-secondary)'}}>최신 수입액</p>
              <p style={{fontSize:'0.95rem', fontWeight:800, color:'#2563eb'}}>{fmtB(sector.import_latest)}</p>
            </div>
            <div className="glass-panel" style={{padding:'0.8rem 1rem'}}>
              <p style={{fontSize:'0.68rem', color:'var(--text-secondary)'}}>수입 전월 대비</p>
              <p style={{fontSize:'0.95rem', fontWeight:800}}>{pct(sector.import_mom)}</p>
            </div>
          </div>

          {sectorQuantContext?.sector_key === sector.sector_key && (
            <div style={{borderTop:'1px solid rgba(15,23,42,0.2)',borderBottom:'1px solid rgba(15,23,42,0.2)',padding:'0.65rem 0'}}>
              <div style={{fontSize:'0.78rem',fontWeight:800,color:'#2563eb',marginBottom:'0.45rem'}}>
                퀀트 지표 교차확인 · {sectorQuantContext.quant_indicator_count || 0}개
              </div>
              <div style={{display:'flex',gap:'0.4rem',flexWrap:'wrap'}}>
                {(sectorQuantContext.indicators || []).map((item) => {
                  const signal = item.latest_signal?.signal_type;
                  const color = ['green','positive','buy','spike_up'].includes(signal) ? '#047857' : ['red','negative','sell','spike_down'].includes(signal) ? '#dc2626' : '#b45309';
                  return <span key={item.indicator_key} title={(item.matching_hs || []).map((h) => `${h.hs_code} ${h.hs_name}`).join(' · ')} style={{padding:'0.25rem 0.45rem',borderRadius:'6px',border:'1px solid rgba(15,23,42,0.2)',fontSize:'0.68rem',color}}>{item.epic_indicator_name}{signal ? ` · ${signal}` : ''}</span>;
                })}
                {!sectorQuantContext.indicators?.length && <span style={{fontSize:'0.7rem',color:'var(--text-secondary)'}}>직접 일치하는 퀀트 HS 지표가 없습니다.</span>}
              </div>
            </div>
          )}

          <div className="glass-panel" style={{padding:'0.75rem 1rem', display:'flex', alignItems:'center', gap:'0.75rem', flexWrap:'wrap'}}>
            <span style={{display:'inline-flex', alignItems:'center', gap:'0.35rem', fontSize:'0.78rem', color:'var(--text-primary)'}}>
              <span style={{width:'10px', height:'10px', borderRadius:'3px', background:'rgba(202,138,4,0.52)', display:'inline-block'}} />
              수출 금액
            </span>
            <span style={{display:'inline-flex', alignItems:'center', gap:'0.35rem', fontSize:'0.78rem', color:'var(--text-primary)'}}>
              <span style={{width:'10px', height:'10px', borderRadius:'3px', background:'rgba(37,99,235,0.42)', display:'inline-block'}} />
              수입 금액
            </span>
            <span style={{display:'inline-flex', alignItems:'center', gap:'0.35rem', fontSize:'0.78rem', color:'var(--text-primary)'}}>
              <span style={{width:'18px', height:'2px', background:'#2563eb', display:'inline-block'}} />
              수출 평균단가
            </span>
            <span style={{fontSize:'0.75rem', color:'var(--text-secondary)', marginLeft:'auto'}}>
              수입은 원자재/부품 선행 신호로 분리 표시됩니다
            </span>
          </div>

          <SemiconductorSubgroups />

          <div className="glass-panel" style={{padding:'1rem', overflowX:'auto'}}>
            <svg viewBox={`0 0 ${monthly.length * 28 + 60} 380`} style={{width:'100%', minWidth:`${monthly.length * 28 + 60}px`, height:'380px'}}>
              {[0,1,2,3,4].map((i) => (
                <line key={i} x1="40" x2={monthly.length * 28 + 40} y1={20 + i * 60} y2={20 + i * 60} stroke="rgba(15,23,42,0.05)" strokeWidth="1" />
              ))}
              {monthly.map((m, i) => {
                const exportH = Math.max(4, (m.export_val / maxExport) * 275);
                const importH = Math.max(2, ((m.import_val || 0) / maxExport) * 275);
                const x = 42 + i * 28;
                return (
                  <g key={m.period_ym}>
                    <rect x={x} y={320 - exportH} width={12} height={exportH}
                      fill={i >= monthly.length - 3 ? 'rgba(5,150,105,0.48)' : 'rgba(202,138,4,0.52)'}
                      rx="3">
                      <title>{`${m.period_ym} | 수출액 ${fmt(m.export_val)} | 수출중량 ${fmt(m.export_kg)}kg`}</title>
                    </rect>
                    <rect x={x + 13} y={320 - importH} width={8} height={importH}
                      fill="rgba(37,99,235,0.42)" rx="3">
                      <title>{`${m.period_ym} | 수입액 ${fmt(m.import_val)} | 수입중량 ${fmt(m.import_kg)}kg`}</title>
                    </rect>
                  </g>
                );
              })}
              {monthly.length > 1 && validUnitPrices.length > 0 && (
                <polyline
                  fill="none"
                  stroke="#2563eb"
                  strokeWidth="2.4"
                  strokeLinejoin="round"
                  strokeLinecap="round"
                  points={monthly.map((m, i) => {
                    const unit = m.export_kg ? (m.export_val / m.export_kg) : minUnitPrice;
                    const y = 320 - (((unit - minUnitPrice) / ((maxUnitPrice - minUnitPrice) || 1)) * 275);
                    return `${42 + i * 28 + 9},${y}`;
                  }).join(' ')}
                />
              )}
              {monthly.filter((_, i) => i % 3 === 0 || i === monthly.length - 1).map((m) => {
                const i = monthly.findIndex((x) => x.period_ym === m.period_ym);
                return (
                  <text key={m.period_ym} x={42 + i * 28 + 9} y={338} fontSize="8" fill="rgba(15,23,42,0.45)" textAnchor="middle">
                    {m.period_ym.slice(2)}
                  </text>
                );
              })}
              {[0,1,2,3,4].map((i) => {
                const value = maxExport - ((maxExport / 4) * i);
                return (
                  <text key={i} x="34" y={24 + i * 60} fontSize="9" fill="rgba(15,23,42,0.42)" textAnchor="end">
                    {fmtAxis(value)}
                  </text>
                );
              })}
              <text x={monthly.length * 28 + 48} y="18" fontSize="9" fill="rgba(15,23,42,0.42)">${maxUnitPrice.toFixed(0)}</text>
              <text x={monthly.length * 28 + 48} y="322" fontSize="9" fill="rgba(15,23,42,0.28)">${minUnitPrice.toFixed(0)}</text>
            </svg>
          </div>
        </div>
      );
    };

    // 기업 라인 차트
    const CompanyChart = ({ data }) => {
      if (!data || !data.monthly || data.monthly.length === 0) {
        return <div style={{padding:'3rem', textAlign:'center', color:'rgba(15,23,42,0.88)'}}>데이터 없음</div>;
      }
      const monthly = data.monthly;
      const latestPoint = monthly[monthly.length - 1] || null;
      const latestExportDisplay = latestPoint?.export_val ?? data.export_latest ?? 0;
      const latestImportDisplay = latestPoint?.import_val ?? data.import_latest ?? 0;
      const latestIsProv = !!latestPoint?.is_provisional;
      const exportVals = monthly.map(m => m.export_val || 0);
      const importVals = monthly.map(m => m.import_val || 0);
      const maxV = Math.max(...exportVals, ...importVals) || 1;
      const minV = 0;

      return (
        <div style={{width:'100%'}}>
          <div style={{display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:'0.5rem'}}>
            <div style={{display:'flex', gap:'1rem', flexWrap:'wrap'}}>
              <div className="glass-panel" style={{padding:'0.5rem 1rem', minWidth:'220px'}}>
                <p style={{fontSize:'0.65rem', color:'var(--text-secondary)'}}>선택 기업</p>
                <p style={{fontSize:'1rem', fontWeight:800, color:'var(--text-primary)'}}>
                  {data.stock_name} <span style={{fontSize:'0.72rem', color:'var(--text-secondary)'}}>({data.stock_code})</span>
                </p>
                <div style={{display:'flex', alignItems:'center', gap:'0.45rem', marginTop:'0.35rem'}}>
                  <span style={{fontSize:'0.7rem', color:'var(--text-secondary)'}}>HS 기준월</span>
                  <select
                    value={companyPeriod || companyHs?.period_ym || data.latest_period || ''}
                    onChange={(e) => loadCompanyHs(selCompany, selSector?.sector_key, e.target.value)}
                    style={{
                      padding:'0.22rem 0.5rem', borderRadius:'6px', fontSize:'0.72rem',
                      background:'rgba(15,23,42,0.07)', border:'1px solid var(--glass-border)', color:'var(--text-primary)',
                      maxWidth:'110px'
                    }}
                  >
                    {(companyHs?.periods || [data.latest_period].filter(Boolean)).map((period) => (
                      <option key={period} value={period} style={{background:'#ffffff'}}>{period}</option>
                    ))}
                  </select>
                </div>
              </div>
              <div className="glass-panel" style={{padding:'0.5rem 1rem', minWidth:'120px'}}>
                <p style={{fontSize:'0.65rem', color:'var(--text-secondary)'}}>최신 수출액</p>
                <p style={{fontSize:'1rem', fontWeight:700, color:'#7c3aed'}}>{fmtB(latestExportDisplay)}</p>
                <p style={{fontSize:'0.62rem', color: latestIsProv ? '#b45309' : 'var(--text-secondary)'}}>
                  {latestPoint?.period_ym || '-'} {latestIsProv ? '잠정 포함' : '확정'}
                </p>
              </div>
              <div className="glass-panel" style={{padding:'0.5rem 1rem', minWidth:'100px'}}>
                <p style={{fontSize:'0.65rem', color:'var(--text-secondary)'}}>수출 전월 대비</p>
                <p style={{fontSize:'1rem', fontWeight:700}}>{pct(data.export_mom)}</p>
              </div>
              <div className="glass-panel" style={{padding:'0.5rem 1rem', minWidth:'100px'}}>
                <p style={{fontSize:'0.65rem', color:'var(--text-secondary)'}}>수출 전년 동월</p>
                <p style={{fontSize:'1rem', fontWeight:700}}>{pct(data.export_yoy)}</p>
              </div>
              <div className="glass-panel" style={{padding:'0.5rem 1rem', minWidth:'120px'}}>
                <p style={{fontSize:'0.65rem', color:'var(--text-secondary)'}}>관련 수입액</p>
                <p style={{fontSize:'1rem', fontWeight:700, color:'#2563eb'}}>{fmtM(latestImportDisplay)}</p>
                <p style={{fontSize:'0.62rem', color: latestIsProv ? '#b45309' : 'var(--text-secondary)'}}>
                  {latestPoint?.period_ym || '-'} {latestIsProv ? '잠정 포함' : '확정'}
                </p>
              </div>
              <div className="glass-panel" style={{padding:'0.5rem 1rem', minWidth:'100px'}}>
                <p style={{fontSize:'0.65rem', color:'var(--text-secondary)'}}>수입 전월 대비</p>
                <p style={{fontSize:'1rem', fontWeight:700}}>{pct(data.import_mom)}</p>
              </div>
              <div className="glass-panel" style={{padding:'0.5rem 1rem'}}>
                <p style={{fontSize:'0.65rem', color:'var(--text-secondary)'}}>관련 HS 섹터</p>
                <p style={{fontSize:'0.75rem', color:'var(--text-secondary)', maxWidth:'280px', overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap'}}>
                  {data.hs_names || monthly[monthly.length-1]?.hs_names || '-'}
                </p>
              </div>
              {data.provisional_10day && (
                <div className="glass-panel" style={{padding:'0.5rem 1rem', minWidth:'190px', borderColor:'rgba(5,150,105,0.28)'}}>
                  <p style={{fontSize:'0.65rem', color:'#15803d'}}>
                    {data.provisional_10day.period_ym} {data.provisional_10day.period_day} 잠정
                  </p>
                  <p style={{fontSize:'0.92rem', fontWeight:800, color:'#047857'}}>
                    {data.provisional_10day.export_category || '섹터'} {fmtB(data.provisional_10day.export_value || 0)}
                  </p>
                  <p style={{fontSize:'0.68rem', color:'var(--text-secondary)', marginTop:'0.1rem'}}>
                    HS/기업별 확정치 전 대분류 프록시
                  </p>
                </div>
              )}
            </div>
	          </div>
	          {companyQuantContext?.stock_code === data.stock_code && (
	            <div style={{borderTop:'1px solid rgba(15,23,42,0.2)',borderBottom:'1px solid rgba(15,23,42,0.2)',padding:'0.65rem 0',marginBottom:'0.7rem'}}>
	              <div style={{display:'flex',alignItems:'center',gap:'0.55rem',flexWrap:'wrap',marginBottom:'0.5rem'}}>
	                <span style={{fontSize:'0.78rem',fontWeight:800,color:'#2563eb'}}>퀀트 지표 교차검증</span>
	                <span style={{fontSize:'0.68rem',color:companyQuantContext.cross_validation==='cross_confirmed'?'#047857':'#b45309'}}>
	                  {companyQuantContext.cross_validation==='cross_confirmed'?'HS·퀀트 양쪽 확인':'단일 원천 매핑'}
	                </span>
	                <span style={{fontSize:'0.68rem',color:'var(--text-secondary)'}}>
	                  퀀트 {companyQuantContext.summary?.quant_indicator_count || 0}개 · HS {companyQuantContext.summary?.hs_mapping_count || 0}개
	                </span>
	              </div>
	              {companyQuantContext.quant_indicators?.length ? (
	                <div style={{display:'flex',gap:'0.45rem',flexWrap:'wrap'}}>
	                  {companyQuantContext.quant_indicators.slice(0,10).map((item) => {
	                    const signal = item.latest_signal?.signal_type;
	                    const color = ['green','positive','buy','spike_up'].includes(signal) ? '#047857' : ['red','negative','sell','spike_down'].includes(signal) ? '#dc2626' : '#b45309';
	                    return (
	                      <div key={item.indicator_key} title={`${item.indicator_key} · ${item.mapping_status}`} style={{padding:'0.38rem 0.55rem',border:'1px solid rgba(15,23,42,0.2)',borderRadius:'6px',background:'rgba(15,23,42,0.03)'}}>
	                        <div style={{fontSize:'0.7rem',fontWeight:750}}>{item.indicator_name}</div>
	                        <div style={{fontSize:'0.62rem',color,marginTop:'0.15rem'}}>
	                          {item.cross_validation === 'cross_confirmed' ? 'HS 일치' : '퀀트만'} · {signal ? `${signal} · ${item.latest_signal.period}` : '신호 계산 전'}
	                          {item.revenue_exposure_pct != null ? ` · 매출 ${item.revenue_exposure_pct}%` : ''}
	                        </div>
	                      </div>
	                    );
	                  })}
	                </div>
	              ) : <div style={{fontSize:'0.72rem',color:'var(--text-secondary)'}}>연결된 퀀트 종목 지표가 없습니다. HS 매핑만 참고합니다.</div>}
	            </div>
	          )}
	          {/* 범례 */}
          <div style={{display:'flex', gap:'1.2rem', flexWrap:'wrap', marginBottom:'0.5rem', padding:'0.4rem 0'}}>
            <span style={{display:'inline-flex', alignItems:'center', gap:'0.35rem', fontSize:'0.74rem', color:'rgba(15,23,42,0.88)'}}>
              <span style={{width:'12px', height:'12px', borderRadius:'3px', background:'rgba(124,58,237,0.45)', display:'inline-block'}} />
              수출 (확정)
            </span>
            <span style={{display:'inline-flex', alignItems:'center', gap:'0.35rem', fontSize:'0.74rem', color:'rgba(15,23,42,0.88)'}}>
              <span style={{width:'12px', height:'12px', borderRadius:'3px', background:'rgba(234,88,12,0.45)', border:'1.5px dashed rgba(234,88,12,0.9)', display:'inline-block'}} />
              수출 (잠정·추정)
            </span>
            <span style={{display:'inline-flex', alignItems:'center', gap:'0.35rem', fontSize:'0.74rem', color:'rgba(15,23,42,0.88)'}}>
              <span style={{width:'12px', height:'12px', borderRadius:'3px', background:'rgba(37,99,235,0.55)', display:'inline-block'}} />
              수입 (확정)
            </span>
            <span style={{display:'inline-flex', alignItems:'center', gap:'0.35rem', fontSize:'0.74rem', color:'rgba(15,23,42,0.88)'}}>
              <span style={{width:'18px', height:'2px', background:'#7c3aed', display:'inline-block'}} />
              수출 추세선
            </span>
          </div>
          {/* 바+라인 차트 — 28px/월로 넓게, X축 매월 표시 */}
          <div style={{overflowX:'auto'}}>
            <svg viewBox={`0 0 ${monthly.length * 28 + 50} 370`} style={{width:'100%', minWidth:`${monthly.length * 28 + 50}px`, height:'370px'}}>
              {/* 그리드 라인 */}
              {[0,1,2,3,4].map(i => (
                <line key={i} x1="42" x2={monthly.length * 28 + 42} y1={10 + i*60} y2={10 + i*60}
                  stroke="rgba(15,23,42,0.05)" strokeWidth="1"/>
              ))}
              {/* 바 */}
              {monthly.map((m, i) => {
                const exportH = Math.max(2, ((m.export_val - minV) / (maxV - minV || 1)) * 300);
                const importH = Math.max(0, ((m.import_val - minV) / (maxV - minV || 1)) * 300);
                const x = 42 + i * 28;
                const isLatest = i === monthly.length - 1;
                const isProv = m.is_provisional;
                return (
                  <g key={i}>
                    <rect x={x+1} y={330 - exportH} width={16} height={exportH}
                      fill={isLatest ? 'rgba(217,119,6,0.6)' : isProv ? 'rgba(234,88,12,0.4)' : 'rgba(124,58,237,0.4)'}
                      stroke={isProv ? 'rgba(234,88,12,0.9)' : isLatest ? 'rgba(217,119,6,0.8)' : 'none'}
                      strokeWidth={isProv || isLatest ? '1.5' : '0'}
                      strokeDasharray={isProv ? '4 2' : 'none'}
                      rx="2">
                      <title>{`${m.period_ym}${isProv ? ' ⚠️잠정' : ' ✓확정'}: 수출 ${fmtM(m.export_val)}`}</title>
                    </rect>
                    {/* 잠정 표식 (상단 점) */}
                    {isProv && <circle cx={x+9} cy={330 - exportH - 4} r="2.5" fill="rgba(234,88,12,0.9)" />}
                    <rect x={x+18} y={330 - importH} width={6} height={importH}
                      fill="rgba(37,99,235,0.55)" rx="2">
                      <title>{`${m.period_ym}${isProv ? ' ⚠️잠정' : ' ✓확정'}: 수입 ${fmtM(m.import_val)}`}</title>
                    </rect>
                  </g>
                );
              })}
              {/* 라인 */}
              {monthly.length > 1 && (
                <polyline
                  fill="none"
                  stroke="#7c3aed"
                  strokeWidth="2"
                  strokeLinejoin="round"
                  points={monthly.map((m, i) => {
                    const exportH = ((m.export_val - minV) / (maxV - minV || 1)) * 300;
                    return `${42 + i * 28 + 9},${330 - exportH}`;
                  }).join(' ')}
                />
              )}
              {/* X축 라벨: 매월, 연도 변경 시 굵게 */}
              {monthly.map((m, i) => {
                const isYearStart = m.period_ym.endsWith('-01');
                const label = isYearStart ? m.period_ym.slice(0, 4) : m.period_ym.slice(5, 7) + '월';
                return (
                  <text key={i} x={42 + i * 28 + 9} y={isYearStart ? 349 : 346} fontSize={isYearStart ? '8' : '7'}
                    fill={isYearStart ? 'rgba(15,23,42,0.7)' : 'rgba(15,23,42,0.38)'}
                    fontWeight={isYearStart ? '700' : '400'}
                    textAnchor="middle">
                    {label}
                  </text>
                );
              })}
              {/* 연도 구분선 */}
              {monthly.map((m, i) => m.period_ym.endsWith('-01') && (
                <line key={`yr-${i}`} x1={42 + i * 28} x2={42 + i * 28} y1={10} y2={332}
                  stroke="rgba(15,23,42,0.1)" strokeWidth="1" strokeDasharray="4 3"/>
              ))}
              {/* Y축 */}
              {[0,1,2,3,4].map(i => {
                const val = maxV - (maxV / 4) * i;
                return (
                  <text key={i} x="38" y={14 + i * 60} fontSize="8" fill="rgba(15,23,42,0.35)" textAnchor="end">
                    {fmtAxis(val)}
                  </text>
                );
              })}
            </svg>
          </div>
        </div>
      );
    };

    const sectorColors = {
      semiconductors: '#7c3aed', autos: '#2563eb', batteries: '#047857',
      biotech: '#dc2626', consumer: '#c2410c', shipbuilding: '#0284c7', energy_materials: '#a16207',
    };
	    const companyExportItems = companyHs?.export_items || (companyHs?.items || []).filter((item) => item.flow_type !== 'import');
	    const companyImportItems = companyHs?.import_items || (companyHs?.items || []).filter((item) => item.flow_type === 'import');
	    const resolveHsRevenueExposure = (hsCode) => {
	      const indicators = companyQuantContext?.quant_indicators || [];
	      return indicators.find((indicator) =>
	        (indicator.matching_hs_mappings || []).some((mapping) => String(mapping.hs_code) === String(hsCode))
	        && indicator.revenue_exposure_pct != null
	      ) || null;
	    };

    const SECTOR_ORDER = ['반도체 밸류체인','자동차/부품','이차전지','조선/기계','바이오/헬스케어','화장품/소비재','에너지','화학/석유화학','비료/농자재','철강/소재','전력인프라','에너지/소재 기타'];

    const filteredAllCompanies = allCompanies.filter(c => {
      const matchSearch = !allCompSearch || c.stock_name?.includes(allCompSearch) || c.stock_code?.includes(allCompSearch);
      const matchSector = allCompSector === 'all' || (c.sector_labels && c.sector_labels.some(l => l === allCompSector));
      return matchSearch && matchSector;
    });

    // 섹터별 그룹화 (검색 중이거나 특정 섹터 선택 시 그룹 헤더 숨김)
    const groupedAllCompanies = React.useMemo(() => {
      if (allCompSearch || allCompSector !== 'all') return [{ sectorLabel: null, companies: filteredAllCompanies }];
      const groups = {};
      filteredAllCompanies.forEach(c => {
        const label = (c.sector_labels && c.sector_labels[0]) || '기타';
        if (!groups[label]) groups[label] = [];
        groups[label].push(c);
      });
      const sorted = [...SECTOR_ORDER.filter(l => groups[l]), ...Object.keys(groups).filter(l => !SECTOR_ORDER.includes(l)).sort()];
      return sorted.map(label => ({ sectorLabel: label, companies: groups[label] }));
    }, [filteredAllCompanies, allCompSearch, allCompSector]);

    // 기업별 탭 섹터 목록 (전체 기업 기반)
    const allCompSectors = React.useMemo(() => {
      const labels = new Set();
      allCompanies.forEach(c => (c.sector_labels || []).forEach(l => l && labels.add(l)));
      return ['all', ...SECTOR_ORDER.filter(l => labels.has(l)), ...[...labels].filter(l => !SECTOR_ORDER.includes(l)).sort()];
    }, [allCompanies]);

    return (
      <div className="trade-analysis2" style={{padding:'1.5rem', display:'flex', flexDirection:'column', gap:'1.5rem'}}>
        {/* 헤더 */}
        <div style={{display:'flex', justifyContent:'space-between', alignItems:'center', flexWrap:'wrap', gap:'0.75rem'}}>
          <div style={{display:'flex', alignItems:'center', gap:'0.5rem'}}>
            {mainTab === 'sector' && (<>
              <span style={{fontSize:'0.75rem', color:'var(--text-secondary)'}}>기간:</span>
              {[12,24,36].map(m => (
                <button key={m} onClick={() => setMonths(m)} style={{
                  padding:'0.25rem 0.65rem', borderRadius:'6px', fontSize:'0.75rem', cursor:'pointer',
                  fontWeight: months === m ? 700 : 400,
                  border: months === m ? '1px solid var(--accent-purple)' : '1px solid var(--glass-border)',
                  background: months === m ? 'rgba(124,58,237,0.15)' : 'transparent',
                  color: months === m ? 'var(--accent-purple)' : 'var(--text-secondary)',
                }}>{m}개월</button>
              ))}
              <button onClick={loadSectors} disabled={loading}
                style={{padding:'0.25rem 0.65rem', borderRadius:'6px', fontSize:'0.75rem', cursor:'pointer',
                  border:'1px solid var(--glass-border)', background:'rgba(15,23,42,0.05)', color:'var(--text-secondary)'}}>
                {loading ? '⏳' : '🔄'}
              </button>
            </>)}
            {mainTab === 'company' && (<>
              <span style={{fontSize:'0.75rem', color:'var(--text-secondary)'}}>기간:</span>
              {[12,24,36].map(m => (
                <button key={m} onClick={() => { setAllCompMonths(m); loadAllCompanies(m); }} style={{
                  padding:'0.25rem 0.65rem', borderRadius:'6px', fontSize:'0.75rem', cursor:'pointer',
                  fontWeight: allCompMonths === m ? 700 : 400,
                  border: allCompMonths === m ? '1px solid var(--accent-purple)' : '1px solid var(--glass-border)',
                  background: allCompMonths === m ? 'rgba(124,58,237,0.15)' : 'transparent',
                  color: allCompMonths === m ? 'var(--accent-purple)' : 'var(--text-secondary)',
                }}>{m}개월</button>
              ))}
              <button onClick={() => loadAllCompanies(allCompMonths)} disabled={allCompLoading}
                style={{padding:'0.25rem 0.65rem', borderRadius:'6px', fontSize:'0.75rem', cursor:'pointer',
                  border:'1px solid var(--glass-border)', background:'rgba(15,23,42,0.05)', color:'var(--text-secondary)'}}>
                {allCompLoading ? '⏳' : '🔄'}
              </button>
            </>)}
          </div>
        </div>

        {/* 메인 탭 */}
        <div style={{display:'flex', gap:'0.5rem', borderBottom:'1px solid var(--glass-border)', paddingBottom:'0.75rem'}}>
          {[['sector','🏭 섹터별'],['company','🏢 기업별']].map(([key, label]) => (
            <button key={key} onClick={() => setMainTab(key)} style={{
              padding:'0.5rem 1.2rem', borderRadius:'8px', fontSize:'0.9rem', cursor:'pointer',
              fontWeight: mainTab === key ? 700 : 400,
              border: mainTab === key ? '1px solid rgba(124,58,237,0.45)' : '1px solid var(--glass-border)',
              background: mainTab === key ? 'rgba(124,58,237,0.14)' : 'rgba(15,23,42,0.04)',
              color: mainTab === key ? 'var(--accent-purple)' : 'var(--text-secondary)',
            }}>{label}</button>
          ))}
        </div>

        {error && (
          <div style={{padding:'0.75rem 1rem', background:'rgba(220,38,38,0.12)', border:'1px solid rgba(220,38,38,0.3)',
            borderRadius:'10px', color:'#dc2626', fontSize:'0.8rem'}}>⚠️ {error}</div>
        )}

        <TradeTriggerPanel />

        {/* ── 섹터별 탭 ── */}
        {mainTab === 'sector' && (<>

        {/* ── 상단: 섹터별 수출 추세 표 ── */}
        <div className="glass-panel" style={{overflow:'clip'}}>
          <div style={{padding:'0.9rem 1.2rem', borderBottom:'1px solid var(--glass-border)', display:'flex', alignItems:'center', gap:'0.5rem'}}>
            <span style={{fontSize:'1rem'}}>🏭</span>
            <h2 style={{margin:0, fontSize:'1rem', fontWeight:700}}>섹터별 수출 추세</h2>
            <span style={{fontSize:'0.72rem', color:'var(--text-secondary)', marginLeft:'auto'}}>
              클릭하면 해당 섹터 기업이 아래에 표시됩니다
            </span>
          </div>
          {loading ? (
            <div style={{padding:'3rem', textAlign:'center', color:'var(--text-secondary)'}}>
              <div style={{width:'28px', height:'28px', border:'2px solid rgba(124,58,237,0.3)', borderTop:'2px solid var(--accent-purple)',
                borderRadius:'50%', animation:'spin 0.8s linear infinite', margin:'0 auto 0.5rem'}} />
              데이터 로딩 중...
            </div>
          ) : (
            <div style={{overflowX:'auto', overflowY:'clip'}}>
              <table className="premium-table" style={{minWidth:'930px'}}>
                <thead><tr>
                  <th>섹터</th>
                  <th style={{textAlign:'right'}}>최신 수출액</th>
                  <th style={{textAlign:'right'}}>최신 수입액</th>
                  <th style={{textAlign:'center'}}>수출 MoM</th>
                  <th style={{textAlign:'center'}}>수입 MoM</th>
                  <th style={{textAlign:'center'}}>수출 YoY</th>
                  <th style={{textAlign:'center'}}>최근 12개월 추세</th>
                </tr></thead>
                <tbody>
                  {sectors.map(s => {
                    const color = sectorColors[s.sector_key] || '#7c3aed';
                    const isSelected = selSector?.sector_key === s.sector_key;
                    return (
                      <tr key={s.sector_key}
                        onClick={() => { setSelSector(s); }}
                        style={{
                          cursor:'pointer',
                          background: isSelected ? 'rgba(124,58,237,0.1)' : undefined,
                          borderLeft: isSelected ? `3px solid ${color}` : '3px solid transparent',
                          transition:'background 0.15s',
                        }}>
                        <td>
                          <div style={{display:'flex', alignItems:'center', gap:'0.5rem'}}>
                            <span style={{width:'8px', height:'8px', borderRadius:'50%', background:color, display:'inline-block', flexShrink:0}} />
                            <span style={{fontWeight:600}}>{s.label}</span>
                          </div>
                        </td>
                        <td style={{textAlign:'right', fontWeight:700, color:'var(--text-primary)'}}>
                          {fmtB(s.export_latest)}
                        </td>
                        <td style={{textAlign:'right', fontWeight:700, color:'#2563eb'}}>
                          {fmtB(s.import_latest)}
                        </td>
                        <td style={{textAlign:'center'}}>{pct(s.export_mom)}</td>
                        <td style={{textAlign:'center'}}>{pct(s.import_mom)}</td>
                        <td style={{textAlign:'center'}}>{pct(s.export_yoy)}</td>
                        <td style={{textAlign:'center'}}>
                          <SparkBar monthly={s.monthly} color={color} />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="glass-panel" style={{overflow:'clip'}}>
          <div style={{padding:'0.9rem 1.2rem', borderBottom:'1px solid var(--glass-border)', display:'flex', alignItems:'center', gap:'0.75rem', flexWrap:'wrap'}}>
            <span style={{fontSize:'1rem'}}>📈</span>
            <h2 style={{margin:0, fontSize:'1rem', fontWeight:700}}>
              선택 섹터 상세 분석
              {selSector && <span style={{color:'var(--accent-purple)', marginLeft:'0.5rem'}}>{selSector.label}</span>}
            </h2>
          </div>

          <div style={{padding:'1rem 1.2rem'}}>
            {!selSector ? (
              <div style={{padding:'3rem', textAlign:'center', color:'rgba(15,23,42,0.88)'}}>
                <p style={{fontSize:'2rem', marginBottom:'0.5rem'}}>☝️</p>
                <p>위 섹터 표에서 관심 섹터를 클릭하세요</p>
              </div>
            ) : (
              <div style={{display:'flex', justifyContent:'space-between', alignItems:'center', gap:'0.75rem', flexWrap:'wrap', marginBottom:'1rem'}}>
                <div style={{display:'flex', gap:'0.45rem', flexWrap:'wrap'}}>
                  <TabButton active={sectorTab === 'trend'} onClick={() => setSectorTab('trend')}>월별 추세</TabButton>
                </div>
                {sectorTab === 'hs' && (
                  <div style={{display:'flex', alignItems:'center', gap:'0.5rem'}}>
                    <span style={{fontSize:'0.74rem', color:'var(--text-secondary)'}}>기준월</span>
                    <select
                      value={sectorPeriod || sectorHs?.period_ym || ''}
                      onChange={(e) => loadSectorHs(selSector.sector_key, e.target.value)}
                      style={{
                        padding:'0.3rem 0.65rem', borderRadius:'7px', fontSize:'0.78rem',
                        background:'rgba(15,23,42,0.07)', border:'1px solid var(--glass-border)', color:'var(--text-primary)'
                      }}
                    >
                      {(sectorHs?.periods || []).map((period) => (
                        <option key={period} value={period} style={{background:'#ffffff'}}>{period}</option>
                      ))}
                    </select>
                  </div>
                )}
              </div>
            )}
            {!selSector ? null : sectorTab === 'trend' ? (
              <div style={{display:'flex', flexDirection:'column', gap:'1rem'}}>
                <SectorChart sector={selSector} />
                <div style={{
                  border:'1px solid var(--glass-border)',
                  borderRadius:'12px',
                  background:'rgba(15,23,42,0.03)',
                  overflow:'hidden'
                }}>
                  <div style={{
                    padding:'0.8rem 1rem',
                    borderBottom:'1px solid var(--glass-border)',
                    display:'flex',
                    justifyContent:'space-between',
                    alignItems:'center',
                    gap:'0.75rem',
                    flexWrap:'wrap'
                  }}>
                    <div>
                      <div style={{fontSize:'0.9rem', fontWeight:700, color:'var(--text-primary)'}}>해당 수출액을 구성하는 HS 상세</div>
                      <div style={{fontSize:'0.74rem', color:'var(--text-secondary)', marginTop:'0.15rem'}}>
                        선택 섹터의 최신 기준월 HS 코드별 수출/수입 비중
                      </div>
                    </div>
                    <button
                      onClick={() => {
                        setSectorTab('hs');
                        if (!sectorHs) loadSectorHs(selSector.sector_key, selSector.latest_period || '');
                      }}
                      style={{
                        padding:'0.35rem 0.75rem',
                        borderRadius:'999px',
                        fontSize:'0.75rem',
                        border:'1px solid rgba(124,58,237,0.35)',
                        background:'rgba(124,58,237,0.12)',
                        color:'var(--accent-purple)',
                        cursor:'pointer'
                      }}
                    >
                      전체 HS 구성 보기
                    </button>
                  </div>
                  {sectorHsLoading ? (
                    <div style={{padding:'1.5rem', textAlign:'center', color:'var(--text-secondary)'}}>HS 상세를 불러오는 중...</div>
                  ) : (
                    <BreakdownTable items={(sectorHs?.items || []).slice(0, 8)} type="sector" sectorKey={selSector?.sector_key} />
                  )}
                </div>
              </div>
            ) : sectorHsLoading ? (
              <div style={{padding:'3rem', textAlign:'center', color:'var(--text-secondary)'}}>
                HS 구성 데이터를 불러오는 중...
              </div>
            ) : (
              <BreakdownTable items={sectorHs?.items || []} type="sector" sectorKey={selSector?.sector_key} />
            )}
          </div>
        </div>

        {/* ── 하단: 기업별 수출 추세 ── */}
        <div className="glass-panel" style={{overflow:'clip'}}>
          <div style={{padding:'0.9rem 1.2rem', borderBottom:'1px solid var(--glass-border)', display:'flex', alignItems:'center', gap:'0.75rem', flexWrap:'wrap'}}>
            <span style={{fontSize:'1rem'}}>🏢</span>
            <h2 style={{margin:0, fontSize:'1rem', fontWeight:700}}>
              기업별 수출 추세
              {selSector && <span style={{color:'var(--accent-purple)', marginLeft:'0.5rem'}}>{selSector.label}</span>}
            </h2>
            {/* 기업 드롭다운 */}
            {companies.length > 0 && (
              <select
                value={selCompany || ''}
                onChange={e => loadCompanyTrend(e.target.value)}
                style={{
                  padding:'0.3rem 0.65rem', borderRadius:'7px', fontSize:'0.82rem',
                  background:'rgba(15,23,42,0.07)', border:'1px solid var(--glass-border)',
                  color:'var(--text-primary)', cursor:'pointer', outline:'none', marginLeft:'auto',
                }}>
                {companies.map(c => (
                  <option key={c.stock_code} value={c.stock_code} style={{background:'#ffffff'}}>
                    {c.stock_name} ({c.stock_code}){formatCompositionLabel(c.sector_name, c.hs_names) ? ` - ${formatCompositionLabel(c.sector_name, c.hs_names)}` : ''}
                  </option>
                ))}
              </select>
            )}
          </div>

          <div style={{padding:'1rem 1.2rem'}}>
            {!selSector ? (
              <div style={{padding:'3rem', textAlign:'center', color:'rgba(15,23,42,0.88)'}}>
                <p style={{fontSize:'2rem', marginBottom:'0.5rem'}}>☝️</p>
                <p>위 섹터 표에서 관심 섹터를 클릭하세요</p>
              </div>
            ) : compLoading ? (
              <div style={{padding:'3rem', textAlign:'center', color:'var(--text-secondary)'}}>
                <div style={{width:'28px', height:'28px', border:'2px solid rgba(124,58,237,0.3)', borderTop:'2px solid var(--accent-purple)',
                  borderRadius:'50%', animation:'spin 0.8s linear infinite', margin:'0 auto 0.5rem'}} />
                기업 데이터 로딩 중...
              </div>
            ) : compTrend ? (
              <div>
                <div style={{display:'flex', alignItems:'center', gap:'0.5rem', marginBottom:'1rem'}}>
                  <span style={{fontSize:'1.1rem', fontWeight:800, color:'var(--text-primary)'}}>{compTrend.stock_name}</span>
                  <span style={{fontSize:'0.75rem', color:'var(--text-secondary)'}}>({compTrend.stock_code})</span>
                  {String(compTrend.sector_name || '')
                    .split(',')
                    .filter(Boolean)
                    .map((sectorName) => (
                      <span key={sectorName} style={{fontSize:'0.72rem', padding:'0.1rem 0.5rem', borderRadius:'10px',
                        background:'rgba(124,58,237,0.15)', color:'var(--accent-purple)', border:'1px solid rgba(124,58,237,0.3)'}}>
                        {sectorName}
                      </span>
                    ))}
                  <span style={{fontSize:'0.68rem', padding:'0.12rem 0.45rem', borderRadius:'999px',
                    background:
                      compTrend.mapping_status === 'exact' ? 'rgba(5,150,105,0.14)' :
                      compTrend.mapping_status === 'composite' ? 'rgba(202,138,4,0.14)' :
                      'rgba(220,38,38,0.14)',
                    color:
                      compTrend.mapping_status === 'exact' ? '#047857' :
                      compTrend.mapping_status === 'composite' ? '#a16207' :
                      '#dc2626',
                    border:'1px solid rgba(15,23,42,0.2)'}}>
                    {compTrend.mapping_status === 'exact' ? 'exact' : compTrend.mapping_status === 'composite' ? 'composite' : 'provisional'}
                  </span>
                  {compTrend.mapping_status !== 'exact' && (
                    <span style={{fontSize:'0.68rem', color:'#b45309'}}>
                      산업 HS 프록시이며 기업 공시 실적이 아닙니다
                    </span>
                  )}
                </div>
                <div style={{display:'flex', justifyContent:'space-between', alignItems:'center', gap:'0.75rem', flexWrap:'wrap', marginBottom:'1rem'}}>
                  <div style={{display:'flex', gap:'0.45rem', flexWrap:'wrap'}}>
	                    {companyExportItems.slice(0, 4).map((item) => {
	                      const exposure = resolveHsRevenueExposure(item.hs_code);
	                      return (
	                      <span key={`export-chip-${item.hs_code}`} style={{
                        fontSize:'0.72rem',
                        padding:'0.28rem 0.55rem',
                        borderRadius:'999px',
                        background:'rgba(15,23,42,0.05)',
                        border:'1px solid var(--glass-border)',
                        color:'#374151'
                      }}>
	                        수출 {item.hs_name}{exposure?.revenue_exposure_pct != null ? ` · 연관 사업부 매출 ${Number(exposure.revenue_exposure_pct).toFixed(1)}%` : ' · 제품별 매출 미공시'}
	                      </span>
	                      );
	                    })}
                    {companyImportItems.slice(0, 3).map((item) => (
                      <span key={`import-chip-${item.hs_code}`} style={{
                        fontSize:'0.72rem',
                        padding:'0.28rem 0.55rem',
                        borderRadius:'999px',
                        background:'rgba(37,99,235,0.1)',
                        border:'1px solid rgba(37,99,235,0.28)',
                        color:'#2563eb'
                      }}>
                        수입 {item.hs_name} {item.import_share != null ? `(${item.import_share.toFixed(1)}%)` : ''}
                      </span>
                    ))}
                  </div>
                  <div style={{display:'flex', alignItems:'center', gap:'0.5rem'}}>
                    <span style={{fontSize:'0.74rem', color:'var(--text-secondary)'}}>HS 기준월</span>
                    <select
                      value={companyPeriod || companyHs?.period_ym || ''}
                      onChange={(e) => loadCompanyHs(selCompany, selSector?.sector_key, e.target.value)}
                      style={{
                        padding:'0.3rem 0.65rem', borderRadius:'7px', fontSize:'0.78rem',
                        background:'rgba(15,23,42,0.07)', border:'1px solid var(--glass-border)', color:'var(--text-primary)'
                      }}
                    >
                      {(companyHs?.periods || []).map((period) => (
                        <option key={period} value={period} style={{background:'#ffffff'}}>{period}</option>
                      ))}
                    </select>
                  </div>
                </div>
                <div style={{
                  marginBottom:'1rem',
                  padding:'0.9rem 1rem',
                  borderRadius:'12px',
                  border:'1px solid var(--glass-border)',
                  background:'rgba(15,23,42,0.04)'
                }}>
                  <div style={{fontSize:'0.78rem', color:'var(--text-secondary)', marginBottom:'0.2rem'}}>구성 요약</div>
                  <div style={{fontSize:'0.95rem', fontWeight:700, color:'var(--text-primary)'}}>
                    {formatCompositionLabel(compTrend.sector_name, compTrend.hs_names) || '-'}
                  </div>
                  <div style={{fontSize:'0.74rem', color:'var(--text-secondary)', marginTop:'0.35rem'}}>
                    {String(compTrend.hs_names || '').split(',').map((v) => v.trim()).filter(Boolean).length > 1
                      ? `현재 선택 기업은 ${String(compTrend.hs_names || '').split(',').map((v) => v.trim()).filter(Boolean).length}개 HS 코드 합산으로 계산됩니다.`
                      : '현재 선택 기업은 단일 HS 코드 기준으로 계산됩니다.'}
                  </div>
                </div>
                <CompanyChart data={compTrend} />
                <div style={{
                  marginTop:'1rem',
                  border:'1px solid var(--glass-border)',
                  borderRadius:'12px',
                  background:'rgba(15,23,42,0.03)',
                  overflow:'hidden'
                }}>
                  <div style={{
                    padding:'0.8rem 1rem',
                    borderBottom:'1px solid var(--glass-border)',
                    display:'flex',
                    justifyContent:'space-between',
                    alignItems:'center',
                    gap:'0.75rem',
                    flexWrap:'wrap'
                  }}>
                    <div>
                      <div style={{fontSize:'0.9rem', fontWeight:700, color:'var(--text-primary)'}}>기업 HS 비중 상세</div>
                      <div style={{fontSize:'0.74rem', color:'var(--text-secondary)', marginTop:'0.15rem'}}>
                        {compTrend.stock_name}의 선택 섹터 내 HS 코드별 수출/수입 비중
                      </div>
                    </div>
                  </div>
                  {companyHsLoading ? (
                    <div style={{padding:'1.5rem', textAlign:'center', color:'var(--text-secondary)'}}>HS 비중 데이터를 불러오는 중...</div>
                  ) : (
                    <div style={{display:'flex', flexDirection:'column', gap:'1rem', padding:'1rem'}}>
                      <div style={{border:'1px solid rgba(220,38,38,0.16)', borderRadius:'10px', overflow:'hidden', background:'rgba(220,38,38,0.03)'}}>
                        <div style={{padding:'0.7rem 0.9rem', borderBottom:'1px solid rgba(220,38,38,0.16)', display:'flex', justifyContent:'space-between', alignItems:'center', gap:'0.75rem', flexWrap:'wrap'}}>
                          <div>
                            <div style={{fontSize:'0.86rem', fontWeight:700, color:'#b91c1c'}}>수출 품목</div>
                            <div style={{fontSize:'0.72rem', color:'var(--text-secondary)', marginTop:'0.12rem'}}>기업명 = 수출 제품명 기준으로 매핑된 HS 코드</div>
                          </div>
                          <span style={{fontSize:'0.72rem', color:'var(--text-secondary)'}}>{companyExportItems.length}개</span>
                        </div>
	                        <BreakdownTable items={companyExportItems} type="company-export" exposureResolver={resolveHsRevenueExposure} sectorKey={selSector?.sector_key} />
                      </div>
                      <div style={{border:'1px solid rgba(37,99,235,0.2)', borderRadius:'10px', overflow:'hidden', background:'rgba(37,99,235,0.04)'}}>
                        <div style={{padding:'0.7rem 0.9rem', borderBottom:'1px solid rgba(37,99,235,0.2)', display:'flex', justifyContent:'space-between', alignItems:'center', gap:'0.75rem', flexWrap:'wrap'}}>
                          <div>
                            <div style={{fontSize:'0.86rem', fontWeight:700, color:'#2563eb'}}>수입 품목</div>
                            <div style={{fontSize:'0.72rem', color:'var(--text-secondary)', marginTop:'0.12rem'}}>장비·원재료 등 수입 실적으로 별도 확인해야 하는 HS 코드</div>
                          </div>
                          <span style={{fontSize:'0.72rem', color:'var(--text-secondary)'}}>{companyImportItems.length}개</span>
                        </div>
	                        <BreakdownTable items={companyImportItems} type="company-import" exposureResolver={resolveHsRevenueExposure} sectorKey={selSector?.sector_key} />
                      </div>
                    </div>
                  )}
                </div>
              </div>
            ) : companies.length === 0 && selSector ? (
              <div style={{padding:'2rem', textAlign:'center', color:'rgba(15,23,42,0.88)'}}>
                이 섹터에 매핑된 기업이 없습니다.
              </div>
            ) : null}
          </div>
        </div>

        </>)}

        {/* ── 기업별 탭 ── */}
        {mainTab === 'company' && (
          <div style={{display:'flex', flexDirection:'column', gap:'1.5rem'}}>
            {/* 에러 배너 */}
            {allCompError && (
              <div style={{padding:'0.75rem 1.2rem', borderRadius:'10px', background:'rgba(220,38,38,0.12)',
                border:'1px solid rgba(220,38,38,0.3)', color:'#b91c1c', display:'flex', alignItems:'center', gap:'0.6rem', fontSize:'0.82rem'}}>
                <span>⚠️</span>
                <span style={{flex:1}}>{allCompError}</span>
                <button onClick={() => { setAllCompError(''); loadAllCompanies(); }}
                  style={{padding:'0.2rem 0.6rem', borderRadius:'6px', background:'rgba(220,38,38,0.2)',
                    border:'1px solid rgba(220,38,38,0.4)', color:'#b91c1c', cursor:'pointer', fontSize:'0.75rem'}}>
                  재시도
                </button>
              </div>
            )}
            {/* 기업 목록 + 검색 */}
            <div className="glass-panel" style={{overflow:'clip'}}>
              <div style={{padding:'0.9rem 1.2rem', borderBottom:'1px solid var(--glass-border)', display:'flex', alignItems:'center', gap:'0.75rem', flexWrap:'wrap'}}>
                <span style={{fontSize:'1rem'}}>🏢</span>
                <h2 style={{margin:0, fontSize:'1rem', fontWeight:700}}>전체 기업 수출 현황</h2>
                <span style={{fontSize:'0.72rem', color:'var(--text-secondary)', marginLeft:'auto'}}>
                  {allCompanies.length}개 기업 · 클릭하면 하단에 상세 표시
                </span>
              </div>
              {/* 섹터 선택 탭 */}
              <div style={{padding:'0.6rem 1.2rem', borderBottom:'1px solid var(--glass-border)', display:'flex', gap:'0.4rem', flexWrap:'wrap', alignItems:'center'}}>
                {allCompSectors.map(s => (
                  <button key={s} onClick={() => { setAllCompSector(s); setAllCompSearch(''); }}
                    style={{
                      padding:'0.25rem 0.65rem', borderRadius:'999px', fontSize:'0.74rem', cursor:'pointer',
                      fontWeight: allCompSector === s ? 700 : 400,
                      border: allCompSector === s ? '1px solid rgba(124,58,237,0.5)' : '1px solid var(--glass-border)',
                      background: allCompSector === s ? 'rgba(124,58,237,0.18)' : 'rgba(15,23,42,0.04)',
                      color: allCompSector === s ? 'var(--accent-purple)' : 'var(--text-secondary)',
                    }}>
                    {s === 'all' ? '전체' : s}
                  </button>
                ))}
              </div>
              <div style={{padding:'0.6rem 1.2rem', borderBottom:'1px solid var(--glass-border)'}}>
                <input
                  type="text"
                  value={allCompSearch}
                  onChange={e => setAllCompSearch(e.target.value)}
                  placeholder="기업명 또는 종목코드 검색..."
                  style={{
                    width:'100%', padding:'0.5rem 0.85rem', borderRadius:'8px', fontSize:'0.85rem',
                    background:'rgba(15,23,42,0.07)', border:'1px solid var(--glass-border)', color:'var(--text-primary)', outline:'none',
                    boxSizing:'border-box'
                  }}
                />
              </div>
              {allCompLoading ? (
                <div style={{padding:'3rem', textAlign:'center', color:'var(--text-secondary)'}}>
                  <div style={{width:'28px', height:'28px', border:'2px solid rgba(124,58,237,0.3)', borderTop:'2px solid var(--accent-purple)',
                    borderRadius:'50%', animation:'spin 0.8s linear infinite', margin:'0 auto 0.5rem'}} />
                  기업 목록 로딩 중...
                </div>
              ) : (
                <div style={{overflowX:'auto', overflowY:'visible'}}>
                  <table className="premium-table" style={{minWidth:'700px'}}>
                    <thead><tr>
                      <th>기업명</th>
                      <th style={{textAlign:'right'}}>최신 수출액</th>
                      <th style={{textAlign:'center'}}>수출 MoM</th>
                      <th style={{textAlign:'center'}}>수출 YoY</th>
                      <th style={{textAlign:'right'}}>최신 수입액</th>
                      <th style={{textAlign:'center'}}>수입 MoM</th>
                      <th style={{textAlign:'center'}}>최근 추세</th>
                    </tr></thead>
                    <tbody>
                      {groupedAllCompanies.map(({ sectorLabel, companies: grpComps }) => {
                        const color = sectorLabel ? (sectorColors[
                          sectorLabel === '반도체' ? 'semiconductors' :
                          sectorLabel === '자동차/부품' ? 'autos' :
                          sectorLabel === '이차전지' ? 'batteries' :
                          sectorLabel === '바이오/헬스케어' ? 'biotech' :
                          sectorLabel === '화장품/소비재' ? 'consumer' :
                          sectorLabel === '조선/기계' ? 'shipbuilding' :
                          sectorLabel === '에너지/소재' ? 'energy_materials' : ''
                        ] || '#334155') : null;
                        return (
                          <React.Fragment key={sectorLabel || 'all'}>
                            {sectorLabel && (
                              <tr style={{background:'rgba(15,23,42,0.03)', pointerEvents:'none'}}>
                                <td colSpan={7} style={{
                                  padding:'0.4rem 0.8rem',
                                  fontSize:'0.72rem', fontWeight:700,
                                  color: color, letterSpacing:'0.03em',
                                  borderLeft: `3px solid ${color}`,
                                  borderBottom:'1px solid rgba(15,23,42,0.2)'
                                }}>
                                  ▸ {sectorLabel} <span style={{fontWeight:400, color:'rgba(15,23,42,0.88)', marginLeft:'0.4rem'}}>{grpComps.length}개사</span>
                                </td>
                              </tr>
                            )}
                            {grpComps.map(c => {
                              const isSelected = selAllComp === c.stock_code;
                              return (
                                <tr key={c.stock_code}
                                  onClick={() => { loadAllCompTrend(c.stock_code, allCompMonths); }}
                                  style={{
                                    cursor:'pointer',
                                    background: isSelected ? 'rgba(124,58,237,0.1)' : undefined,
                                    borderLeft: isSelected ? `3px solid ${color || 'var(--accent-purple)'}` : '3px solid transparent',
                                    transition:'background 0.15s',
                                  }}>
                                  <td>
                                    <div style={{fontWeight:600}}>{c.stock_name}</div>
                                    <div style={{fontSize:'0.7rem', color:'var(--text-secondary)'}}>{c.stock_code}
                                      {c.mapping_status === 'provisional' && (
                                        <span style={{marginLeft:'0.3rem', fontSize:'0.62rem', color:'#b45309'}}>추정</span>
                                      )}
                                    </div>
                                  </td>
                                  <td style={{textAlign:'right', fontWeight:700}}>{c.total_export ? fmtM(c.total_export) : '-'}</td>
                                  <td style={{textAlign:'center'}}>{pct(c.export_mom)}</td>
                                  <td style={{textAlign:'center'}}>{pct(c.export_yoy)}</td>
                                  <td style={{textAlign:'right', color:'#2563eb'}}>{fmtM(c.import_latest)}</td>
                                  <td style={{textAlign:'center'}}>{pct(c.import_mom)}</td>
                                  <td style={{textAlign:'center'}}>
                                    <SparkBar monthly={c.monthly} color={color || '#7c3aed'} />
                                  </td>
                                </tr>
                              );
                            })}
                          </React.Fragment>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            {/* 선택 기업 상세 */}
            {selAllComp && (
              <div className="glass-panel" style={{overflow:'clip'}}>
                <div style={{padding:'0.9rem 1.2rem', borderBottom:'1px solid var(--glass-border)', display:'flex', alignItems:'center', gap:'0.75rem', flexWrap:'wrap'}}>
                  <span style={{fontSize:'1rem'}}>📈</span>
                  <h2 style={{margin:0, fontSize:'1rem', fontWeight:700}}>
                    기업 수출입 상세
                    {allCompTrend && <span style={{color:'var(--accent-purple)', marginLeft:'0.5rem'}}>{allCompTrend.stock_name}</span>}
                  </h2>
                  {allCompHs?.periods?.length > 0 && (
                    <div style={{display:'flex', alignItems:'center', gap:'0.5rem', marginLeft:'auto'}}>
                      <span style={{fontSize:'0.74rem', color:'var(--text-secondary)'}}>HS 기준월</span>
                      <select
                        value={allCompHsPeriod || allCompHs?.period_ym || ''}
                        onChange={e => { setAllCompHsPeriod(e.target.value); loadAllCompHs(selAllComp, e.target.value); }}
                        style={{
                          padding:'0.3rem 0.65rem', borderRadius:'7px', fontSize:'0.78rem',
                          background:'rgba(15,23,42,0.07)', border:'1px solid var(--glass-border)', color:'var(--text-primary)'
                        }}
                      >
                        {allCompHs.periods.map(p => (
                          <option key={p} value={p} style={{background:'#ffffff'}}>{p}</option>
                        ))}
                      </select>
                    </div>
                  )}
                </div>
                <div style={{padding:'1rem 1.2rem'}}>
                  {allCompTrendLoading ? (
                    <div style={{padding:'3rem', textAlign:'center', color:'var(--text-secondary)'}}>
                      <div style={{width:'28px', height:'28px', border:'2px solid rgba(124,58,237,0.3)', borderTop:'2px solid var(--accent-purple)',
                        borderRadius:'50%', animation:'spin 0.8s linear infinite', margin:'0 auto 0.5rem'}} />
                      기업 데이터 로딩 중...
                    </div>
                  ) : allCompTrend ? (
                    <div style={{display:'flex', flexDirection:'column', gap:'1.5rem'}}>
                      <CompanyChart data={allCompTrend} />
                      {/* 월별 데이터 테이블 */}
                      <div style={{overflowX:'auto', overflowY:'visible'}}>
                        <table className="premium-table ta2-sticky" style={{fontSize:'0.78rem', minWidth:'700px'}}>
                          <thead><tr>
                            <th>기간</th>
                            <th style={{textAlign:'left', fontSize:'0.68rem', color:'rgba(15,23,42,0.88)', fontWeight:400}}>확정/잠정</th>
                            <th style={{textAlign:'right'}}>수출액</th>
                            <th style={{textAlign:'right'}}>수입액</th>
                            <th style={{textAlign:'right'}}>수출 MoM</th>
                            <th style={{textAlign:'right'}}>수출 YoY</th>
                            <th style={{textAlign:'right'}}>수입 MoM</th>
                            <th style={{textAlign:'left'}}>주요 HS</th>
                          </tr></thead>
                          <tbody>
                            {[...allCompTrend.monthly].reverse().map((m, i, arr) => {
                              const prev1  = arr[i + 1];
                              const prev12 = arr[i + 12];
                              const exportMom = prev1  ? (m.export_val - prev1.export_val)  / (prev1.export_val  || 1) * 100 : null;
                              const exportYoy = prev12 ? (m.export_val - prev12.export_val) / (prev12.export_val || 1) * 100 : null;
                              const importMom = prev1  ? (m.import_val - prev1.import_val)  / (prev1.import_val  || 1) * 100 : null;
                              return (
                                <tr key={m.period_ym} style={{opacity: i === 0 ? 1 : 0.9, background: m.is_provisional ? 'rgba(234,88,12,0.04)' : undefined}}>
                                  <td style={{fontWeight: i === 0 ? 700 : 400}}>{m.period_ym}</td>
                                  <td>
                                    {m.is_provisional
                                      ? <span style={{fontSize:'0.65rem', padding:'0.1rem 0.4rem', borderRadius:'4px', background:'rgba(234,88,12,0.18)', color:'#c2410c', border:'1px dashed rgba(234,88,12,0.5)'}}>잠정</span>
                                      : <span style={{fontSize:'0.65rem', padding:'0.1rem 0.4rem', borderRadius:'4px', background:'rgba(5,150,105,0.12)', color:'#047857', border:'1px solid rgba(5,150,105,0.3)'}}>확정</span>
                                    }
                                  </td>
                                  <td style={{textAlign:'right', fontWeight: i === 0 ? 700 : 400, color: m.is_provisional ? '#c2410c' : undefined}}>
                                    ${(m.export_val / 1e6).toFixed(2)}M
                                  </td>
                                  <td style={{textAlign:'right', color:'#2563eb'}}>
                                    ${(m.import_val / 1e6).toFixed(2)}M
                                  </td>
                                  <td style={{textAlign:'right'}}>{pct(exportMom == null ? null : parseFloat(exportMom.toFixed(1)))}</td>
                                  <td style={{textAlign:'right'}}>{pct(exportYoy == null ? null : parseFloat(exportYoy.toFixed(1)))}</td>
                                  <td style={{textAlign:'right'}}>{pct(importMom == null ? null : parseFloat(importMom.toFixed(1)))}</td>
                                  <td style={{fontSize:'0.72rem', color:'var(--text-secondary)', maxWidth:'280px'}}>{m.hs_names || '-'}</td>
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                      {/* HS 품목별 구성 */}
                      {allCompHsLoading ? (
                        <div style={{padding:'1.5rem', textAlign:'center', color:'var(--text-secondary)'}}>HS 구성 로딩 중...</div>
                      ) : allCompHs?.items?.length > 0 ? (
                        <div style={{display:'flex', flexDirection:'column', gap:'1rem'}}>
                          <div style={{border:'1px solid rgba(220,38,38,0.16)', borderRadius:'10px', overflow:'hidden', background:'rgba(220,38,38,0.03)'}}>
                            <div style={{padding:'0.7rem 0.9rem', borderBottom:'1px solid rgba(220,38,38,0.16)', display:'flex', justifyContent:'space-between', alignItems:'center', gap:'0.75rem', flexWrap:'wrap'}}>
                              <div>
                                <div style={{fontSize:'0.86rem', fontWeight:700, color:'#b91c1c'}}>수출 품목</div>
                                <div style={{fontSize:'0.72rem', color:'var(--text-secondary)', marginTop:'0.12rem'}}>최근 3개월 합산 기준</div>
                              </div>
                              <span style={{fontSize:'0.72rem', color:'var(--text-secondary)'}}>{(allCompHs.export_items || allCompHs.items.filter(i => i.flow_type !== 'import')).length}개</span>
                            </div>
                            <div style={{overflowX:'auto', overflowY:'visible'}}>
                              <table className="premium-table" style={{minWidth:'820px'}}>
                                <thead><tr>
                                  <th>HS 코드</th>
                                  <th>품목명</th>
                                  <th style={{textAlign:'right'}}>수출액(3M)</th>
                                  <th style={{textAlign:'right'}}>수출 비중</th>
                                  <th style={{textAlign:'right'}}>평균단가/kg</th>
                                  <th style={{textAlign:'center'}}>최근 추세</th>
                                </tr></thead>
                                <tbody>
                                  {(allCompHs.export_items || allCompHs.items.filter(i => i.flow_type !== 'import')).map((item, idx) => (
                                    <tr key={`all-exp-${item.hs_code}-${idx}`}>
                                      <td style={{fontFamily:'monospace', fontWeight:700}}>{item.hs_code}</td>
                                      <td style={{maxWidth:'280px'}}>{item.hs_name}</td>
                                      <td style={{textAlign:'right', fontWeight:700}}>{fmt(item.export_3m)}</td>
                                      <td style={{textAlign:'right', color:'#a16207'}}>{item.export_share != null ? `${item.export_share.toFixed(1)}%` : '-'}</td>
                                      <td style={{textAlign:'right', color:'rgba(15,23,42,0.88)'}}>{item.avg_unit_price_kg != null ? `$${item.avg_unit_price_kg.toLocaleString()}` : '-'}</td>
                                      <td style={{textAlign:'center'}}><SparkBar monthly={item.monthly || []} color="#7c3aed" /></td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          </div>
                          <div style={{border:'1px solid rgba(37,99,235,0.2)', borderRadius:'10px', overflow:'hidden', background:'rgba(37,99,235,0.04)'}}>
                            <div style={{padding:'0.7rem 0.9rem', borderBottom:'1px solid rgba(37,99,235,0.2)', display:'flex', justifyContent:'space-between', alignItems:'center', gap:'0.75rem', flexWrap:'wrap'}}>
                              <div>
                                <div style={{fontSize:'0.86rem', fontWeight:700, color:'#2563eb'}}>수입 품목</div>
                                <div style={{fontSize:'0.72rem', color:'var(--text-secondary)', marginTop:'0.12rem'}}>최근 3개월 합산 기준</div>
                              </div>
                              <span style={{fontSize:'0.72rem', color:'var(--text-secondary)'}}>{(allCompHs.import_items || allCompHs.items.filter(i => i.flow_type === 'import')).length}개</span>
                            </div>
                            <div style={{overflowX:'auto', overflowY:'visible'}}>
                              <table className="premium-table" style={{minWidth:'760px'}}>
                                <thead><tr>
                                  <th>HS 코드</th>
                                  <th>품목명</th>
                                  <th style={{textAlign:'right'}}>수입액(3M)</th>
                                  <th style={{textAlign:'center'}}>최근 추세</th>
                                </tr></thead>
                                <tbody>
                                  {(allCompHs.import_items || allCompHs.items.filter(i => i.flow_type === 'import')).map((item, idx) => (
                                    <tr key={`all-imp-${item.hs_code}-${idx}`}>
                                      <td style={{fontFamily:'monospace', fontWeight:700}}>{item.hs_code}</td>
                                      <td style={{maxWidth:'300px'}}>{item.hs_name}</td>
                                      <td style={{textAlign:'right', color:'#2563eb', fontWeight:700}}>{fmt(item.import_3m)}</td>
                                      <td style={{textAlign:'center'}}><SparkBar monthly={item.monthly || []} color="#2563eb" /></td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          </div>
                        </div>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              </div>
            )}
          </div>
        )}

      </div>
    );
  };

// ── DartContractView (module-level: App 재렌더와 무관하게 안정적인 컴포넌트 identity 유지) ──
  const DartContractView = ({ changeStock, changeTab }) => {
    const [contracts, setContracts] = React.useState([]);
    const [stats, setStats] = React.useState(null);
    const [surge, setSurge] = React.useState(null);
    const [advanceSignals, setAdvanceSignals] = React.useState(null);
    const [inventorySignals, setInventorySignals] = React.useState(null);
    const [cashQualitySignals, setCashQualitySignals] = React.useState(null);
    const [mode, setMode] = React.useState('surge');
    const [loading, setLoading] = React.useState(false);
    const [selected, setSelected] = React.useState(null);
    const [detail, setDetail]     = React.useState(null);
    const [reviewStock, setReviewStock] = React.useState(null);
    const [reviewData, setReviewData] = React.useState(null);
    const [reviewBacklog, setReviewBacklog] = React.useState(null);
    const [reviewLoading, setReviewLoading] = React.useState(false);
    const [reviewError, setReviewError] = React.useState('');
    const [reviewDrafts, setReviewDrafts] = React.useState({});
    const [reviewSaving, setReviewSaving] = React.useState({});
    const [refreshingOrders, setRefreshingOrders] = React.useState(false);
    const [refreshMessage, setRefreshMessage] = React.useState('');
    const [filters, setFilters]   = React.useState({
      days: 30, min_signal: 1, signal_type: '', is_overseas: -1
    });

    const SIGNAL_COLOR = { '강한매수':'#dc2626','매수':'#15803d','관망':'#b45309','주의':'#334155' };
    const SIGNAL_EMOJI = { '강한매수':'🚀','매수':'📈','관망':'👀','주의':'⚠️' };
    const STARS = n => '★'.repeat(n||0) + '☆'.repeat(5-(n||0));
    const fmt = (v) => v == null ? '-' : Math.round(v).toLocaleString('ko-KR');
    const fmtRebuiltAt = (iso) => {
      if (!iso) return null;
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return null;
      const days = Math.floor((Date.now() - d.getTime()) / 86400000);
      const label = `${iso.slice(0,10)} ${iso.slice(11,16)}`;
      return { label, days, stale: days >= 10 };
    };

    const load = async () => {
      setLoading(true);
      try {
        const qs = new URLSearchParams({
          days: filters.days, min_signal: filters.min_signal, limit: 100,
          ...(filters.signal_type && { signal_type: filters.signal_type }),
          ...(filters.is_overseas >= 0 && { is_overseas: filters.is_overseas }),
        });
        // 2026-09-06: Promise.all은 6개 중 하나만 실패(백엔드 재시작 등으로 순간 끊김)해도
        // 전체가 reject돼 나머지 5개 탭까지 전부 "데이터 없음"으로 보이게 만드는 문제가
        // 있었음(사용자 리포트: 수주잔고 급증 탭이 비어 보임). 각 fetch를 독립적으로
        // 처리해 하나가 실패해도 나머지는 정상 표시되도록 수정.
        const [listRes, statsRes, surgeRes, advanceRes, inventoryRes, cashQualityRes] = await Promise.allSettled([
          fetch(`/api/dart-contracts/list?${qs}`).then(r=>r.json()),
          fetch('/api/dart-contracts/stats').then(r=>r.json()),
          fetch('/api/order-contracts/screener/surge?window_months=3&min_growth_pct=50&limit=80').then(r=>r.json()),
          fetch('/api/contract-advance-signals/top?min_score=4&limit=100&fs_div=CFS').then(r=>r.json()),
          fetch('/api/inventory-sales-signals/top?mode=all&min_score=4&limit=100&fs_div=CFS').then(r=>r.json()),
          fetch('/api/cash-conversion-signals/top?mode=all&min_score=4&limit=100&fs_div=CFS').then(r=>r.json()),
        ]);
        if (listRes.status === 'fulfilled') setContracts(Array.isArray(listRes.value) ? listRes.value : []);
        else console.error('dart-contracts/list 실패', listRes.reason);
        if (statsRes.status === 'fulfilled') setStats(statsRes.value);
        else console.error('dart-contracts/stats 실패', statsRes.reason);
        if (surgeRes.status === 'fulfilled') setSurge(surgeRes.value);
        else console.error('order-contracts/screener/surge 실패', surgeRes.reason);
        if (advanceRes.status === 'fulfilled') setAdvanceSignals(advanceRes.value);
        else console.error('contract-advance-signals/top 실패', advanceRes.reason);
        if (inventoryRes.status === 'fulfilled') setInventorySignals(inventoryRes.value);
        else console.error('inventory-sales-signals/top 실패', inventoryRes.reason);
        if (cashQualityRes.status === 'fulfilled') setCashQualitySignals(cashQualityRes.value);
        else console.error('cash-conversion-signals/top 실패', cashQualityRes.reason);
      } catch(e) { console.error(e); }
      setLoading(false);
    };

    const loadDetail = async (rcept_no) => {
      if (selected === rcept_no) { setSelected(null); setDetail(null); return; }
      setSelected(rcept_no);
      try {
        const d = await fetch(`/api/dart-contracts/${rcept_no}`).then(r=>r.json());
        setDetail(d);
      } catch(e) { console.error(e); }
    };

    const doRefresh = async () => {
      setRefreshingOrders(true);
      setRefreshMessage('');
      try {
        const res = await fetch('/api/order-contracts/collect/today', { method:'POST' });
        const data = await res.json();
        if (!res.ok) throw new Error(`refresh failed: ${res.status}`);
        setRefreshMessage(`오늘자 수주공시 스캔 ${data.scanned || 0}건 · 신규 저장 ${data.saved || 0}건`);
        await load();
      } catch (e) {
        console.error(e);
        setRefreshMessage('오늘자 수주공시 수집 요청에 실패했습니다.');
      }
      setRefreshingOrders(false);
    };

    const openReviewPanel = async (candidate) => {
      setReviewStock(candidate);
      setReviewData(null);
      setReviewBacklog(null);
      setReviewDrafts({});
      setReviewError('');
      setReviewLoading(true);
      try {
        const [stockRes, backlogRes] = await Promise.all([
          fetch(`/api/order-contracts/stock/${candidate.stock_code}?months=24`).then(r => r.json()),
          fetch(`/api/order-contracts/backlog/${candidate.stock_code}?months=24`).then(r => r.json()),
        ]);
        setReviewData(stockRes);
        setReviewBacklog(backlogRes);
        const drafts = {};
        for (const item of stockRes?.disclosures || []) {
          drafts[item.id] = {
            contract_amount: item.contract_amount ?? '',
            revenue_ratio_pct: item.revenue_ratio_pct ?? '',
            recent_revenue: item.recent_revenue ?? '',
            counterpart: item.counterpart ?? '',
            contract_date: item.contract_date ?? '',
            contract_start: item.contract_start ?? '',
            contract_end: item.contract_end ?? '',
            is_termination: Number(item.is_termination || 0),
          };
        }
        setReviewDrafts(drafts);
      } catch (e) {
        console.error(e);
        setReviewError('검증 데이터를 불러오지 못했습니다.');
      }
      setReviewLoading(false);
    };

    const closeReviewPanel = () => {
      setReviewStock(null);
      setReviewData(null);
      setReviewBacklog(null);
      setReviewDrafts({});
      setReviewError('');
      setReviewSaving({});
    };

    const updateReviewDraft = (id, field, value) => {
      setReviewDrafts(prev => ({
        ...prev,
        [id]: {
          ...(prev[id] || {}),
          [field]: value,
        },
      }));
    };

    const submitReview = async (id) => {
      const draft = reviewDrafts[id] || {};
      setReviewSaving(prev => ({ ...prev, [id]: true }));
      try {
        const payload = {
          contract_amount: draft.contract_amount === '' ? null : Number(draft.contract_amount),
          revenue_ratio_pct: draft.revenue_ratio_pct === '' ? null : Number(draft.revenue_ratio_pct),
          recent_revenue: draft.recent_revenue === '' ? null : Number(draft.recent_revenue),
          counterpart: (draft.counterpart || '').trim() || null,
          contract_date: (draft.contract_date || '').trim() || null,
          contract_start: (draft.contract_start || '').trim() || null,
          contract_end: (draft.contract_end || '').trim() || null,
          is_termination: Number(draft.is_termination || 0),
        };
        const res = await fetch(`/api/order-contracts/${id}/verify`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        if (!res.ok) throw new Error(`verify failed: ${res.status}`);
        if (reviewStock) await openReviewPanel(reviewStock);
        await load();
      } catch (e) {
        console.error(e);
        setReviewError('검증 저장에 실패했습니다.');
      }
      setReviewSaving(prev => ({ ...prev, [id]: false }));
    };

    const deleteReview = async (id) => {
      if (!window.confirm('이 공시를 삭제할까요? 오탐일 때만 사용하세요.')) return;
      setReviewSaving(prev => ({ ...prev, [id]: true }));
      try {
        const res = await fetch(`/api/order-contracts/${id}`, { method: 'DELETE' });
        if (!res.ok) throw new Error(`delete failed: ${res.status}`);
        if (reviewStock) await openReviewPanel(reviewStock);
        await load();
      } catch (e) {
        console.error(e);
        setReviewError('공시 삭제에 실패했습니다.');
      }
      setReviewSaving(prev => ({ ...prev, [id]: false }));
    };

    React.useEffect(() => { load(); }, []);

    const thS = { background:'var(--bg-dark)', color:'var(--text-secondary)', fontSize:'0.72rem', padding:'0.5rem 0.6rem', textAlign:'left', whiteSpace:'nowrap' };
    const tdS = { padding:'0.55rem 0.6rem', fontSize:'0.82rem', borderBottom:'1px solid rgba(15,23,42,0.2)' };

    return (
      <div style={{display:'flex',flexDirection:'column',gap:'1rem'}}>

        {/* 헤더 + 통계 */}
        <div className="glass-panel" style={{padding:'1rem 1.2rem'}}>
          <div style={{display:'flex',alignItems:'center',gap:'1rem',flexWrap:'wrap',marginBottom:'0.8rem'}}>
            <h2 style={{margin:0,fontSize:'1.1rem',fontWeight:700}}>📋 DART 수주·공급계약 공시 알림</h2>
            <span style={{fontSize:'0.75rem',color:'var(--text-secondary)'}}>
              매출액 대비 주요 계약 공시를 AI가 분석하여 매수 시그널을 평가합니다
            </span>
            <div style={{display:'flex',gap:'0.35rem'}}>
              {[
                ['surge', '수주잔고 급증'],
                ['advance', '선수금·계약부채'],
                ['inventory', '재고·매출·수주'],
                ['cash', '현금전환'],
                ['list', '공시 목록'],
              ].map(([k, label]) => (
                <button key={k} onClick={()=>setMode(k)}
                  style={{padding:'0.3rem 0.7rem',borderRadius:'6px',fontSize:'0.75rem',fontWeight:700,cursor:'pointer',
                    background:mode===k?'rgba(37,99,235,0.18)':'rgba(15,23,42,0.04)',
                    border:`1px solid ${mode===k?'rgba(37,99,235,0.55)':'rgba(15,23,42,0.12)'}`,
                    color:mode===k?'var(--accent-mint)':'var(--text-secondary)'}}>
                  {label}
                </button>
              ))}
            </div>
            <div style={{marginLeft:'auto',display:'flex',gap:'0.5rem'}}>
              <button onClick={doRefresh} disabled={refreshingOrders}
                style={{padding:'0.35rem 0.8rem',background:'rgba(37,99,235,0.2)',border:'1px solid rgba(37,99,235,0.4)',borderRadius:'6px',color:'#2563eb',fontSize:'0.78rem',cursor:'pointer',opacity:refreshingOrders?0.7:1}}>
                {refreshingOrders ? '수집 중…' : '⟳ 오늘자 수주공시 수집'}
              </button>
              <button onClick={load} style={{padding:'0.35rem 0.8rem',background:'rgba(22,163,74,0.15)',border:'1px solid rgba(22,163,74,0.3)',borderRadius:'6px',color:'#15803d',fontSize:'0.78rem',cursor:'pointer'}}>
                새로고침
              </button>
            </div>
          </div>

          {refreshMessage && (
            <div style={{marginBottom:'0.8rem', fontSize:'0.76rem', color:'#2563eb'}}>
              {refreshMessage}
            </div>
          )}

          {/* 통계 카드 */}
          {stats && (
            <div style={{display:'flex',gap:'0.8rem',flexWrap:'wrap',marginBottom:'0.8rem'}}>
              <div style={{padding:'0.4rem 0.8rem',background:'rgba(15,23,42,0.04)',borderRadius:'6px',fontSize:'0.78rem'}}>
                전체 <strong>{stats.total || 0}</strong>건
              </div>
              {Object.entries(stats.by_signal || {}).map(([sig,cnt]) => (
                <div key={sig} style={{padding:'0.4rem 0.8rem',background:'rgba(15,23,42,0.04)',borderRadius:'6px',fontSize:'0.78rem',color:SIGNAL_COLOR[sig]||'inherit'}}>
                  {SIGNAL_EMOJI[sig]||''} {sig} <strong>{cnt}</strong>건
                </div>
              ))}
              {Object.entries(stats.by_strength || {}).map(([k,cnt]) => cnt > 0 && (
                <div key={k} style={{padding:'0.4rem 0.8rem',background:'rgba(15,23,42,0.04)',borderRadius:'6px',fontSize:'0.78rem',color:'#b45309'}}>
                  {k} <strong>{cnt}</strong>건
                </div>
              ))}
            </div>
          )}

          {/* 필터 */}
          <div style={{display:'flex',gap:'0.6rem',flexWrap:'wrap',alignItems:'center'}}>
            {[{label:'7일',v:7},{label:'30일',v:30},{label:'90일',v:90}].map(o=>(
              <button key={o.v} onClick={()=>{setFilters(p=>({...p,days:o.v}));setTimeout(load,50);}}
                style={{padding:'0.25rem 0.65rem',borderRadius:'5px',fontSize:'0.75rem',cursor:'pointer',
                  background:filters.days===o.v?'rgba(79,70,229,0.25)':'transparent',
                  border:`1px solid ${filters.days===o.v?'rgba(79,70,229,0.6)':'rgba(15,23,42,0.15)'}`,
                  color:filters.days===o.v?'#4f46e5':'var(--text-secondary)'}}>
                {o.label}
              </button>
            ))}
            <select value={filters.signal_type}
              onChange={e=>{setFilters(p=>({...p,signal_type:e.target.value}));setTimeout(load,50);}}
              style={{background:'var(--bg-dark)',border:'1px solid rgba(15,23,42,0.2)',borderRadius:'5px',color:'var(--text-primary)',fontSize:'0.75rem',padding:'0.25rem 0.5rem'}}>
              <option value="">전체 시그널</option>
              <option value="강한매수">🚀 강한매수</option>
              <option value="매수">📈 매수</option>
              <option value="관망">👀 관망</option>
            </select>
            <select value={filters.is_overseas}
              onChange={e=>{setFilters(p=>({...p,is_overseas:Number(e.target.value)}));setTimeout(load,50);}}
              style={{background:'var(--bg-dark)',border:'1px solid rgba(15,23,42,0.2)',borderRadius:'5px',color:'var(--text-primary)',fontSize:'0.75rem',padding:'0.25rem 0.5rem'}}>
              <option value={-1}>전체(해외+국내)</option>
              <option value={1}>🌏 해외계약만</option>
              <option value={0}>🏠 국내계약만</option>
            </select>
            <select value={filters.min_signal}
              onChange={e=>{setFilters(p=>({...p,min_signal:Number(e.target.value)}));setTimeout(load,50);}}
              style={{background:'var(--bg-dark)',border:'1px solid rgba(15,23,42,0.2)',borderRadius:'5px',color:'var(--text-primary)',fontSize:'0.75rem',padding:'0.25rem 0.5rem'}}>
              <option value={1}>★1 이상</option>
              <option value={2}>★★2 이상</option>
              <option value={3}>★★★3 이상</option>
              <option value={4}>★★★★4 이상</option>
            </select>
          </div>
        </div>

        {mode === 'surge' && (
          <div className="glass-panel" style={{overflow:'clip'}}>
            <div style={{padding:'0.8rem 1rem',borderBottom:'1px solid var(--glass-border)',display:'flex',alignItems:'center',gap:'0.6rem',flexWrap:'wrap'}}>
              <div style={{fontWeight:800}}>수주잔고 급증 후보</div>
              <span style={{fontSize:'0.74rem',color:'var(--text-secondary)'}}>
                최근 3개월 신규계약 합계가 직전 3개월 대비 50% 이상 증가한 종목
              </span>
              <span style={{marginLeft:'auto',fontSize:'0.72rem',color:'#b45309'}}>
                DART 개별 수주공시 기반 proxy · 사람 검증 필요
              </span>
            </div>
            {loading ? (
              <div style={{padding:'2rem',textAlign:'center',color:'var(--text-secondary)'}}>계산 중…</div>
            ) : !surge?.candidates?.length ? (
              <div style={{padding:'2rem',textAlign:'center',color:'var(--text-secondary)'}}>급증 후보가 없습니다</div>
            ) : (
              <div style={{overflowX:'auto'}}>
                <table className="premium-table" style={{width:'100%',minWidth:'980px'}}>
                  <thead><tr>
                    <th style={thS}>종목</th>
                    <th style={{...thS,textAlign:'center'}}>중요도</th>
                    <th style={{...thS,textAlign:'right'}}>최근 3개월</th>
                    <th style={{...thS,textAlign:'right'}}>직전 3개월</th>
                    <th style={{...thS,textAlign:'right'}}>증가율</th>
                    <th style={{...thS,textAlign:'right'}}>매출 대비</th>
                    <th style={{...thS,textAlign:'center'}}>공시수</th>
                    <th style={{...thS,textAlign:'center'}}>검증</th>
                    <th style={thS}>최근 공시일</th>
                    <th style={{...thS,textAlign:'center'}}>작업</th>
                  </tr></thead>
                  <tbody>
                    {surge.candidates.map(c => (
                      <tr key={c.stock_code} style={{cursor:'pointer'}} onClick={()=>{ changeStock(c.stock_code); changeTab('analysis'); }}>
                        <td style={tdS}>
                          <div style={{fontWeight:800}}>{c.stock_name || c.stock_code}</div>
                          <div style={{fontSize:'0.7rem',color:'var(--text-secondary)'}}>{c.stock_code}</div>
                        </td>
                        <td style={{...tdS,textAlign:'center'}}>
                          <span style={{padding:'0.12rem 0.45rem',borderRadius:'999px',fontWeight:800,
                            background:(c.signal_score||0)>=8?'rgba(220,38,38,0.18)':(c.signal_score||0)>=5?'rgba(217,119,6,0.16)':'rgba(2,132,199,0.12)',
                            color:(c.signal_score||0)>=8?'#dc2626':(c.signal_score||0)>=5?'#b45309':'#0284c7'}}>
                            {c.signal_score || 0}
                          </span>
                        </td>
                        <td style={{...tdS,textAlign:'right',fontWeight:800,color:'#0284c7'}}>{fmt(c.recent_sum)}</td>
                        <td style={{...tdS,textAlign:'right'}}>{fmt(c.prev_sum)}</td>
                        <td style={{...tdS,textAlign:'right',fontWeight:800,color:c.is_new_surge?'#b45309':'#dc2626'}}>
                          {c.is_new_surge ? '신규' : `+${Number(c.growth_pct || 0).toFixed(1)}%`}
                        </td>
                        <td style={{...tdS,textAlign:'right',color:(c.recent_to_revenue_pct||0)>=20?'#dc2626':'#b45309'}}>
                          {c.recent_to_revenue_pct != null ? `${Number(c.recent_to_revenue_pct).toFixed(1)}%` : '-'}
                        </td>
                        <td style={{...tdS,textAlign:'center'}}>{c.recent_disclosure_count || 0}</td>
                        <td style={{...tdS,textAlign:'center',color:c.needs_verification?'#b45309':'#047857'}}>
                          {c.needs_verification ? `필요 ${c.reviewed_count || 0}/${c.recent_disclosure_count || 0}` : '완료'}
                        </td>
                        <td style={tdS}>{c.latest_disclosure_date || '-'}</td>
                        <td style={{...tdS,textAlign:'center'}}>
                          <button
                            onClick={(e) => { e.stopPropagation(); openReviewPanel(c); }}
                            style={{
                              padding:'0.25rem 0.6rem', borderRadius:'6px', cursor:'pointer',
                              background:'rgba(37,99,235,0.16)', border:'1px solid rgba(37,99,235,0.35)',
                              color:'#2563eb', fontSize:'0.74rem', fontWeight:700,
                            }}
                          >
                            검증
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {reviewStock && (
          <div style={{
            position:'fixed', inset:0, background:'rgba(255,255,255,0.76)', zIndex:1200,
            display:'flex', alignItems:'stretch', justifyContent:'flex-end'
          }}>
            <div style={{
              width:'min(980px, 100vw)', height:'100%', background:'#ffffff',
              borderLeft:'1px solid rgba(15,23,42,0.2)', display:'flex', flexDirection:'column'
            }}>
              <div style={{
                padding:'1rem 1.2rem', borderBottom:'1px solid rgba(15,23,42,0.2)',
                display:'flex', justifyContent:'space-between', alignItems:'center', gap:'1rem'
              }}>
                <div>
                  <div style={{fontSize:'1rem', fontWeight:800, color:'#0f172a'}}>
                    수주공시 검증 · {reviewStock.stock_name || reviewStock.stock_code}
                  </div>
                  <div style={{fontSize:'0.76rem', color:'#334155', marginTop:'0.2rem'}}>
                    {reviewStock.stock_code} · 최근 급증 후보의 공시별 금액/비율/상대방을 수정하고 검증 완료 처리
                  </div>
                </div>
                <button
                  onClick={closeReviewPanel}
                  style={{
                    padding:'0.35rem 0.8rem', borderRadius:'6px', cursor:'pointer',
                    background:'rgba(220,38,38,0.14)', border:'1px solid rgba(220,38,38,0.28)',
                    color:'#b91c1c', fontSize:'0.78rem'
                  }}
                >
                  닫기
                </button>
              </div>

              <div style={{flex:1, overflowY:'auto', padding:'1rem 1.2rem', display:'flex', flexDirection:'column', gap:'1rem'}}>
                {reviewError && (
                  <div style={{
                    padding:'0.8rem 1rem', borderRadius:'10px', background:'rgba(220,38,38,0.1)',
                    border:'1px solid rgba(220,38,38,0.2)', color:'#b91c1c', fontSize:'0.8rem'
                  }}>
                    {reviewError}
                  </div>
                )}

                {reviewLoading ? (
                  <div style={{padding:'2rem', textAlign:'center', color:'#334155'}}>검증 데이터 불러오는 중…</div>
                ) : (
                  <>
                    <div style={{display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(180px, 1fr))', gap:'0.75rem'}}>
                      <div className="glass-panel" style={{padding:'0.8rem 0.95rem'}}>
                        <div style={{fontSize:'0.72rem', color:'#1e293b'}}>최근 3개월 공시합계</div>
                        <div style={{marginTop:'0.2rem', fontSize:'1rem', fontWeight:800, color:'#0284c7'}}>{fmt(reviewStock.recent_sum)}</div>
                      </div>
                      <div className="glass-panel" style={{padding:'0.8rem 0.95rem'}}>
                        <div style={{fontSize:'0.72rem', color:'#1e293b'}}>직전 3개월 합계</div>
                        <div style={{marginTop:'0.2rem', fontSize:'1rem', fontWeight:800, color:'#1e293b'}}>{fmt(reviewStock.prev_sum)}</div>
                      </div>
                      <div className="glass-panel" style={{padding:'0.8rem 0.95rem'}}>
                        <div style={{fontSize:'0.72rem', color:'#1e293b'}}>매출 대비</div>
                        <div style={{marginTop:'0.2rem', fontSize:'1rem', fontWeight:800, color:'#b45309'}}>
                          {reviewStock.recent_to_revenue_pct != null ? `${Number(reviewStock.recent_to_revenue_pct).toFixed(1)}%` : '-'}
                        </div>
                      </div>
                      <div className="glass-panel" style={{padding:'0.8rem 0.95rem'}}>
                        <div style={{fontSize:'0.72rem', color:'#1e293b'}}>누적 backlog proxy</div>
                        <div style={{marginTop:'0.2rem', fontSize:'1rem', fontWeight:800, color:'#7c3aed'}}>
                          {fmt((reviewBacklog?.data || []).slice(-1)[0]?.cumulative_backlog_est || 0)}
                        </div>
                      </div>
                    </div>

                    <div className="glass-panel" style={{padding:'0.9rem 1rem'}}>
                      <div style={{fontWeight:800, marginBottom:'0.7rem'}}>공시별 검증</div>
                      {!reviewData?.disclosures?.length ? (
                        <div style={{color:'#334155', fontSize:'0.8rem'}}>최근 24개월 공시가 없습니다.</div>
                      ) : (
                        <div style={{display:'flex', flexDirection:'column', gap:'0.9rem'}}>
                          {reviewData.disclosures.map(item => {
                            const draft = reviewDrafts[item.id] || {};
                            const saving = !!reviewSaving[item.id];
                            return (
                              <div key={item.id} style={{
                                border:'1px solid rgba(15,23,42,0.2)', borderRadius:'12px',
                                background:'rgba(15,23,42,0.03)', padding:'0.9rem 1rem'
                              }}>
                                <div style={{display:'flex', justifyContent:'space-between', gap:'1rem', flexWrap:'wrap', marginBottom:'0.7rem'}}>
                                  <div>
                                    <div style={{fontWeight:800, color:'#0f172a'}}>{(item.report_nm || '').trim() || '공시명 없음'}</div>
                                    <div style={{fontSize:'0.74rem', color:'#334155', marginTop:'0.18rem'}}>
                                      {item.rcept_dt || '-'} · {item.rcept_no}
                                      {item.dart_url ? ` · DART` : ''}
                                    </div>
                                  </div>
                                  <div style={{display:'flex', gap:'0.45rem', alignItems:'center', flexWrap:'wrap'}}>
                                    <a
                                      href={item.dart_url}
                                      target="_blank"
                                      rel="noreferrer"
                                      style={{fontSize:'0.74rem', color:'#2563eb', textDecoration:'none'}}
                                      onClick={(e) => e.stopPropagation()}
                                    >
                                      원문 열기
                                    </a>
                                    <span style={{
                                      padding:'0.15rem 0.45rem', borderRadius:'999px', fontSize:'0.7rem', fontWeight:800,
                                      background:item.parse_ok ? 'rgba(22,163,74,0.14)' : 'rgba(217,119,6,0.14)',
                                      color:item.parse_ok ? '#15803d' : '#a16207'
                                    }}>
                                      {item.parse_ok ? '자동파싱 OK' : '수동확인 필요'}
                                    </span>
                                    <span style={{
                                      padding:'0.15rem 0.45rem', borderRadius:'999px', fontSize:'0.7rem', fontWeight:800,
                                      background:item.verified ? 'rgba(22,163,74,0.14)' : 'rgba(220,38,38,0.14)',
                                      color:item.verified ? '#15803d' : '#b91c1c'
                                    }}>
                                      {item.verified ? '검증완료' : '미검증'}
                                    </span>
                                  </div>
                                </div>

                                <div style={{display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(160px, 1fr))', gap:'0.65rem'}}>
                                  <label style={{display:'flex', flexDirection:'column', gap:'0.3rem', fontSize:'0.74rem', color:'#334155'}}>
                                    계약금액(원)
                                    <input
                                      value={draft.contract_amount}
                                      onChange={(e) => updateReviewDraft(item.id, 'contract_amount', e.target.value)}
                                      style={{background:'#ffffff', border:'1px solid rgba(15,23,42,0.2)', borderRadius:'6px', color:'#0f172a', padding:'0.42rem 0.55rem'}}
                                    />
                                  </label>
                                  <label style={{display:'flex', flexDirection:'column', gap:'0.3rem', fontSize:'0.74rem', color:'#334155'}}>
                                    매출 대비(%)
                                    <input
                                      value={draft.revenue_ratio_pct}
                                      onChange={(e) => updateReviewDraft(item.id, 'revenue_ratio_pct', e.target.value)}
                                      style={{background:'#ffffff', border:'1px solid rgba(15,23,42,0.2)', borderRadius:'6px', color:'#0f172a', padding:'0.42rem 0.55rem'}}
                                    />
                                  </label>
                                  <label style={{display:'flex', flexDirection:'column', gap:'0.3rem', fontSize:'0.74rem', color:'#334155'}}>
                                    최근 매출액(원)
                                    <input
                                      value={draft.recent_revenue}
                                      onChange={(e) => updateReviewDraft(item.id, 'recent_revenue', e.target.value)}
                                      style={{background:'#ffffff', border:'1px solid rgba(15,23,42,0.2)', borderRadius:'6px', color:'#0f172a', padding:'0.42rem 0.55rem'}}
                                    />
                                  </label>
                                  <label style={{display:'flex', flexDirection:'column', gap:'0.3rem', fontSize:'0.74rem', color:'#334155'}}>
                                    계약상대방
                                    <input
                                      value={draft.counterpart}
                                      onChange={(e) => updateReviewDraft(item.id, 'counterpart', e.target.value)}
                                      style={{background:'#ffffff', border:'1px solid rgba(15,23,42,0.2)', borderRadius:'6px', color:'#0f172a', padding:'0.42rem 0.55rem'}}
                                    />
                                  </label>
                                  <label style={{display:'flex', flexDirection:'column', gap:'0.3rem', fontSize:'0.74rem', color:'#334155'}}>
                                    계약일
                                    <input
                                      value={draft.contract_date}
                                      onChange={(e) => updateReviewDraft(item.id, 'contract_date', e.target.value)}
                                      style={{background:'#ffffff', border:'1px solid rgba(15,23,42,0.2)', borderRadius:'6px', color:'#0f172a', padding:'0.42rem 0.55rem'}}
                                    />
                                  </label>
                                  <label style={{display:'flex', flexDirection:'column', gap:'0.3rem', fontSize:'0.74rem', color:'#334155'}}>
                                    시작일
                                    <input
                                      value={draft.contract_start}
                                      onChange={(e) => updateReviewDraft(item.id, 'contract_start', e.target.value)}
                                      style={{background:'#ffffff', border:'1px solid rgba(15,23,42,0.2)', borderRadius:'6px', color:'#0f172a', padding:'0.42rem 0.55rem'}}
                                    />
                                  </label>
                                  <label style={{display:'flex', flexDirection:'column', gap:'0.3rem', fontSize:'0.74rem', color:'#334155'}}>
                                    종료일
                                    <input
                                      value={draft.contract_end}
                                      onChange={(e) => updateReviewDraft(item.id, 'contract_end', e.target.value)}
                                      style={{background:'#ffffff', border:'1px solid rgba(15,23,42,0.2)', borderRadius:'6px', color:'#0f172a', padding:'0.42rem 0.55rem'}}
                                    />
                                  </label>
                                  <label style={{display:'flex', flexDirection:'column', gap:'0.3rem', fontSize:'0.74rem', color:'#334155'}}>
                                    공시 유형
                                    <select
                                      value={draft.is_termination}
                                      onChange={(e) => updateReviewDraft(item.id, 'is_termination', Number(e.target.value))}
                                      style={{background:'#ffffff', border:'1px solid rgba(15,23,42,0.2)', borderRadius:'6px', color:'#0f172a', padding:'0.42rem 0.55rem'}}
                                    >
                                      <option value={0}>신규 계약</option>
                                      <option value={1}>해지 계약</option>
                                    </select>
                                  </label>
                                </div>

                                {item.raw_snippet ? (
                                  <div style={{
                                    marginTop:'0.7rem', padding:'0.65rem 0.75rem', borderRadius:'8px',
                                    background:'rgba(255,255,255,0.8)', color:'#334155', fontSize:'0.72rem',
                                    lineHeight:1.55, maxHeight:'120px', overflowY:'auto'
                                  }}>
                                    {(item.raw_snippet || '').slice(0, 1200)}
                                  </div>
                                ) : null}

                                <div style={{display:'flex', justifyContent:'flex-end', gap:'0.5rem', marginTop:'0.8rem'}}>
                                  <button
                                    onClick={() => deleteReview(item.id)}
                                    disabled={saving}
                                    style={{
                                      padding:'0.34rem 0.8rem', borderRadius:'6px', cursor:'pointer',
                                      background:'rgba(220,38,38,0.14)', border:'1px solid rgba(220,38,38,0.28)',
                                      color:'#b91c1c', fontSize:'0.76rem'
                                    }}
                                  >
                                    삭제
                                  </button>
                                  <button
                                    onClick={() => submitReview(item.id)}
                                    disabled={saving}
                                    style={{
                                      padding:'0.34rem 0.8rem', borderRadius:'6px', cursor:'pointer',
                                      background:'rgba(22,163,74,0.16)', border:'1px solid rgba(22,163,74,0.3)',
                                      color:'#15803d', fontSize:'0.76rem', fontWeight:700
                                    }}
                                  >
                                    {saving ? '저장 중…' : '검증 완료 저장'}
                                  </button>
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  </>
                )}
              </div>
            </div>
          </div>
        )}

        {mode === 'advance' && (
          <div className="glass-panel" style={{overflow:'clip'}}>
            <div style={{padding:'0.8rem 1rem',borderBottom:'1px solid var(--glass-border)',display:'flex',alignItems:'center',gap:'0.6rem',flexWrap:'wrap'}}>
              <div style={{fontWeight:800}}>선수금·계약부채 급증 후보</div>
              <span style={{fontSize:'0.74rem',color:'var(--text-secondary)'}}>
                계약부채 + 선수금 - 계약자산 흐름으로 실적 인식 전 고객자금 유입을 추적
              </span>
              <span style={{marginLeft:'auto',fontSize:'0.72rem',color:'#b45309'}}>
                금융/보험성 계약부채 제외 · CFS 기준
              </span>
              {(() => { const r = fmtRebuiltAt(advanceSignals?.last_rebuilt_at); return r ? (
                <span style={{fontSize:'0.68rem',color:r.stale?'#dc2626':'var(--text-secondary)'}} title="이 신호를 마지막으로 재계산한 시각">
                  {r.stale ? '⚠️ ' : ''}갱신 {r.label}{r.days>0?` (${r.days}일 전)`:''}
                </span>
              ) : null; })()}
            </div>
            {loading ? (
              <div style={{padding:'2rem',textAlign:'center',color:'var(--text-secondary)'}}>계산 중…</div>
            ) : !advanceSignals?.signals?.length ? (
              <div style={{padding:'2rem',textAlign:'center',color:'var(--text-secondary)'}}>선수성 부채 급증 후보가 없습니다</div>
            ) : (
              <div style={{overflowX:'auto'}}>
                <table className="premium-table" style={{width:'100%',minWidth:'1120px'}}>
                  <thead><tr>
                    <th style={thS}>종목</th>
                    <th style={{...thS,textAlign:'center'}}>기간</th>
                    <th style={{...thS,textAlign:'center'}}>점수</th>
                    <th style={{...thS,textAlign:'right'}}>고객선수성부채</th>
                    <th style={{...thS,textAlign:'right'}}>순선수성잔액</th>
                    <th style={{...thS,textAlign:'right'}}>매출 대비</th>
                    <th style={{...thS,textAlign:'right'}}>QoQ</th>
                    <th style={{...thS,textAlign:'right'}}>YoY</th>
                    <th style={thS}>해석</th>
                  </tr></thead>
                  <tbody>
                    {advanceSignals.signals.map(s => {
                      const baseEffect = Math.abs(Number(s.gross_qoq_pct || 0)) >= 1000 && Number(s.gross_to_revenue_pct || 0) < 10;
                      return (
                        <tr key={`${s.stock_code}-${s.fiscal_year}-${s.fiscal_quarter}-${s.fs_div}`} style={{cursor:'pointer'}} onClick={()=>{ changeStock(s.stock_code); changeTab('analysis'); }}>
                          <td style={tdS}>
                            <div style={{fontWeight:800}}>{s.stock_name || s.stock_code}</div>
                            <div style={{fontSize:'0.7rem',color:'var(--text-secondary)'}}>{s.stock_code} · {s.sector_large || '-'}</div>
                          </td>
                          <td style={{...tdS,textAlign:'center',whiteSpace:'nowrap'}}>{s.fiscal_year}Q{s.fiscal_quarter} {s.fs_div}</td>
                          <td style={{...tdS,textAlign:'center'}}>
                            <span style={{padding:'0.12rem 0.45rem',borderRadius:'999px',fontWeight:800,
                              background:(s.signal_score||0)>=8?'rgba(220,38,38,0.18)':(s.signal_score||0)>=6?'rgba(217,119,6,0.16)':'rgba(2,132,199,0.12)',
                              color:(s.signal_score||0)>=8?'#dc2626':(s.signal_score||0)>=6?'#b45309':'#0284c7'}}>
                              {s.signal_score || 0}
                            </span>
                          </td>
                          <td style={{...tdS,textAlign:'right',fontWeight:800,color:'#0284c7'}}>{fmt(s.gross_customer_funding)}</td>
                          <td style={{...tdS,textAlign:'right',color:(s.net_customer_funding||0)>=0?'#047857':'#dc2626'}}>{fmt(s.net_customer_funding)}</td>
                          <td style={{...tdS,textAlign:'right',fontWeight:800,color:(s.gross_to_revenue_pct||0)>=20?'#dc2626':'#b45309'}}>
                            {s.gross_to_revenue_pct != null ? `${Number(s.gross_to_revenue_pct).toFixed(1)}%` : '-'}
                          </td>
                          <td style={{...tdS,textAlign:'right',color:baseEffect?'#334155':'#dc2626'}}>
                            {s.gross_qoq_pct != null ? `+${Number(s.gross_qoq_pct).toFixed(1)}%` : '-'}
                            {baseEffect ? <div style={{fontSize:'0.65rem',color:'#334155'}}>기저효과</div> : null}
                          </td>
                          <td style={{...tdS,textAlign:'right',color:'#dc2626'}}>
                            {s.gross_yoy_pct != null ? `+${Number(s.gross_yoy_pct).toFixed(1)}%` : '-'}
                          </td>
                          <td style={{...tdS,fontSize:'0.75rem',color:'var(--text-secondary)',maxWidth:'320px'}}>
                            {s.signal_label || '-'}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {mode === 'inventory' && (
          <div className="glass-panel" style={{overflow:'clip'}}>
            <div style={{padding:'0.8rem 1rem',borderBottom:'1px solid var(--glass-border)',display:'flex',alignItems:'center',gap:'0.6rem',flexWrap:'wrap'}}>
              <div style={{fontWeight:800}}>재고·매출·수주 동시 변화</div>
              <span style={{fontSize:'0.74rem',color:'var(--text-secondary)'}}>
                재고 증가가 매출·수주 증가와 같이 나타나는지, 악성재고 위험인지 구분
              </span>
              <span style={{marginLeft:'auto',fontSize:'0.72rem',color:'#b45309'}}>
                DART 원가재고 + 재무 + 수주잔고/수주공시 결합 · CFS 기준
              </span>
              {(() => { const r = fmtRebuiltAt(inventorySignals?.last_rebuilt_at); return r ? (
                <span style={{fontSize:'0.68rem',color:r.stale?'#dc2626':'var(--text-secondary)'}} title="이 신호를 마지막으로 재계산한 시각">
                  {r.stale ? '⚠️ ' : ''}갱신 {r.label}{r.days>0?` (${r.days}일 전)`:''}
                </span>
              ) : null; })()}
            </div>
            {loading ? (
              <div style={{padding:'2rem',textAlign:'center',color:'var(--text-secondary)'}}>계산 중…</div>
            ) : !inventorySignals?.signals?.length ? (
              <div style={{padding:'2rem',textAlign:'center',color:'var(--text-secondary)'}}>재고·매출·수주 신호가 없습니다</div>
            ) : (
              <div style={{overflowX:'auto'}}>
                <table className="premium-table" style={{width:'100%',minWidth:'1320px'}}>
                  <thead><tr>
                    <th style={thS}>종목</th>
                    <th style={{...thS,textAlign:'center'}}>기간</th>
                    <th style={{...thS,textAlign:'center'}}>유형</th>
                    <th style={{...thS,textAlign:'center'}}>좋은신호</th>
                    <th style={{...thS,textAlign:'center'}}>위험</th>
                    <th style={{...thS,textAlign:'right'}}>재고</th>
                    <th style={{...thS,textAlign:'right'}}>재고/매출</th>
                    <th style={{...thS,textAlign:'right'}}>재고QoQ</th>
                    <th style={{...thS,textAlign:'right'}}>매출QoQ</th>
                    <th style={{...thS,textAlign:'right'}}>수주잔고QoQ</th>
                    <th style={{...thS,textAlign:'right'}}>수주공시QoQ</th>
                    <th style={thS}>해석</th>
                  </tr></thead>
                  <tbody>
                    {inventorySignals.signals.map(s => {
                      const good = Number(s.signal_score || 0);
                      const risk = Number(s.risk_score || 0);
                      const typeLabel = s.signal_type === 'build_up' ? '증산준비' : s.signal_type === 'digestion' ? '재고소화' : s.signal_type === 'risk' ? '악성재고' : '중립';
                      const typeColor = s.signal_type === 'risk' ? '#dc2626' : good > 0 ? '#047857' : '#334155';
                      return (
                        <tr key={`${s.stock_code}-${s.fiscal_year}-${s.fiscal_quarter}-${s.fs_div}`} style={{cursor:'pointer'}} onClick={()=>{ changeStock(s.stock_code); changeTab('analysis'); }}>
                          <td style={tdS}>
                            <div style={{fontWeight:800}}>{s.stock_name || s.stock_code}</div>
                            <div style={{fontSize:'0.7rem',color:'var(--text-secondary)'}}>{s.stock_code} · {s.sector_large || '-'}</div>
                          </td>
                          <td style={{...tdS,textAlign:'center',whiteSpace:'nowrap'}}>{s.fiscal_year}Q{s.fiscal_quarter} {s.fs_div}</td>
                          <td style={{...tdS,textAlign:'center',fontWeight:800,color:typeColor}}>{typeLabel}</td>
                          <td style={{...tdS,textAlign:'center',color:good>=4?'#047857':'#1e293b',fontWeight:800}}>{good || '-'}</td>
                          <td style={{...tdS,textAlign:'center',color:risk>=4?'#dc2626':'#1e293b',fontWeight:800}}>{risk || '-'}</td>
                          <td style={{...tdS,textAlign:'right',fontWeight:800}}>{fmt(s.inventory_krw)}</td>
                          <td style={{...tdS,textAlign:'right',color:(s.inventory_to_revenue_pct||0)>=50?'#b45309':'var(--text-primary)'}}>
                            {s.inventory_to_revenue_pct != null ? `${Number(s.inventory_to_revenue_pct).toFixed(1)}%` : '-'}
                          </td>
                          <td style={{...tdS,textAlign:'right',color:(s.inventory_qoq_pct||0)>=20?'#0284c7':(s.inventory_qoq_pct||0)<0?'#047857':'var(--text-primary)'}}>
                            {s.inventory_qoq_pct != null ? `${Number(s.inventory_qoq_pct).toFixed(1)}%` : '-'}
                          </td>
                          <td style={{...tdS,textAlign:'right',color:(s.revenue_qoq_pct||0)>=10?'#047857':(s.revenue_qoq_pct||0)<0?'#dc2626':'var(--text-primary)'}}>
                            {s.revenue_qoq_pct != null ? `${Number(s.revenue_qoq_pct).toFixed(1)}%` : '-'}
                          </td>
                          <td style={{...tdS,textAlign:'right'}}>
                            {s.backlog_qoq_pct != null ? `${Number(s.backlog_qoq_pct).toFixed(1)}%` : '-'}
                          </td>
                          <td style={{...tdS,textAlign:'right'}}>
                            {s.contract_qoq_pct != null ? `${Number(s.contract_qoq_pct).toFixed(1)}%` : '-'}
                          </td>
                          <td style={{...tdS,fontSize:'0.75rem',color:'var(--text-secondary)',maxWidth:'340px'}}>
                            {s.signal_label || '-'}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {mode === 'cash' && (
          <div className="glass-panel" style={{overflow:'clip'}}>
            <div style={{padding:'0.8rem 1rem',borderBottom:'1px solid var(--glass-border)',display:'flex',alignItems:'center',gap:'0.6rem',flexWrap:'wrap'}}>
              <div style={{fontWeight:800}}>현금전환 품질</div>
              <span style={{fontSize:'0.74rem',color:'var(--text-secondary)'}}>
                매출·이익이 영업현금흐름으로 전환되는지, 매출채권이 과하게 쌓이는지 점검
              </span>
              <span style={{marginLeft:'auto',fontSize:'0.72rem',color:'#b45309'}}>
                현금흐름 전종목 + 매출채권 보유 종목 추가검증 · 금융업 제외 · CFS 기준
              </span>
              {(() => { const r = fmtRebuiltAt(cashQualitySignals?.last_rebuilt_at); return r ? (
                <span style={{fontSize:'0.68rem',color:r.stale?'#dc2626':'var(--text-secondary)'}} title="이 신호를 마지막으로 재계산한 시각">
                  {r.stale ? '⚠️ ' : ''}갱신 {r.label}{r.days>0?` (${r.days}일 전)`:''}
                </span>
              ) : null; })()}
            </div>
            {loading ? (
              <div style={{padding:'2rem',textAlign:'center',color:'var(--text-secondary)'}}>계산 중…</div>
            ) : !cashQualitySignals?.signals?.length ? (
              <div style={{padding:'2rem',textAlign:'center',color:'var(--text-secondary)'}}>현금전환 신호가 없습니다</div>
            ) : (
              <div style={{overflowX:'auto'}}>
                <table className="premium-table" style={{width:'100%',minWidth:'1180px'}}>
                  <thead><tr>
                    <th style={thS}>종목</th>
                    <th style={{...thS,textAlign:'center'}}>기간</th>
                    <th style={{...thS,textAlign:'center'}}>유형</th>
                    <th style={{...thS,textAlign:'center'}}>좋은신호</th>
                    <th style={{...thS,textAlign:'center'}}>위험</th>
                    <th style={{...thS,textAlign:'right'}}>매출</th>
                    <th style={{...thS,textAlign:'right'}}>순이익</th>
                    <th style={{...thS,textAlign:'right'}}>영업CF</th>
                    <th style={{...thS,textAlign:'right'}}>FCF</th>
                    <th style={{...thS,textAlign:'right'}}>OCF마진</th>
                    <th style={{...thS,textAlign:'right'}}>4Q OCF마진</th>
                    <th style={{...thS,textAlign:'right'}}>4Q FCF마진</th>
                    <th style={{...thS,textAlign:'right'}}>매출채권/매출</th>
                    <th style={thS}>해석</th>
                  </tr></thead>
                  <tbody>
                    {cashQualitySignals.signals.map(s => {
                      const good = Number(s.signal_score || 0);
                      const risk = Number(s.risk_score || 0);
                      const typeLabel = s.signal_type === 'cash_quality' ? '현금전환양호' : s.signal_type === 'cash_risk' ? '현금전환위험' : '중립';
                      const typeColor = risk > 0 ? '#dc2626' : good > 0 ? '#047857' : '#334155';
                      return (
                        <tr key={`${s.stock_code}-${s.fiscal_year}-${s.fiscal_quarter}-${s.fs_div}-${s.quality_flag}`} style={{cursor:'pointer'}} onClick={()=>{ changeStock(s.stock_code); changeTab('analysis'); }}>
                          <td style={tdS}>
                            <div style={{fontWeight:800}}>{s.stock_name || s.stock_code}</div>
                            <div style={{fontSize:'0.7rem',color:'var(--text-secondary)'}}>{s.stock_code} · {s.sector_large || '-'}</div>
                          </td>
                          <td style={{...tdS,textAlign:'center',whiteSpace:'nowrap'}}>{s.fiscal_year}Q{s.fiscal_quarter} {s.fs_div}</td>
                          <td style={{...tdS,textAlign:'center',fontWeight:800,color:typeColor}}>{typeLabel}</td>
                          <td style={{...tdS,textAlign:'center',color:good>=4?'#047857':'#1e293b',fontWeight:800}}>{good || '-'}</td>
                          <td style={{...tdS,textAlign:'center',color:risk>=4?'#dc2626':'#1e293b',fontWeight:800}}>{risk || '-'}</td>
                          <td style={{...tdS,textAlign:'right',fontWeight:800}}>{fmt(s.revenue)}</td>
                          <td style={{...tdS,textAlign:'right',color:(s.net_income||0)>=0?'#047857':'#dc2626'}}>{fmt(s.net_income)}</td>
                          <td style={{...tdS,textAlign:'right',color:(s.operating_cf||0)>=0?'#047857':'#dc2626',fontWeight:800}}>{fmt(s.operating_cf)}</td>
                          <td style={{...tdS,textAlign:'right',color:(s.free_cf||0)>=0?'#047857':'#dc2626'}}>{fmt(s.free_cf)}</td>
                          <td style={{...tdS,textAlign:'right',color:(s.ocf_margin_pct||0)>=8?'#047857':(s.ocf_margin_pct||0)<0?'#dc2626':'var(--text-primary)'}}>
                            {s.ocf_margin_pct != null ? `${Number(s.ocf_margin_pct).toFixed(1)}%` : '-'}
                          </td>
                          <td style={{...tdS,textAlign:'right',color:(s.rolling4_ocf_margin_pct||0)>=5?'#047857':(s.rolling4_ocf_margin_pct||0)<0?'#dc2626':'var(--text-primary)'}}>
                            {s.rolling4_ocf_margin_pct != null ? `${Number(s.rolling4_ocf_margin_pct).toFixed(1)}%` : '-'}
                            {s.rolling4_ocf_positive_quarters != null ? <div style={{fontSize:'0.65rem',color:'#334155'}}>{s.rolling4_ocf_positive_quarters}/4분기 +</div> : null}
                          </td>
                          <td style={{...tdS,textAlign:'right',color:(s.rolling4_fcf_margin_pct||0)>=0?'#047857':(s.rolling4_fcf_margin_pct||0)<-10?'#dc2626':'var(--text-primary)'}}>
                            {s.rolling4_fcf_margin_pct != null ? `${Number(s.rolling4_fcf_margin_pct).toFixed(1)}%` : '-'}
                          </td>
                          <td style={{...tdS,textAlign:'right',color:(s.receivable_to_revenue_pct||0)>=80?'#dc2626':(s.receivable_to_revenue_pct||0)>=50?'#b45309':'var(--text-primary)'}}>
                            {s.receivable_to_revenue_pct != null ? `${Number(s.receivable_to_revenue_pct).toFixed(1)}%` : '자료없음'}
                          </td>
                          <td style={{...tdS,fontSize:'0.75rem',color:'var(--text-secondary)',maxWidth:'360px'}}>
                            {s.signal_label || '-'}
                            {s.quality_flag === 'missing_receivable' ? <div style={{fontSize:'0.65rem',color:'#334155'}}>매출채권 미수집 종목: 현금흐름 중심 판정</div> : null}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {/* 공시 목록 */}
        {mode === 'list' && (
        <div className="glass-panel" style={{overflow:'clip'}}>
          {loading ? (
            <div style={{padding:'2rem',textAlign:'center',color:'var(--text-secondary)'}}>분석 중…</div>
          ) : contracts.length === 0 ? (
            <div style={{padding:'2rem',textAlign:'center',color:'var(--text-secondary)'}}>
              <div style={{fontSize:'2rem',marginBottom:'0.5rem'}}>📭</div>
              <div>해당 기간에 수주공시가 없습니다</div>
              <div style={{fontSize:'0.8rem',marginTop:'0.5rem',color:'#374151'}}>
                "즉시 수집" 버튼으로 DART 공시를 새로 가져오거나,<br/>
                백필: <code>python3 collectors/dart_contract_collector.py --backfill 30</code>
              </div>
            </div>
          ) : (
            <table className="premium-table" style={{width:'100%'}}>
              <thead><tr>
                <th style={thS}>시그널</th>
                <th style={thS}>종목</th>
                <th style={thS}>공시 제목</th>
                <th style={thS}>계약금액</th>
                <th style={thS}>매출비중</th>
                <th style={thS}>상대방</th>
                <th style={thS}>구분</th>
                <th style={thS}>AI 요약</th>
                <th style={thS}>공시일</th>
              </tr></thead>
              <tbody>
                {contracts.map(c => (
                  <React.Fragment key={c.rcept_no}>
                    <tr onClick={()=>loadDetail(c.rcept_no)}
                      style={{cursor:'pointer', background:selected===c.rcept_no?'rgba(79,70,229,0.08)':'transparent',
                        transition:'background 0.15s'}}>
                      <td style={{...tdS,textAlign:'center'}}>
                        <div style={{color:SIGNAL_COLOR[c.ai_signal]||'#334155',fontWeight:700,fontSize:'0.85rem'}}>
                          {SIGNAL_EMOJI[c.ai_signal]||''} {c.ai_signal||'관망'}
                        </div>
                        <div style={{fontSize:'0.72rem',color:'#b45309',letterSpacing:'-1px'}}>{c.signal_stars}</div>
                      </td>
                      <td style={tdS}>
                        <div style={{fontWeight:600}}>{c.stock_name}</div>
                        <div style={{fontSize:'0.72rem',color:'var(--text-secondary)'}}>{c.stock_code||'-'}</div>
                      </td>
                      <td style={{...tdS,maxWidth:'240px'}}>
                        <div style={{fontSize:'0.78rem',overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap'}}
                          title={c.report_nm}>{c.report_nm}</div>
                        <div style={{fontSize:'0.7rem',color:c.contract_type?.includes('기술')? '#7c3aed':'#0284c7'}}>
                          {c.contract_type||''}
                        </div>
                      </td>
                      <td style={{...tdS,textAlign:'right',whiteSpace:'nowrap'}}>
                        {c.contract_amount ? `${c.contract_amount.toLocaleString('ko-KR')}${c.contract_unit||''}` : '-'}
                      </td>
                      <td style={{...tdS,textAlign:'right'}}>
                        {c.contract_ratio_pct != null ? (
                          <span style={{color:c.contract_ratio_pct>=20?'#dc2626':c.contract_ratio_pct>=10?'#b45309':'inherit',fontWeight:c.contract_ratio_pct>=10?700:400}}>
                            {c.contract_ratio_pct.toFixed(1)}%
                          </span>
                        ) : '-'}
                      </td>
                      <td style={tdS}>
                        <div style={{fontSize:'0.78rem',maxWidth:'100px',overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap'}}>
                          {c.counterparty||'-'}
                        </div>
                        {c.is_overseas ? <span style={{fontSize:'0.68rem',color:'#047857'}}>🌏{c.counterparty_country||'해외'}</span> : null}
                      </td>
                      <td style={{...tdS,textAlign:'center'}}>
                        {c.telegram_sent ? <span style={{fontSize:'0.72rem',color:'#0284c7'}}>✈ 발송</span> : '—'}
                      </td>
                      <td style={{...tdS,fontSize:'0.75rem',maxWidth:'200px',color:'var(--text-secondary)'}}>
                        {c.ai_summary||'-'}
                      </td>
                      <td style={{...tdS,fontSize:'0.72rem',color:'var(--text-secondary)',whiteSpace:'nowrap'}}>
                        {c.disclosed_at||'-'}
                      </td>
                    </tr>

                    {/* 상세 펼치기 */}
                    {selected === c.rcept_no && detail && (
                      <tr><td colSpan={9} style={{padding:'0.8rem 1rem',background:'rgba(255,255,255,0.6)'}}>
                        <div style={{display:'grid',gridTemplateColumns:'1fr 1fr',gap:'1rem'}}>
                          {/* AI 분석 */}
                          <div style={{background:'rgba(79,70,229,0.06)',borderRadius:'8px',padding:'0.8rem',border:'1px solid rgba(79,70,229,0.15)'}}>
                            <div style={{fontWeight:700,marginBottom:'0.5rem',color:'#4f46e5'}}>🧠 AI 매수 분석</div>
                            <div style={{fontSize:'0.82rem',lineHeight:1.7}}>
                              <div><strong>시그널:</strong> <span style={{color:SIGNAL_COLOR[c.ai_signal]}}>{c.ai_signal}</span> (스코어 {c.ai_score||0}/100)</div>
                              <div style={{margin:'0.4rem 0'}}><strong>요약:</strong> {c.ai_summary||'-'}</div>
                              {/* 전략 매칭 */}
                              <div style={{marginTop:'0.5rem',display:'flex',gap:'0.4rem',flexWrap:'wrap'}}>
                                {['V8','V10','V11','V4'].map(s => (
                                  <span key={s} style={{padding:'0.15rem 0.5rem',borderRadius:'4px',fontSize:'0.7rem',
                                    background:'rgba(79,70,229,0.15)',border:'1px solid rgba(79,70,229,0.3)',color:'#4f46e5'}}>
                                    {s}
                                  </span>
                                ))}
                              </div>
                            </div>
                          </div>
                          {/* 수급/수출 데이터 */}
                          <div style={{background:'rgba(22,163,74,0.04)',borderRadius:'8px',padding:'0.8rem',border:'1px solid rgba(22,163,74,0.12)'}}>
                            <div style={{fontWeight:700,marginBottom:'0.5rem',color:'#15803d'}}>📊 선행지표 연계</div>
                            <div style={{fontSize:'0.8rem',lineHeight:1.8}}>
                              <div>🏦 공시전 10일 기관: <strong style={{color:'#15803d'}}>{detail.pre_inst_amt_억 != null ? `${detail.pre_inst_amt_억}억원` : '-'}</strong></div>
                              <div>🌏 공시전 10일 외인: <strong style={{color:'#0284c7'}}>{detail.pre_frn_amt_억 != null ? `${detail.pre_frn_amt_억}억원` : '-'}</strong></div>
                              {detail.export_trend?.length > 0 && (
                                <div style={{marginTop:'0.4rem'}}>
                                  <div style={{color:'var(--text-secondary)',fontSize:'0.75rem'}}>HS 수출 추이 (최근 3개월)</div>
                                  {detail.export_trend.slice(0,3).map(e=>(
                                    <div key={e.period_ym} style={{fontSize:'0.75rem'}}>
                                      {e.period_ym}: {Math.round(e.total_exp/1e8).toLocaleString('ko-KR')}억원
                                    </div>
                                  ))}
                                </div>
                              )}
                            </div>
                          </div>
                        </div>
                        {/* 전략 연계 안내 */}
                        <div style={{marginTop:'0.6rem',padding:'0.5rem 0.8rem',background:'rgba(217,119,6,0.06)',borderRadius:'6px',border:'1px solid rgba(217,119,6,0.15)',fontSize:'0.75rem',color:'#b45309'}}>
                          💡 이 공시가 포착되면: V8(수출선행)에서 {c.is_overseas?'해외계약 가중치 +1★':'국내계약 포함'} |
                          V11(흑자전환)에서 {c.contract_ratio_pct>=10?'우선순위 상향':'참고 데이터'} |
                          V10(이익폭발)에서 {c.contract_type?.includes('기술')? '기술이전 고마진 가산':'매출기여 추적'}
                        </div>
                      </td></tr>
                    )}
                  </React.Fragment>
                ))}
              </tbody>
            </table>
          )}
        </div>
        )}
      </div>
    );
  };

// ── TelegramSettings ────────────────────────────────────────────────
  const TelegramSettings = () => (
    <div className="glass-panel" style={{padding:'1rem',color:'var(--text-secondary)',fontSize:'0.8rem',lineHeight:1.6}}>
      설정 항목 없음
    </div>
  );

// ── CompanyChartView (module-level: App 재렌더와 무관하게 안정적인 컴포넌트 identity 유지) ──
  const CompanyChartView = () => {
    const [input, setInput] = React.useState('');
    const [suggestions, setSuggestions] = React.useState([]);
    const [chartData, setChartData] = React.useState(null);
    const [loading, setLoading] = React.useState(false);
    const [notFound, setNotFound] = React.useState(false);

    const doSearch = async (codeOrName) => {
      const raw = (codeOrName || input).trim();
      if (!raw) return;
      setLoading(true); setNotFound(false); setSuggestions([]);

      // 6자리 숫자면 코드로 직접 조회, 아니면 종목명 검색 먼저
      let code = raw;
      if (!/^\d{6}$/.test(raw)) {
        try {
          const rs = await fetch(`/api/search?q=${encodeURIComponent(raw)}`).then(r => r.json());
          const items = rs.results || rs || [];
          if (items.length === 0) { setNotFound(true); setLoading(false); return; }
          if (items.length > 1) { setSuggestions(items.slice(0, 8)); setLoading(false); return; }
          code = items[0].stock_code || items[0].code;
        } catch { setNotFound(true); setLoading(false); return; }
      }

      try {
        const d = await fetch(`/api/employment-v2/insurance/chart?code=${code}`).then(r => r.json());
        if (d.notFound || !d.history?.length) { setNotFound(true); setChartData(null); }
        else { setChartData(d); }
      } catch { setNotFound(true); }
      setLoading(false);
    };

    const maxW = chartData ? Math.max(...chartData.history.map(h => h.worker_count || 0)) : 1;

    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
        <div className="glass-panel" style={{ padding: '1rem 1.4rem', display: 'flex', gap: '0.6rem', alignItems: 'center', flexWrap: 'wrap' }}>
          <span style={{ fontWeight: 600, fontSize: '0.88rem' }}>📈 기업별 인원 월별 추이</span>
          <input value={input} onChange={e => setInput(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && doSearch()}
            placeholder="종목명 또는 종목코드 입력"
            style={{ padding: '0.35rem 0.8rem', borderRadius: '7px', border: '1px solid rgba(15,23,42,0.2)', background: 'rgba(15,23,42,0.07)', color: 'var(--text-primary)', fontSize: '0.82rem', width: '220px' }} />
          <button onClick={() => doSearch()} style={{ padding: '0.35rem 1rem', borderRadius: '7px', background: 'rgba(37,99,235,0.2)', border: '1px solid var(--accent-mint)', color: 'var(--accent-mint)', fontSize: '0.82rem', cursor: 'pointer' }}>조회</button>
        </div>
        <div className="glass-panel" style={{ padding: '0.55rem 1rem', fontSize: '0.72rem', color: '#b45309', background: 'rgba(217,119,6,0.08)' }}>
          안내: 피보험자 수는 특수고용직/사업장 집계를 포함할 수 있어 사업보고서 인원보다 크게 보일 수 있습니다.
        </div>
        {suggestions.length > 0 && (
          <div className="glass-panel" style={{ padding: '0.8rem 1.2rem' }}>
            <div style={{ fontSize: '0.78rem', color: 'var(--text-secondary)', marginBottom: '0.5rem' }}>종목을 선택하세요:</div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem' }}>
              {suggestions.map(s => (
                <button key={s.stock_code || s.code} onClick={() => { setInput(s.stock_name || s.name); doSearch(s.stock_code || s.code); }}
                  style={{ padding: '0.3rem 0.7rem', borderRadius: '6px', fontSize: '0.78rem', cursor: 'pointer', background: 'rgba(37,99,235,0.12)', border: '1px solid rgba(37,99,235,0.3)', color: 'var(--text-primary)' }}>
                  {s.stock_code || s.code} {s.stock_name || s.name}
                </button>
              ))}
            </div>
          </div>
        )}

        {loading && <div className="glass-panel" style={{ padding: '2rem', textAlign: 'center', color: 'var(--text-secondary)' }}>로딩 중...</div>}
        {notFound && <div className="glass-panel" style={{ padding: '2rem', textAlign: 'center', color: 'rgba(15,23,42,0.88)' }}>수집된 데이터가 없습니다.</div>}

        {chartData && (() => {
          const hist = chartData.history || [];
          const lineData = hist.map(h => ({
            ym: h.ym,
            label: h.ym ? h.ym.replace(/(\d{4})(\d{2})/, '$1-$2') : '',
            workers: h.worker_count != null ? h.worker_count : null,
            workersActual: h.is_actual ? h.worker_count : null,
            workersEst: !h.is_actual ? h.worker_count : null,
            netChange: h.net_change,
            newHires: h.new_hires,
            terminations: h.terminations,
            isActual: h.is_actual,
          }));
          const allW = lineData.map(d => d.workers).filter(v => v != null);
          const minV = allW.length ? Math.min(...allW) : 0;
          const maxV = allW.length ? Math.max(...allW) : 100;
          const pad = Math.max((maxV - minV) * 0.1, 10);
          return (
            <div className="glass-panel" style={{ padding: '1.2rem' }}>
              <div style={{ fontWeight: 700, fontSize: '0.92rem', marginBottom: '0.5rem', display: 'flex', alignItems: 'center', gap: '0.8rem', flexWrap: 'wrap' }}>
                <span>{chartData.stock_code} · {chartData.stock_name} 피보험자 추이 (25.05~26.05)</span>
                <span style={{ fontSize: '0.78rem', color: '#6d28d9', fontWeight: 600 }}>
                  기준 인원(사업보고서 12월): {chartData.report_workers != null ? chartData.report_workers.toLocaleString('ko-KR') : '-'}명
                </span>
                <span style={{ display: 'flex', gap: '0.5rem', fontSize: '0.73rem', fontWeight: 400 }}>
                  <span style={{ display: 'flex', alignItems: 'center', gap: '0.25rem' }}>
                    <span style={{ display: 'inline-block', width: 20, height: 2, background: '#2563eb' }}></span>
                    <span style={{ color: '#2563eb' }}>고용보험 실측</span>
                  </span>
                  <span style={{ display: 'flex', alignItems: 'center', gap: '0.25rem' }}>
                    <span style={{ display: 'inline-block', width: 20, height: 2, background: '#7c3aed', borderTop: '2px dashed #7c3aed' }}></span>
                    <span style={{ color: '#7c3aed' }}>NPS 증감기반 추정치</span>
                  </span>
                </span>
              </div>
              <div style={{ marginBottom:'0.75rem', padding:'0.6rem 0.75rem', borderRadius:'7px', background:'rgba(217,119,6,0.08)', border:'1px solid rgba(217,119,6,0.25)' }}>
                <div style={{ color:'#b45309', fontSize:'0.74rem', fontWeight:700 }}>{chartData.employment_scope?.label || '사업장·피보험자 기준'}</div>
                <div style={{ color:'rgba(15,23,42,0.88)', fontSize:'0.7rem', lineHeight:1.45, marginTop:'0.15rem' }}>{chartData.employment_scope?.note}</div>
              </div>
              <ResponsiveContainer width="100%" height={270}>
                <LineChart data={lineData} margin={{ top: 10, right: 20, left: 10, bottom: 5 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(15,23,42,0.07)" />
                  <XAxis dataKey="label" tick={{ fill: 'rgba(15,23,42,0.45)', fontSize: 11 }} interval={0} angle={-30} textAnchor="end" height={40} />
                  <YAxis domain={[Math.max(0, minV - pad), maxV + pad]}
                    tickFormatter={v => v >= 10000 ? (v/10000).toFixed(1)+'만' : v.toLocaleString('ko-KR')}
                    tick={{ fill: 'rgba(15,23,42,0.45)', fontSize: 11 }} width={65} />
                  <Tooltip
                    contentStyle={{ background: 'rgba(255,255,255,0.95)', border: '1px solid rgba(15,23,42,0.2)', borderRadius: '8px', fontSize: '0.8rem' }}
                    formatter={(v, name) => {
                      if (v == null) return ['-', ''];
                      const label = name === 'workersActual' ? '피보험자(실측)' : '피보험자(추정)';
                      return [v.toLocaleString('ko-KR') + '명', label];
                    }}
                    labelFormatter={l => `기준: ${l}`}
                  />
                  <Line type="monotone" dataKey="workersActual" stroke="#2563eb" strokeWidth={2.5} connectNulls={false}
                    dot={props => {
                      const { cx, cy, payload } = props;
                      if (payload.workersActual == null) return null;
                      return <circle key={payload.ym} cx={cx} cy={cy} r={5} fill="#2563eb" stroke="var(--text-primary)" strokeWidth={1.5} />;
                    }}
                    activeDot={{ r: 6, fill: 'var(--text-primary)', stroke: '#2563eb', strokeWidth: 2 }} />
                  <Line type="monotone" dataKey="workersEst" stroke="#7c3aed" strokeWidth={2} strokeDasharray="5 3" connectNulls={false}
                    dot={props => {
                      const { cx, cy, payload } = props;
                      if (payload.workersEst == null) return null;
                      return <circle key={payload.ym} cx={cx} cy={cy} r={3} fill="#7c3aed" strokeWidth={0} />;
                    }}
                    activeDot={{ r: 5, fill: 'var(--text-primary)', stroke: '#7c3aed', strokeWidth: 2 }} />
                </LineChart>
              </ResponsiveContainer>
              <div style={{ overflowX: 'auto', marginTop: '0.8rem' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.78rem' }}>
                  <thead><tr style={{ borderBottom: '1px solid rgba(15,23,42,0.2)' }}>
                    {['기준월', '피보험자', '신규취득(국연)', '상실(국연)', '순증감', '출처'].map(h => (
                      <th key={h} style={{ padding: '0.3rem 0.6rem', textAlign: h === '기준월' || h === '출처' ? 'left' : 'right', color: 'rgba(15,23,42,0.88)', fontWeight: 600 }}>{h}</th>
                    ))}
                  </tr></thead>
                  <tbody>
                    {[...lineData].reverse().map(h => (
                      <tr key={h.ym} style={{ borderBottom: '1px solid rgba(15,23,42,0.2)', background: h.isActual ? 'rgba(37,99,235,0.05)' : 'transparent' }}>
                        <td style={{ padding: '0.28rem 0.6rem', color: h.isActual ? '#2563eb' : 'rgba(15,23,42,0.88)', fontWeight: h.isActual ? 600 : 400 }}>{h.label}</td>
                        <td style={{ padding: '0.28rem 0.6rem', textAlign: 'right', fontWeight: 600, color: h.isActual ? '#047857' : '#7c3aed' }}>
                          {h.workers != null ? h.workers.toLocaleString('ko-KR') + '명' : '-'}
                          {!h.isActual && <span style={{ fontSize: '0.7rem', color: 'rgba(124,58,237,0.9)', marginLeft: '0.2rem' }}>(추정)</span>}
                        </td>
                        <td style={{ padding: '0.28rem 0.6rem', textAlign: 'right', color: 'rgba(15,23,42,0.88)' }}>
                          {h.newHires != null ? h.newHires.toLocaleString('ko-KR') : '-'}
                        </td>
                        <td style={{ padding: '0.28rem 0.6rem', textAlign: 'right', color: 'rgba(15,23,42,0.88)' }}>
                          {h.terminations != null ? h.terminations.toLocaleString('ko-KR') : '-'}
                        </td>
                        <td style={{ padding: '0.28rem 0.6rem', textAlign: 'right', color: h.netChange > 0 ? '#dc2626' : h.netChange < 0 ? '#2563eb' : 'rgba(15,23,42,0.88)' }}>
                          {h.netChange != null ? (h.netChange > 0 ? '+' : '') + h.netChange.toLocaleString('ko-KR') : '-'}
                        </td>
                        <td style={{ padding: '0.28rem 0.6rem', color: h.isActual ? '#2563eb' : '#7c3aed', fontSize: '0.72rem' }}>
                          {h.isActual ? '고용보험(실측)' : 'NPS 증감기반 추정'}
                        </td>
                      </tr>
                    ))}
                    <tr>
                      <td colSpan={6} style={{ padding: '0.55rem 0.65rem', color: 'rgba(15,23,42,0.88)', fontSize: '0.72rem', lineHeight: 1.45, borderTop: '1px dashed rgba(15,23,42,0.2)' }}>
                        ※ 설명: 보라색 구간은 국민연금의 월별 취득·상실(증감) 데이터를 이용한 추정치입니다.
                        기준 인원은 사업보고서 12월 값이며, 해당 기준점에서 월별 NPS 순증감을 가감해 월별 흐름을 추정합니다
                        (국민연금 절대 인원으로 직접 표기한 값이 아닙니다).
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          );
        })()}
      </div>
    );
  };

// ── GlobalEconView (module-level: App 재렌더와 무관하게 안정적인 컴포넌트 identity 유지) ──
  const GlobalEconView = () => {
    const [tab, setTab] = React.useState('roadmap');
    const [roadmap, setRoadmap] = React.useState(null);
    const [dashboard, setDashboard] = React.useState(null);
    const [stats, setStats] = React.useState(null);
    const [collecting, setCollecting] = React.useState(false);
    const [collectMsg, setCollectMsg] = React.useState('');
    const [selCategory, setSelCategory] = React.useState('ALL');
    const [timeseries, setTimeseries] = React.useState(null);
    const [selCode, setSelCode] = React.useState(null);
    const [searchQ, setSearchQ] = React.useState('');
    const [sortBy, setSortBy] = React.useState('importance');

    const reloadStats = () => fetch('/api/global-macro/stats').then(r=>r.json()).then(setStats).catch(()=>{});

    React.useEffect(() => {
      fetch('/api/global-macro/roadmap').then(r=>r.json()).then(setRoadmap).catch(()=>{});
      reloadStats();
    }, []);

    React.useEffect(() => {
      if (tab === 'dashboard') {
        // importance=1로 모든 지표 불러오기 (importance 필터 없음)
        const url = selCategory === 'ALL'
          ? '/api/global-macro/dashboard'
          : `/api/global-macro/latest?category=${selCategory}&importance=1&limit=200`;
        fetch(url).then(r=>r.json()).then(setDashboard).catch(()=>{});
      }
    }, [tab, selCategory]);

    const triggerCollect = async (source='all') => {
      setCollecting(true); setCollectMsg(`${source} 수집 요청 중...`);
      try {
        const r = await fetch(`/api/global-macro/collect?source=${source}`, {method:'POST'});
        const d = await r.json();
        setCollectMsg(d.message || '수집 시작됨 (30초 후 완료)');
        setTimeout(()=>{ reloadStats(); }, 8000);
        setTimeout(()=>{ reloadStats(); if(tab==='dashboard') fetch('/api/global-macro/dashboard').then(r=>r.json()).then(setDashboard); }, 20000);
      } catch(e) { setCollectMsg('오류: ' + e.message); }
      finally { setCollecting(false); }
    };

    const loadTimeseries = (code) => {
      setSelCode(code);
      fetch(`/api/global-macro/timeseries/${code}?days=1825`).then(r=>r.json()).then(setTimeseries);
    };

    const CAT_LABELS = {
      KOREA:'🇰🇷 한국', US:'🇺🇸 미국', EU:'🇪🇺 유럽', CN:'🇨🇳 중국',
      JP:'🇯🇵 일본', COMMODITY:'🛢 원자재', GLOBAL:'🌐 글로벌'
    };
    const IMP_COLORS = ['','#334155','#b45309','#dc2626'];
    const IMP_LABELS = ['','보통','중요','★핵심'];

    const fmtVal = (val, unit) => {
      if (val === null || val === undefined) return '-';
      const n = parseFloat(val);
      if (isNaN(n)) return '-';
      if (unit === '조원') return (n/10000).toFixed(1)+'조';
      if (unit === '십억달러') return n.toLocaleString('ko-KR',{maximumFractionDigits:0})+'B';
      if (unit === '천명') return n.toLocaleString('ko-KR',{maximumFractionDigits:0})+'천';
      if (['%','전년비%'].includes(unit)) return n.toFixed(2)+'%';
      if (n > 10000) return n.toLocaleString('ko-KR',{maximumFractionDigits:0});
      return n.toLocaleString('ko-KR',{maximumFractionDigits:2});
    };

    const fmtChg = (chg) => {
      if (chg === null || chg === undefined) return null;
      const n = parseFloat(chg);
      const s = n >= 0 ? '+' : '';
      return { text: `${s}${n.toFixed(2)}%`, color: n >= 0 ? '#15803d' : '#dc2626' };
    };

    // 시계열 미니 차트 (SVG)
    const MiniChart = ({ data, color='#2563eb', height=40, width=120 }) => {
      if (!data || data.length < 2) return <span style={{color:'var(--text-secondary)',fontSize:'0.7rem'}}>데이터 없음</span>;
      const vals = data.map(d=>d.value).filter(v=>v!==null);
      const mn = Math.min(...vals), mx = Math.max(...vals);
      const range = mx - mn || 1;
      const pts = data.filter(d=>d.value!==null).map((d,i,arr)=>{
        const x = (i/(arr.length-1))*(width-4)+2;
        const y = height-2-((d.value-mn)/range)*(height-4);
        return `${x},${y}`;
      }).join(' ');
      return (
        <svg width={width} height={height} style={{display:'block'}}>
          <polyline points={pts} fill="none" stroke={color} strokeWidth="1.5" />
        </svg>
      );
    };

    // 지표 카드
    const IndicatorCard = ({ ind }) => {
      const chg = fmtChg(ind.change_pct);
      const isUp = ind.change_pct >= 0;
      return (
        <div onClick={()=>{ loadTimeseries(ind.code); setTab('chart'); }}
          style={{ background:'rgba(15,23,42,0.04)', border:'1px solid var(--glass-border)',
            borderRadius:10, padding:'0.8rem', cursor:'pointer',
            borderLeft:`3px solid ${IMP_COLORS[ind.importance]||'#334155'}`,
            transition:'background 0.15s' }}
          onMouseOver={e=>e.currentTarget.style.background='rgba(37,99,235,0.07)'}
          onMouseOut={e=>e.currentTarget.style.background='rgba(15,23,42,0.04)'}>
          <div style={{display:'flex',justifyContent:'space-between',alignItems:'flex-start',marginBottom:'0.4rem'}}>
            <div>
              <span style={{fontSize:'0.7rem',color:IMP_COLORS[ind.importance]||'#334155',fontWeight:600}}>
                {IMP_LABELS[ind.importance]}
              </span>
              <div style={{fontWeight:600,fontSize:'0.85rem',marginTop:'0.1rem'}}>{ind.name}</div>
              <div style={{fontSize:'0.7rem',color:'var(--text-secondary)'}}>{ind.source} · {ind.frequency}</div>
            </div>
            <div style={{textAlign:'right'}}>
              {ind.value !== null
                ? <div style={{fontWeight:700,fontSize:'1rem',color:'#1e293b'}}>{fmtVal(ind.value, ind.unit)} <span style={{fontSize:'0.7rem',color:'var(--text-secondary)'}}>{ind.unit}</span></div>
                : <div style={{color:'var(--text-secondary)',fontSize:'0.8rem'}}>미수집</div>
              }
              {chg && <div style={{fontSize:'0.75rem',color:chg.color,fontWeight:600}}>{chg.text}</div>}
              {ind.date && <div style={{fontSize:'0.65rem',color:'var(--text-secondary)'}}>{ind.date?.slice(0,7)}</div>}
            </div>
          </div>
        </div>
      );
    };

    // 로드맵 탭
    const RoadmapTab = () => {
      if (!roadmap) return <div style={{color:'var(--text-secondary)'}}>로딩 중...</div>;
      const statusStyles = {
        in_progress: { border:'1px solid #2563eb', bg:'rgba(37,99,235,0.08)', badge:'진행 중', badgeColor:'#2563eb' },
        planned:     { border:'1px solid rgba(15,23,42,0.2)', bg:'rgba(15,23,42,0.02)', badge:'예정', badgeColor:'#334155' },
        done:        { border:'1px solid #15803d', bg:'rgba(22,163,74,0.05)', badge:'완료', badgeColor:'#15803d' },
      };
      return (
        <div>
          <div style={{marginBottom:'1.5rem',padding:'1rem',background:'rgba(37,99,235,0.06)',borderRadius:12,border:'1px solid rgba(37,99,235,0.2)'}}>
            <h2 style={{fontSize:'1.2rem',fontWeight:800,color:'var(--accent-mint)',marginBottom:'0.4rem'}}>
              ⚔️ 글로벌 경제 인텔리전스 시스템 — 12주 구축 로드맵
            </h2>
            <p style={{color:'var(--text-secondary)',fontSize:'0.85rem',lineHeight:1.6}}>
              전세계 주요 경제지표를 실시간으로 수집·분석하여 투자 의사결정에 활용하는 제갈공명 인텔리전스 시스템.
              지표 발표 즉시 변화의 의미를 해석하고 인사이트를 제공합니다.
            </p>
            {stats && (
              <div style={{display:'flex',gap:'1.5rem',marginTop:'0.8rem',flexWrap:'wrap'}}>
                <span style={{color:'#2563eb',fontWeight:700}}>📊 추적 지표: {stats.total_indicators}종</span>
                <span style={{color:'#7c3aed',fontWeight:700}}>💾 수집 데이터: {stats.total_data_points?.toLocaleString()}건</span>
                <span style={{color:'#b45309',fontWeight:700}}>🔄 현재: 1주차 진행 중</span>
              </div>
            )}
          </div>

          <div style={{display:'flex',flexDirection:'column',gap:'1rem'}}>
            {roadmap.roadmap.map(week => {
              const s = statusStyles[week.status] || statusStyles.planned;
              const doneCount = week.tasks.filter(t=>t.done).length;
              const progress = Math.round(doneCount / week.tasks.length * 100);
              return (
                <div key={week.week} style={{border:s.border,background:s.bg,borderRadius:12,padding:'1rem'}}>
                  <div style={{display:'flex',justifyContent:'space-between',alignItems:'center',marginBottom:'0.6rem'}}>
                    <div style={{display:'flex',alignItems:'center',gap:'0.75rem'}}>
                      <div style={{width:32,height:32,borderRadius:'50%',background:'rgba(15,23,42,0.08)',
                        display:'flex',alignItems:'center',justifyContent:'center',
                        fontWeight:800,fontSize:'0.85rem',color:s.badgeColor,border:`1px solid ${s.badgeColor}40`}}>
                        {week.week}
                      </div>
                      <div>
                        <div style={{fontWeight:700,fontSize:'0.95rem'}}>{week.title}</div>
                        <div style={{fontSize:'0.75rem',color:'var(--text-secondary)'}}>{week.description}</div>
                      </div>
                    </div>
                    <span style={{fontSize:'0.72rem',fontWeight:600,color:s.badgeColor,
                      border:`1px solid ${s.badgeColor}40`,padding:'0.2rem 0.6rem',borderRadius:20}}>
                      {s.badge}
                    </span>
                  </div>

                  {/* 진행바 */}
                  {week.status !== 'planned' && (
                    <div style={{marginBottom:'0.6rem'}}>
                      <div style={{height:4,background:'rgba(15,23,42,0.08)',borderRadius:2}}>
                        <div style={{height:'100%',width:`${progress}%`,background:'var(--accent-mint)',borderRadius:2,transition:'width 0.3s'}}/>
                      </div>
                      <div style={{fontSize:'0.65rem',color:'var(--text-secondary)',marginTop:'0.2rem'}}>{doneCount}/{week.tasks.length} 완료</div>
                    </div>
                  )}

                  {/* 태스크 목록 */}
                  <div style={{display:'flex',flexDirection:'column',gap:'0.2rem'}}>
                    {week.tasks.map((t,i) => (
                      <div key={i} style={{display:'flex',alignItems:'center',gap:'0.5rem',fontSize:'0.8rem',
                        color: t.done ? '#15803d' : 'var(--text-secondary)'}}>
                        <span style={{fontSize:'0.7rem'}}>{t.done ? '✅' : '⬜'}</span>
                        <span style={{textDecoration: t.done?'none':'none'}}>{t.text}</span>
                      </div>
                    ))}
                  </div>

                  {/* API 목록 */}
                  {week.apis && week.apis.length > 0 && (
                    <div style={{marginTop:'0.6rem',paddingTop:'0.6rem',borderTop:'1px solid rgba(15,23,42,0.2)'}}>
                      <div style={{fontSize:'0.72rem',color:'var(--text-secondary)',marginBottom:'0.3rem'}}>📡 사용 API</div>
                      <div style={{display:'flex',flexWrap:'wrap',gap:'0.4rem'}}>
                        {week.apis.map((api,i) => (
                          <span key={i} style={{fontSize:'0.7rem',padding:'0.15rem 0.5rem',borderRadius:20,
                            background: api.key ? 'rgba(217,119,6,0.1)' : 'rgba(37,99,235,0.1)',
                            border: `1px solid ${api.key ? 'rgba(217,119,6,0.3)' : 'rgba(37,99,235,0.3)'}`,
                            color: api.key ? '#b45309' : '#2563eb'}}>
                            {api.name} {api.key ? `🔑 ${api.key_name}` : '🔓 키 불필요'}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      );
    };

    // 대시보드 탭
    const DashboardTab = () => {
      const CATS = ['ALL','KOREA','US','EU','CN','JP','COMMODITY','GLOBAL'];
      // 데이터 추출 (카테고리별 그룹 또는 배열)
      let allItems = [];
      if (dashboard) {
        if (selCategory === 'ALL') {
          // dashboard는 카테고리별 객체
          if (typeof dashboard === 'object' && !Array.isArray(dashboard)) {
            Object.values(dashboard).forEach(arr => { if (Array.isArray(arr)) allItems.push(...arr); });
          } else if (Array.isArray(dashboard)) {
            allItems = dashboard;
          }
        } else {
          // latest API는 배열 반환
          allItems = Array.isArray(dashboard) ? dashboard : (dashboard[selCategory] || []);
        }
      }

      // 검색 필터
      let items = allItems;
      if (searchQ.trim()) {
        const q = searchQ.toLowerCase();
        items = allItems.filter(d => (d.name||'').toLowerCase().includes(q) || (d.code||'').toLowerCase().includes(q));
      }

      // 정렬
      items = [...items].sort((a,b) => {
        if (sortBy === 'importance') return (b.importance||0)-(a.importance||0) || (a.name||'').localeCompare(b.name||'');
        if (sortBy === 'name') return (a.name||'').localeCompare(b.name||'');
        if (sortBy === 'change') return Math.abs(b.change_pct||0)-Math.abs(a.change_pct||0);
        return 0;
      });

      const withData = items.filter(d=>d.value!==null&&d.value!==undefined);
      const noData   = items.filter(d=>d.value===null||d.value===undefined);

      return (
        <div>
          {/* 수집 버튼 행 */}
          <div style={{display:'flex',gap:'0.5rem',alignItems:'center',marginBottom:'0.8rem',flexWrap:'wrap',
            padding:'0.6rem 0.8rem',background:'rgba(15,23,42,0.03)',borderRadius:10,border:'1px solid var(--glass-border)'}}>
            <span style={{fontSize:'0.78rem',color:'var(--text-secondary)',marginRight:'0.2rem'}}>📡 수집:</span>
            {[
              {s:'world_bank', label:'🌐 World Bank', color:'#2563eb'},
              {s:'yahoo',      label:'📈 Yahoo(환율·원자재)', color:'#7c3aed'},
              {s:'kosis',      label:'📊 KOSIS(통계청)', color:'#047857'},
              {s:'ecos',       label:'🏦 ECOS(한국은행)', color:'#b45309', note:'키필요'},
              {s:'fred',       label:'🏛 FRED(미국연준)', color:'#dc2626', note:'키필요'},
            ].map(({s,label,color,note})=>(
              <button key={s} onClick={()=>triggerCollect(s)} disabled={collecting}
                style={{padding:'0.3rem 0.7rem',borderRadius:8,border:`1px solid ${color}40`,
                  background:`${color}12`,color,cursor:collecting?'not-allowed':'pointer',fontSize:'0.78rem',
                  opacity:collecting?0.6:1}}>
                {label}{note&&<span style={{fontSize:'0.65rem',opacity:0.7}}> ({note})</span>}
              </button>
            ))}
            {collectMsg && <span style={{fontSize:'0.78rem',color:'#2563eb',marginLeft:'0.3rem'}}>{collectMsg}</span>}
          </div>

          {/* 카테고리 + 검색 + 정렬 */}
          <div style={{display:'flex',gap:'0.5rem',flexWrap:'wrap',marginBottom:'0.8rem',alignItems:'center'}}>
            <div style={{display:'flex',gap:'0.3rem',flexWrap:'wrap'}}>
              {CATS.map(c=>(
                <button key={c} onClick={()=>setSelCategory(c)}
                  style={{padding:'0.25rem 0.65rem',borderRadius:20,border:'1px solid var(--glass-border)',
                    background: selCategory===c ? 'var(--accent-mint)' : 'transparent',
                    color: selCategory===c ? '#000' : 'var(--text-secondary)',
                    cursor:'pointer',fontSize:'0.78rem',fontWeight: selCategory===c?700:400}}>
                  {CAT_LABELS[c] || c}
                </button>
              ))}
            </div>
            <input value={searchQ} onChange={e=>setSearchQ(e.target.value)}
              placeholder="지표 검색..."
              style={{marginLeft:'auto',padding:'0.3rem 0.7rem',borderRadius:8,border:'1px solid var(--glass-border)',
                background:'rgba(15,23,42,0.05)',color:'var(--text-primary)',fontSize:'0.8rem',width:160}} />
            <select value={sortBy} onChange={e=>setSortBy(e.target.value)}
              style={{padding:'0.3rem 0.6rem',borderRadius:8,border:'1px solid var(--glass-border)',
                background:'rgba(15,23,42,0.07)',color:'var(--text-primary)',fontSize:'0.78rem',cursor:'pointer'}}>
              <option value="importance">중요도순</option>
              <option value="name">이름순</option>
              <option value="change">변화율순</option>
            </select>
          </div>

          {/* 통계 요약 */}
          {items.length > 0 && (
            <div style={{display:'flex',gap:'0.5rem',marginBottom:'0.8rem',fontSize:'0.78rem',color:'var(--text-secondary)'}}>
              <span>전체 <strong style={{color:'#1e293b'}}>{items.length}</strong>개</span>
              <span>·</span>
              <span>데이터 있음 <strong style={{color:'#15803d'}}>{withData.length}</strong>개</span>
              <span>·</span>
              <span>미수집 <strong style={{color:'#dc2626'}}>{noData.length}</strong>개</span>
            </div>
          )}

          {/* 데이터 있는 지표 */}
          {withData.length > 0 && (
            <div style={{marginBottom:'1.2rem'}}>
              <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fill,minmax(270px,1fr))',gap:'0.65rem'}}>
                {withData.map(ind=><IndicatorCard key={ind.code} ind={ind} />)}
              </div>
            </div>
          )}

          {/* 미수집 지표 (접기 형태) */}
          {noData.length > 0 && (
            <details style={{marginTop:'0.5rem'}}>
              <summary style={{cursor:'pointer',fontSize:'0.82rem',color:'var(--text-secondary)',padding:'0.4rem 0',
                borderTop:'1px solid var(--glass-border)',listStyle:'none',display:'flex',alignItems:'center',gap:'0.4rem'}}>
                <span>▸</span> 미수집 지표 {noData.length}개 (API 키 등록 후 수집 가능)
              </summary>
              <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fill,minmax(270px,1fr))',gap:'0.5rem',marginTop:'0.5rem'}}>
                {noData.map(ind=><IndicatorCard key={ind.code} ind={ind} />)}
              </div>
            </details>
          )}

          {items.length === 0 && (
            <div style={{textAlign:'center',padding:'3rem',color:'var(--text-secondary)'}}>
              <div style={{fontSize:'2rem',marginBottom:'0.5rem'}}>📭</div>
              <div>데이터가 없습니다. 위 수집 버튼을 클릭하세요.</div>
              <div style={{fontSize:'0.8rem',marginTop:'0.5rem'}}>World Bank · Yahoo · KOSIS는 API 키 없이 바로 수집됩니다.</div>
            </div>
          )}
        </div>
      );
    };

    // 차트 탭
    const ChartTab = () => {
      if (!timeseries) return (
        <div style={{textAlign:'center',padding:'3rem',color:'var(--text-secondary)'}}>
          <div style={{fontSize:'2rem',marginBottom:'0.5rem'}}>📉</div>
          <div>대시보드에서 지표를 클릭하면 시계열 차트가 표시됩니다.</div>
        </div>
      );
      const { meta, data } = timeseries;
      const validData = data.filter(d=>d.value!==null);
      const vals = validData.map(d=>d.value);
      const mn = Math.min(...vals), mx = Math.max(...vals);
      const range = mx - mn || 1;
      const W=700, H=200, PAD=40;
      const pts = validData.map((d,i)=>{
        const x = PAD + (i/(validData.length-1||1))*(W-PAD*2);
        const y = H-PAD-((d.value-mn)/range)*(H-PAD*2);
        return `${x},${y}`;
      }).join(' ');
      const latest = validData[validData.length-1];
      const prev = validData[validData.length-2];
      const chg = latest && prev ? fmtChg(((latest.value-prev.value)/Math.abs(prev.value)*100)) : null;
      return (
        <div>
          <div style={{display:'flex',justifyContent:'space-between',alignItems:'flex-start',marginBottom:'1rem',flexWrap:'wrap',gap:'0.5rem'}}>
            <div>
              <h3 style={{fontWeight:700,fontSize:'1.1rem'}}>{meta?.name}</h3>
              <div style={{fontSize:'0.8rem',color:'var(--text-secondary)'}}>{meta?.name_en} · {meta?.source} · {meta?.frequency}</div>
            </div>
            {latest && (
              <div style={{textAlign:'right'}}>
                <div style={{fontWeight:800,fontSize:'1.4rem'}}>{fmtVal(latest.value, meta?.unit)} <span style={{fontSize:'0.8rem',color:'var(--text-secondary)'}}>{meta?.unit}</span></div>
                {chg && <div style={{color:chg.color,fontWeight:600}}>{chg.text} (전기대비)</div>}
                <div style={{fontSize:'0.75rem',color:'var(--text-secondary)'}}>{latest.date}</div>
              </div>
            )}
          </div>
          {validData.length >= 2 ? (
            <div style={{background:'rgba(15,23,42,0.03)',borderRadius:10,padding:'1rem',overflow:'auto'}}>
              <svg viewBox={`0 0 ${W} ${H}`} style={{width:'100%',height:'auto'}}>
                <defs>
                  <linearGradient id="gmaGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#2563eb" stopOpacity="0.3"/>
                    <stop offset="100%" stopColor="#2563eb" stopOpacity="0"/>
                  </linearGradient>
                </defs>
                {/* fill area */}
                <polygon points={`${PAD},${H-PAD} ${pts} ${PAD+(validData.length-1)/(validData.length-1||1)*(W-PAD*2)},${H-PAD}`} fill="url(#gmaGrad)"/>
                <polyline points={pts} fill="none" stroke="#2563eb" strokeWidth="2"/>
                {/* latest dot */}
                {validData.length > 0 && (() => {
                  const last = validData[validData.length-1];
                  const lx = PAD + (W-PAD*2);
                  const ly = H-PAD-((last.value-mn)/range)*(H-PAD*2);
                  return <circle cx={lx} cy={ly} r={4} fill="#2563eb"/>;
                })()}
                {/* Y axis labels */}
                {[0,0.5,1].map(pct=>(
                  <text key={pct} x={PAD-4} y={H-PAD-(pct*(H-PAD*2))+4}
                    textAnchor="end" fontSize="11" fill="#334155">
                    {fmtVal(mn+range*pct, meta?.unit)}
                  </text>
                ))}
                {/* X axis labels */}
                {[0, Math.floor(validData.length/2), validData.length-1].map((idx,i)=>{
                  if (!validData[idx]) return null;
                  const x = PAD + (idx/(validData.length-1||1))*(W-PAD*2);
                  return (
                    <text key={i} x={x} y={H-8} textAnchor="middle" fontSize="11" fill="#334155">
                      {validData[idx].date?.slice(0,7)}
                    </text>
                  );
                })}
              </svg>
            </div>
          ) : <div style={{color:'var(--text-secondary)'}}>데이터 부족 (수집 후 표시)</div>}

          {/* 테이블 */}
          <div style={{marginTop:'1rem',maxHeight:'300px',overflowY:'auto'}}>
            <table style={{width:'100%',borderCollapse:'collapse',fontSize:'0.82rem'}}>
              <thead>
                <tr style={{borderBottom:'1px solid var(--glass-border)',color:'var(--text-secondary)'}}>
                  <th style={{padding:'0.4rem',textAlign:'left'}}>날짜</th>
                  <th style={{padding:'0.4rem',textAlign:'right'}}>값</th>
                  <th style={{padding:'0.4rem',textAlign:'right'}}>전기대비</th>
                </tr>
              </thead>
              <tbody>
                {[...validData].reverse().slice(0,30).map((d,i)=>{
                  const c = fmtChg(d.change_pct);
                  return (
                    <tr key={i} style={{borderBottom:'1px solid rgba(15,23,42,0.2)'}}>
                      <td style={{padding:'0.35rem'}}>{d.date}</td>
                      <td style={{padding:'0.35rem',textAlign:'right',fontWeight:600}}>{fmtVal(d.value,meta?.unit)}</td>
                      <td style={{padding:'0.35rem',textAlign:'right',color:c?.color}}>{c?.text || '-'}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      );
    };

    // API 키 안내 탭
    const ApiKeyTab = () => (
      <div>
        <div style={{marginBottom:'1rem',padding:'0.8rem 1rem',background:'rgba(217,119,6,0.08)',borderRadius:10,border:'1px solid rgba(217,119,6,0.2)'}}>
          <strong style={{color:'#b45309'}}>⚠️ API 키 등록 안내</strong>
          <p style={{fontSize:'0.85rem',color:'var(--text-secondary)',marginTop:'0.3rem'}}>
            아래 API 키를 .env 파일에 등록하면 더 많은 데이터를 수집할 수 있습니다. 모두 무료입니다.
          </p>
        </div>
        {[
          {
            name: 'FRED (미국 연방준비제도)',
            key: 'FRED_API_KEY',
            url: 'https://fred.stlouisfed.org/docs/api/api_key.html',
            data: '미국 기준금리·CPI·GDP·고용·소매판매·국채수익률·M2 등 80만개 시계열',
            color: '#2563eb',
            free: true,
          },
          {
            name: '한국은행 ECOS',
            key: 'ECOS_API_KEY',
            url: 'https://ecos.bok.or.kr/api/#/DevGuide/TokenStat',
            data: '한국 기준금리·CPI·GDP·M2·환율·무역수지·경상수지 등',
            color: '#15803d',
            free: true,
          },
          {
            name: '통계청 KOSIS',
            key: 'KOSIS_API_KEY',
            url: 'https://kosis.kr/openapi/',
            data: '한국 산업생산·소매판매·고용·인구·주택가격 등',
            color: '#7c3aed',
            free: true,
          },
        ].map(api=>(
          <div key={api.key} style={{border:'1px solid var(--glass-border)',borderRadius:12,padding:'1rem',marginBottom:'0.75rem'}}>
            <div style={{display:'flex',justifyContent:'space-between',alignItems:'center',marginBottom:'0.5rem'}}>
              <strong style={{color:api.color}}>{api.name}</strong>
              <span style={{fontSize:'0.72rem',color:'#15803d',border:'1px solid rgba(22,163,74,0.3)',padding:'0.1rem 0.5rem',borderRadius:20}}>무료</span>
            </div>
            <div style={{fontSize:'0.82rem',color:'var(--text-secondary)',marginBottom:'0.5rem'}}>📊 {api.data}</div>
            <div style={{fontFamily:'monospace',fontSize:'0.8rem',background:'rgba(0,0,0,0.3)',padding:'0.4rem 0.6rem',borderRadius:6,marginBottom:'0.5rem'}}>
              .env: <span style={{color:'#2563eb'}}>{api.key}=여기에키입력</span>
            </div>
            <a href={api.url} target="_blank" rel="noopener noreferrer"
              style={{color:'#2563eb',fontSize:'0.8rem',textDecoration:'none'}}>
              🔗 {api.url}
            </a>
          </div>
        ))}
        <div style={{border:'1px solid rgba(37,99,235,0.2)',borderRadius:12,padding:'1rem',background:'rgba(37,99,235,0.04)'}}>
          <strong style={{color:'#2563eb'}}>✅ 키 없이 즉시 사용 가능</strong>
          <div style={{marginTop:'0.5rem',display:'flex',flexDirection:'column',gap:'0.3rem',fontSize:'0.83rem',color:'var(--text-secondary)'}}>
            <div>🌐 World Bank Open Data — GDP·물가·실업률 등 (국가별 연간)</div>
            <div>📈 Yahoo Finance — 환율·원자재·주가지수 (일별)</div>
            <div>🏛 OECD API — 경기선행지수·구조지표 (2주차 예정)</div>
            <div>💱 IMF API — WEO 전망치 (4주차 예정)</div>
          </div>
        </div>
      </div>
    );

    const TABS = [
      { key:'roadmap',    label:'📋 12주 로드맵' },
      { key:'dashboard',  label:'📊 지표 대시보드' },
      { key:'chart',      label:'📈 시계열 차트' },
      { key:'apikey',     label:'🔑 API 키 안내' },
    ];

    return (
      <div style={{maxWidth:1100,margin:'0 auto'}}>
        {/* 헤더 */}
        <div style={{display:'flex',justifyContent:'space-between',alignItems:'center',marginBottom:'1.2rem',flexWrap:'wrap',gap:'0.5rem'}}>
          <div>
            <h1 style={{fontWeight:800,fontSize:'1.3rem',color:'var(--accent-mint)'}}>⚔️ 글로벌 경제 인텔리전스</h1>
            <p style={{fontSize:'0.82rem',color:'var(--text-secondary)'}}>전세계 주요 경제지표 통합 분석 · 투자 의사결정 지원 시스템</p>
          </div>
          {stats && (
            <div style={{display:'flex',gap:'1rem',flexWrap:'wrap'}}>
              <div style={{textAlign:'center',padding:'0.4rem 0.8rem',background:'rgba(37,99,235,0.08)',borderRadius:8,border:'1px solid rgba(37,99,235,0.2)'}}>
                <div style={{fontWeight:700,color:'#2563eb'}}>{stats.total_indicators}</div>
                <div style={{fontSize:'0.68rem',color:'var(--text-secondary)'}}>추적 지표</div>
              </div>
              <div style={{textAlign:'center',padding:'0.4rem 0.8rem',background:'rgba(124,58,237,0.08)',borderRadius:8,border:'1px solid rgba(124,58,237,0.2)'}}>
                <div style={{fontWeight:700,color:'#7c3aed'}}>{(stats.total_data_points||0).toLocaleString()}</div>
                <div style={{fontSize:'0.68rem',color:'var(--text-secondary)'}}>수집 데이터</div>
              </div>
            </div>
          )}
        </div>

        {/* 탭 */}
        <div style={{display:'flex',gap:'0.4rem',marginBottom:'1.2rem',borderBottom:'1px solid var(--glass-border)',paddingBottom:'0.5rem',overflowX:'auto'}}>
          {TABS.map(t=>(
            <button key={t.key} onClick={()=>setTab(t.key)}
              style={{padding:'0.4rem 0.9rem',border:'none',background: tab===t.key?'var(--accent-mint)':'transparent',
                color: tab===t.key?'#000':'var(--text-secondary)',borderRadius:8,
                cursor:'pointer',fontWeight: tab===t.key?700:400,fontSize:'0.85rem',whiteSpace:'nowrap'}}>
              {t.label}
            </button>
          ))}
        </div>

        {/* 컨텐츠 */}
        {tab === 'roadmap'   && <RoadmapTab />}
        {tab === 'dashboard' && <DashboardTab />}
        {tab === 'chart'     && <ChartTab />}
        {tab === 'apikey'    && <ApiKeyTab />}
      </div>
    );
  };

// ── DetailedAnalysisView (module-level: App 재렌더와 무관하게 안정적인 컴포넌트 identity 유지, changeStock/changeTab 등은 props로 전달) ──
  const DetailedAnalysisView = ({ isMobile }) => {
    const [query, setQuery] = React.useState('');
    const [posts, setPosts] = React.useState([]);
    const [selectedPostId, setSelectedPostId] = React.useState(null);
    const [detail, setDetail] = React.useState(null);
    const [companyIntel, setCompanyIntel] = React.useState(null);
    const [refreshing, setRefreshing] = React.useState(false);
    const [page, setPage] = React.useState(1);
    const pageSize = 10;
    const [totalPages, setTotalPages] = React.useState(1);

    const loadPosts = React.useCallback(async () => {
      const params = new URLSearchParams({
        q: query.trim(),
        page: String(page),
        page_size: String(pageSize),
      });
      const r = await fetch(API(`/api/detailed-analysis/posts?${params.toString()}`));
      if (!r.ok) { setPosts([]); return; }
      const d = await r.json();
      const items = Array.isArray(d?.items) ? d.items : [];
      setPosts(items);
      setTotalPages(Math.max(1, Number(d?.total_pages || 1)));
      if (items.length === 0) {
        setSelectedPostId(null);
        setDetail(null);
        return;
      }
      if (!selectedPostId || !items.some(p => p.id === selectedPostId)) {
        setSelectedPostId(items[0].id);
      }
    }, [page, pageSize, query, selectedPostId]);

    const loadDetail = React.useCallback(async (id) => {
      if (!id) return;
      const r = await fetch(API(`/api/detailed-analysis/posts/${id}`));
      if (!r.ok) return;
      const d = await r.json();
      setDetail(d);
    }, []);

    const loadCompanyIntel = React.useCallback(async (stockCode) => {
      if (!stockCode) {
        setCompanyIntel(null);
        return;
      }
      const r = await fetch(API(`/api/company-intelligence/company/${stockCode}`));
      if (!r.ok) {
        setCompanyIntel(null);
        return;
      }
      const d = await r.json();
      setCompanyIntel(d?.found ? d : null);
    }, []);

    React.useEffect(() => { loadPosts(); }, [loadPosts]);
    React.useEffect(() => { if (selectedPostId) loadDetail(selectedPostId); }, [selectedPostId, loadDetail]);
    React.useEffect(() => { loadCompanyIntel(detail?.stock_code); }, [detail?.stock_code, loadCompanyIntel]);
    React.useEffect(() => { setPage(1); }, [query]);

    const fmtMkCap = (v) => {
      if (v == null) return '-';
      const n = Number(v);
      if (Number.isNaN(n)) return '-';
      if (n >= 10000) return `${(n / 10000).toFixed(1)}조`;
      return `${Math.round(n).toLocaleString('ko-KR')}억`;
    };
    const fmtPrice = (v) => {
      if (v == null) return '-';
      const n = Number(v);
      if (Number.isNaN(n)) return '-';
      return `${Math.round(n).toLocaleString('ko-KR')}원`;
    };
    const fmtRate = (v) => {
      if (v == null) return '-';
      const n = Number(v);
      if (Number.isNaN(n)) return '-';
      return `${n >= 0 ? '+' : ''}${n.toFixed(1)}%`;
    };
    const marketBadge = (m) => {
      const s = (m || '').toString();
      const u = s.toUpperCase();
      if (u.includes('KOSPI') || s.includes('코스피') || s.includes('유가증권')) return { icon: '🔵', label: '코스피' };
      if (u.includes('KOSDAQ') || s.includes('코스닥')) return { icon: '🟣', label: '코스닥' };
      return { icon: '⚪', label: '-' };
    };
    const parseAnalysisSections = (md) => {
      const raw = (md || '').replace(/\r\n/g, '\n').trim();
      if (!raw) return [];
      const lines = raw.split('\n');
      const cleaned = lines.filter((ln, i) => !(i === 0 && /^#\s+/.test(ln.trim()))).join('\n').trim();
      const sections = [];
      let current = null;
      for (const ln of cleaned.split('\n')) {
        const h = ln.match(/^#{2,4}\s+(.*)$/);
        if (h) {
          if (current) sections.push(current);
          current = { title: h[1].trim(), lines: [] };
          continue;
        }
        if (!current) current = { title: '요약', lines: [] };
        current.lines.push(ln);
      }
      if (current) sections.push(current);
      return sections;
    };
    const sectionTone = (title='') => {
      const t = title.toLowerCase();
      if (t.includes('재무') || t.includes('실적') || t.includes('수익성') || t.includes('현금흐름')) {
        return { border: 'rgba(2,132,199,0.45)', bg: 'rgba(14,116,144,0.13)' };
      }
      if (t.includes('공시') || t.includes('이벤트')) {
        return { border: 'rgba(124,58,237,0.45)', bg: 'rgba(109,40,217,0.12)' };
      }
      if (t.includes('리스크') || t.includes('주의')) {
        return { border: 'rgba(234,88,12,0.45)', bg: 'rgba(194,65,12,0.12)' };
      }
      return { border: 'rgba(100,116,139,0.35)', bg: 'rgba(248,250,252,0.45)' };
    };

    const bootstrapFromAttachedFiles = async () => {
      setRefreshing(true);
      const defaultFiles = [
        '/Users/brainlee/Downloads/아이엠티_25.4Q (2).xlsx',
        '/Users/brainlee/Downloads/잉크테크_25.3Q.xlsx',
        '/Users/brainlee/Downloads/아이엠티_25.4Q (1).xlsx',
        '/Users/brainlee/Downloads/화신_리포트.xlsx',
        '/Users/brainlee/Downloads/마크로젠_038290_5년분석_26_02_18.xlsx',
        '/Users/brainlee/Downloads/에스에이엠티_리포트.xlsx',
        '/Users/brainlee/Downloads/아이센스.xlsx',
        '/Users/brainlee/Downloads/한화오션.xlsx',
        '/Users/brainlee/Downloads/포인트모바일_318020.xlsx',
        '/Users/brainlee/Downloads/빅솔론.xlsx',
        '/Users/brainlee/Downloads/에이엘티_분석_260510.xlsx',
        '/Users/brainlee/Downloads/위드텍_재무분석_2026_1Q_26_05_21.xlsx',
      ];
      let r = await fetch(API('/api/detailed-analysis/bootstrap'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ file_paths: defaultFiles }),
      });
      setRefreshing(false);
      if (!r.ok) {
        window.alert('AI 요약 생성 실패');
        return;
      }
      const d = await r.json();
      window.alert(`AI 요약 생성 완료: 생성 ${d.created}건 / 갱신 ${d.updated}건`);
      await loadPosts();
      if (selectedPostId) await loadDetail(selectedPostId);
    };

    return (
      <div className="fade-in" style={{display:'grid', gap:'1rem'}}>
        <div className="glass-panel" style={{padding:'0.9rem'}}>
          <div style={{display:'flex', gap:'0.45rem', marginBottom:'0.65rem', flexWrap:'wrap'}}>
            <button className="nav-item" onClick={bootstrapFromAttachedFiles} disabled={refreshing} style={{justifyContent:'center'}}>
              {refreshing ? '업데이트 중...' : '분석 업데이트'}
            </button>
          </div>

          <div style={{overflowX:'auto'}}>
            <table style={{width:'100%',borderCollapse:'collapse',fontSize:'0.84rem'}}>
              <thead>
                <tr style={{background:'linear-gradient(180deg, rgba(100,116,139,0.34) 0%, rgba(51,65,85,0.28) 100%)', borderBottom:'1px solid rgba(15,23,42,0.34)'}}>
                  <th style={{padding:'0.55rem 0.5rem',textAlign:'left', borderRight:'1px solid rgba(15,23,42,0.2)'}}>종목</th>
                  <th style={{padding:'0.55rem 0.5rem',textAlign:'right'}}>시총</th>
                  <th style={{padding:'0.55rem 0.5rem',textAlign:'right'}}>현재가·등락률</th>
                  <th style={{padding:'0.55rem 0.5rem 0.55rem 1rem',textAlign:'left', borderLeft:'1px solid rgba(15,23,42,0.2)'}}>업데이트</th>
                </tr>
              </thead>
              <tbody>
                {posts.map(p => {
                  const mb = marketBadge(p.market);
                  const rate = Number(p.change_rate);
                  const up = !Number.isNaN(rate) && rate >= 0;
                  return (
                  <tr key={p.id} onClick={()=>setSelectedPostId(p.id)}
                    style={{cursor:'pointer',background:selectedPostId===p.id?'rgba(37,99,235,0.16)':'transparent',borderTop:'1px solid var(--glass-border)'}}>
                    <td style={{padding:'0.5rem',fontWeight:700, borderRight:'1px solid rgba(15,23,42,0.2)'}}>
                      <span style={{
                        marginRight:'0.45rem',
                        fontSize:'0.68rem',
                        padding:'0.1rem 0.35rem',
                        borderRadius:'999px',
                        border:'1px solid rgba(15,23,42,0.2)',
                        background: mb.label==='코스피' ? 'rgba(37,99,235,0.18)' : mb.label==='코스닥' ? 'rgba(168,85,247,0.18)' : 'rgba(15,23,42,0.08)',
                        color: mb.label==='코스피' ? '#2563eb' : mb.label==='코스닥' ? '#7e22ce' : '#1e293b',
                        fontWeight:700
                      }}>
                        {mb.icon} {mb.label}
                      </span>
                      {p.stock_name}
                    </td>
                    <td style={{padding:'0.5rem',textAlign:'right',fontWeight:700}}>{fmtMkCap(p.market_cap)}</td>
                    <td style={{padding:'0.5rem',textAlign:'right'}}>
                      <span style={{fontWeight:700}}>{fmtPrice(p.current_price)}</span>
                      <span style={{display:'inline-block',marginLeft:'0.38rem',color:up ? '#15803d' : '#dc2626',fontWeight:700}}>{fmtRate(p.change_rate)}</span>
                    </td>
                    <td style={{padding:'0.5rem 0.5rem 0.5rem 1rem',color:'var(--text-secondary)', borderLeft:'1px solid rgba(15,23,42,0.2)'}}>{p.updated_at}</td>
                  </tr>
                );})}
              </tbody>
            </table>
          </div>
          <div style={{display:'flex',justifyContent:'space-between',alignItems:'center',marginTop:'0.65rem',gap:'0.6rem',flexWrap:'wrap'}}>
            <div style={{display:'flex',gap:'0.35rem',alignItems:'center'}}>
              {Array.from({length: totalPages}, (_,i)=>i+1).map(n=>(
                <button key={n} onClick={()=>setPage(n)}
                  style={{padding:'0.2rem 0.5rem',borderRadius:6,border:'1px solid var(--glass-border)',background:n===page?'rgba(37,99,235,0.2)':'rgba(15,23,42,0.03)',color:'var(--text-primary)',cursor:'pointer',fontSize:'0.75rem'}}>
                  {n}
                </button>
              ))}
            </div>
            <input
              value={query}
              onChange={e=>{setQuery(e.target.value); setPage(1);}}
              placeholder="종목검색"
              style={{width:isMobile?'140px':'180px',padding:'0.3rem 0.45rem',borderRadius:8,background:'rgba(15,23,42,0.05)',border:'1px solid var(--glass-border)',color:'var(--text-primary)',fontSize:'0.75rem'}}
            />
          </div>
        </div>

        <div className="glass-panel" style={{padding:'1rem'}}>
          <h3 style={{fontSize:'1rem',marginBottom:'0.7rem'}}>AI 상세분석 본문</h3>
          <p style={{fontSize:'0.8rem',color:'var(--text-secondary)',marginBottom:'0.8rem'}}>
            사용자가 수동 작성하지 않고, 첨부 리포트/재무 파일을 AI가 읽어 자동 요약한 게시글입니다.
          </p>

          {companyIntel && (
            <div style={{
              marginBottom:'1rem',
              padding:'0.9rem',
              borderRadius:'14px',
              border:'1px solid rgba(2,132,199,0.28)',
              background:'linear-gradient(180deg, rgba(8,47,73,0.38) 0%, rgba(255,255,255,0.55) 100%)'
            }}>
              <div style={{display:'flex',justifyContent:'space-between',gap:'0.8rem',flexWrap:'wrap',marginBottom:'0.65rem'}}>
                <div>
                  <div style={{fontSize:'0.98rem',fontWeight:800,color:'#0369a1'}}>기업 특징 DB</div>
                  <div style={{fontSize:'0.76rem',color:'#334155'}}>
                    {companyIntel.stock_name} · {companyIntel.sector_large || '-'} / {companyIntel.sector_small || '-'}
                  </div>
                </div>
                <div style={{fontSize:'0.76rem',color:'#1e293b',textAlign:isMobile?'left':'right'}}>
                  <div>시총 {companyIntel.market_cap_억 != null ? `${Math.round(companyIntel.market_cap_억).toLocaleString('ko-KR')}억` : '-'}</div>
                  <div>{companyIntel.latest_financial?.year ? `${companyIntel.latest_financial.year}Q${companyIntel.latest_financial.quarter} 기준` : '최근 재무 미확인'}</div>
                </div>
              </div>

              <div style={{display:'grid',gridTemplateColumns:isMobile?'1fr':'repeat(2, minmax(0, 1fr))',gap:'0.7rem'}}>
                <div style={{padding:'0.75rem',borderRadius:'12px',background:'rgba(15,23,42,0.04)'}}>
                  <div style={{fontSize:'0.74rem',color:'#0284c7',fontWeight:700,marginBottom:'0.35rem'}}>사업 포지션</div>
                  <div style={{fontSize:'0.84rem',fontWeight:700}}>{companyIntel.profile?.value_chain_position || '-'}</div>
                  <div style={{fontSize:'0.76rem',color:'#1e293b',marginTop:'0.35rem'}}>비즈니스 모델: {companyIntel.profile?.business_model || '-'}</div>
                  <div style={{fontSize:'0.76rem',color:'#1e293b'}}>싸이클 해석: {companyIntel.profile?.cycle_type || '-'}</div>
                </div>

                <div style={{padding:'0.75rem',borderRadius:'12px',background:'rgba(15,23,42,0.04)'}}>
                  <div style={{fontSize:'0.74rem',color:'#0284c7',fontWeight:700,marginBottom:'0.35rem'}}>핵심 제품/차별점</div>
                  <div style={{fontSize:'0.8rem',color:'#1e293b'}}>
                    {(companyIntel.profile?.main_products || []).length ? companyIntel.profile.main_products.join(', ') : '-'}
                  </div>
                  <div style={{fontSize:'0.76rem',color:'#1e293b',marginTop:'0.35rem'}}>
                    {(companyIntel.profile?.differentiations || []).length ? companyIntel.profile.differentiations.join(' / ') : '차별화 포인트 추출 중'}
                  </div>
                </div>

                <div style={{padding:'0.75rem',borderRadius:'12px',background:'rgba(15,23,42,0.04)'}}>
                  <div style={{fontSize:'0.74rem',color:'#15803d',fontWeight:700,marginBottom:'0.35rem'}}>강세 논거</div>
                  {(companyIntel.profile?.bull_points || []).length ? (
                    <div style={{display:'grid',gap:'0.3rem'}}>
                      {companyIntel.profile.bull_points.map((x, i)=><div key={i} style={{fontSize:'0.77rem',color:'#15803d'}}>• {x}</div>)}
                    </div>
                  ) : <div style={{fontSize:'0.77rem',color:'#1e293b'}}>아직 추출된 강세 논거가 제한적입니다.</div>}
                </div>

                <div style={{padding:'0.75rem',borderRadius:'12px',background:'rgba(15,23,42,0.04)'}}>
                  <div style={{fontSize:'0.74rem',color:'#e11d48',fontWeight:700,marginBottom:'0.35rem'}}>약세 논거</div>
                  {(companyIntel.profile?.bear_points || []).length ? (
                    <div style={{display:'grid',gap:'0.3rem'}}>
                      {companyIntel.profile.bear_points.map((x, i)=><div key={i} style={{fontSize:'0.77rem',color:'#be123c'}}>• {x}</div>)}
                    </div>
                  ) : <div style={{fontSize:'0.77rem',color:'#1e293b'}}>아직 추출된 약세 논거가 제한적입니다.</div>}
                </div>
              </div>

              <div style={{marginTop:'0.8rem',padding:'0.75rem',borderRadius:'12px',background:'rgba(15,23,42,0.04)'}}>
                <div style={{fontSize:'0.74rem',color:'#0284c7',fontWeight:700,marginBottom:'0.35rem'}}>비교군</div>
                {(companyIntel.peer_candidates || []).length ? (
                  <div style={{display:'flex',gap:'0.45rem',flexWrap:'wrap'}}>
                    {companyIntel.peer_candidates.map((peer) => (
                      <div key={peer.stock_code} style={{
                        padding:'0.4rem 0.55rem',
                        borderRadius:'999px',
                        border:'1px solid rgba(15,23,42,0.2)',
                        background:'rgba(15,23,42,0.05)',
                        fontSize:'0.76rem',
                        color:'#1e293b'
                      }}>
                        {peer.stock_name} · {peer.stock_code}
                      </div>
                    ))}
                  </div>
                ) : <div style={{fontSize:'0.77rem',color:'#1e293b'}}>비교군 추출 중</div>}
              </div>
            </div>
          )}

          {detail && (
            <div style={{paddingTop:'0.4rem'}}>
              <h3 style={{fontSize:'1rem',marginBottom:'0.4rem'}}>{detail.title}</h3>
              <p style={{fontSize:'0.76rem',color:'var(--text-secondary)',marginBottom:'0.8rem'}}>{detail.stock_name} · {detail.updated_at}</p>
              <div style={{display:'grid',gap:'0.65rem'}}>
                {parseAnalysisSections(detail.content_md).map((sec, idx) => {
                  const tone = sectionTone(sec.title);
                  const body = sec.lines.map(s => s.trim()).filter(Boolean);
                  const bullets = body.filter(s => /^[-*]\s+/.test(s)).map(s => s.replace(/^[-*]\s+/, ''));
                  const numbered = body.filter(s => /^\d+\.\s+/.test(s)).map(s => s.replace(/^\d+\.\s+/, ''));
                  const paragraphs = body.filter(s => !/^[-*]\s+/.test(s) && !/^\d+\.\s+/.test(s));
                  const scoreLineTone = (text) => {
                    const t = (text || '').toLowerCase();
                    if (
                      t.includes('긍정') ||
                      t.includes('기회') ||
                      t.includes('상승') ||
                      t.includes('개선') ||
                      t.includes('수혜') ||
                      t.includes('모멘텀')
                    ) return { icon:'✅', color:'#15803d', bg:'rgba(22,163,74,0.08)', border:'rgba(22,163,74,0.3)' };
                    if (
                      t.includes('리스크') ||
                      t.includes('위험') ||
                      t.includes('하락') ||
                      t.includes('부진') ||
                      t.includes('악화') ||
                      t.includes('불확실')
                    ) return { icon:'⚠️', color:'#b45309', bg:'rgba(217,119,6,0.08)', border:'rgba(217,119,6,0.3)' };
                    if (t.includes('확인') || t.includes('체크') || t.includes('모니터링')) {
                      return { icon:'🔎', color:'#2563eb', bg:'rgba(37,99,235,0.08)', border:'rgba(37,99,235,0.3)' };
                    }
                    return { icon:'•', color:'#1e293b', bg:'transparent', border:'transparent' };
                  };
                  return (
                    <div
                      key={`${sec.title}-${idx}`}
                      style={{
                        border: `1px solid ${tone.border}`,
                        background: tone.bg,
                        borderRadius: 10,
                        padding: '0.75rem 0.8rem'
                      }}
                    >
                      <div style={{fontSize:'0.86rem',fontWeight:800,color:'#1e293b',marginBottom:'0.45rem'}}>
                        {sec.title}
                      </div>
                      {paragraphs.map((p, i) => (
                        <p key={`p-${i}`} style={{margin:'0 0 0.42rem 0',lineHeight:1.55,fontSize:'0.81rem',color:'#1d4ed8'}}>
                          {p}
                        </p>
                      ))}
                      {bullets.length > 0 && (
                        <div style={{display:'grid', gap:'0.28rem', marginTop:'0.22rem'}}>
                          {bullets.map((b, i) => {
                            const st = scoreLineTone(b);
                            return (
                              <div
                                key={`b-${i}`}
                                style={{
                                  display:'flex',
                                  alignItems:'flex-start',
                                  gap:'0.45rem',
                                  fontSize:'0.8rem',
                                  lineHeight:1.52,
                                  color:'#1e293b',
                                  background:st.bg,
                                  border:`1px solid ${st.border}`,
                                  borderRadius:8,
                                  padding:'0.32rem 0.46rem'
                                }}
                              >
                                <span style={{width:'1.1rem', textAlign:'center', color:st.color, fontWeight:700, flexShrink:0}}>{st.icon}</span>
                                <span>{b}</span>
                              </div>
                            );
                          })}
                        </div>
                      )}
                      {numbered.length > 0 && (
                        <div style={{display:'grid', gap:'0.28rem', marginTop:'0.22rem'}}>
                          {numbered.map((n, i) => {
                            const st = scoreLineTone(n);
                            return (
                              <div
                                key={`n-${i}`}
                                style={{
                                  display:'flex',
                                  alignItems:'flex-start',
                                  gap:'0.45rem',
                                  fontSize:'0.8rem',
                                  lineHeight:1.52,
                                  color:'#1e293b',
                                  background:st.bg,
                                  border:`1px solid ${st.border}`,
                                  borderRadius:8,
                                  padding:'0.32rem 0.46rem'
                                }}
                              >
                                <span style={{width:'1.1rem', textAlign:'center', color:st.color, fontWeight:700, flexShrink:0}}>
                                  {st.icon === '•' ? `${i + 1}.` : st.icon}
                                </span>
                                <span>{n}</span>
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
              <div style={{marginTop:'0.75rem'}}>
                <h4 style={{fontSize:'0.88rem',marginBottom:'0.45rem'}}>보유 파일 목록</h4>
                <div style={{overflowX:'auto'}}>
                  <table style={{width:'100%',borderCollapse:'collapse',fontSize:'0.78rem'}}>
                    <thead>
                      <tr style={{background:'rgba(15,23,42,0.04)'}}>
                        <th style={{padding:'0.45rem',textAlign:'left'}}>파일명</th>
                        <th style={{padding:'0.45rem',textAlign:'left'}}>유형</th>
                        <th style={{padding:'0.45rem',textAlign:'left'}}>수정일</th>
                        <th style={{padding:'0.45rem',textAlign:'left'}}>다운로드</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(detail.files || []).map(f => (
                        <tr key={f.id} style={{borderTop:'1px solid var(--glass-border)'}}>
                          <td style={{padding:'0.45rem'}}>{f.file_name}</td>
                          <td style={{padding:'0.45rem',color:'var(--text-secondary)'}}>
                            {f.file_type === 'telegram'
                              ? `telegram · ${f.channel_id || '-'}`
                              : (f.file_type || '-')}
                          </td>
                          <td style={{padding:'0.45rem',color:'var(--text-secondary)'}}>{f.modified_at || '-'}</td>
                          <td style={{padding:'0.45rem'}}>
                            {f.modified_at ? (
                              <a
                                href={API(f.download_url)}
                                target="_blank"
                                rel="noreferrer"
                                style={{color:'#0284c7',textDecoration:'none',fontWeight:700}}
                              >
                                다운로드
                              </a>
                            ) : (
                              <span title="원본 파일이 서버 디스크에서 유실되어 다운로드할 수 없습니다" style={{color:'rgba(15,23,42,0.88)',fontWeight:600,cursor:'not-allowed'}}>
                                파일 없음
                              </span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
              <div style={{marginTop:'0.9rem'}}>
                <h4 style={{fontSize:'0.88rem',marginBottom:'0.45rem'}}>텔레그램 배포 첨부파일 (전체)</h4>
                <div style={{overflowX:'auto'}}>
                  <table style={{width:'100%',borderCollapse:'collapse',fontSize:'0.78rem'}}>
                    <thead>
                      <tr style={{background:'rgba(15,23,42,0.04)'}}>
                        <th style={{padding:'0.45rem',textAlign:'left'}}>채널</th>
                        <th style={{padding:'0.45rem',textAlign:'left'}}>파일명</th>
                        <th style={{padding:'0.45rem',textAlign:'left'}}>기준일</th>
                        <th style={{padding:'0.45rem',textAlign:'left'}}>수정일</th>
                        <th style={{padding:'0.45rem',textAlign:'left'}}>다운로드</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(detail.telegram_files || []).length === 0 && (
                        <tr>
                          <td colSpan={5} style={{padding:'0.55rem',color:'var(--text-secondary)'}}>연관 텔레그램 첨부파일이 없습니다.</td>
                        </tr>
                      )}
                      {(detail.telegram_files || []).map(f => (
                        <tr key={`tg-${f.id}`} style={{borderTop:'1px solid var(--glass-border)'}}>
                          <td style={{padding:'0.45rem',color:'var(--text-secondary)'}}>{f.channel_id || '-'}</td>
                          <td style={{padding:'0.45rem'}}>{f.file_name}</td>
                          <td style={{padding:'0.45rem',color:'var(--text-secondary)'}}>{f.report_date || '-'}</td>
                          <td style={{padding:'0.45rem',color:'var(--text-secondary)'}}>{f.modified_at || '-'}</td>
                          <td style={{padding:'0.45rem'}}>
                            {f.modified_at ? (
                              <a
                                href={API(f.download_url)}
                                target="_blank"
                                rel="noreferrer"
                                style={{color:'#0284c7',textDecoration:'none',fontWeight:700}}
                              >
                                다운로드
                              </a>
                            ) : (
                              <span title="원본 파일이 서버 디스크에서 유실되어 다운로드할 수 없습니다" style={{color:'rgba(15,23,42,0.88)',fontWeight:600,cursor:'not-allowed'}}>
                                파일 없음
                              </span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}
          {!detail && <div style={{fontSize:'0.82rem',color:'var(--text-secondary)'}}>상단 테이블에서 게시글을 선택해주세요.</div>}
        </div>
      </div>
    );
  };

// 사업 요약 접기/펼치기 — 훅을 조건부 IIFE 안에서 호출하면 종목 전환 시 훅 개수가 달라져 렌더가 깨지므로 별도 컴포넌트로 분리
const BusinessSummaryText = ({ text: rawText }) => {
  const [summExpanded, setSummExpanded] = React.useState(false);
  const text = rawText || '';
  const LIMIT = 280;
  const isLong = text.length > LIMIT;
  return (
    <div>
      <p style={{fontSize:'0.8rem', color:'#1e293b', lineHeight:1.65, margin:0}}>
        {summExpanded || !isLong ? text : text.slice(0, LIMIT) + '…'}
      </p>
      {isLong && (
        <button onClick={() => setSummExpanded(v => !v)} style={{marginTop:'0.3rem', background:'none', border:'none', cursor:'pointer', color:'#0284c7', fontSize:'0.75rem', padding:0}}>
          {summExpanded ? '접기 ▲' : '더 보기 ▼'}
        </button>
      )}
    </div>
  );
};

// ── USStocksView (module-level: App 재렌더와 무관하게 안정적인 컴포넌트 identity 유지, changeStock/changeTab 등은 props로 전달) ──
  const USStocksView = ({ isMobile, isAdmin = false }) => {
    const [usMainTab, setUsMainTab] = React.useState('stocks'); // stocks | screener | insight
    const [usScreenerPreset, setUsScreenerPreset] = React.useState('trend_leaders'); // trend_leaders | graham_bargains | high_growth
    const [screenerList, setScreenerList] = React.useState([]);
    const [market, setMarket] = React.useState('all');
    const [query, setQuery] = React.useState('');
    const [list, setList] = React.useState([]);
    const [indices, setIndices] = React.useState([]);
    const [sectorRows, setSectorRows] = React.useState([]);
    const [top50, setTop50] = React.useState([]);
    const [noMatchFallback, setNoMatchFallback] = React.useState(false);
    // 2026-10-17: 다른 화면(에너지 투자 가이드 등)이 localStorage 'sd_us_open'에 티커를 넣고 이동하면 그 종목으로 연다(1회성).
    // USStocksView는 App 렌더마다 다시 마운트될 수 있어 1회 읽고 지우면 NVDA로 돌아간다 → 2분 동안 유효한 값으로 읽는다.
    const _usOpen = React.useState(() => { try { const o = JSON.parse(localStorage.getItem('sd_us_open') || 'null'); if (o && o.t && Date.now() - o.at < 120000) return o.t; } catch { /* 의도적으로 무시 */ } return 'NVDA'; })[0];
    const [selected, setSelected] = React.useState(_usOpen);
    const [selectedQuery, setSelectedQuery] = React.useState(_usOpen);
    const _usOpenPending = React.useRef(_usOpen !== 'NVDA');   // 넘겨받은 티커는 첫 목록 로드가 덮어쓰지 않게
    const [showUsPicker, setShowUsPicker] = React.useState(false);
    const [detail, setDetail] = React.useState(null);
    const [chart, setChart] = React.useState([]);
    const [disclosures, setDisclosures] = React.useState([]);
    const [loadingUs, setLoadingUs] = React.useState(false);
    const [chartDaysUs, setChartDaysUs] = React.useState(365);
    const [chartPeriodUs, setChartPeriodUs] = React.useState('daily'); // daily|weekly|monthly
    const [usFinPeriodView, setUsFinPeriodView] = React.useState('annual');   // annual|quarter
    const [usCfPeriodView, setUsCfPeriodView] = React.useState('annual');     // annual|quarter
    const [usPaper, setUsPaper] = React.useState(null);
    const [usPaperBusy, setUsPaperBusy] = React.useState(false);
    const [usPaperMsg, setUsPaperMsg] = React.useState('');
    const [usKiwoomRealtime, setUsKiwoomRealtime] = React.useState(null);
    const [bioMinCap, setBioMinCap] = React.useState(300000000);
    const [bioData, setBioData] = React.useState({ items: [], eligible_count: 0, structured_count: 0 });
    const [bioSelected, setBioSelected] = React.useState('');
    const [bioPipeline, setBioPipeline] = React.useState(null);
    const [bioProfile, setBioProfile] = React.useState(null);
    const [bioCompare, setBioCompare] = React.useState('');
    const [bioCompareProfile, setBioCompareProfile] = React.useState(null);
    const [bioCategory, setBioCategory] = React.useState('all');
    const [bioSearch, setBioSearch] = React.useState('');
    const [bioBusy, setBioBusy] = React.useState(false);
    const [bioSourceOpinions, setBioSourceOpinions] = React.useState([]);
    const [bioOpinionSort, setBioOpinionSort] = React.useState('mentions');
    const [bioOpinionDetails, setBioOpinionDetails] = React.useState(null);
    const bioDetailRef = React.useRef(null);
    const [thirteenFData, setThirteenFData] = React.useState(null);
    const [thirteenFBusy, setThirteenFBusy] = React.useState(false);
    const [thirteenFError, setThirteenFError] = React.useState('');
    const [thirteenFManager, setThirteenFManager] = React.useState('all');
    const [thirteenFAction, setThirteenFAction] = React.useState('buy');
    const [buffettCash, setBuffettCash] = React.useState([]);

    const loadScreener = React.useCallback(async (presetKey) => {
      try {
        const p = presetKey || usScreenerPreset;
        const r = await fetch(API(`/api/us/screener/presets?preset=${p}&limit=60`));
        if (!r.ok) return;
        const d = await r.json();
        setScreenerList(Array.isArray(d) ? d : []);
      } catch { /* 의도적으로 무시 */ }
    }, [usScreenerPreset]);

    const fmtUsd = (v) => {
      if (v == null) return '-';
      const n = Number(v); if (isNaN(n)) return '-';
      const abs = Math.abs(n);
      if (abs >= 1e12) return `$${Number((n/1e12).toFixed(2)).toLocaleString('en-US')}T`;
      if (abs >= 1e9) return `$${Number((n/1e9).toFixed(2)).toLocaleString('en-US')}B`;
      if (abs >= 1e6) return `$${Number((n/1e6).toFixed(2)).toLocaleString('en-US')}M`;
      return `$${n.toLocaleString('en-US', { maximumFractionDigits: 2 })}`;
    };
    const fmtPctUs = (v) => {
      if (v == null) return '-';
      const n = Number(v); if (isNaN(n)) return '-';
      return `${n >= 0 ? '+' : ''}${n.toFixed(2)}%`;
    };

    const loadList = React.useCallback(async () => {
      try {
        setNoMatchFallback(false);
        const r = await fetch(API(`/api/us/stocks/list?market=${encodeURIComponent(market)}&q=${encodeURIComponent(query)}&limit=500`));
        if (!r.ok) return;
        const d = await r.json();
        const arr = Array.isArray(d) ? d : [];
        if (arr.length === 0 && (query || '').trim()) {
          // 검색결과 0건이면 전체목록 fallback으로 페이지 공백 방지
          const r2 = await fetch(API(`/api/us/stocks/list?market=${encodeURIComponent(market)}&q=&limit=500`));
          const d2 = r2.ok ? await r2.json() : [];
          const arr2 = Array.isArray(d2) ? d2 : [];
	          setList(arr2);
	          setNoMatchFallback(arr2.length > 0);
	          if (arr2.length > 0) {
	            setSelected(arr2[0].ticker);
	            setSelectedQuery(`${arr2[0].ticker} · ${arr2[0].name || arr2[0].ticker}`);
	          }
	          return;
        }
	        setList(arr);
	        if (_usOpenPending.current) { _usOpenPending.current = false; }
	        else if (arr.length > 0) {
	          setSelected(arr[0].ticker);
	          setSelectedQuery(`${arr[0].ticker} · ${arr[0].name || arr[0].ticker}`);
	        }
	      } catch { /* 의도적으로 무시 */ }
	    }, [market, query]);

    const loadIndices = React.useCallback(async () => {
      try {
        const r = await fetch(API('/api/us/indices'));
        if (!r.ok) return;
        const d = await r.json();
        setIndices(Array.isArray(d) ? d : []);
      } catch { /* 의도적으로 무시 */ }
    }, []);

    const loadSectors = React.useCallback(async () => {
      try {
        const r = await fetch(API('/api/us/sectors'));
        if (!r.ok) return;
        const d = await r.json();
        setSectorRows(Array.isArray(d) ? d : []);
      } catch { /* 의도적으로 무시 */ }
    }, []);

    const loadTop50 = React.useCallback(async () => {
      try {
        const r = await fetch(API('/api/us/stocks/list?market=all&q=&limit=50'));
        if (!r.ok) return;
        const d = await r.json();
        setTop50(Array.isArray(d) ? d : []);
      } catch { /* 의도적으로 무시 */ }
    }, []);

    const loadBiotech = React.useCallback(async () => {
      try {
        const r = await fetch(API(`/api/us/biotech/analysis?min_market_cap=${bioMinCap}&limit=500`));
        if (!r.ok) return;
        const d = await r.json();
        setBioData(d && typeof d === 'object' ? d : { items: [] });
        const first = d?.items?.[0]?.ticker;
        if (first && !(d?.items || []).some(x => x.ticker === bioSelected)) setBioSelected(first);
      } catch { /* 의도적으로 무시 */ }
    }, [bioMinCap, bioSelected]);

    const loadBioSourceOpinions = React.useCallback(async () => {
      try {
        const r = await fetch(API('/api/source-intelligence/opinions?asset_class=us_biotech&limit=160'));
        if (r.ok) setBioSourceOpinions((await r.json()).items || []);
      } catch { /* 의도적으로 무시 */ }
    }, []);

    const loadBioPipeline = React.useCallback(async (ticker) => {
      if (!ticker) return;
      try {
        const [pipelineResponse, profileResponse] = await Promise.all([
          fetch(API(`/api/us/biotech/pipeline/${ticker}`)),
          fetch(API(`/api/us/biotech/profile/${ticker}`)),
        ]);
        if (pipelineResponse.ok) setBioPipeline(await pipelineResponse.json());
        if (profileResponse.ok) setBioProfile(await profileResponse.json());
      } catch { /* 의도적으로 무시 */ }
    }, []);

    const loadBioCompareProfile = React.useCallback(async (ticker) => {
      if (!ticker) { setBioCompareProfile(null); return; }
      try {
        const r = await fetch(API(`/api/us/biotech/profile/${ticker}`));
        if (r.ok) setBioCompareProfile(await r.json());
      } catch { /* 의도적으로 무시 */ }
    }, []);

    const refreshBioPipeline = async () => {
      if (!bioSelected || bioBusy) return;
      setBioBusy(true);
      try {
        await fetch(API(`/api/us/biotech/pipeline/${bioSelected}/refresh`), { method:'POST' });
        await Promise.all([loadBioPipeline(bioSelected), loadBiotech()]);
      } catch { /* 의도적으로 무시 */ } finally { setBioBusy(false); }
    };

    const refreshPendingBiotech = async () => {
      if (bioBusy) return;
      setBioBusy(true);
      try {
        await fetch(API(`/api/us/biotech/refresh-pending?min_market_cap=${bioMinCap}&limit=100`), { method:'POST' });
        await loadBiotech();
      } catch { /* 의도적으로 무시 */ } finally { setBioBusy(false); }
    };

    const loadUsPaper = React.useCallback(async () => {
      try {
        const r = await fetch(API('/api/us-virtual/positions'));
        if (!r.ok) return;
        setUsPaper(await r.json());
      } catch { /* 의도적으로 무시 */ }
    }, []);

    const load13F = React.useCallback(async (force = false) => {
      setThirteenFBusy(true);
      setThirteenFError('');
      try {
        const response = await fetch(API(`/api/us-13f/summary${force ? '?force=true' : ''}`));
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data?.detail?.message || data?.detail || '13F 데이터를 불러오지 못했습니다.');
        setThirteenFData(data);
      } catch (error) {
        setThirteenFError(error?.message || '13F 데이터를 불러오지 못했습니다.');
      } finally {
        setThirteenFBusy(false);
      }
    }, []);
    const loadBuffettCash = React.useCallback(async () => {
      try {
        const response = await fetch(API('/api/us-13f/buffett-cash'));
        if (response.ok) setBuffettCash((await response.json()).series || []);
      } catch { /* 의도적으로 무시 */ }
    }, []);

	    const loadSelected = React.useCallback(async (ticker) => {
	      if (!ticker) return;
	      setLoadingUs(true);
	      try {
	        const [rd, rc, rf, rk] = await Promise.all([
	          fetch(API(`/api/us/stocks/detail/${ticker}`)),
	          fetch(API(`/api/us/stocks/chart/${ticker}?days=${chartDaysUs}&period=${chartPeriodUs}`)),
	          fetch(API(`/api/us/stocks/disclosures/${ticker}`)),
	          fetch(API(`/api/kiwoom/us/realtime/${ticker}`)),
	        ]);
	        if (rd.ok) setDetail(await rd.json());
	        if (rc.ok) setChart(await rc.json());
	        if (rf.ok) setDisclosures(await rf.json());
	        if (rk.ok) setUsKiwoomRealtime(await rk.json()); else setUsKiwoomRealtime(null);
	        // 부족한 데이터 보완은 화면 표시 이후 백그라운드로 실행한다.
        // Refresh is a write/collection action. Anonymous page loads must stay
        // read-only; admins can still request the background warm-up here.
        if (isAdmin) {
          fetch(API(`/api/us/stocks/refresh/${ticker}`), { method: 'POST' }).catch(() => {});
        }
	      } catch { /* 의도적으로 무시 */ }
	      finally { setLoadingUs(false); }
    }, [chartDaysUs, chartPeriodUs, isAdmin]);

    React.useEffect(() => { loadList(); }, [loadList]);
    React.useEffect(() => { loadIndices(); }, [loadIndices]);
    React.useEffect(() => { loadSectors(); }, [loadSectors]);
    React.useEffect(() => { loadTop50(); }, [loadTop50]);
    React.useEffect(() => { loadUsPaper(); }, [loadUsPaper]);
    React.useEffect(() => { loadScreener(usScreenerPreset); }, [usScreenerPreset, loadScreener]);
    React.useEffect(() => { if (usMainTab === 'biotech') loadBiotech(); }, [usMainTab, loadBiotech]);
    React.useEffect(() => { if (usMainTab === 'biotech') loadBioSourceOpinions(); }, [usMainTab, loadBioSourceOpinions]);
    React.useEffect(() => { if (usMainTab === '13f') load13F(); }, [usMainTab, load13F]);
    React.useEffect(() => { if (usMainTab === '13f' && thirteenFManager === 'berkshire') loadBuffettCash(); }, [usMainTab, thirteenFManager, loadBuffettCash]);
    React.useEffect(() => { if (bioSelected) loadBioPipeline(bioSelected); }, [bioSelected, loadBioPipeline]);
    React.useEffect(() => { loadBioCompareProfile(bioCompare); }, [bioCompare, loadBioCompareProfile]);
    React.useEffect(() => {
      if (!selected && list.length > 0) setSelected(list[0].ticker);
    }, [list, selected]);
    React.useEffect(() => { if (selected) loadSelected(selected); }, [selected, loadSelected]);

	    const chosen = detail || (list.find(x => x.ticker === selected) || {});
	    const pickerMatches = React.useMemo(() => {
	      const q = (selectedQuery || '').trim().toUpperCase();
	      const src = Array.isArray(list) ? list : [];
	      if (!q) return src.slice(0, 30);
	      return src.filter(x => {
	        const t = String(x.ticker || '').toUpperCase();
	        const n = String(x.name || '').toUpperCase();
	        return t.includes(q) || n.includes(q);
	      }).slice(0, 30);
	    }, [list, selectedQuery]);
	    const chooseUsTicker = (item) => {
	      if (!item?.ticker) return;
	      setSelected(item.ticker);
	      setSelectedQuery(`${item.ticker} · ${item.name || item.ticker}`);
	      setShowUsPicker(false);
	    };

	    const price = Number(chosen.price || 0);
	    const chg = Number(chosen.change_pct || 0);
    const selectedUsPosition = (usPaper?.positions || []).find(p => p.ticker === selected);
    const executeUsPaper = async (side) => {
      if (!selected || usPaperBusy) return;
      const body = side === 'buy'
        ? { ticker: selected, side: 'buy', amount_usd: 10000, strategy_key: 'manual_us_analysis' }
        : { ticker: selected, side: 'sell', qty: selectedUsPosition?.qty || 0, strategy_key: 'manual_us_analysis' };
      if (side === 'sell' && !body.qty) {
        setUsPaperMsg('보유 수량이 없습니다.');
        return;
      }
      setUsPaperBusy(true);
      setUsPaperMsg('');
      try {
        const r = await fetch(API('/api/us-virtual/order'), {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        });
        const d = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(d.detail || '미국 가상주문 실패');
        setUsPaperMsg(`${side === 'buy' ? '가상매수' : '가상매도'} 완료: ${d.ticker} ${d.qty}주 @ $${Number(d.fill_price).toFixed(2)}`);
        await loadUsPaper();
      } catch (e) {
        setUsPaperMsg(e?.message || '미국 가상주문 실패');
      } finally {
        setUsPaperBusy(false);
      }
    };
	    const usPeriodKey = (r) => {
	      const period = String(r?.period || r?.period_end || r?.date || '');
	      const year = Number(r?.year ?? period.match(/(\d{4})/)?.[1] ?? 0);
	      const quarter = Number(r?.quarter ?? (period.match(/[Qq](\d)/)?.[1]) ?? 0);
	      return (Number.isFinite(year) ? year : 0) * 10 + (Number.isFinite(quarter) ? quarter : 0);
	    };
	    const recentUsPeriodsAsc = (rows, limit) => [...(rows || [])]
	      .sort((a, b) => usPeriodKey(a) - usPeriodKey(b))
	      .slice(-limit);
	    const usFinRows = usFinPeriodView === 'annual' ? (chosen.financial_annual || []) : (chosen.financial_quarter || []);
	    const usCfRows = usCfPeriodView === 'annual' ? (chosen.cashflow_annual || []) : (chosen.cashflow_quarter || []);
	    const usFinCols = recentUsPeriodsAsc(usFinRows, usFinPeriodView === 'annual' ? 6 : 16).map((r) => ({
	      ...r,
	      op_profit: r.operating_income,
	      assets: r.assets ?? null,
      liabilities: r.liabilities ?? null,
      equity: r.equity ?? null,
      capital: r.capital ?? null,
    }));
	    const usCfCols = recentUsPeriodsAsc(usCfRows, usCfPeriodView === 'annual' ? 6 : 16).map((r) => ({
	      ...r,
	      free_cf: (r.operating_cf != null && r.capex != null) ? (Number(r.operating_cf) - Number(r.capex)) : null,
	      cash_end: r.cash_end ?? null,
	    }));
	    const usFinAnnualCols = recentUsPeriodsAsc(chosen.financial_annual || [], 6).map((r) => ({
	      ...r,
	      op_profit: r.operating_income,
	      assets: r.assets ?? null,
      liabilities: r.liabilities ?? null,
      equity: r.equity ?? null,
      capital: r.capital ?? null,
    }));
	    const usFinQuarterCols = recentUsPeriodsAsc(chosen.financial_quarter || [], 16).map((r) => ({
	      ...r,
	      op_profit: r.operating_income,
	      assets: r.assets ?? null,
      liabilities: r.liabilities ?? null,
      equity: r.equity ?? null,
      capital: r.capital ?? null,
    }));
    const usNumColor = (v) => (v == null ? 'rgba(15,23,42,0.55)' : Number(v) >= 0 ? '#374151' : '#dc2626');
    const usFinRowDefs = [
      { key:'revenue', label:'매출액', fmt:fmtUsd },
      { key:'cogs', label:'매출원가', fmt:fmtUsd },
      { key:'gross_profit', label:'매출총이익', fmt:fmtUsd },
      { key:'operating_expense', label:'영업비용', fmt:fmtUsd },
      { key:'sga', label:'판관비(SG&A)', fmt:fmtUsd },
      { key:'rnd', label:'R&D', fmt:fmtUsd },
      { key:'ebitda', label:'EBITDA', fmt:fmtUsd },
      { key:'op_profit', label:'영업이익', fmt:fmtUsd },
      { key:'interest_expense', label:'이자비용', fmt:fmtUsd },
      { key:'pretax_income', label:'세전이익', fmt:fmtUsd },
      { key:'tax_expense', label:'법인세비용', fmt:fmtUsd },
      { key:'net_income', label:'순이익', fmt:fmtUsd },
      { key:'opm', label:'영업이익률', fmt:fmtPctUs },
      { key:'assets', label:'자산', fmt:fmtUsd },
      { key:'liabilities', label:'부채', fmt:fmtUsd },
      { key:'equity', label:'자본', fmt:fmtUsd },
      { key:'capital', label:'자본금', fmt:fmtUsd },
      { key:'eps', label:'EPS(원)', fmt:(v)=>v!=null?Math.round(Number(v)).toLocaleString('ko-KR'):'-' },
    ];
    const usCfRowDefs = [
      { key:'operating_cf', label:'영업활동현금흐름', fmt:fmtUsd },
      { key:'change_working_capital', label:'운전자본변동', fmt:fmtUsd },
      { key:'stock_based_compensation', label:'주식보상비용', fmt:fmtUsd },
      { key:'investing_cf', label:'투자활동현금흐름', fmt:fmtUsd },
      { key:'financing_cf', label:'재무활동현금흐름', fmt:fmtUsd },
      { key:'capex', label:'설비투자(CapEx)', fmt:fmtUsd },
      { key:'dividends_paid', label:'배당금지급', fmt:fmtUsd },
      { key:'cash_begin', label:'기초현금', fmt:fmtUsd },
      { key:'free_cf', label:'잉여현금흐름(FCF)', fmt:fmtUsd },
      { key:'cash_end', label:'기말현금', fmt:fmtUsd },
      { key:'depreciation', label:'감가상각비', fmt:fmtUsd },
	    ];
	    const usAnnualChartRows = React.useMemo(
	      () => recentUsPeriodsAsc(chosen.financial_annual || [], 8).map((r) => ({
	        period: r.period || r.period_end || '-',
	        revenue: Number(r.revenue || 0),
	        opm: Number(r.opm || 0),
      })),
      [chosen.financial_annual]
	    );
	    const usQuarterChartRows = React.useMemo(
	      () => recentUsPeriodsAsc(chosen.financial_quarter || [], 16).map((r) => ({
	        period: r.period || r.period_end || '-',
	        revenue: Number(r.revenue || 0),
        opm: Number(r.opm || 0),
      })),
      [chosen.financial_quarter]
    );

    const topSector = (sectorRows && sectorRows.length) ? sectorRows[0] : null;
    const positive3mRatio = (sectorRows && sectorRows.length)
      ? (sectorRows.filter(s => Number(s.ret_3m || 0) > 0).length / sectorRows.length) * 100
      : null;
    const avgAbove200 = (sectorRows && sectorRows.length)
      ? sectorRows.reduce((a, b) => a + Number(b.above_200ma_ratio || 0), 0) / sectorRows.length
      : null;
    const bioCategoryItems = (bioData.items || []).filter(item =>
      bioCategory === 'all' || (item.therapy_categories || ['other']).includes(bioCategory)
    );
    const normalizedBioSearch = bioSearch.trim().toLowerCase();
    const bioPickerItems = bioCategoryItems.filter(item =>
      !normalizedBioSearch || `${item.ticker || ''} ${item.name || ''}`.toLowerCase().includes(normalizedBioSearch)
    );
    const all13FPeople = [...(thirteenFData?.managers || []), ...(thirteenFData?.politicians || [])];
    const sortedBioOpinions = [...bioSourceOpinions].sort((a,b) => bioOpinionSort === 'date'
      ? String(b.published_at||'').localeCompare(String(a.published_at||''))
      : bioOpinionSort === 'strength'
        ? ({strong_positive:6,positive:5,watch:4,mixed:3,neutral:2,negative:1,strong_negative:0}[b.signal_level]||0)-({strong_positive:6,positive:5,watch:4,mixed:3,neutral:2,negative:1,strong_negative:0}[a.signal_level]||0)
        : Number(b.mention_count||1)-Number(a.mention_count||1));
    const thirteenFManagers = (thirteenFData?.managers || []).filter(manager =>
      thirteenFManager === 'all' || manager.key === thirteenFManager
    );
    const thirteenFChanges = thirteenFManagers.flatMap(manager => (manager.changes || []).map(change => ({ ...change, manager })));
    const thirteenFIsBuy = (action) => action === 'new' || action === 'add';
    const visible13FChanges = thirteenFChanges.filter(change => thirteenFAction === 'buy' ? thirteenFIsBuy(change.action) : !thirteenFIsBuy(change.action));
    const visible13FConsensus = (thirteenFData?.consensus || []).filter(row => thirteenFAction === 'buy' ? Number(row.buying_count || 0) > 0 : Number(row.selling_count || 0) > 0);
    const selected13FPerson = all13FPeople.find(person => person.key === thirteenFManager);
    const selected13FChanges = selected13FPerson?.changes || [];
    const selected13FBuys = selected13FChanges.filter(change => thirteenFIsBuy(change.action) || change.action === 'buy');
    const selected13FSells = selected13FChanges.filter(change => !thirteenFIsBuy(change.action) || change.action === 'sell');
    const action13FLabel = (action) => ({ new:'신규 편입', add:'추가 매수', reduce:'비중 축소', exit:'전량 매도', buy:'매수', sell:'매도' }[action] || action);
    const action13FColor = (action) => thirteenFIsBuy(action) ? '#047857' : '#b91c1c';

    return (
      <div className="fade-in" style={{display:'flex', flexDirection:'column', gap:'1rem'}}>
        <div className="glass-panel" style={{padding:'0.65rem', display:'flex', gap:'0.4rem'}}>
          <button
            onClick={()=>setUsMainTab('stocks')}
            style={{
              padding:'0.28rem 0.8rem', borderRadius:'6px', border:'1px solid rgba(15,23,42,0.2)',
              background: usMainTab==='stocks' ? 'rgba(37,99,235,0.18)' : 'rgba(15,23,42,0.04)',
              color: usMainTab==='stocks' ? '#2563eb' : 'var(--text-secondary)', cursor:'pointer', fontSize:'0.74rem', fontWeight:600
            }}
          >미국 주식</button>
          <button
            onClick={()=>setUsMainTab('screener')}
            style={{
              padding:'0.28rem 0.8rem', borderRadius:'6px', border:'1px solid rgba(15,23,42,0.2)',
              background: usMainTab==='screener' ? 'rgba(37,99,235,0.18)' : 'rgba(15,23,42,0.04)',
              color: usMainTab==='screener' ? '#2563eb' : 'var(--text-secondary)', cursor:'pointer', fontSize:'0.74rem', fontWeight:600
            }}
          >🔍 매매 스크리너</button>
          <button
            onClick={()=>setUsMainTab('insight')}
            style={{
              padding:'0.28rem 0.8rem', borderRadius:'6px', border:'1px solid rgba(15,23,42,0.2)',
              background: usMainTab==='insight' ? 'rgba(217,119,6,0.18)' : 'rgba(15,23,42,0.04)',
              color: usMainTab==='insight' ? '#b45309' : 'var(--text-secondary)', cursor:'pointer', fontSize:'0.74rem', fontWeight:600
            }}
          >투자 인사이트</button>
          <button
            onClick={()=>setUsMainTab('13f')}
            style={{
              padding:'0.28rem 0.8rem', borderRadius:'6px', border:'1px solid rgba(15,23,42,0.2)',
              background: usMainTab==='13f' ? 'rgba(124,58,237,0.18)' : 'rgba(15,23,42,0.04)',
              color: usMainTab==='13f' ? '#6d28d9' : 'var(--text-secondary)', cursor:'pointer', fontSize:'0.74rem', fontWeight:600
            }}
          >13F 거물 동향</button>
          <button
            onClick={()=>setUsMainTab('biotech')}
            style={{
              padding:'0.28rem 0.8rem', borderRadius:'6px', border:'1px solid rgba(15,23,42,0.2)',
              background: usMainTab==='biotech' ? 'rgba(5,150,105,0.18)' : 'rgba(15,23,42,0.04)',
              color: usMainTab==='biotech' ? '#047857' : 'var(--text-secondary)', cursor:'pointer', fontSize:'0.74rem', fontWeight:600
            }}
          >바이오</button>
        </div>

        {usMainTab === '13f' ? (
          <div className="fade-in" style={{display:'flex', flexDirection:'column', gap:'0.8rem'}}>
            <div className="glass-panel" style={{padding:'1rem', border:'1px solid rgba(124,58,237,0.3)'}}>
              <div style={{display:'flex', justifyContent:'space-between', gap:'0.8rem', flexWrap:'wrap', alignItems:'flex-start'}}>
                <div>
                  <div style={{fontSize:'1.05rem', fontWeight:900, color:'#6d28d9'}}>13F 거물 매매 분석</div>
                  <div style={{fontSize:'0.74rem', color:'var(--text-secondary)', marginTop:'0.25rem'}}>SEC EDGAR 원문 기준으로 최신 분기와 직전 분기의 롱 포지션 수량을 비교합니다.</div>
                </div>
                <button onClick={()=>load13F(true)} disabled={thirteenFBusy} style={{padding:'0.32rem 0.62rem', borderRadius:'6px', cursor:thirteenFBusy?'wait':'pointer', border:'1px solid rgba(196,181,253,.5)', background:'rgba(124,58,237,.15)', color:'#6d28d9', fontSize:'0.72rem', fontWeight:800}}>{thirteenFBusy ? '스냅샷 불러오는 중' : '백그라운드 갱신 요청'}</button>
              </div>
              <div style={{display:'flex', gap:'0.7rem', flexWrap:'wrap', marginTop:'0.7rem', fontSize:'0.72rem', color:'var(--text-secondary)'}}>
                <span>기준 갱신: <b style={{color:'#374151'}}>{thirteenFData?.as_of ? new Date(thirteenFData.as_of).toLocaleString('ko-KR') : '-'}</b></span>
                <span>출처: <b style={{color:'#374151'}}>SEC Form 13F-HR</b></span>
                <span style={{color:thirteenFData?.cache_status==='refreshing'?'#b45309':'#15803d'}}>{thirteenFData?.cache_status==='refreshing' ? 'SEC 갱신 중 · 저장본 표시' : '저장 스냅샷 표시'}</span>
                <span style={{color:'#b45309'}}>분기 지연 공시이므로 현재 주문 신호가 아닙니다.</span>
              </div>
            </div>

            {thirteenFError && <div style={{padding:'0.7rem 0.8rem', border:'1px solid rgba(220,38,38,.42)', borderRadius:'6px', color:'#b91c1c', background:'rgba(127,29,29,.2)', fontSize:'0.75rem'}}>{thirteenFError}</div>}
            {!thirteenFData && thirteenFBusy && <div className="glass-panel" style={{padding:'1.2rem', color:'var(--text-secondary)', fontSize:'0.8rem'}}>SEC 13F 원문을 비교하고 있습니다.</div>}

            {thirteenFData && <>
              <div style={{display:'grid', gridTemplateColumns:isMobile?'1fr 1fr':'repeat(4, minmax(0, 1fr))', gap:'0.55rem'}}>
                {[
                  ['분석 운용사', thirteenFData.managers?.length || 0, '#6d28d9'],
                  ['신규·추가 매수', thirteenFChanges.filter(x=>thirteenFIsBuy(x.action)).length, '#047857'],
                  ['축소·전량 매도', thirteenFChanges.filter(x=>!thirteenFIsBuy(x.action)).length, '#b91c1c'],
                  ['SEC 오류', thirteenFData.errors?.length || 0, '#b45309'],
                ].map(([label, value, color]) => <div key={label} className="glass-panel" style={{padding:'0.7rem 0.8rem'}}><div style={{fontSize:'0.68rem', color:'var(--text-secondary)'}}>{label}</div><div style={{fontSize:'1.15rem', fontWeight:900, color, marginTop:'0.15rem'}}>{Number(value).toLocaleString()}</div></div>)}
              </div>

              <div style={{display:'flex', gap:'0.45rem', flexWrap:'wrap', alignItems:'center'}}>
                <select value={thirteenFManager} onChange={e=>setThirteenFManager(e.target.value)} style={{padding:'0.34rem 0.5rem', borderRadius:'6px', background:'#ffffff', color:'#374151', border:'1px solid rgba(15,23,42,0.2)', fontSize:'0.72rem'}}>
                  <option value="all">모든 운용사</option>
                  {(thirteenFData.managers || []).map(manager => <option key={manager.key} value={manager.key}>{manager.manager} · {manager.style}</option>)}
                  {(thirteenFData.politicians || []).map(person => <option key={person.key} value={person.key}>{person.manager} · {person.source_type}</option>)}
                </select>
                {[['buy', '신규·추가 매수'], ['sell', '축소·전량 매도']].map(([value, label]) => <button key={value} onClick={()=>setThirteenFAction(value)} style={{padding:'0.34rem 0.54rem', borderRadius:'6px', cursor:'pointer', fontSize:'0.72rem', fontWeight:800, border:`1px solid ${thirteenFAction===value ? (value==='buy'?'rgba(5,150,105,.55)':'rgba(252,165,165,.55)'):'rgba(15,23,42,.15)'}`, background:thirteenFAction===value ? (value==='buy'?'rgba(5,150,105,.14)':'rgba(220,38,38,.12)'):'rgba(15,23,42,.04)', color:thirteenFAction===value ? (value==='buy'?'#047857':'#b91c1c'):'var(--text-secondary)'}}>{label}</button>)}
              </div>

              {selected13FPerson && <div style={{display:'flex', flexDirection:'column', gap:'0.65rem'}}>
                <div style={{display:'flex', justifyContent:'space-between', gap:'0.7rem', flexWrap:'wrap', alignItems:'center'}}>
                  <div><b style={{color:'#374151'}}>{selected13FPerson.manager}</b><span style={{display:'inline-block', marginLeft:'0.35rem', padding:'0.12rem 0.35rem', borderRadius:'5px', background:'rgba(124,58,237,.16)', color:'#6d28d9', fontSize:'0.66rem', fontWeight:800}}>{selected13FPerson.style || '공시 투자자'}</span><span style={{fontSize:'0.72rem', color:'var(--text-secondary)'}}> · {selected13FPerson.focus || '-'} · 보고기준일 {selected13FPerson.latest_filing?.report_date || '-'} · 제출일 {selected13FPerson.latest_filing?.filing_date || '-'} · 13F 실제 매매일 비공개</span></div>
                  {selected13FPerson.latest_filing?.source_url && <a href={selected13FPerson.latest_filing.source_url} target="_blank" rel="noreferrer" style={{fontSize:'0.7rem', color:'#2563eb'}}>원문 공시</a>}
                </div>
                {selected13FPerson.key === 'berkshire' && <div className="glass-panel" style={{padding:'0.8rem'}}>
                  <div style={{fontSize:'0.8rem', fontWeight:900, color:'#374151', marginBottom:'0.4rem'}}>Berkshire 현금·단기투자자산</div>
                  <ResponsiveContainer width="100%" height={220}><LineChart data={buffettCash}><CartesianGrid stroke="rgba(15,23,42,.09)" vertical={false}/><XAxis dataKey="date" tick={{fill:'#334155',fontSize:10}}/><YAxis tickFormatter={v=>`$${(v/1e9).toFixed(0)}B`} tick={{fill:'#334155',fontSize:10}}/><Tooltip formatter={v=>fmtUsd(v)}/><Legend wrapperStyle={{fontSize:'0.7rem'}}/><Line type="monotone" dataKey="cash_usd" name="현금" stroke="#2563eb" strokeWidth={2} dot={false}/><Line type="monotone" dataKey="liquidity_usd" name="현금+단기투자" stroke="#b45309" strokeWidth={2} dot={false}/></LineChart></ResponsiveContainer>
                </div>}
                <div className="glass-panel" style={{padding:'0.8rem', overflowX:'auto'}}>
                  <div style={{fontSize:'0.8rem', fontWeight:900, color:'#374151', marginBottom:'0.45rem'}}>{selected13FPerson.source_type === 'House PTR' ? '공식 PTR 거래 내역' : '현재 보고 포트폴리오'}</div>
                  {selected13FPerson.source_type === 'House PTR' ? <div style={{fontSize:'0.7rem', color:'#b45309'}}>PTR은 거래 공시이며 보유 포트폴리오 전체가 아닙니다. 금액은 신고 범위입니다.</div> : <table style={{width:'100%', borderCollapse:'collapse', minWidth:'560px', fontSize:'0.72rem'}}><thead><tr style={{color:'var(--text-secondary)', textAlign:'left', borderBottom:'1px solid rgba(15,23,42,0.2)'}}><th style={{padding:'0.42rem'}}>기업</th><th>CUSIP</th><th>보유 수량</th><th>보고가치</th></tr></thead><tbody>{(selected13FPerson.holdings || []).slice(0,100).map(row=><tr key={row.cusip} style={{borderBottom:'1px solid rgba(15,23,42,0.2)'}}><td style={{padding:'0.46rem 0.42rem',fontWeight:700}}>{row.issuer}</td><td style={{color:'var(--text-secondary)'}}>{row.cusip}</td><td>{Number(row.shares||0).toLocaleString()}</td><td>{fmtUsd(row.value_usd)}</td></tr>)}</tbody></table>}
                </div>
                <div style={{display:'grid', gridTemplateColumns:isMobile?'1fr':'1fr 1fr', gap:'0.6rem'}}>
                  {[['이번 보고 매수', selected13FBuys, '#047857'], ['이번 보고 매도·축소', selected13FSells, '#b91c1c']].map(([title, rows, color])=><div key={title} className="glass-panel" style={{padding:'0.75rem', overflowX:'auto'}}><div style={{fontSize:'0.78rem',fontWeight:900,color,marginBottom:'0.38rem'}}>{title}</div><table style={{width:'100%',borderCollapse:'collapse',minWidth:'440px',fontSize:'0.7rem'}}><thead><tr style={{textAlign:'left',color:'var(--text-secondary)'}}><th>종목</th><th>실거래일</th><th>변동 규모</th><th>비중</th></tr></thead><tbody>{rows.slice(0,30).map((row,index)=><tr key={`${row.issuer}-${index}`} style={{borderBottom:'1px solid rgba(15,23,42,0.2)'}}><td style={{padding:'0.42rem 0'}}><b>{row.issuer}</b><div style={{color:'var(--text-secondary)'}}>{row.ticker || row.cusip || '-'}</div></td><td>{row.transaction_date || '13F 비공개'}</td><td style={{color,fontWeight:800}}>{row.amount_range || fmtUsd(row.change_notional_usd)}</td><td>{row.position_weight_pct == null ? '-' : `${row.position_weight_pct.toFixed(2)}%`}</td></tr>)}{rows.length===0&&<tr><td colSpan="4" style={{padding:'0.6rem',color:'var(--text-secondary)'}}>해당 변동 없음</td></tr>}</tbody></table></div>)}
                </div>
              </div>}

              <div className="glass-panel" style={{padding:'0.85rem', overflowX:'auto'}}>
                <div style={{fontSize:'0.82rem', fontWeight:900, color:'#374151', marginBottom:'0.55rem'}}>여러 운용사 동시 변동</div>
                <table style={{width:'100%', borderCollapse:'collapse', minWidth:'620px', fontSize:'0.72rem'}}>
                  <thead><tr style={{color:'var(--text-secondary)', textAlign:'left', borderBottom:'1px solid rgba(15,23,42,0.2)'}}><th style={{padding:'0.42rem'}}>기업</th><th>CUSIP</th><th>공통 인원</th><th>추정 변동 규모</th><th>세부 변동</th></tr></thead>
                  <tbody>{visible13FConsensus.slice(0, 30).map(row => <tr key={row.cusip} style={{borderBottom:'1px solid rgba(15,23,42,0.2)'}}><td style={{padding:'0.5rem 0.42rem', fontWeight:800}}>{row.issuer}</td><td style={{color:'var(--text-secondary)'}}>{row.cusip}</td><td style={{color:thirteenFAction==='buy'?'#047857':'#b91c1c',fontWeight:900}}>{thirteenFAction==='buy' ? row.buying_count : row.selling_count}명</td><td>{fmtUsd(thirteenFAction==='buy' ? row.buy_notional_usd : row.sell_notional_usd)}</td><td style={{color:'var(--text-secondary)'}}>{(row.managers || []).filter(item=>thirteenFAction==='buy'?thirteenFIsBuy(item.action):!thirteenFIsBuy(item.action)).map(item=>`${item.manager} ${action13FLabel(item.action)} (${fmtUsd(item.change_notional_usd)})`).join(' · ')}</td></tr>)}{visible13FConsensus.length===0 && <tr><td colSpan="5" style={{padding:'0.8rem', color:'var(--text-secondary)'}}>표시할 동시 변동이 없습니다.</td></tr>}</tbody>
                </table>
              </div>

              <div className="glass-panel" style={{padding:'0.85rem', overflowX:'auto'}}>
                <div style={{fontSize:'0.82rem', fontWeight:900, color:'#374151', marginBottom:'0.2rem'}}>운용사별 보고 변동</div>
                <div style={{fontSize:'0.68rem', color:'var(--text-secondary)', marginBottom:'0.55rem'}}>표시가치는 각 보고서의 보유가치이며, CUSIP은 SEC 원문 식별자입니다.</div>
                <table style={{width:'100%', borderCollapse:'collapse', minWidth:'760px', fontSize:'0.72rem'}}>
                  <thead><tr style={{color:'var(--text-secondary)', textAlign:'left', borderBottom:'1px solid rgba(15,23,42,0.2)'}}><th style={{padding:'0.42rem'}}>운용사</th><th>보고 기준일</th><th>기업</th><th>변동</th><th>주식 수 변화</th><th>보고가치</th><th>AI 검토 가설</th><th>원문</th></tr></thead>
                  <tbody>{visible13FChanges.slice(0, 120).map((change, index) => <tr key={`${change.manager.key}-${change.cusip}-${index}`} style={{borderBottom:'1px solid rgba(15,23,42,0.2)'}}><td style={{padding:'0.5rem 0.42rem', fontWeight:700}}>{change.manager.manager}</td><td>{change.manager.latest_filing?.report_date || '-'}</td><td>{change.issuer}<div style={{fontSize:'0.64rem', color:'var(--text-secondary)'}}>{change.cusip}</div></td><td style={{color:action13FColor(change.action), fontWeight:800}}>{action13FLabel(change.action)}</td><td>{change.shares_change_pct == null ? '-' : fmtPctUs(change.shares_change_pct)}</td><td>{fmtUsd(change.reported_value_usd)}</td><td style={{maxWidth:'290px',color:'var(--text-secondary)',lineHeight:1.35}}>{change.ai_hypothesis || '공시 데이터 기준 검토 대기'}</td><td><a href={change.manager.latest_filing?.source_url} target="_blank" rel="noreferrer" style={{color:'#2563eb'}}>SEC</a></td></tr>)}{visible13FChanges.length===0 && <tr><td colSpan="8" style={{padding:'0.8rem', color:'var(--text-secondary)'}}>표시할 보고 변동이 없습니다.</td></tr>}</tbody>
                </table>
              </div>
              <div style={{fontSize:'0.7rem', lineHeight:1.55, color:'var(--text-secondary)', padding:'0 0.15rem'}}>13F는 분기말 기준 롱 포지션 공시라 옵션·공매도·보고 후 매매는 반영하지 않습니다. 지연된 공시만으로 추격매수·매도를 결정하지 말고 현재 가격, 실적, 변동성 및 본인의 리스크 한도를 함께 확인해야 합니다.</div>
            </>}
          </div>
        ) : usMainTab === 'biotech' ? (
          <div className="fade-in" style={{display:'flex', flexDirection:'column', gap:'0.8rem'}}>
            <div className="glass-panel" style={{padding:'0.85rem', overflowX:'auto', border:'1px solid rgba(37,99,235,.26)'}}>
              <div style={{display:'flex',justifyContent:'space-between',gap:'0.5rem',flexWrap:'wrap',alignItems:'center'}}><div><div style={{fontSize:'0.88rem',fontWeight:900,color:'#2563eb'}}>트릴리온 · 소스 의견 요약</div><div style={{fontSize:'0.7rem',color:'var(--text-secondary)',marginTop:'0.22rem'}}>티커별 집계 결과입니다. 기관 유입은 매수 추천과 구분합니다.</div></div><div style={{display:'flex',gap:'0.35rem'}}>{[['mentions','언급 수'],['strength','의견 강도'],['date','최근일']].map(([key,label])=><button key={key} onClick={()=>setBioOpinionSort(key)} style={{padding:'0.28rem 0.48rem',borderRadius:6,cursor:'pointer',fontSize:'0.68rem',border:`1px solid ${bioOpinionSort===key?'rgba(37,99,235,.6)':'rgba(15,23,42,.16)'}`,background:bioOpinionSort===key?'rgba(37,99,235,.18)':'rgba(15,23,42,.04)',color:bioOpinionSort===key?'#2563eb':'var(--text-secondary)'}}>{label}</button>)}</div></div>
              <table style={{width:'100%',minWidth:'880px',borderCollapse:'collapse',fontSize:'0.71rem',marginTop:'0.55rem'}}><thead><tr style={{textAlign:'left',color:'var(--text-secondary)',borderBottom:'1px solid rgba(15,23,42,0.2)'}}><th style={{padding:'0.42rem'}}>의견</th><th>티커·기업</th><th>언급</th><th>출처</th><th>최근일</th><th>어떻게 언급했나</th></tr></thead><tbody>{sortedBioOpinions.slice(0,120).map((row,i)=>{const meta={strong_positive:['▲','강력 긍정','#047857'],positive:['↗','긍정','#15803d'],watch:['◉','관찰','#b45309'],mixed:['◆','혼재','#6d28d9'],negative:['↘','부정','#b91c1c'],strong_negative:['▼','강력 부정','#e11d48'],neutral:['•','중립','#334155']}[row.signal_level]||['•','중립','#334155'];return <tr key={`${row.ticker}-${row.published_at}-${i}`} style={{borderBottom:'1px solid rgba(15,23,42,0.2)',verticalAlign:'top'}}><td style={{padding:'0.48rem 0.42rem',color:meta[2],fontWeight:900}} title={meta[1]}>{meta[0]} {meta[1]}</td><td><button onClick={()=>{setBioSearch(row.ticker);setBioSelected(row.ticker);setTimeout(()=>bioDetailRef.current?.scrollIntoView({behavior:'smooth',block:'start'}),50)}} style={{padding:0,border:0,background:'transparent',cursor:'pointer',color:'#374151',fontWeight:900,textAlign:'left'}}>{row.ticker}</button><div style={{fontSize:'0.64rem',color:'var(--text-secondary)'}}>{row.company_name}</div></td><td><button onClick={()=>setBioOpinionDetails(row)} style={{padding:'0.18rem 0.35rem',borderRadius:5,cursor:'pointer',border:'1px solid rgba(37,99,235,.38)',background:'rgba(37,99,235,.12)',color:'#2563eb',fontWeight:900,fontSize:'0.68rem'}}>{row.mention_count||1}회 보기</button></td><td>{row.source_name}</td><td>{String(row.published_at||'').slice(0,10)}</td><td style={{maxWidth:460,color:'var(--text-secondary)',lineHeight:1.45}}>{row.summary}</td></tr>})}{sortedBioOpinions.length===0&&<tr><td colSpan="6" style={{padding:'0.7rem',color:'var(--text-secondary)'}}>소스 데이터가 없습니다.</td></tr>}</tbody></table>
              {bioOpinionDetails && <div style={{marginTop:'0.65rem',padding:'0.75rem',border:'1px solid rgba(37,99,235,.28)',background:'rgba(255,255,255,.72)',borderRadius:7}}><div style={{display:'flex',justifyContent:'space-between',gap:'0.5rem'}}><b style={{color:'#2563eb'}}>{bioOpinionDetails.ticker} · 트릴리온 언급 {bioOpinionDetails.mention_count}회</b><button onClick={()=>setBioOpinionDetails(null)} style={{border:0,background:'transparent',color:'#334155',cursor:'pointer'}}>닫기</button></div>{(bioOpinionDetails.mention_details||[]).map((item,index)=><div key={`${item.date}-${index}`} style={{padding:'0.55rem 0',borderTop:index?'1px solid rgba(15,23,42,0.2)':'0',fontSize:'0.72rem',lineHeight:1.5}}><span style={{color:'#2563eb',fontWeight:800}}>{String(item.date||'').slice(0,10)} · {item.level}</span><div style={{color:'#4b5563',marginTop:'0.18rem'}}>{item.text}</div></div>)}</div>}
            </div>
            <div className="glass-panel" style={{padding:'1rem', border:'1px solid rgba(5,150,105,0.28)', background:'linear-gradient(135deg, rgba(6,78,59,0.38), rgba(255,255,255,0.8))'}}>
              <div style={{display:'flex', justifyContent:'space-between', gap:'0.8rem', flexWrap:'wrap', alignItems:'flex-start'}}>
                <div>
                  <div style={{fontSize:'1.05rem', fontWeight:900, color:'#047857'}}>바이오 파이프라인 분석</div>
                  <div style={{fontSize:'0.74rem', color:'var(--text-secondary)', marginTop:'0.25rem'}}>SEC 공시를 우선하고, 부족한 경우 ClinicalTrials.gov 중재약물과 FDA 자료로 보완합니다. 출처가 다른 정보는 섞지 않고 행별로 표시합니다.</div>
                </div>
                <div style={{display:'flex', gap:'0.35rem', flexWrap:'wrap', alignItems:'center'}}>
                  {[['$100M+', 100000000], ['$300M+', 300000000], ['$1B+', 1000000000]].map(([label, value]) => (
                    <button key={value} onClick={()=>setBioMinCap(value)} style={{padding:'0.28rem 0.55rem', borderRadius:'6px', cursor:'pointer', fontSize:'0.7rem', fontWeight:800, border:`1px solid ${bioMinCap===value?'rgba(5,150,105,.55)':'rgba(15,23,42,.14)'}`, background:bioMinCap===value?'rgba(5,150,105,.16)':'rgba(15,23,42,.04)', color:bioMinCap===value?'#047857':'var(--text-secondary)'}}>{label}</button>
                  ))}
                  <select value={bioCategory} onChange={e=>setBioCategory(e.target.value)} style={{padding:'0.28rem 0.45rem', borderRadius:'6px', background:'#ffffff', color:'#374151', border:'1px solid rgba(15,23,42,0.2)', fontSize:'0.7rem'}}>
                    <option value="all">전체 치료영역</option>
                    <option value="oncology">암 치료</option>
                    <option value="neuro">신경·치매</option>
                    <option value="metabolic">비만·대사</option>
                    <option value="immunology">면역·염증</option>
                    <option value="rare">희귀질환</option>
                    <option value="infectious">감염병</option>
                    <option value="other">기타·분류 대기</option>
                  </select>
                  <button onClick={refreshPendingBiotech} disabled={bioBusy} style={{padding:'0.28rem 0.55rem', borderRadius:'6px', cursor:bioBusy?'wait':'pointer', border:'1px solid rgba(5,150,105,.42)', background:'rgba(5,150,105,.14)', color:'#047857', fontSize:'0.7rem', fontWeight:800}}>대기 종목 즉시 수집</button>
                </div>
              </div>
              <div style={{display:'flex', gap:'0.8rem', flexWrap:'wrap', marginTop:'0.75rem', fontSize:'0.75rem'}}>
                <span>대상 <b style={{color:'#374151'}}>{Number(bioData.eligible_count || 0).toLocaleString()}개</b></span>
                <span>구조화 완료 <b style={{color:'#047857'}}>{Number(bioData.structured_count || 0).toLocaleString()}개</b></span>
                <span style={{color:'var(--text-secondary)'}}>기본 필터: 시총 {fmtUsd(bioMinCap)} 이상</span>
              </div>
            </div>
            <div style={{display:'flex', flexDirection:'column', gap:'0.8rem'}}>
              <div className="glass-panel" style={{padding:'0.75rem'}}>
                <div style={{display:'flex', justifyContent:'space-between', gap:'0.6rem', flexWrap:'wrap', alignItems:'center', marginBottom:'0.55rem'}}>
                  <div style={{fontSize:'0.75rem', color:'var(--text-secondary)'}}>치료영역 내 <b style={{color:'#374151'}}>{bioCategoryItems.length.toLocaleString()}개</b> 종목. 목록을 펼치지 않고 검색 또는 드롭다운으로 선택합니다.</div>
                  <div style={{fontSize:'0.68rem', color:'var(--text-secondary)'}}>검색 결과 {bioPickerItems.length.toLocaleString()}개</div>
                </div>
                <div style={{display:'grid', gridTemplateColumns:isMobile?'1fr':'minmax(180px, .8fr) minmax(300px, 1.2fr)', gap:'0.45rem'}}>
                  <input value={bioSearch} onChange={e=>setBioSearch(e.target.value)} placeholder="티커 또는 기업명 검색" style={{minWidth:0, padding:'0.48rem 0.6rem', borderRadius:'7px', background:'#ffffff', color:'#374151', border:'1px solid rgba(15,23,42,0.2)', fontSize:'0.76rem'}} />
                  <select value={bioSelected} onChange={e=>setBioSelected(e.target.value)} style={{minWidth:0, padding:'0.48rem 0.6rem', borderRadius:'7px', background:'#ffffff', color:'#374151', border:'1px solid rgba(5,150,105,.32)', fontSize:'0.76rem'}}>
                    <option value="">종목을 선택하세요</option>
                    {bioPickerItems.map(item => <option key={item.ticker} value={item.ticker}>{item.ticker} · {item.name} · {fmtUsd(item.market_cap)}</option>)}
                  </select>
                </div>
                {bioCategoryItems.length === 0 && <div style={{padding:'0.65rem 0.1rem', color:'var(--text-secondary)', fontSize:'0.75rem'}}>선택한 치료영역의 종목이 없거나 적응증 분류를 기다리고 있습니다.</div>}
              </div>
              <div ref={bioDetailRef} className="glass-panel" style={{padding:'1rem'}}>
                {(() => {
                  const item = (bioData.items || []).find(x => x.ticker === bioSelected);
                  const pipeline = bioProfile?.pipeline || [];
                  if (!item) return <div style={{padding:'1rem', color:'var(--text-secondary)', fontSize:'0.8rem'}}>위의 검색 또는 드롭다운에서 바이오 종목을 선택하세요.</div>;
                  return <>
                    <div style={{display:'flex', justifyContent:'space-between', alignItems:'flex-start', gap:'0.6rem', flexWrap:'wrap'}}>
                      <div><div style={{fontSize:'1.15rem', fontWeight:900, color:'#374151'}}>{item.ticker} <span style={{fontSize:'0.8rem', color:'var(--text-secondary)'}}>{item.name}</span></div><div style={{fontSize:'0.7rem', color:'var(--text-secondary)', marginTop:'0.2rem'}}>{item.sector} · {item.industry}</div></div>
                      <button onClick={refreshBioPipeline} disabled={bioBusy} style={{padding:'0.35rem 0.65rem', cursor:bioBusy?'wait':'pointer', borderRadius:'7px', border:'1px solid rgba(5,150,105,.42)', background:'rgba(5,150,105,.14)', color:'#047857', fontSize:'0.72rem', fontWeight:800, opacity:bioBusy ? 0.6 : 1}}>{bioBusy?'SEC 원문 읽는 중':'SEC 원문 갱신'}</button>
                    </div>
                    <div style={{marginTop:'0.75rem', padding:'0.6rem 0.7rem', borderRadius:'8px', background:'rgba(15,23,42,.035)', fontSize:'0.72rem', color:'var(--text-secondary)'}}>
                      상태: <b style={{color:'#374151'}}>{bioProfile?.source?.pipeline_status || bioPipeline?.extraction_status || 'pending'}</b> · 기준 공시 {bioPipeline?.form || '-'} {bioPipeline?.filing_date || '-'} · 수집 {bioPipeline?.updated_at || '-'}
                      {(bioPipeline?.source_url || item.pipeline_source_url) && <a href={bioPipeline?.source_url || item.pipeline_source_url} target="_blank" rel="noreferrer" style={{marginLeft:'0.5rem', color:'#0891b2'}}>SEC 원문</a>}
                    </div>
                    <div style={{marginTop:'0.6rem',padding:'0.65rem 0.7rem',borderRadius:8,border:'1px solid rgba(217,119,6,.26)',background:'rgba(120,53,15,.1)',fontSize:'0.72rem'}}><b style={{color:'#b45309'}}>저장된 재무·현금 데이터</b><div style={{display:'flex',gap:'0.75rem',flexWrap:'wrap',marginTop:'0.35rem',color:'#374151'}}><span>기준 분기 {bioProfile?.liquidity?.period || '-'}</span><span>기말 현금 {fmtUsd(bioProfile?.liquidity?.cash_end ?? bioProfile?.liquidity?.total_cash)}</span><span>총부채 {fmtUsd(bioProfile?.liquidity?.total_debt)}</span><span>순현금 {fmtUsd(bioProfile?.liquidity?.net_cash)}</span><span>영업현금흐름 {fmtUsd(bioProfile?.liquidity?.operating_cf)}</span></div><button onClick={()=>{setUsMainTab('stocks');setSelected(item.ticker);setSelectedQuery(`${item.ticker} · ${item.name||item.ticker}`)}} style={{marginTop:'0.5rem',padding:'0.28rem 0.5rem',borderRadius:6,cursor:'pointer',border:'1px solid rgba(217,119,6,.45)',background:'rgba(217,119,6,.12)',color:'#a16207',fontSize:'0.7rem',fontWeight:800}}>미국 종목 재무제표·현금흐름 보기</button></div>
                    <div style={{display:'flex', gap:'0.45rem', alignItems:'center', flexWrap:'wrap', marginTop:'0.75rem'}}>
                      <span style={{fontSize:'0.72rem', color:'var(--text-secondary)'}}>비교 기업</span>
                      <select value={bioCompare} onChange={e=>setBioCompare(e.target.value)} style={{padding:'0.3rem 0.45rem', borderRadius:'6px', background:'#ffffff', color:'#374151', border:'1px solid rgba(15,23,42,0.2)', fontSize:'0.72rem'}}>
                        <option value="">선택 안 함</option>
                        {bioCategoryItems.filter(x=>x.ticker!==bioSelected).map(x=><option key={x.ticker} value={x.ticker}>{x.ticker} · {x.name}</option>)}
                      </select>
                    </div>
                    {(() => {
                      const cards = [bioProfile, bioCompareProfile].filter(Boolean);
                      if (!cards.length) return null;
                      return <div style={{display:'grid', gridTemplateColumns:`repeat(${cards.length}, minmax(0, 1fr))`, gap:'0.55rem', marginTop:'0.65rem'}}>{cards.map(profile => <div key={profile.ticker} style={{padding:'0.65rem', borderRadius:'8px', background:'rgba(37,99,235,.08)', border:'1px solid rgba(37,99,235,.18)'}}><div style={{fontWeight:900, color:'#2563eb'}}>{profile.ticker}</div><div style={{fontSize:'0.68rem', color:'var(--text-secondary)', marginTop:'0.25rem'}}>현재가 {fmtUsd(profile.company?.price)} · 시총 {fmtUsd(profile.company?.market_cap)}</div><div style={{fontSize:'0.72rem', marginTop:'0.35rem'}}>컨센서스 목표 <b>{fmtUsd(profile.consensus?.target_mean_price)}</b></div><div style={{fontSize:'0.72rem'}}>괴리 <b style={{color:(profile.consensus?.upside_pct ?? 0)>=0?'#047857':'#b91c1c'}}>{profile.consensus?.upside_pct == null ? '-' : fmtPctUs(profile.consensus.upside_pct)}</b> · 의견 {profile.consensus?.recommendation_key || '-'}</div><div style={{fontSize:'0.72rem'}}>최근 분기 현금 <b style={{color:'#b45309'}}>{fmtUsd(profile.liquidity?.cash_end)}</b> · 현금흐름 {fmtUsd(profile.liquidity?.operating_cf)}</div><div style={{fontSize:'0.7rem', color:'var(--text-secondary)'}}>기준 {profile.liquidity?.period || '-'} · 추정 런웨이 {profile.liquidity?.estimated_runway_months == null ? '-' : `${profile.liquidity.estimated_runway_months.toFixed(1)}개월`}</div><div style={{fontSize:'0.72rem'}}>파이프라인 {profile.pipeline?.length || 0}건 · 임상 {profile.clinical_trials?.length || 0}건</div></div>)}</div>;
                    })()}
                    {bioProfile?.investment_readiness && (() => {
                      const readiness = bioProfile.investment_readiness;
                      const statusMeta = {pass:{label:'확인',color:'#047857',bg:'rgba(5,150,105,.12)'},warn:{label:'주의',color:'#b45309',bg:'rgba(217,119,6,.12)'},missing:{label:'미확인',color:'#b91c1c',bg:'rgba(220,38,38,.12)'}};
                      const headlineColor = readiness.label === '판단 보류' || readiness.label === '자료 보완 필요' ? '#b91c1c' : readiness.label === '추가 검증 필요' ? '#b45309' : '#047857';
                      return <div style={{marginTop:'0.75rem', border:'1px solid rgba(37,99,235,.24)', borderRadius:'9px', overflow:'hidden'}}>
                        <div style={{padding:'0.75rem', background:'linear-gradient(90deg, rgba(30,64,175,.16), rgba(255,255,255,.3))', display:'flex', justifyContent:'space-between', gap:'0.65rem', flexWrap:'wrap', alignItems:'center'}}><div><div style={{fontSize:'0.88rem', fontWeight:900}}>투자판단 준비도 <span style={{color:headlineColor}}>{readiness.label}</span></div><div style={{fontSize:'0.68rem', color:'var(--text-secondary)', marginTop:'0.2rem'}}>{readiness.use_level} · {readiness.note}</div></div><div style={{fontSize:'1.25rem', fontWeight:900, color:headlineColor}}>{readiness.score}<span style={{fontSize:'0.68rem', color:'var(--text-secondary)'}}>/100</span></div></div>
                        {readiness.critical_missing?.length > 0 && <div style={{padding:'0.55rem 0.75rem', background:'rgba(127,29,29,.17)', color:'#b91c1c', fontSize:'0.72rem'}}>현재 이 화면만으로 투자판단 금지: {readiness.critical_missing.join(' · ')} 자료가 부족합니다.</div>}
                        <div style={{overflowX:'auto'}}><table style={{width:'100%', minWidth:'720px', borderCollapse:'collapse', fontSize:'0.71rem'}}><thead><tr style={{color:'var(--text-secondary)', background:'rgba(15,23,42,.025)'}}><th style={{padding:'0.48rem', textAlign:'left'}}>필수 확인 항목</th><th style={{padding:'0.48rem', textAlign:'left'}}>판정</th><th style={{padding:'0.48rem', textAlign:'left'}}>현재 데이터</th><th style={{padding:'0.48rem', textAlign:'left'}}>투자자가 알아야 할 점</th></tr></thead><tbody>{(readiness.checks || []).map(check => { const meta = statusMeta[check.status] || statusMeta.missing; return <tr key={check.key} style={{borderTop:'1px solid rgba(15,23,42,0.2)', verticalAlign:'top'}}><td style={{padding:'0.52rem', fontWeight:800}}>{check.label}</td><td style={{padding:'0.52rem'}}><span style={{display:'inline-block', padding:'0.1rem 0.35rem', borderRadius:'4px', color:meta.color, background:meta.bg, fontWeight:900}}>{meta.label}</span></td><td style={{padding:'0.52rem', color:'#374151'}}>{check.current}</td><td style={{padding:'0.52rem', color:'var(--text-secondary)'}}>{check.meaning}</td></tr>})}</tbody></table></div>
                      </div>;
                    })()}
                    {bioProfile?.biotech_checklist && <div style={{marginTop:'0.75rem', padding:'0.7rem', borderRadius:'8px', border:'1px solid rgba(217,119,6,.22)', background:'rgba(120,53,15,.12)'}}><div style={{fontSize:'0.82rem', fontWeight:900, color:'#b45309'}}>바이오 투자 체크리스트 · <span style={{color:'#92400e'}}>{bioProfile.biotech_checklist.grade} ({bioProfile.biotech_checklist.score}점)</span></div>{bioProfile.biotech_checklist.coverage_missing?.length>0 && <div style={{fontSize:'0.7rem', color:'#b91c1c', marginTop:'0.28rem'}}>등급 보류 항목: {bioProfile.biotech_checklist.coverage_missing.join(' · ')}</div>}<div style={{display:'flex', gap:'0.7rem', flexWrap:'wrap', fontSize:'0.72rem', marginTop:'0.4rem'}}><span>순현금 {fmtUsd(bioProfile.liquidity?.net_cash)}</span><span>총부채 {fmtUsd(bioProfile.liquidity?.total_debt)}</span><span>기관보유 {bioProfile.biotech_checklist.institutional_ownership_pct == null ? '-' : `${Number(bioProfile.biotech_checklist.institutional_ownership_pct).toFixed(1)}%`}</span><span>내부자 {bioProfile.biotech_checklist.insider_ownership_pct == null ? '-' : `${Number(bioProfile.biotech_checklist.insider_ownership_pct).toFixed(1)}%`}</span><span>공매도(Float) {bioProfile.biotech_checklist.short_pct_float == null ? '-' : `${Number(bioProfile.biotech_checklist.short_pct_float).toFixed(1)}%`}</span></div><div style={{fontSize:'0.7rem', color:'var(--text-secondary)', marginTop:'0.35rem'}}>규제 준비도 {bioProfile.biotech_checklist.regulatory_readiness_score}/90 · {bioProfile.biotech_checklist.regulatory_note}</div><div style={{fontSize:'0.7rem', color:'var(--text-secondary)', marginTop:'0.2rem'}}>파이프라인 단계: {Object.entries(bioProfile.biotech_checklist.pipeline_by_phase || {}).map(([phase,count])=>`${phase} ${count}`).join(' · ') || '-'} · 6개월 내 임상 촉매 {bioProfile.biotech_checklist.near_term_clinical_catalysts?.length || 0}건 · 최종 갱신 {bioProfile.biotech_checklist.data_updated_at || '-'}</div></div>}
                    {pipeline.length === 0 ? <div style={{padding:'1.2rem 0.2rem', color:'#b45309', fontSize:'0.78rem'}}>구조화된 후보물질이 아직 없습니다. 최신 10-K/10-Q의 파이프라인 문맥을 확인 중이며, 자동 추출 실패를 ‘파이프라인 없음’으로 표시하지 않습니다.</div> : (() => {
                      const phaseHelp = (phase) => /phase\s*3|phase\s*iii/i.test(phase || '') ? '후기 임상: 허가 신청 전 핵심 검증 단계' : /phase\s*2|phase\s*ii/i.test(phase || '') ? '중기 임상: 효능 신호와 용량을 확인하는 단계' : /phase\s*1|phase\s*i/i.test(phase || '') ? '초기 임상: 안전성 중심 검증 단계' : /approved|nda|bla/i.test(phase || '') ? '허가·상업화 단계' : '공시 원문에 기재된 개발 단계';
                      return <div style={{marginTop:'0.8rem'}}>
                        <div style={{fontSize:'0.86rem', fontWeight:900, color:'#047857'}}>파이프라인 표준 현황</div>
                        <div style={{fontSize:'0.7rem', color:'var(--text-secondary)', margin:'0.25rem 0 0.55rem'}}>SEC 후보물질을 우선하고, 없으면 스폰서가 확인된 ClinicalTrials.gov의 약물·바이오 중재를 사용합니다. 연결되지 않은 회사 단위 임상은 평가에서 제외합니다.</div>
                        <div style={{overflowX:'auto', border:'1px solid rgba(5,150,105,.2)', borderRadius:'8px'}}><table style={{width:'100%', minWidth:'760px', borderCollapse:'collapse', fontSize:'0.72rem'}}><thead><tr style={{background:'rgba(5,150,105,.1)', color:'#047857'}}><th style={{padding:'0.55rem', textAlign:'left'}}>후보물질</th><th style={{padding:'0.55rem', textAlign:'left'}}>대상 질환</th><th style={{padding:'0.55rem', textAlign:'left'}}>개발 단계</th><th style={{padding:'0.55rem', textAlign:'left'}}>연결된 임상시험</th><th style={{padding:'0.55rem', textAlign:'left'}}>주요 일정·상태</th><th style={{padding:'0.55rem', textAlign:'left'}}>읽는 법</th></tr></thead><tbody>{pipeline.map((asset, idx) => { const trial = (asset.linked_trials || [])[0]; return <tr key={`${asset.asset_name}-${idx}`} style={{borderTop:'1px solid rgba(15,23,42,0.2)', verticalAlign:'top'}}><td style={{padding:'0.6rem', fontWeight:900, color:'#374151'}}>{asset.asset_name}{asset.modality && <div style={{fontSize:'0.66rem', color:'#2563eb', marginTop:'0.18rem'}}>{asset.modality}</div>}<div style={{fontSize:'0.64rem', color:asset.source_type==='SEC filing'?'#2563eb':'#6d28d9', marginTop:'0.25rem'}}>{asset.source_url ? <a href={asset.source_url} target="_blank" rel="noreferrer" style={{color:'inherit'}}>출처: {asset.source_type || '원문'}</a> : `출처: ${asset.source_type || '미기재'}`}</div>{asset.ownership_status==='unverified_trial_intervention' && <div style={{fontSize:'0.62rem', color:'#b45309', marginTop:'0.15rem'}}>회사 소유 자산 여부 미검증</div>}</td><td style={{padding:'0.6rem'}}>{asset.indication || '-'}</td><td style={{padding:'0.6rem'}}><b style={{color:'#047857'}}>{asset.phase || '미기재'}</b><div style={{fontSize:'0.65rem', color:'var(--text-secondary)', marginTop:'0.2rem'}}>{phaseHelp(asset.phase)}</div></td><td style={{padding:'0.6rem'}}>{trial ? <><a href={trial.source_url} target="_blank" rel="noreferrer" style={{fontWeight:800, color:'#4f46e5'}}>{trial.nct_id}</a><div style={{fontSize:'0.65rem', color:'var(--text-secondary)', marginTop:'0.2rem'}}>{trial.match_basis}</div></> : <span style={{color:'#b45309'}}>직접 연결 확인 전</span>}</td><td style={{padding:'0.6rem'}}>{trial ? <><b>{trial.status || '-'}</b><div style={{fontSize:'0.66rem', color:'var(--text-secondary)', marginTop:'0.2rem'}}>주요 완료: {trial.primary_completion_date || '-'}</div><div style={{fontSize:'0.66rem', color:trial.has_results?'#047857':'var(--text-secondary)'}}>결과 {trial.has_results ? '공개됨' : '미공개'}</div></> : <span style={{color:'var(--text-secondary)'}}>연결 가능한 공개 임상 미확인</span>}</td><td style={{padding:'0.6rem', color:'var(--text-secondary)'}}>{trial ? '이 행의 임상 일정만 해당 후보물질의 촉매·평가에 반영됩니다.' : '후보물질 근거는 있으나 직접 연결할 임상 일정은 아직 확인되지 않았습니다.'}</td></tr>})}</tbody></table></div>
                        {(bioProfile?.unlinked_clinical_trials || []).length > 0 && <div style={{fontSize:'0.68rem', color:'var(--text-secondary)', marginTop:'0.45rem'}}>참고: 회사명으로 수집됐지만 후보물질과 직접 연결되지 않은 임상 {(bioProfile.unlinked_clinical_trials || []).length}건은 숨김 처리했으며, 등급·일정·점수에는 반영하지 않습니다.</div>}
                      </div>;
                    })()}
                    {(bioProfile?.fda_labels || []).length > 0 && <div style={{marginTop:'0.8rem'}}><div style={{fontSize:'0.82rem', fontWeight:900, color:'#2563eb', marginBottom:'0.35rem'}}>FDA 승인 약품·라벨 · openFDA</div>{bioProfile.fda_labels.slice(0, 10).map((label, idx)=><div key={`${label.brand_name}-${idx}`} style={{padding:'0.5rem 0', borderTop:'1px solid rgba(15,23,42,0.2)', fontSize:'0.72rem'}}><a href={label.source_url} target="_blank" rel="noreferrer" style={{fontWeight:800, color:'#2563eb'}}>{label.brand_name || label.generic_name || 'FDA 라벨'}</a>{label.boxed_warning ? <span style={{marginLeft:'0.4rem', color:'#b91c1c'}}>박스경고</span> : null}<div style={{color:'var(--text-secondary)', marginTop:'0.15rem'}}>라벨 기준일 {label.effective_time || '-'} · {(label.indications || '').slice(0, 320) || '적응증 미기재'}</div></div>)}</div>}
                    {(bioProfile?.news || []).length > 0 && <div style={{marginTop:'0.8rem'}}><div style={{fontSize:'0.82rem', fontWeight:900, color:'#b45309', marginBottom:'0.35rem'}}>최근 뉴스 · 자동 수집</div>{bioProfile.news.slice(0, 10).map((news, idx)=><div key={`${news.url || news.title}-${idx}`} style={{padding:'0.48rem 0', borderTop:'1px solid rgba(15,23,42,0.2)', fontSize:'0.72rem'}}>{news.url ? <a href={news.url} target="_blank" rel="noreferrer" style={{color:'#a16207'}}>{news.title}</a> : <span>{news.title}</span>}<span style={{color:'var(--text-secondary)', marginLeft:'0.4rem'}}>{news.publisher || '-'} · {String(news.published_at || '').slice(0, 10)}</span></div>)}</div>}
                    {bioPipeline?.source_excerpt && <div style={{marginTop:'0.8rem', fontSize:'0.68rem', color:'var(--text-secondary)', lineHeight:1.55}}>SEC 파이프라인 원문 발췌: {bioPipeline.source_excerpt.slice(0, 1200)}</div>}
                  </>;
                })()}
              </div>
            </div>
          </div>
        ) : usMainTab === 'insight' ? (
          <USInsightView />
        ) : usMainTab === 'screener' ? (
          <div className="glass-panel fade-in" style={{padding:'1rem'}}>
            <div style={{display:'flex', justifyContent:'space-between', alignItems:'center', flexWrap:'wrap', gap:'0.6rem', marginBottom:'0.9rem'}}>
              <div>
                <div style={{fontSize:'1.05rem', fontWeight:900, color:'#2563eb'}}>🔍 미국 주식 조건검색 스크리너</div>
                <div style={{fontSize:'0.74rem', color:'var(--text-secondary)', marginTop:'0.2rem'}}>주도주 추세, 그레이엄 가치주, 고성장주 프리셋 조건으로 미국 종목을 실시간 발굴합니다.</div>
              </div>
              <div style={{fontSize:'0.74rem', color:'var(--text-secondary)'}}>{screenerList.length}종목 검색됨</div>
            </div>

            <div style={{display:'flex', gap:'0.45rem', marginBottom:'0.9rem', flexWrap:'wrap'}}>
              {[
                ['trend_leaders', '🚀 주도주 추세 (RS>0 & 200MA상회)'],
                ['graham_bargains', '🏛️ 그레이엄 가치주 (안전마진 15%+)'],
                ['high_growth', '⚡ 고성장주 (매출 성장률 15%+)'],
              ].map(([pKey, pLabel]) => (
                <button key={pKey} onClick={() => { setUsScreenerPreset(pKey); loadScreener(pKey); }}
                  style={{
                    padding:'0.4rem 0.85rem', borderRadius:'8px', fontSize:'0.78rem', fontWeight:700, cursor:'pointer',
                    background: usScreenerPreset === pKey ? 'rgba(37,99,235,0.22)' : 'rgba(15,23,42,0.04)',
                    color: usScreenerPreset === pKey ? '#2563eb' : 'var(--text-secondary)',
                    border: usScreenerPreset === pKey ? '1px solid rgba(37,99,235,0.4)' : '1px solid rgba(15,23,42,0.08)'
                  }}>
                  {pLabel}
                </button>
              ))}
            </div>

            <div style={{overflowX:'auto'}}>
              <table style={{width:'100%', borderCollapse:'collapse', minWidth:'780px', fontSize:'0.8rem'}}>
                <thead>
                  <tr style={{borderBottom:'1px solid var(--glass-border)', color:'var(--text-secondary)', fontSize:'0.74rem'}}>
                    <th style={{textAlign:'left', padding:'0.5rem'}}>티커</th>
                    <th style={{textAlign:'left', padding:'0.5rem'}}>종목명</th>
                    <th style={{textAlign:'right', padding:'0.5rem'}}>현재가</th>
                    <th style={{textAlign:'right', padding:'0.5rem'}}>시가총액</th>
                    <th style={{textAlign:'right', padding:'0.5rem'}}>PER</th>
                    <th style={{textAlign:'right', padding:'0.5rem'}}>PBR</th>
                    <th style={{textAlign:'right', padding:'0.5rem'}}>OPM</th>
                    <th style={{textAlign:'right', padding:'0.5rem'}}>조건지표</th>
                    <th style={{textAlign:'center', padding:'0.5rem'}}>선택</th>
                  </tr>
                </thead>
                <tbody>
                  {screenerList.length === 0 ? (
                    <tr><td colSpan={10} style={{textAlign:'center', padding:'1.5rem', color:'var(--text-secondary)'}}>검색 결과가 없거나 조건 연산 중입니다.</td></tr>
                  ) : screenerList.map((r) => {
                    const ac = r.system_action || (r.rs_score > 5 && r.above_200ma ? 'BUY' : r.rs_score > 0 && r.above_200ma ? 'HOLD' : 'WATCH');
                    const acColor = ac === 'BUY' ? '#15803d' : ac === 'HOLD' ? '#2563eb' : ac === 'SELL' ? '#dc2626' : '#b45309';
                    const acBg = ac === 'BUY' ? 'rgba(22,163,74,0.12)' : ac === 'HOLD' ? 'rgba(37,99,235,0.12)' : ac === 'SELL' ? 'rgba(220,38,38,0.12)' : 'rgba(217,119,6,0.12)';
                    return (
                      <tr key={r.ticker} style={{borderBottom:'1px solid rgba(15,23,42,0.2)'}}>
                        <td style={{padding:'0.5rem', fontWeight:900, color:'#0891b2'}}>{r.ticker}</td>
                        <td style={{padding:'0.5rem', fontWeight:600}}>{r.name || r.ticker}</td>
                        <td style={{padding:'0.5rem', textAlign:'center'}}>
                          <span style={{fontSize:'0.65rem', fontWeight:800, padding:'0.1rem 0.4rem', borderRadius:'4px', background:acBg, color:acColor, border:`1px solid ${acColor}44`}}>{ac}</span>
                        </td>
                        <td style={{padding:'0.5rem', textAlign:'right', fontWeight:700}}>{fmtUsd(r.price)}</td>
                        <td style={{padding:'0.5rem', textAlign:'right', color:'var(--text-secondary)'}}>{fmtUsd(r.market_cap)}</td>
                        <td style={{padding:'0.5rem', textAlign:'right'}}>{r.per != null ? Number(r.per).toFixed(1) : '-'}</td>
                        <td style={{padding:'0.5rem', textAlign:'right', color:'#b45309'}}>{r.opm != null ? `${Number(r.opm).toFixed(1)}%` : (r.op_margin != null ? `${Number(r.op_margin).toFixed(1)}%` : '-')}</td>
                        <td style={{padding:'0.5rem', textAlign:'right', fontWeight:700, color: (r.rs_score ?? 0) >= 0 ? '#2563eb' : '#dc2626'}}>
                          {r.rs_score != null ? `${r.rs_score >= 0 ? '+' : ''}${Number(r.rs_score).toFixed(1)}` : '-'}
                        </td>
                        <td style={{padding:'0.5rem', textAlign:'right', fontWeight:800, color: (r.return_3m ?? r.growth ?? 0) >= 0 ? '#15803d' : '#dc2626'}}>
                          {r.return_3m != null ? `${r.return_3m >= 0 ? '+' : ''}${Number(r.return_3m).toFixed(1)}%`
                            : r.growth != null ? `${r.growth >= 0 ? '+' : ''}${Number(r.growth).toFixed(1)}%` : '-'}
                        </td>
                        <td style={{padding:'0.5rem', textAlign:'center'}}>
                          <button onClick={() => { setSelected(r.ticker); setSelectedQuery(`${r.ticker} · ${r.name || r.ticker}`); setUsMainTab('stocks'); }}
                            style={{padding:'0.2rem 0.65rem', borderRadius:'6px', border:'1px solid rgba(37,99,235,0.3)', background:'rgba(37,99,235,0.12)', color:'#2563eb', cursor:'pointer', fontSize:'0.72rem', fontWeight:700}}>
                            상세보기 ➔
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        ) : (
          <>
        <div className="glass-panel" style={{padding:'0.75rem', overflowX:'auto'}}>
          <div style={{fontSize:'0.86rem', fontWeight:700, marginBottom:'0.45rem'}}>미국 지수 (NASDAQ / S&P500)</div>
          <table style={{width:'100%', borderCollapse:'collapse', minWidth:'640px'}}>
            <thead>
              <tr style={{borderBottom:'1px solid var(--glass-border)', color:'var(--text-secondary)', fontSize:'0.74rem'}}>
                <th style={{textAlign:'left', padding:'0.45rem'}}>지수</th>
                <th style={{textAlign:'right', padding:'0.45rem'}}>현재가</th>
                <th style={{textAlign:'right', padding:'0.45rem'}}>변동률</th>
                <th style={{textAlign:'left', padding:'0.45rem'}}>기준일</th>
              </tr>
            </thead>
            <tbody>
              {indices.map((r) => (
                <tr key={r.symbol} style={{borderBottom:'1px solid rgba(15,23,42,0.2)'}}>
                  <td style={{padding:'0.45rem', fontWeight:700}}>{r.name}</td>
                  <td style={{padding:'0.45rem', textAlign:'right'}}>{r.close != null ? Number(r.close).toLocaleString('en-US', {maximumFractionDigits:2}) : '-'}</td>
                  <td style={{padding:'0.45rem', textAlign:'right', color:(r.change_pct||0)>=0?'#15803d':'#dc2626'}}>
                    {r.change_pct != null ? `${r.change_pct >= 0 ? '+' : ''}${Number(r.change_pct).toFixed(2)}%` : '-'}
                  </td>
                  <td style={{padding:'0.45rem'}}>{r.as_of || '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="glass-panel" style={{padding:'1rem', display:'grid', gridTemplateColumns:isMobile?'1fr':'minmax(260px, 1.2fr) minmax(320px, 2fr)', gap:'0.8rem', alignItems:'center'}}>
          <div style={{display:'flex', gap:'0.45rem', flexWrap:'wrap'}}>
            {[
              ['all', '전체'],
              ['S&P500', 'S&P500'],
              ['NASDAQ', 'Nasdaq'],
            ].map(([key, label]) => (
              <button key={key} onClick={()=>setMarket(key)} className="nav-item" style={{
                padding:'0.42rem 0.8rem',
                background:market===key?'rgba(37,99,235,0.18)':'rgba(15,23,42,0.04)',
                color:market===key?'#2563eb':'var(--text-secondary)'
              }}>{label}</button>
            ))}
          </div>
          <div style={{position:'relative'}}>
            <div style={{fontSize:'0.68rem', color:'var(--text-secondary)', marginBottom:'0.25rem'}}>종목명/티커 검색</div>
	            <input
	              value={selectedQuery}
	              onChange={(e)=>{ setSelectedQuery(e.target.value); setShowUsPicker(true); }}
              onFocus={()=>setShowUsPicker(true)}
              placeholder="예: NVIDIA, NVDA, Microsoft"
              style={{width:'100%', padding:'0.65rem 0.8rem', borderRadius:'10px', background:'rgba(15,23,42,0.07)', border:'1px solid var(--glass-border)', color:'var(--text-primary)', fontSize:'0.9rem', fontWeight:600}}
            />
            {showUsPicker && pickerMatches.length > 0 && (
              <div style={{position:'absolute', left:0, right:0, top:'100%', marginTop:'5px', maxHeight:'320px', overflowY:'auto', zIndex:60, background:'rgba(255,255,255,0.98)', border:'1px solid var(--glass-border)', borderRadius:'12px', boxShadow:'0 18px 44px rgba(0,0,0,0.48)'}}>
                {pickerMatches.map((item) => (
                  <div key={item.ticker} onClick={()=>chooseUsTicker(item)}
                    style={{padding:'0.7rem 0.85rem', cursor:'pointer', display:'grid', gridTemplateColumns:'86px 1fr auto', gap:'0.7rem', alignItems:'center', borderBottom:'1px solid rgba(15,23,42,0.2)'}}
                    onMouseEnter={e=>e.currentTarget.style.background='rgba(37,99,235,0.1)'}
                    onMouseLeave={e=>e.currentTarget.style.background='transparent'}>
                    <span style={{fontWeight:800, color:'#0891b2'}}>{item.ticker}</span>
                    <span style={{fontSize:'0.84rem'}}>{item.name}</span>
                    <span style={{fontSize:'0.7rem', color:'var(--text-secondary)'}}>{item.market}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {noMatchFallback && (
          <div className="glass-panel" style={{padding:'0.55rem 0.75rem', color:'#b45309', fontSize:'0.78rem'}}>
            검색 결과가 없어 전체 목록으로 표시했습니다.
          </div>
        )}

        <div className="glass-panel" style={{padding:'0.9rem'}}>
          <div style={{display:'flex', justifyContent:'space-between', alignItems:'center', gap:'0.6rem', marginBottom:'0.7rem'}}>
            <div>
              <div style={{fontSize:'0.9rem', fontWeight:800}}>빠른 선택</div>
              <div style={{fontSize:'0.7rem', color:'var(--text-secondary)'}}>시가총액 상위 종목을 카드로 표시합니다. 더 많은 종목은 위 검색창에서 찾으세요.</div>
            </div>
            <div style={{fontSize:'0.72rem', color:'var(--text-secondary)'}}>{list.length}종목</div>
          </div>
          <div style={{display:'grid', gridTemplateColumns:'repeat(auto-fill, minmax(190px, 1fr))', gap:'0.65rem'}}>
            {(list.slice(0, 12)).map((r) => {
              const actionColor = r.system_action === 'BUY' ? '#15803d'
                : r.system_action === 'HOLD' ? '#2563eb'
                : r.system_action === 'SELL' ? '#dc2626'
                : r.system_action === 'WATCH' ? '#b45309' : 'rgba(15,23,42,0.3)';
              const actionBg = r.system_action === 'BUY' ? 'rgba(22,163,74,0.12)'
                : r.system_action === 'HOLD' ? 'rgba(37,99,235,0.12)'
                : r.system_action === 'SELL' ? 'rgba(220,38,38,0.12)'
                : r.system_action === 'WATCH' ? 'rgba(217,119,6,0.12)' : 'rgba(15,23,42,0.05)';
              return (
                <button key={r.ticker} onClick={()=>chooseUsTicker(r)}
                  style={{
                    textAlign:'left', padding:'0.85rem', borderRadius:'14px',
                    border:selected===r.ticker?'1px solid rgba(37,99,235,0.75)':'1px solid rgba(15,23,42,0.1)',
                    background:selected===r.ticker?'linear-gradient(135deg, rgba(37,99,235,0.18), rgba(37,99,235,0.08))':'rgba(15,23,42,0.035)',
                    color:'var(--text-primary)', cursor:'pointer'
                  }}>
                  <div style={{display:'flex', justifyContent:'space-between', gap:'0.4rem', alignItems:'center'}}>
                    <span style={{fontSize:'1rem', fontWeight:900, color:'#0891b2'}}>{r.ticker}</span>
                    <div style={{display:'flex', gap:'0.3rem', alignItems:'center'}}>
                      {r.system_action && (
                        <span style={{
                          fontSize:'0.58rem', fontWeight:800, padding:'0.08rem 0.35rem',
                          borderRadius:'4px', background:actionBg, color:actionColor,
                          border:`1px solid ${actionColor}44`, letterSpacing:'0.03em'
                        }}>{r.system_action}</span>
                      )}
                      <span style={{fontSize:'0.66rem', color:'var(--text-secondary)'}}>#{r.market_cap_rank ?? '-'}</span>
                    </div>
                  </div>
                  <div style={{fontSize:'0.78rem', color:'#374151', marginTop:'0.25rem', whiteSpace:'nowrap', overflow:'hidden', textOverflow:'ellipsis'}}>{r.name}</div>
                  <div style={{display:'flex', justifyContent:'space-between', marginTop:'0.55rem', alignItems:'center', fontSize:'0.68rem'}}>
                    <span style={{color:'var(--text-secondary)'}}>{r.market}</span>
                    <span style={{color: r.return_3m == null ? 'var(--text-secondary)' : r.return_3m >= 0 ? '#15803d' : '#dc2626', fontWeight:700}}>
                      {r.return_3m != null ? `${r.return_3m >= 0 ? '+' : ''}${r.return_3m.toFixed(1)}%` : fmtUsd(r.market_cap)}
                    </span>
                  </div>
                </button>
              );
            })}
          </div>
        </div>

        <div className="glass-panel" style={{padding:'1rem', overflow:'hidden', background:'linear-gradient(135deg, rgba(14,165,233,0.12), rgba(13,148,136,0.08), rgba(15,23,42,0.025))'}}>
          <div style={{display:'grid', gridTemplateColumns:isMobile?'1fr':'1.1fr 0.9fr', gap:'1rem', alignItems:'start', marginBottom:'0.8rem'}}>
            <div>
              <div style={{display:'flex', gap:'0.55rem', alignItems:'center', flexWrap:'wrap'}}>
                <span style={{fontSize:'1.7rem', fontWeight:900, letterSpacing:'-0.04em'}}>{selected}</span>
                <span style={{fontSize:'0.72rem', color:'#0891b2', padding:'0.18rem 0.55rem', borderRadius:'999px', background:'rgba(103,232,249,0.12)', border:'1px solid rgba(103,232,249,0.22)'}}>{chosen.market || chosen.index_name || 'US'}</span>
                {chosen.next_earnings_date && (
                  <span style={{
                    fontSize:'0.72rem', fontWeight:800, padding:'0.18rem 0.6rem', borderRadius:'999px',
                    background: chosen.earnings_d_day != null && chosen.earnings_d_day <= 7 ? 'rgba(220,38,38,0.2)' : 'rgba(37,99,235,0.18)',
                    color: chosen.earnings_d_day != null && chosen.earnings_d_day <= 7 ? '#dc2626' : '#2563eb',
                    border: `1px solid ${chosen.earnings_d_day != null && chosen.earnings_d_day <= 7 ? 'rgba(220,38,38,0.4)' : 'rgba(37,99,235,0.3)'}`
                  }}>
                    📅 실적발표 {chosen.next_earnings_date} (D-{chosen.earnings_d_day != null ? chosen.earnings_d_day : '?'})
                  </span>
                )}
                {loadingUs && <span style={{fontSize:'0.72rem', color:'#b45309'}}>데이터 갱신 중</span>}
              </div>
              <div style={{fontSize:'1rem', fontWeight:700, marginTop:'0.25rem'}}>{chosen.name || selected}</div>
              <div style={{fontSize:'0.78rem', color:'var(--text-secondary)', marginTop:'0.2rem'}}>{chosen.sector || '-'} {chosen.industry ? `· ${chosen.industry}` : ''}</div>
	              <div style={{marginTop:'0.45rem', display:'inline-flex', alignItems:'center', gap:'0.35rem', padding:'0.22rem 0.5rem', borderRadius:999, fontSize:'0.67rem', border:`1px solid ${usKiwoomRealtime?.connected ? 'rgba(5,150,105,0.35)' : 'rgba(100,116,139,0.25)'}`, color:usKiwoomRealtime?.connected ? '#047857' : '#334155', background:usKiwoomRealtime?.connected ? 'rgba(5,150,105,0.08)' : 'rgba(100,116,139,0.06)'}}>
	                키움 미국 실시간 {usKiwoomRealtime?.connected ? `연결 · ${usKiwoomRealtime.quote?.updated_at || ''}` : '미연결'}
	              </div>
            </div>
            <div style={{textAlign:isMobile?'left':'right'}}>
              <div style={{fontSize:'2rem', fontWeight:900, color:'#374151'}}>{fmtUsd(price)}</div>
              <div style={{fontSize:'0.95rem', fontWeight:800, color: chg >= 0 ? '#15803d' : '#dc2626'}}>{fmtPctUs(chg)}</div>
              <div style={{fontSize:'0.7rem', color:'var(--text-secondary)', marginTop:'0.2rem'}}>기준일 {chosen.as_of || '-'}</div>
              {/* 52주 위치 게이지 바 */}
              {(() => {
                const h52 = chosen.fifty_two_week_high || chosen.high_52w;
                const l52 = chosen.fifty_two_week_low || chosen.low_52w;
                if (!h52 || !l52 || !price || h52 <= l52) return null;
                const pct = Math.max(0, Math.min(100, (price - l52) / (h52 - l52) * 100));
                const barColor = pct >= 70 ? '#15803d' : pct >= 40 ? '#2563eb' : '#dc2626';
                return (
                  <div style={{marginTop:'0.5rem'}}>
                    <div style={{display:'flex', justifyContent:'space-between', fontSize:'0.62rem', color:'var(--text-secondary)', marginBottom:'0.18rem'}}>
                      <span>52W Low ${Number(l52).toFixed(0)}</span>
                      <span style={{fontWeight:700, color:barColor}}>{pct.toFixed(0)}%</span>
                      <span>High ${Number(h52).toFixed(0)}</span>
                    </div>
                    <div style={{height:'5px', borderRadius:'4px', background:'rgba(15,23,42,0.1)', overflow:'hidden', position:'relative'}}>
                      <div style={{position:'absolute', left:0, top:0, height:'100%', width:`${pct}%`, background:`linear-gradient(90deg, rgba(15,23,42,0.15), ${barColor})`, borderRadius:'4px', transition:'width 0.5s ease'}} />
                      <div style={{position:'absolute', left:`${pct}%`, top:'-2px', width:'9px', height:'9px', background:barColor, borderRadius:'50%', transform:'translateX(-50%)', boxShadow:`0 0 6px ${barColor}`}} />
                    </div>
                  </div>
                );
              })()}
              {/* 퀀트 종합 점수 */}
              {chosen.total_score != null && (
                <div style={{marginTop:'0.45rem', display:'flex', justifyContent: isMobile ? 'flex-start' : 'flex-end', alignItems:'center', gap:'0.4rem'}}>
                  <span style={{fontSize:'0.62rem', color:'var(--text-secondary)'}}>Quant Score</span>
                  <span style={{
                    fontSize:'0.78rem', fontWeight:900, padding:'0.1rem 0.5rem', borderRadius:'6px',
                    background: chosen.total_score >= 70 ? 'rgba(22,163,74,0.15)' : chosen.total_score >= 50 ? 'rgba(37,99,235,0.15)' : 'rgba(220,38,38,0.15)',
                    color: chosen.total_score >= 70 ? '#15803d' : chosen.total_score >= 50 ? '#2563eb' : '#dc2626',
                    border: `1px solid ${chosen.total_score >= 70 ? 'rgba(22,163,74,0.3)' : chosen.total_score >= 50 ? 'rgba(37,99,235,0.3)' : 'rgba(220,38,38,0.3)'}`
                  }}>{Number(chosen.total_score).toFixed(1)}</span>
                </div>
              )}
              <div style={{marginTop:'0.65rem', display:'flex', justifyContent:isMobile?'flex-start':'flex-end', gap:'0.4rem', flexWrap:'wrap'}}>
                <button
                  disabled={usPaperBusy}
                  onClick={() => executeUsPaper('buy')}
                  style={{
                    padding:'0.34rem 0.75rem', borderRadius:'7px', cursor:usPaperBusy?'wait':'pointer',
                    border:'1px solid rgba(22,163,74,0.38)', background:'rgba(22,163,74,0.14)',
                    color:'#15803d', fontSize:'0.72rem', fontWeight:800, opacity:usPaperBusy?0.6:1
                  }}
                >$10,000 가상매수</button>
                <button
                  disabled={usPaperBusy || !selectedUsPosition}
                  onClick={() => executeUsPaper('sell')}
                  style={{
                    padding:'0.34rem 0.75rem', borderRadius:'7px', cursor:(usPaperBusy || !selectedUsPosition)?'not-allowed':'pointer',
                    border:'1px solid rgba(220,38,38,0.35)', background:'rgba(220,38,38,0.12)',
                    color:'#dc2626', fontSize:'0.72rem', fontWeight:800, opacity:(usPaperBusy || !selectedUsPosition)?0.45:1
                  }}
                >보유 전량 가상매도</button>
              </div>
              {selectedUsPosition && (
                <div style={{marginTop:'0.4rem', fontSize:'0.7rem', color:'#2563eb'}}>
                  보유 {selectedUsPosition.qty.toLocaleString('en-US')}주 · 평균 ${Number(selectedUsPosition.avg_price).toFixed(2)} · 평가손익 {fmtUsd(selectedUsPosition.unrealized_pnl_usd)} ({fmtPctUs(selectedUsPosition.unrealized_pct)})
                </div>
              )}
              {usPaperMsg && (
                <div style={{marginTop:'0.4rem', fontSize:'0.7rem', color:usPaperMsg.includes('완료')?'#15803d':'#b45309'}}>
                  {usPaperMsg}
                </div>
              )}
            </div>
          </div>
          <div style={{
            display:'grid',
            gridTemplateColumns:'repeat(auto-fit, minmax(180px, 1fr))',
            gap:'0.55rem',
            marginBottom:'0.75rem'
          }}>
            {[
              { label:'매출액', value:fmtUsd(chosen.annual_revenue), sub:'연간 기준', color:'#374151' },
              { label:'영업이익', value:fmtUsd(chosen.annual_operating_income), sub:'연간 기준', color:'#374151' },
              { label:'순이익', value:fmtUsd(chosen.annual_net_income), sub:'연간 기준', color:'#374151' },
              { label:'OPM', value:fmtPctUs(chosen.opm), sub:'영업이익률', color:'#b45309' },
              { label:'PBR', value:chosen.pbr != null ? Number(chosen.pbr).toFixed(2) : '-', sub:'DB(price×EPS/BPS)', color:'#6d28d9' },
              { label:'PER (TTM)', value:chosen.per != null ? Number(chosen.per).toFixed(2) : '-', sub:'DB(price×EPS/BPS)', color:'#7c3aed' },
              { label:'EPS', value:chosen.eps != null ? Number(chosen.eps).toFixed(2) : '-', sub:'TTM 기준', color:'#047857' },
              { label:'BPS', value:chosen.bps != null ? Number(chosen.bps).toFixed(2) : '-', sub:'최근 연간', color:'#2563eb' },
              { label:'ROE', value:fmtPctUs(chosen.roe), sub:'자기자본이익률', color:'#b45309' },
              { label:'ROA', value:fmtPctUs(chosen.roa), sub:'총자산이익률', color:'#2563eb' },
              { label:'3M 수익률', value:chosen.return_3m != null ? `${chosen.return_3m >= 0 ? '+' : ''}${Number(chosen.return_3m).toFixed(2)}%` : (chosen.revenue_growth != null ? `${chosen.revenue_growth >= 0 ? '+' : ''}${Number(chosen.revenue_growth).toFixed(1)}%` : '-'), sub:'최근 3개월', color: (chosen.return_3m ?? 0) >= 0 ? '#15803d' : '#dc2626' },
              { label:'RS 상대강도', value:chosen.rs_score != null ? `${chosen.rs_score >= 0 ? '+' : ''}${Number(chosen.rs_score).toFixed(1)}%p` : '-', sub:'vs S&P500 3M', color: (chosen.rs_score ?? 0) >= 0 ? '#2563eb' : '#dc2626' },
            ].map((c, i) => (
              <div key={i} style={{
                padding:'0.7rem 0.9rem',
                borderRadius:'10px',
                border:'1px solid rgba(37,99,235,0.22)',
                background:'rgba(255,255,255,0.55)'
              }}>
                <div style={{fontSize:'0.74rem', color:'#4f46e5', marginBottom:'0.24rem'}}>{c.label}</div>
                <div style={{fontSize:'1.05rem', fontWeight:800, color:c.color}}>{c.value}</div>
                <div style={{fontSize:'0.68rem', color:'var(--text-secondary)', marginTop:'0.16rem'}}>{c.sub}</div>
	              </div>
	            ))}
	          </div>
        </div>

        <div className="glass-panel" style={{padding:'0.85rem', border:'1px solid rgba(37,99,235,0.22)', background:'rgba(255,255,255,0.72)'}}>
          <div style={{display:'flex', justifyContent:'space-between', gap:'0.6rem', alignItems:'center', flexWrap:'wrap', marginBottom:'0.65rem'}}>
            <div>
              <div style={{fontSize:'0.9rem', fontWeight:900, color:'#2563eb'}}>🇺🇸 미국 가상매매</div>
              <div style={{fontSize:'0.7rem', color:'var(--text-secondary)', marginTop:'0.15rem'}}>국내 가상매매와 분리된 USD 장부입니다. 미국 후보 검증용으로 사용합니다.</div>
            </div>
            <div style={{display:'flex', gap:'0.6rem', flexWrap:'wrap', fontSize:'0.75rem'}}>
              <span>현금 <b style={{color:'#374151'}}>{fmtUsd(usPaper?.cash_usd)}</b></span>
              <span>평가 <b style={{color:'#374151'}}>{fmtUsd(usPaper?.summary?.total_eval_usd)}</b></span>
              <span>총자산 <b style={{color:'#15803d'}}>{fmtUsd(usPaper?.summary?.equity_usd)}</b></span>
              <span>손익 <b style={{color:(usPaper?.summary?.unrealized_pnl_usd || 0) >= 0 ? '#15803d' : '#dc2626'}}>{fmtUsd(usPaper?.summary?.unrealized_pnl_usd)}</b></span>
            </div>
          </div>
          {(usPaper?.positions || []).length === 0 ? (
            <div style={{padding:'0.7rem', color:'var(--text-secondary)', fontSize:'0.76rem', border:'1px dashed rgba(15,23,42,0.2)', borderRadius:'8px'}}>
              현재 미국 가상 보유종목이 없습니다. 위 상세 종목에서 `$10,000 가상매수`로 검증 포지션을 만들 수 있습니다.
            </div>
          ) : (
            <div style={{overflowX:'auto'}}>
              <table style={{width:'100%', minWidth:'760px', borderCollapse:'collapse', fontSize:'0.78rem'}}>
                <thead>
                  <tr style={{borderBottom:'1px solid var(--glass-border)', color:'var(--text-secondary)', fontSize:'0.7rem'}}>
                    <th style={{textAlign:'left', padding:'0.45rem'}}>티커</th>
                    <th style={{textAlign:'left', padding:'0.45rem'}}>종목명</th>
                    <th style={{textAlign:'right', padding:'0.45rem'}}>수량</th>
                    <th style={{textAlign:'right', padding:'0.45rem'}}>평균가</th>
                    <th style={{textAlign:'right', padding:'0.45rem'}}>현재가</th>
                    <th style={{textAlign:'right', padding:'0.45rem'}}>평가액</th>
                    <th style={{textAlign:'right', padding:'0.45rem'}}>손익</th>
                    <th style={{textAlign:'right', padding:'0.45rem'}}>기준일</th>
                  </tr>
                </thead>
                <tbody>
                  {(usPaper?.positions || []).map(p => (
                    <tr key={p.ticker} onClick={() => { setSelected(p.ticker); setSelectedQuery(`${p.ticker} · ${p.name || p.ticker}`); }}
                      style={{borderBottom:'1px solid rgba(15,23,42,0.2)', cursor:'pointer'}}>
                      <td style={{padding:'0.45rem', fontWeight:900, color:'#0891b2'}}>{p.ticker}</td>
                      <td style={{padding:'0.45rem'}}>{p.name}</td>
                      <td style={{padding:'0.45rem', textAlign:'right'}}>{Number(p.qty || 0).toLocaleString('en-US')}</td>
                      <td style={{padding:'0.45rem', textAlign:'right'}}>{fmtUsd(p.avg_price)}</td>
                      <td style={{padding:'0.45rem', textAlign:'right'}}>{fmtUsd(p.current_price)}</td>
                      <td style={{padding:'0.45rem', textAlign:'right'}}>{fmtUsd(p.market_value_usd)}</td>
                      <td style={{padding:'0.45rem', textAlign:'right', fontWeight:800, color:(p.unrealized_pnl_usd || 0) >= 0 ? '#15803d' : '#dc2626'}}>
                        {fmtUsd(p.unrealized_pnl_usd)} · {fmtPctUs(p.unrealized_pct)}
                      </td>
                      <td style={{padding:'0.45rem', textAlign:'right', color:'var(--text-secondary)'}}>{p.price_as_of || '-'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* ── 🎯 미국 종목 매매 판단 & 시그널 보드 ─────────────────────────── */}
        <div className="glass-panel" style={{padding:'0.9rem', background:'linear-gradient(135deg, rgba(5,150,105,0.09), rgba(37,99,235,0.07), rgba(255,255,255,0.6))', border:'1px solid rgba(5,150,105,0.25)'}}>
          <div style={{display:'flex', justifyContent:'space-between', alignItems:'center', flexWrap:'wrap', gap:'0.5rem', marginBottom:'0.75rem'}}>
            <div style={{display:'flex', alignItems:'center', gap:'0.55rem'}}>
              <span style={{fontSize:'0.95rem', fontWeight:900, color:'#047857'}}>🎯 매매 판단 & 시그널 보드</span>
              <span style={{fontSize:'0.7rem', color:'var(--text-secondary)'}}>System Decision & Trading Signals</span>
            </div>
            {chosen.system_label && (
              <span style={{
                fontSize:'0.82rem', fontWeight:800, padding:'0.28rem 0.75rem', borderRadius:'999px',
                background: chosen.system_action?.startsWith('BUY') ? 'rgba(22,163,74,0.2)' : chosen.system_action==='WATCH' ? 'rgba(217,119,6,0.2)' : 'rgba(220,38,38,0.2)',
                color: chosen.system_action?.startsWith('BUY') ? '#15803d' : chosen.system_action==='WATCH' ? '#b45309' : '#dc2626',
                border: `1px solid ${chosen.system_action?.startsWith('BUY') ? 'rgba(22,163,74,0.4)' : chosen.system_action==='WATCH' ? 'rgba(217,119,6,0.4)' : 'rgba(220,38,38,0.4)'}`
              }}>
                {chosen.system_label}
              </span>
            )}
          </div>

          {chosen.system_desc && (
            <div style={{fontSize:'0.78rem', color:'#1e293b', marginBottom:'0.85rem', padding:'0.5rem 0.75rem', background:'rgba(255,255,255,0.5)', borderRadius:'8px', borderLeft:'3px solid #047857'}}>
              💡 <b>매매 가이던스:</b> {chosen.system_desc}
            </div>
          )}

          <div style={{display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(190px, 1fr))', gap:'0.6rem'}}>
            {/* 1. 기계적 손절가 카드 */}
            <div style={{padding:'0.75rem', borderRadius:'10px', background:'rgba(255,255,255,0.7)', border:'1px solid rgba(220,38,38,0.25)'}}>
              <div style={{fontSize:'0.72rem', color:'#b91c1c', fontWeight:700, marginBottom:'0.2rem'}}>🛑 기계적 권장 손절가 (2×ATR)</div>
              <div style={{fontSize:'1.15rem', fontWeight:900, color:'#dc2626'}}>
                {chosen.atr_stop_loss != null ? `$${Number(chosen.atr_stop_loss).toFixed(2)}` : '-'}
              </div>
              <div style={{fontSize:'0.68rem', color:'var(--text-secondary)', marginTop:'0.25rem'}}>
                {chosen.atr_risk_pct != null ? `현재가 대비 -${Number(chosen.atr_risk_pct).toFixed(1)}% 이탈 시 무조건 손절` : '14일 변동성 데이터 수집 중'}
              </div>
            </div>

            {/* 2. 그레이엄 내재가치 카드 */}
            <div style={{padding:'0.75rem', borderRadius:'10px', background:'rgba(255,255,255,0.7)', border:'1px solid rgba(5,150,105,0.25)'}}>
              <div style={{fontSize:'0.72rem', color:'#047857', fontWeight:700, marginBottom:'0.2rem'}}>🏛️ 그레이엄 내재가치</div>
              <div style={{fontSize:'1.15rem', fontWeight:900, color:'#047857'}}>
                {chosen.graham_intrinsic != null ? `$${Number(chosen.graham_intrinsic).toFixed(2)}` : '-'}
              </div>
              <div style={{fontSize:'0.68rem', color:'var(--text-secondary)', marginTop:'0.25rem'}}>
                {chosen.graham_discount != null ? (
                  <span style={{color: chosen.graham_discount >= 15 ? '#047857' : '#a16207', fontWeight:700}}>
                    {chosen.graham_discount >= 0 ? `안전마진 ${chosen.graham_discount.toFixed(1)}% 할인` : `내재가치 대비 ${Math.abs(chosen.graham_discount).toFixed(1)}% 프리미엄`}
                  </span>
                ) : 'EPS/BPS 양수 종목에 한함'}
              </div>
            </div>

            {/* 3. RS 상대강도 카드 */}
            <div style={{padding:'0.75rem', borderRadius:'10px', background:'rgba(255,255,255,0.7)', border:'1px solid rgba(37,99,235,0.25)'}}>
              <div style={{fontSize:'0.72rem', color:'#2563eb', fontWeight:700, marginBottom:'0.2rem'}}>⚡ RS 상대강도 (vs S&P500)</div>
              <div style={{fontSize:'1.15rem', fontWeight:900, color: (chosen.rs_score||0) >= 0 ? '#2563eb' : '#dc2626'}}>
                {chosen.rs_score != null ? `${chosen.rs_score >= 0 ? '+' : ''}${Number(chosen.rs_score).toFixed(1)}%p` : '-'}
              </div>
              <div style={{fontSize:'0.68rem', color:'var(--text-secondary)', marginTop:'0.25rem'}}>
                {(chosen.rs_score||0) >= 5 ? '🟢 S&P500을 아웃퍼폼하는 강한 주도주' : (chosen.rs_score||0) >= 0 ? '🟢 시장 대비 우상향 추세 유지' : '🔴 시장 대비 상대적 약세 흐름'}
              </div>
            </div>

            {/* 4. 이평선 추세 정배열 카드 */}
            <div style={{padding:'0.75rem', borderRadius:'10px', background:'rgba(255,255,255,0.7)', border:'1px solid rgba(196,181,253,0.25)'}}>
              <div style={{fontSize:'0.72rem', color:'#6d28d9', fontWeight:700, marginBottom:'0.2rem'}}>📈 기술적 정배열 상태</div>
              <div style={{fontSize:'1.05rem', fontWeight:900, color: chosen.is_ma_aligned ? '#7c3aed' : '#334155'}}>
                {chosen.ma_status_label || '-'}
              </div>
              <div style={{fontSize:'0.68rem', color:'var(--text-secondary)', marginTop:'0.25rem'}}>
                {chosen.ma5 ? `MA5: $${Number(chosen.ma5).toFixed(1)} · MA20: $${Number(chosen.ma20).toFixed(1)}` : '이동평균 수집 중'}
              </div>
            </div>
          </div>
        </div>

        <div className="glass-panel" style={{padding:'0.75rem'}}>
          <div style={{fontSize:'0.86rem', fontWeight:700, marginBottom:'0.45rem'}}>섹터별 주가 동향 (참고)</div>
          <div style={{display:'grid', gridTemplateColumns:'repeat(3, minmax(180px,1fr))', gap:'0.6rem', marginBottom:'0.7rem'}}>
            <div style={{padding:'0.65rem', border:'1px solid rgba(15,23,42,0.2)', borderRadius:'8px', background:'rgba(15,23,42,0.03)'}}>
              <div style={{fontSize:'0.7rem', color:'var(--text-secondary)'}}>주도 섹터(Score)</div>
              <div style={{fontSize:'0.95rem', fontWeight:700}}>{topSector?.sector || '-'}</div>
              <div style={{fontSize:'0.75rem', color:'#2563eb'}}>{topSector ? Number(topSector.sector_score || 0).toFixed(1) : '-'}</div>
            </div>
            <div style={{padding:'0.65rem', border:'1px solid rgba(15,23,42,0.2)', borderRadius:'8px', background:'rgba(15,23,42,0.03)'}}>
              <div style={{fontSize:'0.7rem', color:'var(--text-secondary)'}}>3M 상승 섹터 비율</div>
              <div style={{fontSize:'0.95rem', fontWeight:700, color:'#b45309'}}>{positive3mRatio == null ? '-' : `${positive3mRatio.toFixed(1)}%`}</div>
            </div>
            <div style={{padding:'0.65rem', border:'1px solid rgba(15,23,42,0.2)', borderRadius:'8px', background:'rgba(15,23,42,0.03)'}}>
              <div style={{fontSize:'0.7rem', color:'var(--text-secondary)'}}>평균 200MA 상회율</div>
              <div style={{fontSize:'0.95rem', fontWeight:700, color:'#2563eb'}}>{avgAbove200 == null ? '-' : `${avgAbove200.toFixed(1)}%`}</div>
            </div>
          </div>
          <div style={{maxHeight:'240px', overflowY:'auto', border:'1px solid rgba(15,23,42,0.2)', borderRadius:'8px'}}>
            <table style={{width:'100%', borderCollapse:'collapse', minWidth:'840px'}}>
              <thead>
                <tr style={{position:'sticky', top:0, background:'rgba(255,255,255,0.96)', borderBottom:'1px solid var(--glass-border)', color:'var(--text-secondary)', fontSize:'0.72rem'}}>
                  <th style={{textAlign:'left', padding:'0.42rem'}}>Sector</th>
                  <th style={{textAlign:'right', padding:'0.42rem'}}>1M</th>
                  <th style={{textAlign:'right', padding:'0.42rem'}}>3M</th>
                  <th style={{textAlign:'right', padding:'0.42rem'}}>6M</th>
                  <th style={{textAlign:'right', padding:'0.42rem'}}>1Y</th>
                  <th style={{textAlign:'right', padding:'0.42rem'}}>Avg PER</th>
                  <th style={{textAlign:'right', padding:'0.42rem'}}>Rev Growth</th>
                  <th style={{textAlign:'right', padding:'0.42rem'}}>OPM</th>
                  <th style={{textAlign:'right', padding:'0.42rem'}}>200MA%</th>
                  <th style={{textAlign:'right', padding:'0.42rem'}}>Score</th>
                </tr>
              </thead>
              <tbody>
                {(sectorRows || []).map((s, i) => (
                  <tr key={`${s.sector}_${i}`} style={{borderBottom:'1px solid rgba(15,23,42,0.2)'}}>
                    <td style={{padding:'0.42rem', fontWeight:600}}>{s.sector}</td>
                    <td style={{padding:'0.42rem', textAlign:'right'}}>{fmtPctUs(s.ret_1m)}</td>
                    <td style={{padding:'0.42rem', textAlign:'right'}}>{fmtPctUs(s.ret_3m)}</td>
                    <td style={{padding:'0.42rem', textAlign:'right'}}>{fmtPctUs(s.ret_6m)}</td>
                    <td style={{padding:'0.42rem', textAlign:'right'}}>{fmtPctUs(s.ret_1y)}</td>
                    <td style={{padding:'0.42rem', textAlign:'right'}}>{s.avg_per != null ? Number(s.avg_per).toFixed(2) : '-'}</td>
                    <td style={{padding:'0.42rem', textAlign:'right'}}>{fmtPctUs(s.avg_revenue_growth)}</td>
                    <td style={{padding:'0.42rem', textAlign:'right'}}>{fmtPctUs(s.avg_op_margin)}</td>
                    <td style={{padding:'0.42rem', textAlign:'right'}}>{fmtPctUs(s.above_200ma_ratio)}</td>
                    <td style={{padding:'0.42rem', textAlign:'right', fontWeight:700}}>{s.sector_score != null ? Number(s.sector_score).toFixed(1) : '-'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="glass-panel" style={{padding:'0.75rem'}}>
          <div style={{fontSize:'0.86rem', fontWeight:700, marginBottom:'0.45rem'}}>주가 차트</div>
          <div style={{display:'flex', gap:'0.35rem', marginBottom:'0.4rem', flexWrap:'wrap'}}>
            {[90,365,1095,1825,3650].map(d => (
              <button key={d} onClick={()=>setChartDaysUs(d)}
                style={{
                  padding:'0.14rem 0.5rem', borderRadius:'5px', border:'1px solid rgba(15,23,42,0.2)',
                  background: chartDaysUs===d ? 'rgba(37,99,235,0.18)' : 'rgba(15,23,42,0.04)',
                  color: chartDaysUs===d ? '#2563eb' : 'var(--text-secondary)', cursor:'pointer', fontSize:'0.7rem'
                }}>
                {d===90?'3개월':d===365?'1년':d===1095?'3년':d===1825?'5년':'10년'}
              </button>
            ))}
            <div style={{width:'1px', background:'rgba(15,23,42,0.15)', margin:'0 0.15rem'}} />
            {[['daily','일봉'],['weekly','주봉'],['monthly','월봉']].map(([p,label]) => (
              <button key={p} onClick={()=>setChartPeriodUs(p)}
                style={{
                  padding:'0.14rem 0.5rem', borderRadius:'5px', border:'1px solid rgba(8,145,178,0.35)',
                  background: chartPeriodUs===p ? 'rgba(8,145,178,0.2)' : 'rgba(15,23,42,0.04)',
                  color: chartPeriodUs===p ? '#0891b2' : 'var(--text-secondary)', cursor:'pointer', fontSize:'0.7rem', fontWeight:700
                }}>
                {label}
              </button>
            ))}
          </div>
          <div style={{height:'320px'}}>
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={chart}>
                <defs>
                  <linearGradient id="usPriceGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#0891b2" stopOpacity={0.32}/>
                    <stop offset="100%" stopColor="#0891b2" stopOpacity={0.01}/>
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(15,23,42,0.08)" />
                <XAxis dataKey="date" stroke="rgba(15,23,42,0.55)" tick={{fontSize:11}} />
                <YAxis domain={['auto', 'auto']} stroke="rgba(15,23,42,0.55)" tick={{fontSize:11}} />
                <Tooltip formatter={(v, n) => [v != null ? `$${Number(v).toFixed(2)}` : '-', n]} />
                <Legend />
                <Area type="monotone" dataKey="close" name="종가" stroke="#0891b2" fill="url(#usPriceGrad)" strokeWidth={2.5} dot={false} />
                <Line type="monotone" dataKey="ma5" name="MA 5" stroke="#0284c7" strokeWidth={1.2} dot={false} isAnimationActive={false} />
                <Line type="monotone" dataKey="ma20" name="MA 20" stroke="#b45309" strokeWidth={1.5} dot={false} isAnimationActive={false} />
                <Line type="monotone" dataKey="ma60" name="MA 60" stroke="#7c3aed" strokeWidth={1.5} dot={false} isAnimationActive={false} />
                <Line type="monotone" dataKey="ma200" name="MA 200" stroke="#dc2626" strokeWidth={1.8} dot={false} isAnimationActive={false} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="glass-panel" style={{padding:'0.75rem', overflowX:'auto'}}>
          <div style={{fontSize:'0.86rem', fontWeight:700, marginBottom:'0.45rem'}}>3번째 테이블 · 최근 공시(SEC)</div>
          <table style={{width:'100%', borderCollapse:'collapse', minWidth:'860px'}}>
            <thead>
              <tr style={{borderBottom:'1px solid var(--glass-border)', color:'var(--text-secondary)', fontSize:'0.74rem'}}>
                <th style={{textAlign:'left', padding:'0.45rem'}}>일자</th>
                <th style={{textAlign:'left', padding:'0.45rem'}}>폼</th>
                <th style={{textAlign:'left', padding:'0.45rem'}}>제목</th>
                <th style={{textAlign:'left', padding:'0.45rem'}}>링크</th>
              </tr>
            </thead>
            <tbody>
              {disclosures.length === 0 ? (
                <tr><td colSpan={4} style={{padding:'0.8rem', color:'var(--text-secondary)'}}>공시 데이터가 없거나 수집 중입니다.</td></tr>
              ) : disclosures.slice(0, 20).map((d, i) => (
                <tr key={`${d.date}_${i}`} style={{borderBottom:'1px solid rgba(15,23,42,0.2)'}}>
                  <td style={{padding:'0.45rem'}}>{d.date}</td>
                  <td style={{padding:'0.45rem'}}>{d.form}</td>
                  <td style={{padding:'0.45rem'}}>{d.title}</td>
                  <td style={{padding:'0.45rem'}}>
                    {d.url ? <a href={d.url} target="_blank" rel="noreferrer" style={{color:'#0891b2'}}>SEC</a> : '-'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <section className="glass-panel" style={{ overflow:'visible', padding:'0.6rem' }}>
          <div style={{ fontSize:'0.8rem', fontWeight:700, marginBottom:'0.45rem' }}>연간 실적 (그래프 / 숫자 50:50)</div>
          <div style={{display:'grid', gridTemplateColumns:isMobile ? '1fr' : '1fr 1fr', gap:'0.8rem', alignItems:'stretch'}}>
            <div>
              <div style={{height:'240px'}}>
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart data={usAnnualChartRows}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(15,23,42,0.08)" />
                    <XAxis dataKey="period" stroke="rgba(15,23,42,0.55)" tick={{fontSize:11}} />
                    <YAxis yAxisId="left" stroke="rgba(15,23,42,0.55)" tick={{fontSize:11}} />
                    <YAxis yAxisId="right" orientation="right" stroke="rgba(15,23,42,0.55)" tick={{fontSize:11}} />
                    <Tooltip />
                    <Legend />
                    <Bar yAxisId="left" dataKey="revenue" name="revenue" fill="#0284c7" />
                    <Line yAxisId="right" type="monotone" dataKey="opm" name="이익률(%)" stroke="#e11d48" strokeWidth={2} dot={false} />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            </div>
            <div style={{ overflowX:'auto', overflowY:'hidden', width:'100%', WebkitOverflowScrolling:'touch' }}>
              <table className="premium-table" style={{ width:'max-content', minWidth:`${130 + (usFinAnnualCols.length * 118)}px` }}>
                <thead><tr>
                  <th style={{ minWidth:'130px', position:'sticky', left:0, background:'rgba(255,255,255,0.97)' }}>기간</th>
                  {usFinAnnualCols.map((t,i) => <th key={i} style={{ textAlign:'right', minWidth:'118px' }}>{t.period}</th>)}
                </tr></thead>
                <tbody>{usFinRowDefs.map((row) => (
                  <tr key={row.key}>
                    <td style={{ color:'var(--text-secondary)', fontWeight:600, whiteSpace:'nowrap', position:'sticky', left:0, background:'rgba(255,255,255,0.97)' }}>{row.label}</td>
                    {usFinAnnualCols.map((t,i) => <td key={i} style={{ textAlign:'right', color:usNumColor(t[row.key]), whiteSpace:'nowrap' }}>{row.fmt(t[row.key])}</td>)}
                  </tr>
                ))}</tbody>
              </table>
            </div>
          </div>
        </section>

        <section className="glass-panel" style={{ overflow:'visible', padding:'0.6rem' }}>
          <div style={{ fontSize:'0.8rem', fontWeight:700, marginBottom:'0.45rem' }}>분기 실적 (그래프 / 숫자 50:50)</div>
          <div style={{display:'grid', gridTemplateColumns:isMobile ? '1fr' : '1fr 1fr', gap:'0.8rem', alignItems:'stretch'}}>
            <div>
              <div style={{height:'240px'}}>
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart data={usQuarterChartRows}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(15,23,42,0.08)" />
                    <XAxis dataKey="period" stroke="rgba(15,23,42,0.55)" tick={{fontSize:11}} />
                    <YAxis yAxisId="left" stroke="rgba(15,23,42,0.55)" tick={{fontSize:11}} />
                    <YAxis yAxisId="right" orientation="right" stroke="rgba(15,23,42,0.55)" tick={{fontSize:11}} />
                    <Tooltip />
                    <Legend />
                    <Bar yAxisId="left" dataKey="revenue" name="revenue" fill="#0284c7" />
                    <Line yAxisId="right" type="monotone" dataKey="opm" name="이익률(%)" stroke="#c2410c" strokeWidth={2} dot={false} />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            </div>
            <div style={{ maxHeight:'260px', overflow:'auto', width:'100%', WebkitOverflowScrolling:'touch' }}>
              <table className="premium-table" style={{ width:'max-content', minWidth:`${130 + (usFinQuarterCols.length * 118)}px` }}>
                <thead><tr>
                  <th style={{ minWidth:'130px', position:'sticky', top:0, left:0, background:'rgba(255,255,255,0.97)', zIndex:3 }}>기간</th>
                  {usFinQuarterCols.map((t,i) => <th key={i} style={{ textAlign:'right', minWidth:'118px', position:'sticky', top:0, background:'rgba(255,255,255,0.97)', zIndex:2 }}>{t.period}</th>)}
                </tr></thead>
                <tbody>{usFinRowDefs.map((row) => (
                  <tr key={row.key}>
                    <td style={{ color:'var(--text-secondary)', fontWeight:600, whiteSpace:'nowrap', position:'sticky', left:0, background:'rgba(255,255,255,0.97)' }}>{row.label}</td>
                    {usFinQuarterCols.map((t,i) => <td key={i} style={{ textAlign:'right', color:usNumColor(t[row.key]), whiteSpace:'nowrap' }}>{row.fmt(t[row.key])}</td>)}
                  </tr>
                ))}</tbody>
              </table>
            </div>
          </div>
        </section>

        <section className="glass-panel" style={{ overflow:'visible' }}>
          <div style={{ padding:'0.6rem 1rem', borderBottom:'1px solid var(--glass-border)', display:'flex', alignItems:'center', gap:'0.5rem' }}>
            <span style={{ fontSize:'0.8rem', fontWeight:600, color:'#7c3aed' }}>현금흐름표</span>
            <button onClick={() => setUsCfPeriodView('annual')} style={{padding:'0.24rem 0.7rem', borderRadius:'6px', border:'none', cursor:'pointer', fontSize:'0.72rem', fontWeight:600, background: usCfPeriodView==='annual' ? 'rgba(22,163,74,0.2)' : 'rgba(15,23,42,0.06)', color: usCfPeriodView==='annual' ? '#15803d' : 'var(--text-secondary)'}}>연간</button>
            <button onClick={() => setUsCfPeriodView('quarter')} style={{padding:'0.24rem 0.7rem', borderRadius:'6px', border:'none', cursor:'pointer', fontSize:'0.72rem', fontWeight:600, background: usCfPeriodView==='quarter' ? 'rgba(22,163,74,0.2)' : 'rgba(15,23,42,0.06)', color: usCfPeriodView==='quarter' ? '#15803d' : 'var(--text-secondary)'}}>분기</button>
          </div>
          <div style={{ overflowX:'auto', overflowY:'hidden', width:'100%', WebkitOverflowScrolling:'touch' }}>
            <table className="premium-table" style={{ width:'max-content', minWidth:`${130 + (usCfCols.length * 118)}px` }}>
              <thead><tr>
                <th style={{ minWidth:'130px', position:'sticky', left:0, background:'rgba(255,255,255,0.97)' }}>항목</th>
                {usCfCols.map((t,i) => <th key={i} style={{ textAlign:'right', minWidth:'118px' }}>{t.period}</th>)}
              </tr></thead>
              <tbody>{usCfRowDefs.map((row) => (
                <tr key={row.key}>
                  <td style={{ color:'var(--text-secondary)', fontWeight:600, whiteSpace:'nowrap', position:'sticky', left:0, background:'rgba(255,255,255,0.97)' }}>{row.label}</td>
                  {usCfCols.map((t,i) => <td key={i} style={{ textAlign:'right', color:usNumColor(t[row.key]), whiteSpace:'nowrap' }}>{row.fmt(t[row.key])}</td>)}
                </tr>
              ))}</tbody>
            </table>
          </div>
        </section>
        {/* ── 기업 개요 ─────────────────────────────────────────────────── */}
        {(chosen.business_summary || chosen.full_time_employees || chosen.website) && (
          <section className="glass-panel" style={{padding:'0.9rem', background:'linear-gradient(135deg, rgba(248,250,252,0.7), rgba(255,255,255,0.5))'}}>
            <div style={{display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:'0.6rem'}}>
              <div style={{fontSize:'0.86rem', fontWeight:700}}>🏢 기업 개요</div>
              <div style={{display:'flex', gap:'0.75rem', flexWrap:'wrap', fontSize:'0.72rem', color:'var(--text-secondary)'}}>
                {chosen.full_time_employees && <span>👤 직원수 <b style={{color:'#374151'}}>{Number(chosen.full_time_employees).toLocaleString()}명</b></span>}
                {chosen.beta != null && <span>β <b style={{color:'#b45309'}}>{Number(chosen.beta).toFixed(2)}</b></span>}
                {chosen.held_pct_institutions != null && <span>기관보유 <b style={{color:'#2563eb'}}>{Number(chosen.held_pct_institutions).toFixed(1)}%</b></span>}
                {chosen.held_pct_insiders != null && <span>내부자 <b style={{color:'#7c3aed'}}>{Number(chosen.held_pct_insiders).toFixed(2)}%</b></span>}
                {chosen.short_ratio != null && <span>공매도비율 <b style={{color:'#dc2626'}}>{Number(chosen.short_ratio).toFixed(1)}일</b></span>}
                {chosen.website && <a href={chosen.website} target="_blank" rel="noreferrer" style={{color:'#0284c7', textDecoration:'none'}}>🔗 IR</a>}
              </div>
            </div>
            {chosen.business_summary && <BusinessSummaryText text={chosen.business_summary} />}
          </section>
        )}

        {/* ── 밸류에이션 & 성장 ─────────────────────────────────────────── */}
        <section className="glass-panel" style={{padding:'0.9rem'}}>
          <div style={{fontSize:'0.86rem', fontWeight:700, marginBottom:'0.6rem'}}>📈 밸류에이션 & 성장</div>
          <div style={{display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(148px, 1fr))', gap:'0.5rem', marginBottom:'0.6rem'}}>
            {[
              { label:'Forward PER', value: chosen.forward_pe != null ? Number(chosen.forward_pe).toFixed(2) : '-', sub:'예상 실적 기준', color:'#7c3aed' },
              { label:'Forward EPS', value: chosen.forward_eps != null ? `$${Number(chosen.forward_eps).toFixed(2)}` : '-', sub:'다음 12개월', color:'#6d28d9' },
              { label:'PEG Ratio', value: chosen.peg_ratio != null ? Number(chosen.peg_ratio).toFixed(2) : '-', sub:'성장 대비 PER', color:'#b45309' },
              { label:'P/S Ratio', value: chosen.price_to_sales != null ? Number(chosen.price_to_sales).toFixed(2) : '-', sub:'매출 대비 주가', color:'#b45309' },
              { label:'FCF 수익률', value: chosen.fcf_yield != null ? `${Number(chosen.fcf_yield).toFixed(2)}%` : '-', sub:'잉여현금흐름 기준', color: (chosen.fcf_yield||0) > 3 ? '#15803d' : '#b45309' },
              { label:'부채/자본(D/E)', value: chosen.debt_to_equity != null ? Number(chosen.debt_to_equity).toFixed(2) : '-', sub:'재무 안전성', color: (chosen.debt_to_equity||0) < 1 ? '#047857' : (chosen.debt_to_equity||0) < 2 ? '#b45309' : '#dc2626' },
              { label:'Beta (β)', value: chosen.beta != null ? Number(chosen.beta).toFixed(2) : '-', sub:'시장 민감도', color:'#b45309' },
              { label:'공매도 비율', value: chosen.short_pct_float != null ? `${Number(chosen.short_pct_float).toFixed(1)}%` : '-', sub:'Float 대비', color: (chosen.short_pct_float||0) > 15 ? '#dc2626' : '#334155' },
            ].map((c, i) => (
              <div key={i} style={{padding:'0.65rem 0.8rem', borderRadius:'10px', border:'1px solid rgba(79,70,229,0.2)', background:'rgba(255,255,255,0.55)'}}>
                <div style={{fontSize:'0.72rem', color:'#4f46e5', marginBottom:'0.18rem'}}>{c.label}</div>
                <div style={{fontSize:'1.02rem', fontWeight:800, color:c.color}}>{c.value}</div>
                <div style={{fontSize:'0.66rem', color:'var(--text-secondary)', marginTop:'0.12rem'}}>{c.sub}</div>
              </div>
            ))}
          </div>
          {/* 수익률 시리즈 */}
          <div style={{borderTop:'1px solid rgba(15,23,42,0.2)', paddingTop:'0.55rem'}}>
            <div style={{fontSize:'0.74rem', color:'var(--text-secondary)', marginBottom:'0.35rem', fontWeight:600}}>기간별 주가 수익률</div>
            <div style={{display:'grid', gridTemplateColumns:'repeat(4, 1fr)', gap:'0.45rem'}}>
              {[
                { label:'1개월', val: chosen.return_1m },
                { label:'3개월', val: chosen.return_3m },
                { label:'6개월', val: chosen.return_6m },
                { label:'1년', val: chosen.return_1y },
              ].map((r, i) => (
                <div key={i} style={{padding:'0.5rem 0.65rem', borderRadius:'8px', background:'rgba(15,23,42,0.03)', border:`1px solid ${r.val == null ? 'rgba(15,23,42,0.06)' : r.val >= 0 ? 'rgba(22,163,74,0.2)' : 'rgba(220,38,38,0.2)'}`}}>
                  <div style={{fontSize:'0.68rem', color:'var(--text-secondary)', marginBottom:'0.12rem'}}>{r.label}</div>
                  <div style={{fontSize:'1rem', fontWeight:900, color: r.val == null ? '#334155' : r.val >= 0 ? '#15803d' : '#dc2626'}}>
                    {r.val != null ? `${r.val >= 0 ? '+' : ''}${Number(r.val).toFixed(1)}%` : '-'}
                  </div>
                </div>
              ))}
            </div>
          </div>
          {/* YoY 성장률 */}
          {(chosen.revenue_growth_yoy != null || chosen.revenue_growth != null || chosen.op_income_growth_yoy != null || chosen.earnings_growth != null) && (
            <div style={{borderTop:'1px solid rgba(15,23,42,0.2)', paddingTop:'0.55rem', marginTop:'0.55rem'}}>
              <div style={{fontSize:'0.74rem', color:'var(--text-secondary)', marginBottom:'0.35rem', fontWeight:600}}>YoY 성장률</div>
              <div style={{display:'grid', gridTemplateColumns:'repeat(3, 1fr)', gap:'0.45rem'}}>
                {[
                  { label:'매출 YoY', val: chosen.revenue_growth_yoy ?? chosen.revenue_growth },
                  { label:'영업이익 YoY', val: chosen.op_income_growth_yoy },
                  { label:'순이익 YoY', val: chosen.net_income_growth_yoy ?? chosen.earnings_growth },
                ].map((r, i) => (
                  <div key={i} style={{padding:'0.5rem 0.65rem', borderRadius:'8px', background:'rgba(15,23,42,0.03)', border:`1px solid ${r.val == null ? 'rgba(15,23,42,0.06)' : r.val >= 0 ? 'rgba(22,163,74,0.2)' : 'rgba(220,38,38,0.2)'}`}}>
                    <div style={{fontSize:'0.68rem', color:'var(--text-secondary)', marginBottom:'0.12rem'}}>{r.label}</div>
                    <div style={{fontSize:'1rem', fontWeight:900, color: r.val == null ? '#334155' : r.val >= 0 ? '#15803d' : '#dc2626'}}>
                      {r.val != null ? `${r.val >= 0 ? '+' : ''}${Number(r.val).toFixed(1)}%` : '-'}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>

        {/* ── 배당 정보 ─────────────────────────────────────────────────── */}
        {(chosen.dividend_rate != null && chosen.dividend_rate > 0) && (
          <section className="glass-panel" style={{padding:'0.9rem', background:'linear-gradient(135deg, rgba(22,163,74,0.07), rgba(255,255,255,0.5))'}}>
            <div style={{fontSize:'0.86rem', fontWeight:700, marginBottom:'0.6rem'}}>💰 배당 정보</div>
            <div style={{display:'grid', gridTemplateColumns:isMobile ? '1fr 1fr' : 'repeat(6, 1fr)', gap:'0.5rem', marginBottom:'0.8rem'}}>
              {[
                { label:'연간 배당금', value: chosen.dividend_rate != null ? `$${Number(chosen.dividend_rate).toFixed(2)}` : '-', color:'#15803d' },
                { label:'배당수익률', value: chosen.dividend_yield != null ? `${Number(chosen.dividend_yield).toFixed(2)}%` : '-', color:'#047857' },
                { label:'배당성향', value: chosen.payout_ratio != null ? `${Number(chosen.payout_ratio).toFixed(1)}%` : '-', color:'#047857' },
                { label:'5년 평균수익률', value: chosen.five_year_avg_dividend_yield != null ? `${Number(chosen.five_year_avg_dividend_yield).toFixed(2)}%` : '-', color:'#047857' },
                { label:'배당락일', value: chosen.ex_dividend_date || '-', color:'#b45309' },
                { label:'배당지급일', value: chosen.dividend_date || '-', color:'#a16207' },
              ].map((c, i) => (
                <div key={i} style={{padding:'0.55rem 0.7rem', borderRadius:'8px', border:'1px solid rgba(22,163,74,0.2)', background:'rgba(255,255,255,0.55)'}}>
                  <div style={{fontSize:'0.7rem', color:'#047857', marginBottom:'0.14rem'}}>{c.label}</div>
                  <div style={{fontSize:'0.95rem', fontWeight:800, color:c.color}}>{c.value}</div>
                </div>
              ))}
            </div>
            {Array.isArray(chosen.dividends_history) && chosen.dividends_history.length > 0 && (
              <div>
                <div style={{fontSize:'0.74rem', color:'var(--text-secondary)', marginBottom:'0.35rem'}}>배당 이력 (최근 {chosen.dividends_history.length}회)</div>
                <div style={{height:'160px'}}>
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={[...chosen.dividends_history].reverse()} margin={{top:5,right:8,left:0,bottom:30}}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(15,23,42,0.06)" />
                      <XAxis dataKey="date" stroke="rgba(15,23,42,0.4)" tick={{fontSize:9}} angle={-45} textAnchor="end" interval={Math.max(0, Math.floor(chosen.dividends_history.length/6)-1)} />
                      <YAxis stroke="rgba(15,23,42,0.4)" tick={{fontSize:9}} width={38} />
                      <Tooltip formatter={(v) => [`$${Number(v).toFixed(3)}`, '배당금']} />
                      <Bar dataKey="amount" name="배당금" fill="#15803d" radius={[3,3,0,0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            )}
          </section>
        )}

        {/* ── 애널리스트 컨센서스 ──────────────────────────────────────── */}
        {(chosen.target_mean_price != null || chosen.recommendations_summary?.length > 0) && (() => {
          const price_ = Number(chosen.price || 0);
          const meanTarget = chosen.target_mean_price;
          const upside = (meanTarget && price_ > 0) ? ((meanTarget - price_) / price_ * 100) : null;
          const recKey = (chosen.recommendation_key || '').toLowerCase();
          const recColor = recKey === 'buy' || recKey === 'strong_buy' ? '#15803d' : recKey === 'hold' ? '#b45309' : recKey === 'sell' || recKey === 'strong_sell' ? '#dc2626' : '#334155';
          const latestRec = chosen.recommendations_summary?.[0] || {};
          const totalRec = (latestRec.strongBuy || 0) + (latestRec.buy || 0) + (latestRec.hold || 0) + (latestRec.sell || 0) + (latestRec.strongSell || 0);
          return (
            <section className="glass-panel" style={{padding:'0.9rem', background:'linear-gradient(135deg, rgba(79,70,229,0.08), rgba(255,255,255,0.5))'}}>
              <div style={{fontSize:'0.86rem', fontWeight:700, marginBottom:'0.6rem'}}>🎯 애널리스트 컨센서스</div>
              <div style={{display:'grid', gridTemplateColumns:isMobile ? '1fr' : '1fr 1fr', gap:'0.9rem'}}>
                {/* 목표주가 */}
                <div>
                  <div style={{fontSize:'0.74rem', color:'var(--text-secondary)', marginBottom:'0.4rem'}}>목표주가 ({chosen.number_of_analyst_opinions || '-'}명 애널리스트)</div>
                  <div style={{display:'flex', alignItems:'baseline', gap:'0.5rem', marginBottom:'0.35rem'}}>
                    <span style={{fontSize:'1.5rem', fontWeight:900, color:'#4f46e5'}}>{meanTarget != null ? `$${Number(meanTarget).toFixed(2)}` : '-'}</span>
                    {upside != null && <span style={{fontSize:'0.85rem', fontWeight:700, color: upside >= 0 ? '#15803d' : '#dc2626'}}>{upside >= 0 ? '+' : ''}{upside.toFixed(1)}%</span>}
                  </div>
                  {chosen.target_high_price && chosen.target_low_price && (
                    <div style={{fontSize:'0.72rem', color:'var(--text-secondary)'}}>
                      범위: <span style={{color:'#15803d'}}>${Number(chosen.target_high_price).toFixed(2)}</span> ~ <span style={{color:'#dc2626'}}>${Number(chosen.target_low_price).toFixed(2)}</span>
                    </div>
                  )}
                  <div style={{marginTop:'0.45rem', display:'flex', alignItems:'center', gap:'0.5rem'}}>
                    <span style={{fontSize:'0.78rem', fontWeight:700, padding:'0.2rem 0.65rem', borderRadius:'999px', border:`1px solid ${recColor}40`, background:`${recColor}20`, color:recColor}}>
                      {chosen.analyst_rating || chosen.recommendation_key || '-'}
                    </span>
                    {chosen.recommendation_mean && <span style={{fontSize:'0.7rem', color:'var(--text-secondary)'}}>평균 {Number(chosen.recommendation_mean).toFixed(2)} (1=강매수, 5=강매도)</span>}
                  </div>
                </div>
                {/* Buy/Hold/Sell 비율 바 */}
                {totalRec > 0 && (
                  <div>
                    <div style={{fontSize:'0.74rem', color:'var(--text-secondary)', marginBottom:'0.5rem'}}>투자의견 분포 (최근 4개월)</div>
                    {[
                      {label:'강력매수', count:(latestRec.strongBuy||0), color:'#15803d'},
                      {label:'매수', count:(latestRec.buy||0), color:'#15803d'},
                      {label:'보유', count:(latestRec.hold||0), color:'#b45309'},
                      {label:'매도', count:(latestRec.sell||0), color:'#dc2626'},
                      {label:'강력매도', count:(latestRec.strongSell||0), color:'#dc2626'},
                    ].map(r => (
                      <div key={r.label} style={{display:'flex', alignItems:'center', gap:'0.4rem', marginBottom:'0.22rem'}}>
                        <span style={{width:'48px', fontSize:'0.68rem', color:'var(--text-secondary)', flexShrink:0}}>{r.label}</span>
                        <div style={{flex:1, height:'14px', background:'rgba(15,23,42,0.07)', borderRadius:'999px', overflow:'hidden'}}>
                          <div style={{width:`${totalRec > 0 ? (r.count/totalRec*100) : 0}%`, height:'100%', background:r.color, borderRadius:'999px', transition:'width 0.5s ease'}} />
                        </div>
                        <span style={{width:'22px', fontSize:'0.7rem', color:'#374151', textAlign:'right', flexShrink:0}}>{r.count}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
              {/* EPS/매출 추정치 테이블 */}
              {Array.isArray(chosen.earnings_estimate) && chosen.earnings_estimate.length > 0 && (
                <div style={{marginTop:'0.8rem', overflowX:'auto'}}>
                  <div style={{fontSize:'0.74rem', color:'var(--text-secondary)', marginBottom:'0.35rem'}}>EPS & 매출 추정치</div>
                  <table style={{width:'100%', borderCollapse:'collapse', minWidth:'560px', fontSize:'0.74rem'}}>
                    <thead>
                      <tr style={{borderBottom:'1px solid rgba(15,23,42,0.2)', color:'var(--text-secondary)'}}>
                        <th style={{textAlign:'left', padding:'0.35rem'}}>기간</th>
                        <th style={{textAlign:'right', padding:'0.35rem'}}>EPS 추정(평균)</th>
                        <th style={{textAlign:'right', padding:'0.35rem'}}>EPS Low</th>
                        <th style={{textAlign:'right', padding:'0.35rem'}}>EPS High</th>
                        <th style={{textAlign:'right', padding:'0.35rem'}}>성장률</th>
                        <th style={{textAlign:'right', padding:'0.35rem'}}>애널리스트 수</th>
                      </tr>
                    </thead>
                    <tbody>
                      {chosen.earnings_estimate.map((r, i) => (
                        <tr key={i} style={{borderBottom:'1px solid rgba(15,23,42,0.2)'}}>
                          <td style={{padding:'0.35rem', fontWeight:600}}>{r.date || '-'}</td>
                          <td style={{padding:'0.35rem', textAlign:'right', color:'#374151'}}>{r.avg != null ? `$${Number(r.avg).toFixed(2)}` : '-'}</td>
                          <td style={{padding:'0.35rem', textAlign:'right', color:'#dc2626'}}>{r.low != null ? `$${Number(r.low).toFixed(2)}` : '-'}</td>
                          <td style={{padding:'0.35rem', textAlign:'right', color:'#15803d'}}>{r.high != null ? `$${Number(r.high).toFixed(2)}` : '-'}</td>
                          <td style={{padding:'0.35rem', textAlign:'right', color: r.growth > 0 ? '#15803d' : '#dc2626'}}>{r.growth != null ? `${r.growth >= 0 ? '+' : ''}${(Number(r.growth)*100).toFixed(1)}%` : '-'}</td>
                          <td style={{padding:'0.35rem', textAlign:'right', color:'var(--text-secondary)'}}>{r.numberOfAnalysts ?? '-'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          );
        })()}

        {/* ── 어닝 서프라이즈 ──────────────────────────────────────────── */}
        {Array.isArray(chosen.earnings_history) && chosen.earnings_history.length > 0 && (
          <section className="glass-panel" style={{padding:'0.9rem'}}>
            <div style={{fontSize:'0.86rem', fontWeight:700, marginBottom:'0.6rem'}}>📊 어닝 서프라이즈 이력</div>
            <div style={{overflowX:'auto'}}>
              <table style={{width:'100%', borderCollapse:'collapse', minWidth:'520px', fontSize:'0.78rem'}}>
                <thead>
                  <tr style={{borderBottom:'1px solid rgba(15,23,42,0.2)', color:'var(--text-secondary)', fontSize:'0.72rem'}}>
                    <th style={{textAlign:'left', padding:'0.4rem'}}>분기</th>
                    <th style={{textAlign:'right', padding:'0.4rem'}}>실제 EPS</th>
                    <th style={{textAlign:'right', padding:'0.4rem'}}>추정 EPS</th>
                    <th style={{textAlign:'right', padding:'0.4rem'}}>차이</th>
                    <th style={{textAlign:'right', padding:'0.4rem'}}>Surprise %</th>
                  </tr>
                </thead>
                <tbody>
                  {[...chosen.earnings_history].reverse().map((r, i) => {
                    const diff = (r.epsActual != null && r.epsEstimate != null) ? r.epsActual - r.epsEstimate : null;
                    const surpPct = r.surprisePercent != null ? Number(r.surprisePercent) * 100 : null;
                    return (
                      <tr key={i} style={{borderBottom:'1px solid rgba(15,23,42,0.2)'}}>
                        <td style={{padding:'0.4rem', fontWeight:600}}>{r.date || '-'}</td>
                        <td style={{padding:'0.4rem', textAlign:'right', color:'#374151'}}>{r.epsActual != null ? `$${Number(r.epsActual).toFixed(2)}` : '-'}</td>
                        <td style={{padding:'0.4rem', textAlign:'right', color:'var(--text-secondary)'}}>{r.epsEstimate != null ? `$${Number(r.epsEstimate).toFixed(2)}` : '-'}</td>
                        <td style={{padding:'0.4rem', textAlign:'right', color: diff > 0 ? '#15803d' : diff < 0 ? '#dc2626' : '#334155'}}>{diff != null ? `${diff >= 0 ? '+' : ''}$${diff.toFixed(2)}` : '-'}</td>
                        <td style={{padding:'0.4rem', textAlign:'right'}}>
                          {surpPct != null ? (
                            <span style={{padding:'0.14rem 0.45rem', borderRadius:'6px', fontWeight:700, fontSize:'0.73rem', background: surpPct > 0 ? 'rgba(22,163,74,0.18)' : 'rgba(220,38,38,0.18)', color: surpPct > 0 ? '#15803d' : '#dc2626'}}>
                              {surpPct >= 0 ? '+' : ''}{surpPct.toFixed(1)}%
                            </span>
                          ) : '-'}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {loadingUs && <div style={{marginTop:'0.2rem', color:'var(--text-secondary)', fontSize:'0.78rem'}}>미국 데이터 로딩/적재 중...</div>}
          </>
        )}
      </div>
    );
  };

// ── BuyCandidateView (module-level: App 재렌더와 무관하게 안정적인 컴포넌트 identity 유지, changeStock/changeTab 등은 props로 전달) ──
  const BuyCandidateView = ({ changeStock, changeTab }) => {
    const [candidates, setCandidates]   = React.useState([]);
    const [autoBoard, setAutoBoard]     = React.useState(null);
    const [autoBoardLoading, setAutoBoardLoading] = React.useState(true);
    const [loading,    setLoading]      = React.useState(true);
    const [editId,     setEditId]       = React.useState(null);
    const [editForm,   setEditForm]     = React.useState({});
    const [addQuery,   setAddQuery]     = React.useState('');
    const [searchRes,  setSearchRes]    = React.useState([]);
    const [showDrop,   setShowDrop]     = React.useState(false);
    const [adding,     setAdding]       = React.useState(false);
    const [refDate1Label, setRefDate1Label] = React.useState('2026-01-01');
    const [refDate2Label, setRefDate2Label] = React.useState('2025-10-01');
    const [editRefDate1, setEditRefDate1]   = React.useState(false);
    const [editRefDate2, setEditRefDate2]   = React.useState(false);
    const [autoFilter, setAutoFilter]       = React.useState('all');
    const [compareModal, setCompareModal]   = React.useState(null);
    const [compareLoading, setCompareLoading] = React.useState(false);
    const [compareData, setCompareData]     = React.useState(null);

    const load = () => {
      setLoading(true);
      fetch(API('/api/buy-candidates')).then(r=>r.ok?r.json():[]).then(d=>{
        // 정렬: 1) 목표가 도달(현재가<=목표가) 2) 매수신호(strong_buy>buy) 3) 기준일1 상승률
        const sorted = [...d].sort((a,b) => {
          const aReached = a.target_price && a.current_price && a.current_price <= a.target_price;
          const bReached = b.target_price && b.current_price && b.current_price <= b.target_price;
          if(aReached && !bReached) return -1;
          if(!aReached && bReached) return 1;
          const sigOrder = {add_buy:0,strong_buy:0,hold:1,hold_value:2,take_profit:3,caution:3,sell:4,real_sell:4,cut_loss:5,strong_sell:5};
          const aSig = sigOrder[a.trade_signal] ?? 2;
          const bSig = sigOrder[b.trade_signal] ?? 2;
          if(aSig !== bSig) return aSig - bSig;
          return (b.ref_chg1||0) - (a.ref_chg1||0);
        });
        setCandidates(sorted);
        setLoading(false);
      }).catch(()=>setLoading(false));
    };
    React.useEffect(()=>{ load(); }, []);

    React.useEffect(() => {
      let cancelled = false;
      const loadAutoBoard = async () => {
        try {
          setAutoBoardLoading(true);
          for (let attempt = 0; attempt < 18 && !cancelled; attempt += 1) {
            const res = await fetch(API('/api/buy-candidates/auto-board'));
            const data = res.ok ? await res.json() : null;
            if (!cancelled) setAutoBoard(data);
            if (!data?.refreshing) break;
            await new Promise(resolve => setTimeout(resolve, 5000));
          }
        } catch {
          if (!cancelled) setAutoBoard(null);
        } finally {
          if (!cancelled) setAutoBoardLoading(false);
        }
      };
      loadAutoBoard();
      return () => { cancelled = true; };
    }, []);

    // 종목 검색
    React.useEffect(()=>{
      if(!addQuery.trim()){ setSearchRes([]); setShowDrop(false); return; }
      const t = setTimeout(async()=>{
        const res = await fetch(API(`/api/search?q=${encodeURIComponent(addQuery)}`));
        if(res.ok){ setSearchRes(await res.json()); setShowDrop(true); }
      }, 300);
      return ()=>clearTimeout(t);
    }, [addQuery]);

    const addCandidate = async (code, name) => {
      setAdding(true); setShowDrop(false); setAddQuery('');
      await fetch(API('/api/buy-candidates'), {
        method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({stock_code:code, stock_name:name}),
      });
      setAdding(false); load();
    };

    const deleteCandidate = async (code) => {
      if(!window.confirm(`${code} 매수후보에서 삭제하시겠습니까?`)) return;
      await fetch(API(`/api/buy-candidates/${code}`), {method:'DELETE'});
      load();
    };

    const saveEdit = async (code) => {
      await fetch(API(`/api/buy-candidates/${code}`), {
        method:'PATCH', headers:{'Content-Type':'application/json'},
        body: JSON.stringify(editForm),
      });
      setEditId(null); setEditForm({}); load();
    };

    const SIG = {  // 2026-10-05: 모멘텀Easy·피크Easy 진입 조건(trend_rules.entry_signal)
      strong_buy:  {emoji:'🟢', label:'피크Easy 진입',  color:'#15803d', bg:'rgba(22,163,74,0.15)'},
      buy:         {emoji:'🟢', label:'모멘텀Easy 진입', color:'#15803d', bg:'rgba(22,163,74,0.08)'},
      hold:        {emoji:'🟡', label:'대기',    color:'#b45309', bg:'rgba(217,119,6,0.1)'},
      caution:     {emoji:'🟠', label:'반등 대기', color:'#c2410c', bg:'rgba(234,88,12,0.12)'},
      sell:        {emoji:'🔴', label:'진입불가(추세 약화)', color:'#dc2626', bg:'rgba(220,38,38,0.1)'},
      strong_sell: {emoji:'🔴', label:'진입불가(하락 추세)',color:'#dc2626',bg:'rgba(220,38,38,0.15)'},
    };

    const fp = (v) => v ? Math.round(v).toLocaleString('ko-KR') : '-';
    const pc = (v) => !v ? 'rgba(15,23,42,0.4)' : v>0?'#dc2626':'#2563eb';
    const pctStr = (v) => v==null?'-':(v>=0?'+':'')+Number(v).toFixed(1)+'%';
    const fmtMkt = (v) => {
      const capEok = Number(v);
      if (!Number.isFinite(capEok) || capEok <= 0) return '-';
      // /api/buy-candidates의 mktcap은 stock_universe와 같은 억원 단위.
      if (capEok >= 10000) return (capEok / 10000).toLocaleString('ko-KR', {maximumFractionDigits:2}) + '조원';
      return capEok.toLocaleString('ko-KR', {maximumFractionDigits:0}) + '억원';
    };

    const inputSt = {padding:'0.25rem 0.5rem',borderRadius:'5px',background:'rgba(15,23,42,0.08)',
      border:'1px solid rgba(15,23,42,0.2)',color:'var(--text-primary)',fontSize:'0.78rem',width:'100%'};

    const filteredAutoItems = React.useMemo(() => {
      const items = autoBoard?.items || [];
      if (autoFilter === 'all') return items;
      if (autoFilter === 'agreement') {
        return items.filter((item) =>
          (item.sources || []).some((source) => String(source).startsWith('cherry_'))
          && ((item.analyst_analysis?.coverage_count || 0) > 0 || (item.analyst_analysis?.extract_count || 0) > 0)
          && (item.peer_view?.peers || []).length > 0
        );
      }
      if (autoFilter === 'cherry_only') {
        return items.filter((item) =>
          (item.sources || []).some((source) => String(source).startsWith('cherry_'))
          && (item.analyst_analysis?.coverage_count || 0) === 0
          && (item.analyst_analysis?.extract_count || 0) === 0
        );
      }
      if (autoFilter === 'analyst_only') {
        return items.filter((item) =>
          !(item.sources || []).some((source) => String(source).startsWith('cherry_'))
          && ((item.analyst_analysis?.coverage_count || 0) > 0 || (item.analyst_analysis?.extract_count || 0) > 0)
        );
      }
      if (autoFilter === 'strategy_overlap') {
        return items.filter((item) =>
          (item.sources || []).filter((source) => ['gc', 'cm', 'rec', 'v18'].includes(source)).length >= 2
        );
      }
      return items;
    }, [autoBoard, autoFilter]);

    const openCompareModal = async (item) => {
      setCompareModal(item);
      setCompareLoading(true);
      setCompareData(null);
      try {
        const codes = [item.stock_code, ...((item.peer_view?.peers || []).map((p) => p.stock_code).filter(Boolean))].slice(0, 4);
        const res = await fetch(API(`/api/company-intelligence/compare?codes=${codes.join(',')}`));
        const data = res.ok ? await res.json() : null;
        setCompareData(data);
      } catch {
        setCompareData(null);
      } finally {
        setCompareLoading(false);
      }
    };

    return (
      <div className="fade-in" style={{display:'flex',flexDirection:'column',gap:'1rem'}}>
        <section className="glass-panel" style={{padding:'1rem', display:'grid', gap:'0.85rem'}}>
          <div style={{display:'flex', alignItems:'baseline', justifyContent:'space-between', gap:'0.7rem', flexWrap:'wrap'}}>
            <div>
              <h3 style={{margin:'0 0 0.22rem', fontSize:'0.95rem', fontWeight:800}}>자동 매수 후보 리스트</h3>
              <p style={{margin:0, fontSize:'0.73rem', color:'var(--text-secondary)'}}>
                체리형부식 3대 스크리닝, 전략센터 실시간 후보, 기존 수동 후보를 합쳐 우선 검토 종목을 정렬합니다.
              </p>
            </div>
            {autoBoard?.as_of ? (
              <span style={{fontSize:'0.7rem', color:'var(--text-secondary)'}}>최종 분석일 {autoBoard.as_of}</span>
            ) : null}
          </div>

          {autoBoardLoading ? (
            <div style={{fontSize:'0.78rem', color:'var(--text-secondary)'}}>자동 후보를 집계하는 중입니다.</div>
          ) : autoBoard?.summary ? (
            <>
              <div style={{display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(180px, 1fr))', gap:'0.7rem'}}>
                <div className="glass-panel" style={{padding:'0.8rem'}}>
                  <div style={{fontSize:'0.7rem', color:'var(--text-secondary)', marginBottom:'0.18rem'}}>전체 후보</div>
                  <div style={{fontSize:'0.96rem', fontWeight:800}}>{autoBoard.summary.candidate_count || 0}종목</div>
                </div>
                <div className="glass-panel" style={{padding:'0.8rem'}}>
                  <div style={{fontSize:'0.7rem', color:'var(--text-secondary)', marginBottom:'0.18rem'}}>체리형부식 포함</div>
                  <div style={{fontSize:'0.96rem', fontWeight:800}}>{autoBoard.summary.from_cherry || 0}종목</div>
                </div>
                <div className="glass-panel" style={{padding:'0.8rem'}}>
                  <div style={{fontSize:'0.7rem', color:'var(--text-secondary)', marginBottom:'0.18rem'}}>전략센터 포함</div>
                  <div style={{fontSize:'0.96rem', fontWeight:800}}>{autoBoard.summary.from_strategy_center || 0}종목</div>
                </div>
                <div className="glass-panel" style={{padding:'0.8rem'}}>
                  <div style={{fontSize:'0.7rem', color:'var(--text-secondary)', marginBottom:'0.18rem'}}>애널리스트 커버리지</div>
                  <div style={{fontSize:'0.96rem', fontWeight:800}}>{autoBoard.summary.with_analyst_coverage || 0}종목</div>
                </div>
              </div>

              <div style={{display:'flex', gap:'0.45rem', flexWrap:'wrap'}}>
                {[
                  ['all', '전체'],
                  ['agreement', '강한 공통합의'],
                  ['cherry_only', '체리형부만 강한 후보'],
                  ['analyst_only', '애널리스트만 강한 후보'],
                  ['strategy_overlap', '전략센터 2개↑ 겹침'],
                ].map(([key, label]) => (
                  <button
                    key={key}
                    onClick={() => setAutoFilter(key)}
                    style={{
                      padding:'0.28rem 0.72rem',
                      borderRadius:'999px',
                      border: autoFilter === key ? '1px solid #b45309' : '1px solid rgba(15,23,42,0.2)',
                      background: autoFilter === key ? 'rgba(217,119,6,0.16)' : 'transparent',
                      color: autoFilter === key ? '#b45309' : 'var(--text-secondary)',
                      cursor:'pointer',
                      fontSize:'0.72rem',
                      fontWeight: autoFilter === key ? 700 : 500,
                    }}
                  >
                    {label}
                  </button>
                ))}
              </div>

              <div style={{display:'grid', gap:'0.75rem'}}>
                {filteredAutoItems.slice(0, 15).map((item, idx) => (
                  <article key={item.stock_code} className="glass-panel" style={{padding:'0.9rem', display:'grid', gap:'0.55rem'}}>
                    <div style={{display:'flex', alignItems:'flex-start', justifyContent:'space-between', gap:'0.7rem', flexWrap:'wrap'}}>
                      <div>
                        <div style={{display:'flex', alignItems:'center', gap:'0.45rem', flexWrap:'wrap'}}>
                          <span style={{fontSize:'0.7rem', color:'#b45309', fontWeight:800}}>#{idx + 1}</span>
                          <button
                            onClick={() => { changeStock(item.stock_code); changeTab('analysis'); }}
                            style={{background:'transparent', border:'none', padding:0, cursor:'pointer', color:'inherit', textAlign:'left'}}
                          >
                            <strong style={{fontSize:'0.88rem'}}>{item.stock_name} ({item.stock_code})</strong>
                          </button>
                          <span className="chip chip--accent">통합점수 {item.score}</span>
                        </div>
                        <div style={{fontSize:'0.72rem', color:'var(--text-secondary)', marginTop:'0.16rem'}}>
                          {item.cherry_analysis?.value_chain_position || '밸류체인 분석중'} · {item.analyst_analysis?.coverage_count || 0}개 컨센서스
                        </div>
                      </div>
                      <div className="chip-row" style={{justifyContent:'flex-end'}}>
                        {(item.source_labels || []).map((label, i) => <span key={`${item.stock_code}-source-${i}`} className="chip chip--soft">{label}</span>)}
                        <button
                          onClick={() => openCompareModal(item)}
                          style={{padding:'0.25rem 0.6rem', borderRadius:'999px', border:'1px solid rgba(217,119,6,0.35)', background:'rgba(217,119,6,0.12)', color:'#b45309', cursor:'pointer', fontSize:'0.7rem', fontWeight:700}}
                        >
                          비교표 보기
                        </button>
                      </div>
                    </div>

                    <div style={{display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(230px, 1fr))', gap:'0.7rem'}}>
                      <div>
                        <div style={{fontSize:'0.69rem', color:'var(--text-secondary)', marginBottom:'0.2rem'}}>체리형부식 분석</div>
                        <div className="chip-row" style={{marginBottom:'0.35rem'}}>
                          {(item.cherry_analysis?.main_products || []).length
                            ? item.cherry_analysis.main_products.map((x, i) => <span key={`${item.stock_code}-mp-${i}`} className="chip">{x}</span>)
                            : <span className="muted">핵심 제품 정리 중</span>}
                        </div>
                        <div style={{fontSize:'0.74rem', lineHeight:1.55}}>
                          {(item.cherry_analysis?.bull_points || []).length
                            ? item.cherry_analysis.bull_points.join(' / ')
                            : item.why_buy_now}
                        </div>
                      </div>

                      <div>
                        <div style={{fontSize:'0.69rem', color:'var(--text-secondary)', marginBottom:'0.2rem'}}>애널리스트 분석</div>
                        <div className="chip-row" style={{marginBottom:'0.35rem'}}>
                          {(item.analyst_analysis?.positive_themes || []).length
                            ? item.analyst_analysis.positive_themes.map((x, i) => <span key={`${item.stock_code}-ap-${i}`} className="chip chip--soft">{x}</span>)
                            : <span className="muted">애널리스트 텍스트 적음</span>}
                        </div>
                        <div style={{fontSize:'0.73rem', color:'var(--text-secondary)', lineHeight:1.55}}>
                          평균 목표가 {item.analyst_analysis?.avg_target_price != null ? `${Math.round(item.analyst_analysis.avg_target_price).toLocaleString('ko-KR')}원` : '-'}
                          {item.analyst_analysis?.target_gap_pct != null ? ` · 현재가 대비 ${item.analyst_analysis.target_gap_pct > 0 ? '+' : ''}${item.analyst_analysis.target_gap_pct}%` : ''}
                        </div>
                      </div>

                      <div>
                        <div style={{fontSize:'0.69rem', color:'var(--text-secondary)', marginBottom:'0.2rem'}}>경쟁사 대비 왜 이 기업인가</div>
                        <div className="chip-row" style={{marginBottom:'0.35rem'}}>
                          {(item.peer_view?.peers || []).length
                            ? item.peer_view.peers.map((p, i) => <span key={`${item.stock_code}-peer-${i}`} className="chip chip--accent">{p.stock_name}</span>)
                            : <span className="muted">경쟁사 추리는 중</span>}
                        </div>
                        <div style={{fontSize:'0.74rem', lineHeight:1.55}}>
                          {item.peer_view?.why_this_company || '경쟁사 대비 우위 요약 준비 중'}
                        </div>
                      </div>
                    </div>

                    {item.cherry_analysis?.period_summary && (
                      <div style={{fontSize:'0.71rem', color:'var(--text-secondary)', borderTop:'1px solid rgba(15,23,42,0.2)', paddingTop:'0.5rem'}}>
                        기간별 학습 메모: {item.cherry_analysis.period_summary}
                      </div>
                    )}
                  </article>
                ))}
              </div>
            </>
          ) : (
            <div style={{fontSize:'0.78rem', color:'var(--text-secondary)'}}>자동 후보 데이터를 아직 만들지 못했습니다.</div>
          )}
        </section>

        {compareModal && (
          <div
            style={{position:'fixed', inset:0, background:'rgba(0,0,0,0.62)', display:'flex', alignItems:'center', justifyContent:'center', zIndex:120}}
            onClick={(e) => { if (e.target === e.currentTarget) setCompareModal(null); }}
          >
            <div className="glass-panel" style={{width:'min(1100px, 92vw)', maxHeight:'85vh', overflow:'auto', padding:'1.1rem'}}>
              <div style={{display:'flex', alignItems:'flex-start', justifyContent:'space-between', gap:'0.8rem', marginBottom:'0.85rem'}}>
                <div>
                  <h3 style={{margin:'0 0 0.18rem', fontSize:'0.98rem', fontWeight:800}}>
                    {compareModal.stock_name} 경쟁사 비교표
                  </h3>
                  <p style={{margin:0, fontSize:'0.73rem', color:'var(--text-secondary)'}}>
                    왜 {compareModal.stock_name}를 먼저 봐야 하는지 경쟁사와 나란히 비교합니다.
                  </p>
                </div>
                <button
                  onClick={() => setCompareModal(null)}
                  style={{background:'transparent', border:'1px solid rgba(15,23,42,0.2)', color:'var(--text-secondary)', borderRadius:'8px', cursor:'pointer', padding:'0.3rem 0.7rem'}}
                >
                  닫기
                </button>
              </div>

              <div style={{marginBottom:'0.8rem', padding:'0.75rem 0.9rem', borderRadius:'10px', background:'rgba(217,119,6,0.08)', border:'1px solid rgba(217,119,6,0.18)', fontSize:'0.78rem', lineHeight:1.6}}>
                <strong style={{color:'#b45309'}}>한줄 판단</strong>
                <div style={{marginTop:'0.2rem'}}>{compareModal.peer_view?.why_this_company || '경쟁사 대비 우위 요약 준비 중'}</div>
              </div>

              {compareLoading ? (
                <div style={{fontSize:'0.8rem', color:'var(--text-secondary)'}}>비교표를 생성하는 중입니다.</div>
              ) : compareData?.items?.length ? (
                <div style={{overflowX:'auto'}}>
                  <table className="premium-table" style={{width:'100%', minWidth:'980px'}}>
                    <thead>
                      <tr>
                        <th style={{textAlign:'left'}}>기업</th>
                        <th style={{textAlign:'left'}}>사업 포지션</th>
                        <th style={{textAlign:'left'}}>핵심 제품</th>
                        <th style={{textAlign:'left'}}>차별점</th>
                        <th style={{textAlign:'left'}}>강세 논거</th>
                        <th style={{textAlign:'right'}}>현재가</th>
                        <th style={{textAlign:'right'}}>평균 목표가</th>
                        <th style={{textAlign:'center'}}>커버리지</th>
                      </tr>
                    </thead>
                    <tbody>
                      {compareData.items.map((row, rowIdx) => {
                        const isPrimary = row.stock_code === compareModal.stock_code;
                        return (
                          <tr key={row.stock_code} style={{background:isPrimary ? 'rgba(217,119,6,0.08)' : undefined}}>
                            <td>
                              <div style={{fontWeight:800, color:isPrimary ? '#b45309' : undefined}}>
                                {row.stock_name} {isPrimary ? '★' : ''}
                              </div>
                              <div style={{fontSize:'0.68rem', color:'var(--text-secondary)'}}>{row.stock_code}</div>
                            </td>
                            <td style={{fontSize:'0.75rem'}}>{row.value_chain_position || '-'}</td>
                            <td style={{fontSize:'0.74rem'}}>
                              {(row.main_products || []).length ? row.main_products.slice(0, 3).join(', ') : '-'}
                            </td>
                            <td style={{fontSize:'0.74rem'}}>
                              {(row.differentiations || []).length ? row.differentiations.slice(0, 2).join(' / ') : '-'}
                            </td>
                            <td style={{fontSize:'0.74rem'}}>
                              {(row.bull_points || []).length ? row.bull_points[0] : '-'}
                            </td>
                            <td style={{textAlign:'right', fontSize:'0.74rem'}}>
                              {row.current_price != null ? `${Math.round(row.current_price).toLocaleString('ko-KR')}원` : '-'}
                            </td>
                            <td style={{textAlign:'right', fontSize:'0.74rem', color:'#b45309', fontWeight:700}}>
                              {row.analyst_view?.avg_target_price != null ? `${Math.round(row.analyst_view.avg_target_price).toLocaleString('ko-KR')}원` : '-'}
                            </td>
                            <td style={{textAlign:'center', fontSize:'0.74rem'}}>
                              {(row.analyst_view?.consensus_count || 0) + (row.analyst_view?.extract_count || 0)}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div style={{fontSize:'0.8rem', color:'var(--text-secondary)'}}>비교 가능한 경쟁사 데이터가 부족합니다.</div>
              )}
            </div>
          </div>
        )}

        {/* 헤더 */}
        <div className="glass-panel" style={{padding:'1rem 1.2rem',display:'flex',alignItems:'center',justifyContent:'space-between',flexWrap:'wrap',gap:'0.75rem',position:'relative'}}>
          <div style={{display:'flex',alignItems:'center',gap:'0.6rem'}}>
            <Target size={20} color="#b45309"/>
            <h2 style={{fontSize:'1rem',fontWeight:700}}>매수 후보 시그널 보드</h2>
            <span style={{padding:'0.15rem 0.6rem',background:'rgba(217,119,6,0.15)',borderRadius:'20px',fontSize:'0.72rem',color:'#b45309'}}>
              {candidates.length}종목
            </span>
          </div>
          <div style={{display:'flex',gap:'0.5rem',position:'relative'}}>
            <input value={addQuery} onChange={e=>setAddQuery(e.target.value)}
              placeholder="종목명 검색 후 추가..."
              style={{padding:'0.4rem 0.8rem',borderRadius:'8px',background:'rgba(15,23,42,0.06)',
                border:'1px solid var(--glass-border)',color:'var(--text-primary)',fontSize:'0.82rem',width:'200px'}}/>
            {showDrop && searchRes.length>0 && (
              <div style={{position:'absolute',top:'100%',left:0,right:0,marginTop:'3px',
                background:'rgba(255,255,255,0.97)',border:'1px solid var(--glass-border)',
                borderRadius:'8px',zIndex:50,overflow:'hidden',boxShadow:'0 8px 24px rgba(0,0,0,0.5)'}}>
                {searchRes.slice(0,8).map((item,i)=>(
                  <div key={i} onClick={()=>addCandidate(item.code,item.name)}
                    style={{padding:'0.5rem 0.8rem',cursor:'pointer',display:'flex',justifyContent:'space-between',
                      borderBottom:'1px solid rgba(15,23,42,0.2)',fontSize:'0.82rem'}}
                    onMouseEnter={e=>e.currentTarget.style.background='rgba(217,119,6,0.1)'}
                    onMouseLeave={e=>e.currentTarget.style.background='transparent'}>
                    <span style={{fontWeight:600}}>{item.name}</span>
                    <span style={{color:'var(--text-secondary)'}}>{item.code}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
          <div style={{fontSize:'0.72rem',color:'rgba(15,23,42,0.88)'}}>
            💡 행 더블클릭 → 목표가/기준일 수정 가능
          </div>
        </div>

        {/* 테이블 */}
        {loading ? (
          <div style={{textAlign:'center',padding:'3rem',color:'var(--text-secondary)'}}>로딩 중...</div>
        ) : candidates.length === 0 ? (
          <div className="glass-panel" style={{padding:'3rem',textAlign:'center',color:'var(--text-secondary)'}}>
            <Target size={40} style={{margin:'0 auto 1rem',display:'block',opacity:0.3}}/>
            <p>매수 후보 종목을 추가해주세요.</p>
          </div>
        ) : (
          <div className="glass-panel" style={{overflow:'clip'}}>
            <table className="premium-table" style={{width:'100%',minWidth:'1100px'}}>
              <thead><tr>
                <th style={{minWidth:'110px'}}>기업명</th>
                <th style={{textAlign:'right',minWidth:'80px'}}>시총</th>
                <th style={{textAlign:'center',minWidth:'65px'}}>매수신호</th>
                <th style={{textAlign:'right',minWidth:'80px'}}>현재가</th>
                <th style={{textAlign:'right',minWidth:'70px'}}>변동(%)</th>
                <th style={{textAlign:'right',minWidth:'85px'}}>목표매수가</th>
                <th style={{textAlign:'center',minWidth:'130px',cursor:'pointer'}}>
                  {editRefDate1 ? (
                    <input value={refDate1Label} onChange={e=>setRefDate1Label(e.target.value)}
                      onBlur={()=>{setEditRefDate1(false);}}
                      onKeyDown={e=>{ if(e.key==='Enter') setEditRefDate1(false); }}
                      autoFocus style={{width:'100px',padding:'2px 4px',borderRadius:'4px',
                        background:'rgba(15,23,42,0.1)',border:'1px solid #b45309',
                        color:'var(--text-primary)',fontSize:'0.72rem',textAlign:'center'}}/>
                  ) : (
                    <span onClick={()=>setEditRefDate1(true)}
                      title="클릭하여 날짜 변경"
                      style={{color:'#b45309',cursor:'pointer',textDecoration:'underline dotted'}}>
                      {refDate1Label} 대비 ✎
                    </span>
                  )}
                </th>
                <th style={{textAlign:'center',minWidth:'130px',cursor:'pointer'}}>
                  {editRefDate2 ? (
                    <input value={refDate2Label} onChange={e=>setRefDate2Label(e.target.value)}
                      onBlur={()=>setEditRefDate2(false)}
                      onKeyDown={e=>{ if(e.key==='Enter') setEditRefDate2(false); }}
                      autoFocus style={{width:'100px',padding:'2px 4px',borderRadius:'4px',
                        background:'rgba(15,23,42,0.1)',border:'1px solid #b45309',
                        color:'var(--text-primary)',fontSize:'0.72rem',textAlign:'center'}}/>
                  ) : (
                    <span onClick={()=>setEditRefDate2(true)}
                      title="클릭하여 날짜 변경"
                      style={{color:'#b45309',cursor:'pointer',textDecoration:'underline dotted'}}>
                      {refDate2Label} 대비 ✎
                    </span>
                  )}
                </th>
                <th style={{textAlign:'left',minWidth:'180px'}}>추세추종 / 차트신호</th>
                <th style={{minWidth:'70px'}}></th>
              </tr></thead>
              <tbody>
                {candidates.map(h => {
                  const sig = SIG[h.trade_signal] || SIG.hold;
                  const isEdit = editId === h.stock_code;
                  return (
                    <tr key={h.stock_code}
                      onDoubleClick={()=>{ setEditId(h.stock_code); setEditForm({
                        target_price: h.target_price||'',
                        ref_date1: h.ref_date1||'', ref_price1: h.ref_price1||'',
                        ref_date2: h.ref_date2||'', ref_price2: h.ref_price2||'',
                        memo: h.memo||'',
                      }); }}
                      style={{cursor:'pointer',background:isEdit?'rgba(217,119,6,0.05)':undefined}}>

                      {/* 기업명 */}
                      <td onClick={()=>{changeStock(h.stock_code);changeTab('analysis');}}>
                        <div style={{fontWeight:700,fontSize:'0.85rem',color:'var(--text-primary)',cursor:'pointer'}}>
                          {h.stock_name}
                        </div>
                        <div style={{fontSize:'0.68rem',color:'var(--text-secondary)'}}>{h.stock_code}</div>
                      </td>

                      {/* 시총 */}
                      <td style={{textAlign:'right',fontSize:'0.8rem',color:'var(--text-secondary)'}}>{fmtMkt(h.mktcap)}</td>

                      {/* 매수 신호등 */}
                      <td style={{textAlign:'center'}}>
                        <div title={h.trade_reason} style={{display:'inline-flex',flexDirection:'column',alignItems:'center',
                          padding:'2px 6px',borderRadius:'6px',background:sig.bg,cursor:'help'}}>
                          <span style={{fontSize:'1rem',lineHeight:1}}>{sig.emoji}</span>
                          <span style={{fontSize:'0.58rem',color:sig.color,fontWeight:700}}>{sig.label}</span>
                        </div>
                      </td>

                      {/* 현재가 */}
                      <td style={{textAlign:'right',fontWeight:700,fontSize:'0.88rem'}}>
                        {h.current_price ? fp(h.current_price)+'원' : '-'}
                      </td>

                      {/* 등락률 */}
                      <td style={{textAlign:'right',fontWeight:600,color:pc(h.change_pct)}}>
                        {pctStr(h.change_pct)}
                      </td>

                      {/* 목표매수가 */}
                      <td style={{textAlign:'right'}}>
                        {isEdit ? (
                          <input value={editForm.target_price} onChange={e=>setEditForm(p=>({...p,target_price:e.target.value}))}
                            style={inputSt} placeholder="목표가"/>
                        ) : (
                          <span style={{fontSize:'0.85rem',color:'#b45309',fontWeight:700}}>
                            {h.target_price ? fp(h.target_price)+'원' : <span style={{color:'rgba(15,23,42,0.88)',fontSize:'0.75rem'}}>미설정</span>}
                          </span>
                        )}
                        {h.target_price && h.current_price && !isEdit && (() => {
                          const diff = ((h.current_price - h.target_price) / h.target_price * 100);
                          const reached = h.current_price <= h.target_price;
                          return (
                            <div style={{fontSize:'0.65rem',marginTop:'2px',fontWeight:600,
                              color:reached?'#15803d':'rgba(15,23,42,0.88)'}}>
                              {reached
                                ? '✓ 목표가 ▼'+Math.abs(diff).toFixed(1)+'%'
                                : '▲ '+diff.toFixed(1)+'% 위'}
                            </div>
                          );
                        })()}
                      </td>

                      {/* 기준일1 대비 */}
                      <td style={{textAlign:'center'}}>
                        {isEdit ? (
                          <div style={{display:'flex',flexDirection:'column',gap:'2px'}}>
                            <input value={editForm.ref_date1} onChange={e=>setEditForm(p=>({...p,ref_date1:e.target.value}))}
                              style={inputSt} placeholder="2026-01-01"/>
                            <input value={editForm.ref_price1} onChange={e=>setEditForm(p=>({...p,ref_price1:e.target.value}))}
                              style={inputSt} placeholder="기준가"/>
                          </div>
                        ) : h.ref_price1 ? (
                          <div style={{textAlign:'center'}}>
                            <div style={{fontSize:'0.7rem',color:'var(--text-secondary)'}}>{fp(h.ref_price1)}원</div>
                            <div style={{fontSize:'0.85rem',fontWeight:700,color:pc(h.ref_chg1)}}>{pctStr(h.ref_chg1)}</div>
                          </div>
                        ) : <span style={{color:'rgba(15,23,42,0.88)',fontSize:'0.7rem'}}>미설정</span>}
                      </td>

                      {/* 기준일2 대비 */}
                      <td style={{textAlign:'center'}}>
                        {isEdit ? (
                          <div style={{display:'flex',flexDirection:'column',gap:'2px'}}>
                            <input value={editForm.ref_date2} onChange={e=>setEditForm(p=>({...p,ref_date2:e.target.value}))}
                              style={inputSt} placeholder="2025-10-01"/>
                            <input value={editForm.ref_price2} onChange={e=>setEditForm(p=>({...p,ref_price2:e.target.value}))}
                              style={inputSt} placeholder="기준가"/>
                          </div>
                        ) : h.ref_price2 ? (
                          <div style={{textAlign:'center'}}>
                            <div style={{fontSize:'0.7rem',color:'var(--text-secondary)'}}>{fp(h.ref_price2)}원</div>
                            <div style={{fontSize:'0.85rem',fontWeight:700,color:pc(h.ref_chg2)}}>{pctStr(h.ref_chg2)}</div>
                          </div>
                        ) : <span style={{color:'rgba(15,23,42,0.88)',fontSize:'0.7rem'}}>미설정</span>}
                      </td>

                      {/* 추세추종 / 차트신호 */}
                      <td>
                        <div title={h.trade_reason} style={{fontSize:'0.72rem',color:sig.color,lineHeight:1.4,cursor:'help'}}>
                          {h.trade_reason ? h.trade_reason.split('[')[0].trim() : '-'}
                        </div>
                        {h.trade_reason && h.trade_reason.includes('[') && (
                          <div style={{fontSize:'0.62rem',color:'rgba(15,23,42,0.88)',marginTop:'2px'}}>
                            {h.trade_reason.match(/\[.*?\]/)?.[0]}
                          </div>
                        )}
                      </td>

                      {/* 액션 버튼 */}
                      <td>
                        {isEdit ? (
                          <div style={{display:'flex',flexDirection:'column',gap:'3px'}}>
                            <button onClick={()=>saveEdit(h.stock_code)}
                              style={{padding:'0.2rem 0.5rem',borderRadius:'4px',border:'none',
                                background:'#b45309',color:'#000',cursor:'pointer',fontSize:'0.72rem',fontWeight:700}}>저장</button>
                            <button onClick={()=>{setEditId(null);setEditForm({});}}
                              style={{padding:'0.2rem 0.5rem',borderRadius:'4px',
                                border:'1px solid var(--glass-border)',background:'transparent',
                                color:'var(--text-secondary)',cursor:'pointer',fontSize:'0.72rem'}}>취소</button>
                          </div>
                        ) : (
                          <button onClick={()=>deleteCandidate(h.stock_code)}
                            style={{padding:'0.2rem 0.45rem',borderRadius:'4px',border:'none',
                              background:'rgba(220,38,38,0.12)',color:'#dc2626',cursor:'pointer',fontSize:'0.72rem'}}>삭제</button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* 범례 */}
        <div className="glass-panel" style={{padding:'0.75rem 1rem',display:'flex',gap:'1rem',flexWrap:'wrap',alignItems:'center'}}>
          <span style={{fontSize:'0.72rem',color:'rgba(15,23,42,0.88)',fontWeight:600}}>신호 기준:</span>
          {Object.entries(SIG).map(([k,v])=>(
            <span key={k} style={{fontSize:'0.7rem',color:v.color}}>
              {v.emoji} {v.label}
            </span>
          ))}
          <span style={{fontSize:'0.68rem',color:'rgba(15,23,42,0.88)',marginLeft:'auto'}}>
            더블클릭 → 목표가/기준일/기준가 수정
          </span>
          <div style={{flexBasis:'100%',fontSize:'0.64rem',color:'var(--text-muted)',lineHeight:1.7,marginTop:'0.3rem'}}>
            <b>진입 기준</b>(백테스트 채택 전략의 진입 조건, 기계적 신호 — 투자 자문 아님) ·
            <b> 피크Easy 진입</b>: 52주 신고가권(고점×0.995 이상) + 20일선 &gt; 60일선 + 현재가 &gt; 20일선 + 거래량 재증가(5일 평균 &gt; 20일 평균×1.3) ·
            <b> 모멘텀Easy 진입</b>: 5일선 &gt; 20일선 + 현재가 ≥ 20일선×0.97 + 기관 또는 외국인 5일 순매수 ·
            <b> 대기</b>: 상승 추세지만 위 조건 미충족(부족한 조건 표시) ·
            <b> 반등 대기</b>: 20일선 &lt; 60일선인데 현재가가 20일선 위 — 골든크로스 전까지 대기 ·
            <b> 진입불가</b>: 추세 약화(5일선 &lt; 20일선×0.96) 또는 하락 추세(현재가 &lt; 20일선 &lt; 60일선).
            원 전략의 '주도 섹터 상위'·'KOSPI 대비 상대강도' 조건은 이 화면에서 확인하지 않습니다.
          </div>
        </div>
      </div>
    );
  };


// ── PortfolioView (module-level: App 재렌더와 무관하게 안정적인 컴포넌트 identity 유지, changeStock/changeTab 등은 props로 전달) ──
  const PortfolioView = ({ changeStock, changeTab, collecting, setCollecting, fetchWatchlist }) => {
    const [portfolio, setPortfolio]     = React.useState([]);
    const [transactions, setTransactions] = React.useState([]);
    const [tab, setTab]                 = React.useState("holdings");
    const [kakaoText, setKakaoText]     = React.useState("");
    const [parsedTx, setParsedTx]       = React.useState([]);
    const [showModal, setShowModal]     = React.useState(false);
    // 더블클릭 인라인 편집
    const [editRow, setEditRow]         = React.useState(null);
    const [editForm, setEditForm]       = React.useState({});
    const [editCodePreview, setEditCodePreview] = React.useState(null); // 검색된 새 코드 미리보기
    const [form, setForm] = React.useState({
      stock_code:"", stock_name:"", sector:"", tx_type:"buy",
      quantity:"", price:"", tx_date:"", memo:""
    });
    const [autoSummary, setAutoSummary] = React.useState(null);
    const [autoLoading, setAutoLoading] = React.useState(false);
    const [autoError, setAutoError] = React.useState('');
    const [portfolioCompare, setPortfolioCompare] = React.useState(null);
    const [portfolioCompareLoading, setPortfolioCompareLoading] = React.useState(false);
    const [portfolioCompareExpanded, setPortfolioCompareExpanded] = React.useState({});
    const [portfolioCompareRequested, setPortfolioCompareRequested] = React.useState(false);

    const load = async () => {
      const p = await fetch(API('/api/portfolio')).then(r=>r.ok?r.json():[]);
      setPortfolio(p);
    };
    const loadTransactions = async () => {
      const t = await fetch(API('/api/portfolio/transactions')).then(r=>r.ok?r.json():[]);
      setTransactions(t);
    };

    // ── 실시간 1분 폴링: /api/realtime/prices 로 현재가·손익만 갱신 ──
    const [realtimeMeta, setRealtimeMeta] = React.useState({ updated_at: '', market_open: false });
    React.useEffect(() => {
      load();

      const applyRealtime = async () => {
        try {
          const res = await fetch(API('/api/realtime/prices'));
          if (!res.ok) return;
          const rt = await res.json();
          setRealtimeMeta({ updated_at: rt.updated_at, market_open: rt.market_open });
          if (rt?.summary) setRtSummary(rt.summary);
          setPortfolio(prev => prev.map(h => {
            const r = rt.holdings[h.stock_code];
            if (!r) return h;
            return { ...h,
              current_price: r.current_price,
              change_pct:    r.change_pct,
              profit:        r.profit,
              profit_pct:    r.profit_pct,
              total_value:   r.total_value,
              buy_total:     r.buy_total,
            };
          }));
        } catch { /* 의도적으로 무시 */ }
      };

      // 장 시간: 1분 / 장 외: 5분 (초기 1회는 즉시)
      applyRealtime();
      const iv=isKRMarketOpen()?setInterval(applyRealtime,60000):null;
      const syncHoldings = () => load().catch(() => {});
      const onVisible = () => {
        if (document.visibilityState === 'visible') syncHoldings();
      };
      window.addEventListener('focus', syncHoldings);
      document.addEventListener('visibilitychange', onVisible);
      const holdingsIv = setInterval(syncHoldings, 60000);
      return ()=>{
        if(iv)clearInterval(iv);
        clearInterval(holdingsIv);
        window.removeEventListener('focus', syncHoldings);
        document.removeEventListener('visibilitychange', onVisible);
      };
    }, []);

    React.useEffect(() => {
      if (tab === 'tx' && transactions.length === 0) {
        loadTransactions();
      }
    }, [tab]);

    // 섹터 그룹핑
    const groups = React.useMemo(()=>{
      const g = {};
      portfolio.forEach(h=>{ const s=h.sector||"기타"; if(!g[s]) g[s]=[]; g[s].push(h); });
      // 섹터 내 종목: 평가금액 내림차순 정렬
      Object.keys(g).forEach(s => g[s].sort((a,b) => b.total_value - a.total_value));
      // 섹터 자체도 섹터 합계 평가금액 내림차순
      return Object.fromEntries(
        Object.entries(g).sort((a,b) => {
          const sa = a[1].reduce((s,h)=>s+h.total_value,0);
          const sb = b[1].reduce((s,h)=>s+h.total_value,0);
          return sb - sa;
        })
      );
    }, [portfolio]);

    // 총합: realtime API summary 우선, 없으면 portfolio 로컬 합산
    const [rtSummary, setRtSummary] = React.useState(null);

    const totalBuy       = rtSummary?.total_buy    ?? portfolio.reduce((s,h)=>s+h.buy_total, 0);
    const totalVal       = rtSummary?.total_value   ?? portfolio.reduce((s,h)=>s+h.total_value, 0);
    const totalProfit    = rtSummary?.total_profit  ?? portfolio.reduce((s,h)=>s+h.profit, 0);
    const totalProfitPct = rtSummary?.total_profit_pct
      ?? (totalBuy > 0 ? ((totalVal-totalBuy)/totalBuy*100).toFixed(2) : 0);
    // ── [버그 ② 수정] 전일 대비 당일 손익 ──────────────────────
    const dailyProfit    = rtSummary?.daily_profit
      ?? portfolio.reduce((s,h) => s + (h.daily_profit ?? 0), 0);
    const dailyProfitPct = rtSummary?.daily_profit_pct
      ?? (totalVal > 0 && dailyProfit !== 0 ? ((dailyProfit / (totalVal - dailyProfit)) * 100).toFixed(2) : null);
    const hasDailyData   = dailyProfit !== 0 || rtSummary?.daily_profit != null;

    const fp  = v => v!=null ? Math.round(v).toLocaleString('ko-KR') : '-';
    const pct = v => v!=null ? `${v>0?'+':''}${v}%` : '-';
    const pc  = v => v>0?'#dc2626':v<0?'#2563eb':'inherit';

    // ── 더블클릭 편집 ──────────────────────────────────────────
    const startEdit = (h) => {
      setEditRow(h.stock_code);
      setEditCodePreview(null);
      setEditForm({
        stock_name: h.stock_name,
        sector:     h.sector || "",
        avg_price:  h.avg_price,
        quantity:   h.quantity,
      });
    };

    const cancelEdit = () => { setEditRow(null); setEditForm({}); setEditCodePreview(null); };

    // 종목명 변경 시 티커 미리보기
    const handleNameChange = async (name) => {
      setEditForm(p => ({...p, stock_name: name}));
      if (name.length < 2) { setEditCodePreview(null); return; }
      try {
        const r = await fetch(API(`/api/search?q=${encodeURIComponent(name)}`));
        if (r.ok) {
          const results = await r.json();
          setEditCodePreview(results.length > 0 ? results[0] : null);
        }
      } catch { /* 의도적으로 무시 */ }
    };

    const saveEdit = async (stock_code) => {
      // PUT API: 종목명 변경 시 ticker_mapper로 새 코드 자동 조회
      const res = await fetch(API(`/api/portfolio/${stock_code}`), {
        method: 'PUT',
        headers: {'Content-Type':'application/json'},
        body: JSON.stringify({
          stock_name: editForm.stock_name,
          sector:     editForm.sector,
          quantity:   Number(editForm.quantity),
          avg_price:  Number(editForm.avg_price),
        }),
      });
      if (res.ok) {
        const data = await res.json();
        // ── [버그 ① 수정] 저장 즉시 로컬 state 먼저 반영 (load() 재호출로 인한 원복 방지) ──
        const newCode = data.code_changed ? data.new_code : stock_code;
        setPortfolio(prev => prev.map(h => {
          if (h.stock_code !== stock_code) return h;
          const updated = {
            ...h,
            stock_name: data.stock_name || editForm.stock_name,
            sector:     editForm.sector,
            quantity:   Number(editForm.quantity),
            avg_price:  Number(editForm.avg_price),
            stock_code: newCode,
          };
          // 수량 변경 시 buy_total / total_value / profit 재계산
          updated.buy_total   = updated.avg_price * updated.quantity;
          updated.total_value = (h.current_price || h.avg_price) * updated.quantity;
          updated.profit      = updated.total_value - updated.buy_total;
          updated.profit_pct  = updated.buy_total > 0
            ? Number(((updated.total_value - updated.buy_total) / updated.buy_total * 100).toFixed(2))
            : 0;
          return updated;
        }));
        if (data.code_changed) {
          alert(`종목코드가 변경되었습니다: ${stock_code} → ${data.new_code} (${data.stock_name})\n주가 데이터를 백그라운드에서 수집합니다.`);
          fetchWatchlist();
        }
        // 서버 저장 완료 후 1.5초 뒤 재동기화 (즉시 load() 하면 서버 반영 전 원복될 수 있음)
        setTimeout(load, 1500);
      }
      setEditRow(null); setEditForm({}); setEditCodePreview(null);
    };

    // ── 카카오 파싱 ────────────────────────────────────────────
    const handleKakaoParse = async () => {
      const res = await fetch(API('/api/portfolio/kakao-parse'), {
        method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({text: kakaoText}),
      });
      if(res.ok){ const d=await res.json(); setParsedTx(d.parsed||[]); }
    };

    const applyParsed = async (item) => {
      if(!item.valid) return;
      await fetch(API('/api/portfolio/transaction'), {
        method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({stock_code:item.stock_code, stock_name:item.stock_name,
          tx_type:item.tx_type, quantity:item.quantity, price:item.price, memo:item.raw}),
      });
      load(); setParsedTx(prev=>prev.filter(p=>p!==item));
    };

    const saveTx = async () => {
      if(!form.stock_code || !form.quantity || !form.price) {
        alert('종목코드, 수량, 단가는 필수 입력 항목입니다.');
        return;
      }
      const qty   = Number(form.quantity);
      const price = Number(form.price);
      if(qty <= 0 || price <= 0) {
        alert('수량과 단가는 0보다 커야 합니다.');
        return;
      }
      // 매도 시 보유 수량 확인
      if(form.tx_type === 'sell') {
        const holding = portfolio.find(h => h.stock_code === form.stock_code);
        if(!holding) {
          if(!window.confirm(`${form.stock_code} 종목이 포트폴리오에 없습니다. 계속하시겠습니까?`)) return;
        } else if(holding.quantity < qty) {
          if(!window.confirm(`보유 수량(${Math.round(holding.quantity)}주)보다 매도 수량(${qty}주)이 많습니다. 계속하시겠습니까?`)) return;
        }
      }
      try {
        const res = await fetch(API('/api/portfolio/transaction'), {
          method:'POST', headers:{'Content-Type':'application/json'},
          body: JSON.stringify({...form, quantity: qty, price: price}),
        });
        if(!res.ok) {
          const err = await res.json().catch(()=>({}));
          alert('저장 실패: ' + (err.detail || res.status));
          return;
        }
        setShowModal(false);
        setForm({stock_code:"",stock_name:"",sector:"",tx_type:"buy",quantity:"",price:"",tx_date:"",memo:""});
        load();
      } catch(e) {
        alert('오류 발생: ' + e.message);
      }
    };

    const deleteHolding = async (stock_code) => {
      if(!window.confirm(`${stock_code} 보유종목을 삭제하시겠습니까?`)) return;
      await fetch(API(`/api/portfolio/${stock_code}`), { method:'DELETE' });
      load();
    };

    const inputStyle = {
      padding:'0.25rem 0.4rem', borderRadius:'4px', fontSize:'0.82rem',
      background:'rgba(15,23,42,0.1)', border:'1px solid var(--accent-mint)',
      color:'var(--text-primary)', width:'100%', textAlign:'right',
    };

    const collectingCount = portfolio.filter(h => h.collecting).length;
    const noDataCount     = portfolio.filter(h => h.has_price === false).length;
    const loadAutoTrading = async () => {
      try {
        setAutoLoading(true);
        setAutoError('');
        const res = await fetch(API('/api/kis-trading/account/summary'));
        if (!res.ok) {
          const msg = `계좌 요약 조회 실패 (HTTP ${res.status})`;
          setAutoSummary(null);
          setAutoError(msg);
          return;
        }
        const s = await res.json();
        setAutoSummary(s || null);
        if (!s?.summary) setAutoError('계좌 요약 데이터가 비어 있습니다.');
      } catch (e) {
        setAutoSummary(null);
        setAutoError(`계좌 요약 조회 오류: ${e?.message || e}`);
      } finally {
        setAutoLoading(false);
      }
    };
    React.useEffect(() => {
      if (tab === 'auto') loadAutoTrading();
    }, [tab]);

    React.useEffect(() => {
      if (!portfolioCompareRequested || portfolioCompare || portfolioCompareLoading) return;
      let cancelled = false;
      const loadPortfolioCompare = async () => {
        try {
          setPortfolioCompareLoading(true);
          const res = await fetch(API('/api/company-intelligence/portfolio/compare?limit=30'));
          const data = res.ok ? await res.json() : null;
          if (!cancelled) setPortfolioCompare(data);
        } catch {
          if (!cancelled) setPortfolioCompare(null);
        } finally {
          if (!cancelled) setPortfolioCompareLoading(false);
        }
      };
      loadPortfolioCompare();
      return () => { cancelled = true; };
    }, [portfolioCompareRequested]);

    return (
      <div className="fade-in" style={{display:'flex',flexDirection:'column',gap:'1rem'}}>

        {/* 실시간 갱신 상태 뱃지 */}
        <div style={{display:'flex',alignItems:'center',gap:'0.6rem',fontSize:'0.75rem',color:'var(--text-secondary)',paddingLeft:'0.2rem'}}>
          <span style={{
            width:'7px', height:'7px', borderRadius:'50%',
            background: realtimeMeta.market_open ? 'var(--accent-mint)' : '#888',
            display:'inline-block',
            animation: realtimeMeta.market_open ? 'spin 2s linear infinite' : 'none',
          }}/>
          {realtimeMeta.market_open
            ? <span style={{color:'var(--accent-mint)',fontWeight:600}}>장 운영 중 — 1분마다 자동 갱신</span>
            : <span>장 마감 (다음 갱신: 09:00)</span>}
          {realtimeMeta.updated_at && (
            <span style={{marginLeft:'0.3rem'}}>· 마지막 업데이트: {realtimeMeta.updated_at}</span>
          )}
        </div>

        {/* 수집 중 배너 */}
        {(collectingCount > 0 || noDataCount > 0) && (
          <div style={{padding:'0.65rem 1rem',background:'rgba(37,99,235,0.08)',border:'1px solid rgba(37,99,235,0.25)',borderRadius:'8px',display:'flex',alignItems:'center',gap:'0.75rem'}}>
            <div style={{width:'10px',height:'10px',borderRadius:'50%',border:'2px solid var(--accent-mint)',borderTopColor:'transparent',animation:'spin 0.8s linear infinite',flexShrink:0}}/>
            <span style={{fontSize:'0.82rem',color:'var(--accent-mint)',fontWeight:600}}>
              {collectingCount > 0
                ? `${collectingCount}개 종목 실시간 데이터 수집 중... (20초마다 자동 새로고침)`
                : `${noDataCount}개 종목 주가 데이터 없음 — 조회 시 자동 수집됩니다.`}
            </span>
            <button onClick={load} style={{marginLeft:'auto',padding:'0.2rem 0.7rem',borderRadius:'4px',border:'1px solid rgba(37,99,235,0.4)',background:'transparent',color:'var(--accent-mint)',cursor:'pointer',fontSize:'0.75rem',whiteSpace:'nowrap'}}>
              지금 새로고침
            </button>
          </div>
        )}

        {/* 요약 카드 — 스크롤해도 상단 고정 */}
        <div style={{
          position:'sticky', top:0, zIndex:10,
          background:'var(--bg-dark)', paddingBottom:'0.5rem',
          marginBottom:'-0.5rem',
        }}>
        <div style={{display:'grid',gridTemplateColumns:'repeat(3,1fr)',gap:'0.75rem'}}>
          <div className="glass-panel" style={{padding:'1rem'}}>
            <p style={{fontSize:'0.75rem',color:'var(--text-secondary)',marginBottom:'0.3rem'}}>매입 총액</p>
            <h3 style={{fontSize:'1.05rem'}}>{fp(totalBuy)}원</h3>
          </div>
          <div className="glass-panel" style={{padding:'1rem'}}>
            <p style={{fontSize:'0.75rem',color:'var(--text-secondary)',marginBottom:'0.3rem'}}>평가 총액</p>
            <h3 style={{fontSize:'1.05rem',color:pc(totalVal-totalBuy)}}>{fp(totalVal)}원</h3>
          </div>
          <div className="glass-panel" style={{padding:'1rem'}}>
            <p style={{fontSize:'0.75rem',color:'var(--text-secondary)',marginBottom:'0.3rem'}}>총 손익</p>
            <h3 style={{fontSize:'1.05rem',color:pc(totalProfit)}}>
              {totalProfit>=0?'+':''}{fp(totalProfit)}원
            </h3>
            <p style={{fontSize:'0.78rem',color:pc(totalProfit),marginTop:'0.2rem',fontWeight:600}}>
              {Number(totalProfitPct)>=0?'+':''}{totalProfitPct}%
            </p>
            {/* [버그 ② 수정] 전일 대비 당일 손익 표시 */}
            {hasDailyData && (
              <div style={{marginTop:'0.4rem',paddingTop:'0.4rem',borderTop:'1px solid rgba(15,23,42,0.2)'}}>
                <p style={{fontSize:'0.68rem',color:'var(--text-secondary)',marginBottom:'0.15rem'}}>전일 대비</p>
                <p style={{fontSize:'0.82rem',fontWeight:700,color:pc(dailyProfit)}}>
                  {dailyProfit>=0?'+':''}{fp(dailyProfit)}원
                  {dailyProfitPct != null && (
                    <span style={{marginLeft:'0.3rem',fontSize:'0.75rem'}}>
                      ({Number(dailyProfitPct)>=0?'+':''}{dailyProfitPct}%)
                    </span>
                  )}
                </p>
              </div>
            )}
          </div>
        </div>
        </div>{/* sticky wrapper end */}

        {/* 탭 + 버튼 */}
        <div style={{display:'flex',justifyContent:'space-between',alignItems:'center'}}>
          <div style={{display:'flex',gap:'0.4rem'}}>
            {[{k:'holdings',l:'보유종목'},{k:'tx',l:'거래내역'},{k:'auto',l:'자동매매'}].map(({k,l})=>(
              <button key={k} onClick={()=>setTab(k)} style={{
                padding:'0.35rem 0.9rem',borderRadius:'6px',fontSize:'0.8rem',cursor:'pointer',fontWeight:600,
                border:tab===k?'1px solid var(--accent-mint)':'1px solid var(--glass-border)',
                background:tab===k?'rgba(37,99,235,0.15)':'transparent',
                color:tab===k?'var(--accent-mint)':'var(--text-secondary)',
              }}>{l}</button>
            ))}
          </div>
          <div style={{display:'flex',gap:'0.5rem',alignItems:'center'}}>
            <span style={{fontSize:'0.72rem',color:'var(--text-secondary)'}}>💡 행 더블클릭 = 수정</span>
            <button onClick={load} style={{padding:'0.4rem 0.8rem',borderRadius:'8px',
              background:'rgba(37,99,235,0.12)',border:'1px solid rgba(37,99,235,0.35)',
              color:'var(--accent-mint)',cursor:'pointer',fontWeight:600,fontSize:'0.78rem'}}>
              새로고침
            </button>
            {/* 평균단가 재계산 */}
            <button onClick={async()=>{
              if(!window.confirm('거래내역 기준으로 평균매입가를 재계산합니다.\n(KIS 매도 시 잘못 낮아진 평균단가를 복원)\n계속하시겠습니까?')) return;
              const r = await fetch(API('/api/portfolio/recalculate-avg'), {method:'POST'});
              if(r.ok){
                const d = await r.json();
                alert(`평균단가 재계산 완료\n수정: ${d.fixed}/${d.total}종목\n${d.details.filter(x=>x.fixed).map(x=>`${x.stock_name}: ${Math.round(x.old_avg).toLocaleString()}→${Math.round(x.new_avg).toLocaleString()}원`).join('\n')}`);
                load();
              } else { alert('재계산 실패'); }
            }} style={{padding:'0.4rem 0.8rem',borderRadius:'8px',
              background:'rgba(251,113,133,0.12)',border:'1px solid rgba(251,113,133,0.35)',
              color:'#dc2626',cursor:'pointer',fontWeight:600,fontSize:'0.78rem'}}>
              🔄 평단 재계산
            </button>
            {/* 엑셀 다운로드 */}
            <button onClick={()=>{ window.location.href='/api/portfolio/export/excel'; }}
              style={{padding:'0.4rem 0.8rem',borderRadius:'8px',
                background:'rgba(22,163,74,0.15)',border:'1px solid rgba(22,163,74,0.4)',
                color:'#15803d',cursor:'pointer',fontWeight:600,fontSize:'0.82rem'}}>
              ⬇ 엑셀
            </button>
            {/* 엑셀 업로드 */}
            <label style={{padding:'0.4rem 0.8rem',borderRadius:'8px',
              background:'rgba(217,119,6,0.15)',border:'1px solid rgba(217,119,6,0.4)',
              color:'#b45309',cursor:'pointer',fontWeight:600,fontSize:'0.82rem'}}>
              ⬆ 업로드
              <input type="file" accept=".xlsx,.xls" style={{display:'none'}}
                onChange={async(e)=>{
                  const f = e.target.files[0]; if(!f) return;
                  const fd = new FormData(); fd.append('file', f);
                  const r = await fetch(API('/api/portfolio/import/excel'),{method:'POST',body:fd});
                  if(r.ok){
                    const d = await r.json();
                    alert(`업로드 완료\n성공: ${d.success_count}건\n실패: ${d.failed_count}건${d.failed.length>0?'\n실패항목: '+d.failed.map(x=>x.name).join(', '):''}`)
                    load();
                  } else { alert('업로드 실패'); }
                  e.target.value='';
                }}/>
            </label>
            <button onClick={()=>setShowModal(true)} style={{
              padding:'0.4rem 1rem',borderRadius:'8px',background:'var(--accent-purple)',
              border:'none',color:'var(--text-primary)',cursor:'pointer',fontWeight:600,fontSize:'0.85rem',
            }}>+ 거래 입력</button>
          </div>
        </div>

        {/* 보유종목 탭 */}
        {tab==='holdings' && (
          portfolio.length===0 ? (
            <div className="glass-panel" style={{padding:'3rem',textAlign:'center',color:'var(--text-secondary)'}}>
              <p>보유 종목이 없습니다.</p>
            </div>
          ) : (
            <>
              <section className="glass-panel" style={{padding:'1rem', display:'grid', gap:'0.85rem'}}>
                <div style={{display:'flex', alignItems:'baseline', justifyContent:'space-between', gap:'0.7rem', flexWrap:'wrap'}}>
                  <div>
                    <h3 style={{margin:'0 0 0.2rem', fontSize:'0.92rem', fontWeight:800}}>보유종목 체리형부식 vs 애널리스트 비교</h3>
                    <p style={{margin:0, fontSize:'0.73rem', color:'var(--text-secondary)'}}>
                      현재 보유 종목을 기준으로 체리형부식 분석 포인트와 애널리스트 관점을 일괄 비교합니다.
                    </p>
                  </div>
                  {!portfolioCompareRequested ? (
                    <button
                      onClick={() => setPortfolioCompareRequested(true)}
                      style={{padding:'0.35rem 0.75rem', borderRadius:'8px', border:'1px solid rgba(37,99,235,0.3)', background:'rgba(37,99,235,0.1)', color:'#2563eb', cursor:'pointer', fontSize:'0.72rem', fontWeight:700}}
                    >
                      비교 분석 불러오기
                    </button>
                  ) : portfolioCompare?.as_of ? (
                    <span style={{fontSize:'0.7rem', color:'var(--text-secondary)'}}>
                      최종 분석일 {portfolioCompare.as_of}
                    </span>
                  ) : null}
                </div>

                {!portfolioCompareRequested ? (
                  <div style={{fontSize:'0.76rem', color:'var(--text-secondary)'}}>
                    보유종목과 애널리스트 리포트 비교는 필요할 때만 불러와 초기 화면을 빠르게 표시합니다.
                  </div>
                ) : portfolioCompareLoading ? (
                  <div style={{fontSize:'0.78rem', color:'var(--text-secondary)'}}>비교 데이터를 불러오는 중입니다.</div>
                ) : portfolioCompare?.summary ? (
                  <>
                    <div style={{display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(180px, 1fr))', gap:'0.7rem'}}>
                      <div className="glass-panel" style={{padding:'0.8rem'}}>
                        <div style={{fontSize:'0.7rem', color:'var(--text-secondary)', marginBottom:'0.2rem'}}>보유 종목</div>
                        <div style={{fontSize:'0.95rem', fontWeight:800}}>{portfolioCompare.summary.holdings_count || 0}개</div>
                      </div>
                      <div className="glass-panel" style={{padding:'0.8rem'}}>
                        <div style={{fontSize:'0.7rem', color:'var(--text-secondary)', marginBottom:'0.2rem'}}>체리형부식 프로필 생성</div>
                        <div style={{fontSize:'0.95rem', fontWeight:800}}>{portfolioCompare.summary.with_cherry_profile || 0}개</div>
                      </div>
                      <div className="glass-panel" style={{padding:'0.8rem'}}>
                        <div style={{fontSize:'0.7rem', color:'var(--text-secondary)', marginBottom:'0.2rem'}}>애널리스트 커버리지</div>
                        <div style={{fontSize:'0.95rem', fontWeight:800}}>{portfolioCompare.summary.with_analyst_coverage || 0}개</div>
                      </div>
                      <div className="glass-panel" style={{padding:'0.8rem'}}>
                        <div style={{fontSize:'0.7rem', color:'var(--text-secondary)', marginBottom:'0.2rem'}}>관점 겹침 2개 이상</div>
                        <div style={{fontSize:'0.95rem', fontWeight:800}}>{portfolioCompare.summary.high_overlap || 0}개</div>
                      </div>
                    </div>

                    <div style={{display:'grid', gap:'0.7rem'}}>
                      {(portfolioCompare.items || []).slice(0, 12).map((item) => (
                        <article key={item.stock_code} className="glass-panel" style={{padding:'0.85rem', display:'grid', gap:'0.55rem'}}>
                          <div style={{display:'flex', alignItems:'flex-start', justifyContent:'space-between', gap:'0.7rem', flexWrap:'wrap'}}>
                            <div>
                              <button
                                onClick={() => { changeStock(item.stock_code); changeTab('analysis'); }}
                                style={{background:'transparent', border:'none', padding:0, cursor:'pointer', color:'inherit', textAlign:'left'}}
                              >
                                <strong style={{fontSize:'0.86rem'}}>{item.stock_name} ({item.stock_code})</strong>
                              </button>
                              <div style={{fontSize:'0.71rem', color:'var(--text-secondary)', marginTop:'0.18rem'}}>
                                {item.sector || '섹터 미분류'} · {item.industry || '업종 미분류'} · 보유 {Math.round(item.quantity || 0).toLocaleString('ko-KR')}주
                              </div>
                            </div>
                            <div style={{display:'flex', gap:'0.4rem', flexWrap:'wrap', justifyContent:'flex-end'}}>
                              <span className="chip">{item.value_chain_position || '포지션 분석중'}</span>
                              <span className="chip chip--soft">
                                애널리스트 {item.analyst_coverage_count || 0}건
                              </span>
                              <span className="chip chip--accent">
                                겹침 {item.overlap_points?.length || 0}개
                              </span>
                            </div>
                          </div>

                          <div style={{display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(220px, 1fr))', gap:'0.65rem'}}>
                            <div>
                              <div style={{fontSize:'0.69rem', color:'var(--text-secondary)', marginBottom:'0.22rem'}}>체리형부식 핵심</div>
                              <div className="chip-row" style={{marginBottom:'0.35rem'}}>
                                {(item.main_products || []).length ? item.main_products.map((x, i) => <span key={`${item.stock_code}-prod-${i}`} className="chip">{x}</span>) : <span className="muted">제품 정리 중</span>}
                              </div>
                              <div style={{fontSize:'0.73rem', lineHeight:1.55}}>
                                {(item.bull_points || []).length ? item.bull_points.join(' / ') : '강세 논리 정리 중'}
                              </div>
                            </div>
                            <div>
                              <div style={{fontSize:'0.69rem', color:'var(--text-secondary)', marginBottom:'0.22rem'}}>애널리스트 요약</div>
                              <div className="chip-row" style={{marginBottom:'0.35rem'}}>
                                {(item.analyst_positive_themes || []).length ? item.analyst_positive_themes.map((x, i) => <span key={`${item.stock_code}-pos-${i}`} className="chip chip--soft">{x}</span>) : <span className="muted">리포트 요약 적음</span>}
                              </div>
                              {item.analyst_trend_summary && (
                                <div style={{fontSize:'0.72rem', lineHeight:1.55, color:'rgba(15,23,42,0.88)', marginBottom:'0.22rem'}}>
                                  {item.analyst_trend_summary}
                                </div>
                              )}
                              <div style={{fontSize:'0.73rem', lineHeight:1.55, color:'var(--text-secondary)'}}>
                                최근 1년 리포트 {item.analyst_one_year_report_count || 0}건 · 읽은 원문 {item.analyst_one_year_report_read_count || 0}건
                              </div>
                              <div style={{fontSize:'0.73rem', color:'var(--text-secondary)', lineHeight:1.55}}>
                                목표가 {item.analyst_avg_target_price != null ? `${Math.round(item.analyst_avg_target_price).toLocaleString('ko-KR')}원` : '-'}
                                {item.analyst_target_upside_pct != null ? ` · 현재가 대비 ${item.analyst_target_upside_pct > 0 ? '+' : ''}${item.analyst_target_upside_pct}%` : ''}
                              </div>
                            </div>
                            <div>
                              <div style={{fontSize:'0.69rem', color:'var(--text-secondary)', marginBottom:'0.22rem'}}>겹침 / 차이</div>
                              <div className="chip-row" style={{marginBottom:'0.35rem'}}>
                                {(item.overlap_points || []).length ? item.overlap_points.map((x, i) => <span key={`${item.stock_code}-overlap-${i}`} className="chip chip--accent">{x}</span>) : <span className="muted">공통 논리 적음</span>}
                              </div>
                              <div style={{fontSize:'0.72rem', lineHeight:1.55, color:'var(--text-secondary)'}}>
                                {(item.difference_points || []).length ? item.difference_points[0] : '관점 차이 분석 중'}
                              </div>
                            </div>
                          </div>

                          {item.joint_verdict?.joint_summary && (
                            <div style={{fontSize:'0.73rem', lineHeight:1.6, padding:'0.55rem 0.7rem', borderRadius:'8px', background:'rgba(37,99,235,0.08)', border:'1px solid rgba(37,99,235,0.18)'}}>
                              <strong style={{color:'#2563eb', marginRight:'0.35rem'}}>한줄 판정</strong>
                              {item.joint_verdict.joint_summary}
                            </div>
                          )}

                          {item.period_comparison_summary && (
                            <div style={{fontSize:'0.71rem', color:'var(--text-secondary)', borderTop:'1px solid rgba(15,23,42,0.2)', paddingTop:'0.5rem'}}>
                              기간별 학습: {item.period_comparison_summary}
                            </div>
                          )}

                          {((item.analyst_latest_reports || []).length > 0 || (item.analyst_one_year_reports || []).length > 0) && (
                            <div style={{borderTop:'1px solid rgba(15,23,42,0.2)', paddingTop:'0.55rem', display:'grid', gap:'0.5rem'}}>
                              <div style={{display:'flex', alignItems:'center', justifyContent:'space-between', gap:'0.6rem', flexWrap:'wrap'}}>
                                <div style={{fontSize:'0.72rem', color:'var(--text-secondary)'}}>
                                  최근 1년 애널리스트 리포트 타임라인
                                </div>
                                <button
                                  onClick={() => setPortfolioCompareExpanded(prev => ({ ...prev, [item.stock_code]: !prev[item.stock_code] }))}
                                  style={{padding:'0.22rem 0.65rem', borderRadius:'999px', border:'1px solid rgba(15,23,42,0.2)', background:'transparent', color:'var(--text-secondary)', cursor:'pointer', fontSize:'0.7rem'}}
                                >
                                  {portfolioCompareExpanded[item.stock_code] ? '접기' : '펼치기'}
                                </button>
                              </div>

                              {portfolioCompareExpanded[item.stock_code] && (
                                <div style={{display:'grid', gap:'0.45rem'}}>
                                  {(item.analyst_quarter_trend || []).length > 0 && (
                                    <div style={{padding:'0.5rem 0.65rem', borderRadius:'8px', background:'rgba(15,23,42,0.03)', border:'1px solid rgba(15,23,42,0.2)'}}>
                                      <div style={{fontSize:'0.7rem', color:'var(--text-secondary)', marginBottom:'0.24rem'}}>분기별 논조 변화</div>
                                      <div className="chip-row">
                                        {item.analyst_quarter_trend.map((q, idx) => (
                                          <span key={`${item.stock_code}-quarter-${idx}`} className="chip chip--soft">
                                            {q.quarter} · {q.reports}건
                                          </span>
                                        ))}
                                      </div>
                                    </div>
                                  )}

                                  {(item.analyst_latest_reports || []).slice(0, 6).map((report, idx) => (
                                    <div key={`${item.stock_code}-timeline-${idx}`} style={{padding:'0.55rem 0.65rem', borderRadius:'8px', background:'rgba(15,23,42,0.03)', border:'1px solid rgba(15,23,42,0.2)'}}>
                                      <div style={{display:'flex', alignItems:'baseline', justifyContent:'space-between', gap:'0.5rem', flexWrap:'wrap'}}>
                                        <strong style={{fontSize:'0.75rem'}}>{report.securities_firm || '증권사 미상'}</strong>
                                        <span style={{fontSize:'0.68rem', color:'var(--text-secondary)'}}>
                                          {report.report_date || '-'} · {report.analyst || '애널리스트 미상'}
                                        </span>
                                      </div>
                                      <div style={{fontSize:'0.73rem', marginTop:'0.18rem', lineHeight:1.5}}>
                                        {report.report_title || '리포트 제목 없음'}
                                      </div>
                                      {(report.timeline_tags || []).length > 0 && (
                                        <div className="chip-row" style={{marginTop:'0.3rem'}}>
                                          {report.timeline_tags.map((tag, tagIdx) => {
                                            const color = tag.includes('상향') || tag.includes('저평가') || tag.includes('턴어라운드') || tag.includes('모멘텀')
                                              ? { bg:'rgba(22,163,74,0.14)', border:'1px solid rgba(22,163,74,0.28)', color:'#15803d' }
                                              : { bg:'rgba(234,88,12,0.14)', border:'1px solid rgba(234,88,12,0.28)', color:'#c2410c' };
                                            return (
                                              <span
                                                key={`${item.stock_code}-tag-${idx}-${tagIdx}`}
                                                style={{padding:'0.14rem 0.5rem', borderRadius:'999px', fontSize:'0.65rem', fontWeight:700, background:color.bg, border:color.border, color:color.color}}
                                              >
                                                {tag}
                                              </span>
                                            );
                                          })}
                                        </div>
                                      )}
                                      <div style={{fontSize:'0.68rem', color:'var(--text-secondary)', marginTop:'0.22rem'}}>
                                        {report.quarter_label ? `${report.quarter_label} · ` : ''}의견 {report.opinion || '-'} · 목표가 {report.target_price != null ? `${Math.round(report.target_price).toLocaleString('ko-KR')}원` : '-'}
                                      </div>
                                      {(report.reference_price != null || report.current_gap_pct != null) && (
                                        <div style={{fontSize:'0.67rem', color:'var(--text-secondary)', marginTop:'0.18rem'}}>
                                          당시 주가 {report.reference_price != null ? `${Math.round(report.reference_price).toLocaleString('ko-KR')}원` : '-'}
                                          {report.current_gap_pct != null ? ` · 현재 대비 ${report.current_gap_pct > 0 ? '+' : ''}${report.current_gap_pct}%` : ''}
                                        </div>
                                      )}
                                    </div>
                                  ))}

                                  {(item.analyst_one_year_reports || []).length > 0 && (
                                    <div style={{padding:'0.55rem 0.65rem', borderRadius:'8px', background:'rgba(217,119,6,0.05)', border:'1px solid rgba(217,119,6,0.14)'}}>
                                      <div style={{fontSize:'0.7rem', color:'#b45309', fontWeight:700, marginBottom:'0.28rem'}}>
                                        1년 리포트 DB 적재 내역
                                      </div>
                                      <div style={{display:'grid', gap:'0.22rem'}}>
                                        {item.analyst_one_year_reports.slice(0, 6).map((report, idx) => (
                                          <div key={`${item.stock_code}-db-${idx}`} style={{fontSize:'0.71rem', color:'var(--text-secondary)', display:'flex', justifyContent:'space-between', gap:'0.5rem', flexWrap:'wrap'}}>
                                            <span style={{color:'rgba(15,23,42,0.88)'}}>{report.file_name || '파일명 없음'}</span>
                                            <span>{report.report_date || '-'} · {report.has_text_preview ? '원문확인' : '메타기반'}</span>
                                          </div>
                                        ))}
                                      </div>
                                    </div>
                                  )}
                                </div>
                              )}
                            </div>
                          )}
                        </article>
                      ))}
                    </div>
                  </>
                ) : (
                  <div style={{fontSize:'0.78rem', color:'var(--text-secondary)'}}>비교 가능한 데이터가 아직 충분하지 않습니다.</div>
                )}
              </section>

              {Object.entries(groups).map(([sector, items])=>{
            const sVal    = items.reduce((s,h)=>s+h.total_value,0);
            const sBuy    = items.reduce((s,h)=>s+h.buy_total,0);
            const sProfit = items.reduce((s,h)=>s+h.profit,0);
            const sPct    = sBuy>0?((sVal-sBuy)/sBuy*100).toFixed(1):0;
            return (
              <section key={sector} className="glass-panel" style={{overflow:'clip'}}>
                <div style={{padding:'0.6rem 1rem',borderBottom:'1px solid var(--glass-border)',display:'flex',justifyContent:'space-between',alignItems:'center'}}>
                  <span style={{fontSize:'0.85rem',fontWeight:700,color:'var(--accent-mint)'}}>{sector}</span>
                  <span style={{fontSize:'0.78rem',color:'var(--text-secondary)'}}>
                    평가액 {fp(sVal)}원&nbsp;|&nbsp;
                    <span style={{color:pc(sProfit)}}>
                      손익 {sProfit>=0?'+':''}{fp(sProfit)}원 ({Number(sPct)>=0?'+':''}{sPct}%)
                    </span>
                  </span>
                </div>
                <table className="premium-table" style={{width:'100%'}}>
                  <thead><tr>
                    <th style={{minWidth:'90px'}}>종목명</th>
                    <th style={{textAlign:'center',minWidth:'70px'}} title="모멘텀Easy(MA5<MA20×0.96)·피크Easy(MA20<MA60) 추세 이탈에서만 매도. 밸류에이션만으로는 매도하지 않음">추세추종 신호</th>
                    <th style={{textAlign:'center',minWidth:'90px'}} title="보유=매도 기준가(추적손절 고점×0.8·손절 평단×0.92 중 높은 값) 아래로 내려가거나 5일선이 20일선×0.96 아래로 가면 매도 / 반등 관찰=하락 추세 속 반등, 최근 20일 저점을 깨면 매도 / 매도=이미 기준 이탈. 마우스를 올리면 근거와 기준선 전체 표시">매도시그널(기준가)</th>
                    <th style={{textAlign:'right',minWidth:'105px',borderLeft:'1px solid rgba(15,23,42,0.2)'}}>주가(%)</th>
                    <th style={{textAlign:'right',minWidth:'105px'}}>매입가(%)</th>
                    <th style={{textAlign:'right',minWidth:'55px'}}>수량</th>
                    <th style={{textAlign:'right',minWidth:'130px',borderLeft:'1px solid rgba(15,23,42,0.2)'}}>평가액 / 손익</th>
                    <th style={{textAlign:'center',minWidth:'110px'}}>5일수급(외/기)</th>
                    <th style={{textAlign:'center',minWidth:'130px'}}>대차잔고</th>
                    <th></th>
                  </tr></thead>
                  <tbody>
                    {items.map(h => editRow===h.stock_code ? (
                      // ── 편집 모드 행 ──────────────────────────
                      <tr key={h.stock_code} style={{background:'rgba(37,99,235,0.07)'}}>
                        <td>
                          <input value={editForm.stock_name}
                            onChange={e => handleNameChange(e.target.value)}
                            style={{...inputStyle,textAlign:'left',width:'100px'}} placeholder="종목명"/>
                          {editCodePreview && editCodePreview.name !== h.stock_name && (
                            <div style={{fontSize:'0.65rem',color:'var(--accent-mint)',marginTop:'2px',whiteSpace:'nowrap'}}>
                              → {editCodePreview.name} ({editCodePreview.code})
                            </div>
                          )}
                          <input value={editForm.sector} onChange={e=>setEditForm(p=>({...p,sector:e.target.value}))}
                            style={{...inputStyle,textAlign:'left',width:'70px',marginTop:'2px'}} placeholder="섹터"/>
                        </td>
                        <td style={{textAlign:'center',color:'var(--text-secondary)'}}>-</td>
                        <td style={{textAlign:'right',color:'var(--text-secondary)',borderLeft:'1px solid rgba(15,23,42,0.2)'}}>{fp(h.current_price)}</td>
                        <td style={{textAlign:'right'}}>
                          <input value={editForm.avg_price} onChange={e=>setEditForm(p=>({...p,avg_price:e.target.value}))}
                            style={inputStyle} placeholder="매입가"/>
                        </td>
                        <td style={{textAlign:'right'}}>
                          <input value={editForm.quantity} onChange={e=>setEditForm(p=>({...p,quantity:e.target.value}))}
                            style={inputStyle} placeholder="수량"/>
                        </td>
                        <td style={{textAlign:'center',borderLeft:'1px solid rgba(15,23,42,0.2)'}}>
                          <div style={{display:'flex',gap:'0.4rem',justifyContent:'center'}}>
                            <button onClick={()=>saveEdit(h.stock_code)} style={{
                              padding:'0.25rem 0.7rem',borderRadius:'5px',border:'none',
                              background:'var(--accent-mint)',color:'#000',cursor:'pointer',fontWeight:700,fontSize:'0.78rem',
                            }}>저장</button>
                            <button onClick={cancelEdit} style={{
                              padding:'0.25rem 0.7rem',borderRadius:'5px',
                              border:'1px solid var(--glass-border)',background:'transparent',
                              color:'var(--text-secondary)',cursor:'pointer',fontSize:'0.78rem',
                            }}>취소</button>
                          </div>
                        </td>
                        <td style={{textAlign:'center',color:'var(--text-secondary)'}}>-</td>
                        <td style={{textAlign:'center',color:'var(--text-secondary)'}}>-</td>
                        <td>
                          <button onClick={()=>deleteHolding(h.stock_code)} style={{
                            padding:'0.2rem 0.5rem',borderRadius:'4px',border:'none',
                            background:'rgba(251,113,133,0.15)',color:'var(--accent-red)',
                            cursor:'pointer',fontSize:'0.75rem',
                          }}>삭제</button>
                        </td>
                      </tr>
                    ) : (
                      // ── 일반 행 (더블클릭 → 편집 모드) ────────
                      <tr key={h.stock_code}
                        onDoubleClick={()=>startEdit(h)}
                        style={{cursor:'pointer', background: h.collecting ? 'rgba(37,99,235,0.03)' : undefined}}
                        title="더블클릭하면 수정 / 종목명 클릭하면 분석">
                        <td onClick={()=>{changeStock(h.stock_code);changeTab('analysis');}}
                          style={{minWidth:'90px',maxWidth:'130px'}}>
                          <div style={{fontWeight:600,display:'flex',alignItems:'center',gap:'0.4rem',whiteSpace:'nowrap',overflow:'hidden',textOverflow:'ellipsis'}}>
                            {h.stock_name || h.stock_code}
                            {(h.avg_price === 0 || h.avg_price == null) && (
                              <span title="평균매입가가 0원입니다. 🔄 평단 재계산 버튼을 눌러 복원하세요"
                                style={{display:'inline-flex',alignItems:'center',fontSize:'0.62rem',color:'#dc2626',padding:'1px 5px',border:'1px solid rgba(248,113,133,0.4)',borderRadius:'4px',flexShrink:0,cursor:'help'}}>
                                ⚠ 평단0
                              </span>
                            )}
                            {h.collecting && (
                              <span style={{display:'inline-flex',alignItems:'center',gap:'3px',fontSize:'0.62rem',color:'var(--accent-mint)',padding:'1px 5px',border:'1px solid rgba(37,99,235,0.35)',borderRadius:'4px',flexShrink:0}}>
                                <span style={{width:'5px',height:'5px',borderRadius:'50%',border:'1.5px solid var(--accent-mint)',borderTopColor:'transparent',display:'inline-block',animation:'spin 0.8s linear infinite'}}/>
                                수집중
                              </span>
                            )}
                          </div>
                          <div style={{fontSize:'0.7rem',color:'var(--text-secondary)'}}>{h.stock_code}</div>
                        </td>
                        {/* 매매 신호 — 4분면(추세×가치) */}
                        <td style={{textAlign:'center'}}>
                          {(() => {
                            const sig = h.trade_signal;
                            if(!sig) return <span style={{color:'rgba(15,23,42,0.88)',fontSize:'0.7rem'}}>-</span>;
                            const cfg = {
                              'add_buy':     {emoji:'💚', label:'추가매수', color:'#15803d', bg:'rgba(22,163,74,0.18)'},
                              'strong_buy':  {emoji:'💚', label:'추가매수', color:'#15803d', bg:'rgba(22,163,74,0.18)'},
                              'hold':        {emoji:'🟡', label:'보유유지', color:'#b45309', bg:'rgba(217,119,6,0.1)'},
                              'hold_value':  {emoji:'🔵', label:'홀딩유지', color:'#2563eb', bg:'rgba(37,99,235,0.13)'},
                              'take_profit': {emoji:'🟠', label:'익절고려', color:'#c2410c', bg:'rgba(234,88,12,0.14)'},
                              'caution':     {emoji:'🟠', label:'반등시도', color:'#c2410c', bg:'rgba(234,88,12,0.1)'},
                              'real_sell':   {emoji:'🔴', label:'하락추세',  color:'#dc2626', bg:'rgba(220,38,38,0.18)'},
                              'sell':        {emoji:'🔴', label:'추세약화',color:'#dc2626', bg:'rgba(220,38,38,0.14)'},
                              'cut_loss':    {emoji:'⛔', label:'손절',    color:'#dc2626', bg:'rgba(220,38,38,0.22)'},
                              'strong_sell': {emoji:'⛔', label:'손절',    color:'#dc2626', bg:'rgba(220,38,38,0.22)'},
                            }[sig] || {emoji:'⚪', label:'중립', color:'#1e293b', bg:'transparent'};
                            const ts = h.trend_score ?? 0;
                            const vs = h.val_score  ?? 0;
                            return (
                              <div title={h.trade_reason||''} style={{display:'flex',flexDirection:'column',alignItems:'center',
                                padding:'3px 5px',borderRadius:'6px',background:cfg.bg,cursor:'help',gap:'2px'}}>
                                <span style={{fontSize:'0.88rem',lineHeight:1}}>{cfg.emoji}</span>
                                <span style={{fontSize:'0.62rem',color:cfg.color,fontWeight:700}}>{cfg.label}</span>
                                <div style={{display:'flex',gap:'3px'}}>
                                  <span style={{fontSize:'0.5rem',padding:'0 3px',borderRadius:'3px',
                                    background: ts>=2?'rgba(22,163,74,0.2)': ts<=-2?'rgba(220,38,38,0.2)':'rgba(15,23,42,0.08)',
                                    color: ts>=2?'#15803d': ts<=-2?'#dc2626':'rgba(15,23,42,0.88)'}}>
                                    추{ts>=0?'+':''}{ts}
                                  </span>
                                  <span style={{fontSize:'0.5rem',padding:'0 3px',borderRadius:'3px',
                                    background: vs>=2?'rgba(22,163,74,0.2)': vs<=-1?'rgba(220,38,38,0.2)':'rgba(15,23,42,0.08)',
                                    color: vs>=2?'#15803d': vs<=-1?'#dc2626':'rgba(15,23,42,0.88)'}}>
                                    가{vs>=0?'+':''}{vs}
                                  </span>
                                </div>
                              </div>
                            );
                          })()}
                        </td>
                        {/* 트레일링스탑 매도시그널 (2026-07-21 신규, V-GC/V-SECTOR/V-MEGATREND 검증 로직) */}
                        <td style={{textAlign:'center'}}>
                          {(() => {
                            const tr = h.trail_signal;
                            if(!tr) return <span style={{color:'rgba(15,23,42,0.88)',fontSize:'0.7rem'}}>-</span>;
                            // 2026-10-05 재설계: 보유 / 반등 관찰 / 매도 + 매도 기준가(이 가격 아래로 내려가면 규칙상 매도) — trend_rules.exit_signal
                            const cfg = {
                              'sell':    {emoji:'⛔', color:'#dc2626', bg:'rgba(220,38,38,0.16)'},
                              'rebound': {emoji:'🔵', color:'#1d4ed8', bg:'rgba(37,99,235,0.12)'},
                              'hold':    {emoji:'🟢', color:'#15803d', bg:'rgba(22,163,74,0.1)'},
                            }[tr.status] || {emoji:'⚪', color:'#1e293b', bg:'transparent'};
                            const tip = [
                              tr.reason || '',
                              ...Object.entries(tr.lines || {}).map(([k,v]) => `${k}: ${Number(v).toLocaleString()}원`),
                              tr.peak_price ? `고점(${tr.peak_basis||''}): ${tr.peak_date} ${Number(tr.peak_price).toLocaleString()}원 (현재 ${tr.drawdown_from_peak_pct}%)` : '',
                            ].filter(Boolean).join('\n');
                            return (
                              <div title={tip} style={{display:'flex',flexDirection:'column',alignItems:'center',
                                padding:'3px 5px',borderRadius:'6px',background:cfg.bg,cursor:'help',gap:'2px'}}>
                                <span style={{fontSize:'0.88rem',lineHeight:1}}>{cfg.emoji}</span>
                                <span style={{fontSize:'0.62rem',color:cfg.color,fontWeight:700}}>{tr.label || '-'}</span>
                                {tr.sell_price != null && (
                                  <span style={{fontSize:'0.55rem',color:'rgba(15,23,42,0.88)',whiteSpace:'nowrap'}}>
                                    {tr.status === 'sell' ? '기준가 ' : '매도 기준가 '}{Number(tr.sell_price).toLocaleString()}
                                  </span>
                                )}
                              </div>
                            );
                          })()}
                        </td>
                        <td style={{textAlign:'right',fontSize:'0.85rem',whiteSpace:'nowrap',borderLeft:'1px solid rgba(15,23,42,0.2)',fontVariantNumeric:'tabular-nums'}}>
                          {h.has_price===false
                            ? <span style={{fontSize:'0.72rem',color:'var(--accent-mint)'}}>{h.collecting?'수집중...':'미수집'}</span>
                            : (
                              <div style={{display:'flex',flexDirection:'column',alignItems:'flex-end',lineHeight:1.15}}>
                                <span>{fp(h.current_price)}</span>
                                <span style={{color:pc(h.change_pct),fontWeight:600}}>({pct(h.change_pct)})</span>
                              </div>
                            )}
                        </td>
                        <td style={{textAlign:'right',fontSize:'0.85rem',whiteSpace:'nowrap',fontVariantNumeric:'tabular-nums'}}>
                          <div style={{display:'flex',flexDirection:'column',alignItems:'flex-end',lineHeight:1.15}}>
                            <span>{fp(h.avg_price)}</span>
                            <span style={{color:h.has_price===false?'var(--text-secondary)':pc(h.profit_pct),fontWeight:600}}>
                              ({h.has_price===false?'-':pct(h.profit_pct)})
                            </span>
                          </div>
                        </td>
                        <td style={{textAlign:'right',fontSize:'0.85rem',whiteSpace:'nowrap'}}>{Math.round(h.quantity).toLocaleString('ko-KR')}</td>
                        <td style={{textAlign:'right',fontWeight:600,fontSize:'0.85rem',whiteSpace:'nowrap',borderLeft:'1px solid rgba(15,23,42,0.2)'}}>
                          <div style={{color:'var(--text-primary)'}}>{fp(h.total_value)}</div>
                          <div style={{color:h.has_price===false?'var(--text-secondary)':pc(h.profit)}}>
                            {h.has_price===false?'-':`(${(h.profit>=0?'+':'')+fp(h.profit)})`}
                          </div>
                        </td>
                        {/* 수급 컬럼 */}
                        <td style={{textAlign:'center',whiteSpace:'nowrap'}}>
                          {(() => {
                            const frn  = h.frn_net_buy;   // null=데이터없음, 0=있지만0
                            const inst = h.inst_net_buy;
                            if(frn == null && inst == null) return <span style={{color:'rgba(15,23,42,0.88)',fontSize:'0.7rem'}}>±0</span>;
                            const fmtAmt = (v) => {
                              if(v == null) return '-';
                              if(v === 0) return '0억';
                              const abs = Math.abs(v);
                              const disp = abs < 10 ? abs.toFixed(1) : Math.round(abs).toLocaleString();
                              return `${v>0?'+':'-'}${disp}억`;
                            };
                            const light = (v) => {
                              if(v == null || v === 0) return {bg:'rgba(100,116,139,0.14)', bd:'rgba(100,116,139,0.35)', fg:'#334155', icon:'●'};
                              if(v > 0) return {bg:'rgba(22,163,74,0.16)', bd:'rgba(22,163,74,0.42)', fg:'#15803d', icon:'▲'};
                              return {bg:'rgba(220,38,38,0.16)', bd:'rgba(220,38,38,0.42)', fg:'#dc2626', icon:'▼'};
                            };
                            const fr = light(frn), ins = light(inst);
                            return (
                              <div style={{display:'flex',gap:'4px',justifyContent:'center'}}>
                                <div style={{minWidth:'54px',padding:'2px 4px',borderRadius:'6px',background:fr.bg,border:`1px solid ${fr.bd}`,display:'flex',flexDirection:'column',alignItems:'center',lineHeight:1.05}}>
                                  <span style={{fontSize:'0.54rem',color:'#334155'}}>외인</span>
                                  <span style={{fontSize:'0.72rem',fontWeight:700,color:fr.fg}}>{fr.icon}</span>
                                  <span style={{fontSize:'0.66rem',fontWeight:700,color:fr.fg}}>{fmtAmt(frn)}</span>
                                </div>
                                <div style={{minWidth:'54px',padding:'2px 4px',borderRadius:'6px',background:ins.bg,border:`1px solid ${ins.bd}`,display:'flex',flexDirection:'column',alignItems:'center',lineHeight:1.05}}>
                                  <span style={{fontSize:'0.54rem',color:'#334155'}}>기관</span>
                                  <span style={{fontSize:'0.72rem',fontWeight:700,color:ins.fg}}>{ins.icon}</span>
                                  <span style={{fontSize:'0.66rem',fontWeight:700,color:ins.fg}}>{fmtAmt(inst)}</span>
                                </div>
                              </div>
                            );
                          })()}
                        </td>
                        {/* 대차잔고 — 개별종목(/short-sell)과 동일 형식 */}
                        <td style={{textAlign:'center',whiteSpace:'nowrap'}}>
                          {(() => {
                            const sd = h.short_data;
                            if(!sd) return <span style={{color:'rgba(15,23,42,0.88)',fontSize:'0.7rem'}}>-</span>;
                            const fmtBal = (v) => {
                              const man = (v||0) / 10000;
                              return man >= 1 ? man.toFixed(1)+'만' : Math.round(v||0).toLocaleString();
                            };
                            // 대차잔고: 증가=공매도 부담 확대(붉은색), 감소=부담 완화(녹색)
                            const trend = (cur, prev) => {
                              if(cur == null || prev == null || Number(cur) === Number(prev)) return 'flat';
                              return Number(cur) > Number(prev) ? 'up' : 'down';
                            };
                            const lights = [
                              {label:'당일', val:sd.today,         dir:trend(sd.today, sd.avg5)},
                              {label:'5일↔', val:sd.avg5,          dir:trend(sd.avg5, sd.avg5_prev)},
                              {label:'10일', val:sd.avg10 ?? sd.avg5, dir:trend(sd.avg10, sd.avg10_prev)},
                            ];
                            return (
                              <div style={{display:'flex',gap:'3px',justifyContent:'center'}}>
                                {lights.map(({label,val,dir})=>{
                                  const rising = dir === 'up';
                                  const falling = dir === 'down';
                                  const color = rising ? '#dc2626' : falling ? '#15803d' : '#334155';
                                  return (
                                    <div key={label}
                                      title={`${label}: ${Math.round(val||0).toLocaleString()}주\n${rising?'증가추세(주의)':falling?'감소추세(양호)':'변화 없음'}`}
                                      style={{display:'flex',flexDirection:'column',alignItems:'center',
                                        padding:'2px 4px',borderRadius:'4px',cursor:'help',
                                        background:`${color}18`,border:`1px solid ${color}44`,minWidth:'34px'}}>
                                      <span style={{fontSize:'0.5rem',color:'rgba(15,23,42,0.88)',lineHeight:1.2}}>{label}</span>
                                      <span style={{fontSize:'0.6rem',fontWeight:700,color,lineHeight:1.2}}>{fmtBal(val)}</span>
                                      <span style={{fontSize:'0.52rem',color,lineHeight:1}}>{rising?'▲':falling?'▼':'●'}</span>
                                    </div>
                                  );
                                })}
                              </div>
                            );
                          })()}
                        </td>
                        <td>
                          <button onClick={(e)=>{e.stopPropagation();changeStock(h.stock_code);changeTab('analysis');}}
                            style={{padding:'0.2rem 0.5rem',borderRadius:'4px',border:'none',
                              background:'rgba(37,99,235,0.12)',color:'var(--accent-mint)',
                              cursor:'pointer',fontSize:'0.72rem',whiteSpace:'nowrap'}}>
                            분석↗
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>

                {/* ── 판단 기준 설명 (2026-10-05 재작성 — trend_rules.py, 모멘텀Easy·피크Easy 규칙) ── */}
                <div style={{marginTop:'1.5rem',padding:'1.1rem',borderRadius:'10px',background:'var(--surface)',border:'1px solid var(--line)'}}>
                  <div style={{fontSize:'0.8rem',fontWeight:700,marginBottom:'0.4rem'}}>📏 신호 판단 기준</div>
                  <div style={{fontSize:'0.66rem',color:'var(--text-muted)',marginBottom:'0.9rem',lineHeight:1.6}}>
                    두 열 모두 백테스트로 고른 모멘텀Easy·피크Easy 매도 규칙을 그대로 적용한 <b>기계적 신호</b>입니다(투자 자문 아님).
                    원칙: <b>추세가 살아 있는 동안에는 PER·PBR·ROE 같은 가치 지표만으로 매도하지 않는다</b> — 매도는 추세 이탈·추적손절·기준가 이탈에서만.
                    무상증자·액면분할로 생긴 가격 급변은 보정한 뒤 계산합니다.
                  </div>
                  <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(300px,1fr))',gap:'0.8rem'}}>
                    <div style={{padding:'0.7rem',borderRadius:'8px',border:'1px solid var(--line)'}}>
                      <div style={{fontSize:'0.72rem',fontWeight:700,marginBottom:'0.4rem'}}>① 추세추종 신호 — 지금 추세가 어떤 국면인가</div>
                      <table style={{width:'100%',fontSize:'0.64rem',lineHeight:1.5}}><tbody>
                        {[
                          ['💚 추가매수','상승 추세 + 가치 점수 3 이상','현재가 ≥ 20일선, 20일선 ≥ 60일선, 5일선 ≥ 20일선×0.96'],
                          ['🟡 보유유지','상승 추세(가치 무관) 또는 상승 추세 속 조정','조정 = 20일선 ≥ 60일선 유지 중 현재가만 20일선 아래 → 매도 조건 아님'],
                          ['🟠 반등시도','하락 추세 속 반등','20일선 < 60일선이지만 현재가가 20일선 위. 20일선이 60일선을 넘어서야(골든크로스) 상승 전환 확인'],
                          ['🔴 추세약화','상승 추세가 꺾이기 시작','5일선이 20일선×0.96 아래(모멘텀Easy 매도 조건)'],
                          ['🔴 하락추세','추세 이탈','20일선 < 60일선이고 현재가도 20일선 아래(피크Easy 매도 조건)'],
                        ].map(([a,b,c]) => <tr key={a}><td style={{whiteSpace:'nowrap',fontWeight:700,verticalAlign:'top',paddingRight:'0.5rem'}}>{a}</td><td style={{verticalAlign:'top'}}><b>{b}</b><br/><span style={{color:'var(--text-muted)'}}>{c}</span></td></tr>)}
                      </tbody></table>
                      <div style={{fontSize:'0.62rem',color:'var(--text-muted)',marginTop:'0.4rem',lineHeight:1.6}}>
                        작은 배지 <b>추±N</b> = 이동평균 정배열 정도(+4 완전정배열 … −4 완전역배열, 참고용) · <b>가±N</b> = 가치 점수(PBR·PER·ROE·ROA 합산, 3 이상이면 상승 추세에서 '추가매수'로만 쓰고 매도 판단에는 쓰지 않음).
                      </div>
                    </div>
                    <div style={{padding:'0.7rem',borderRadius:'8px',border:'1px solid var(--line)'}}>
                      <div style={{fontSize:'0.72rem',fontWeight:700,marginBottom:'0.4rem'}}>② 매도시그널(기준가) — 어디까지 내려가면 파는가</div>
                      <table style={{width:'100%',fontSize:'0.64rem',lineHeight:1.5}}><tbody>
                        {[
                          ['🟢 보유','상승 추세. 매도 기준가(가격) = 추적손절가·손절가 중 높은 값, 추세 이탈은 5일선 조건',
                           '· 추적손절가 = 고점 × 0.80 (매수가 대비 +5% 초과일 때부터, 고점은 매수일 이후 — 매수일이 없으면 현재 상승 추세 시작 이후)\n· 손절가 = 평단 × 0.92 (손실이 −8% 이내일 때만)\n· 추세 이탈 = 5일선이 20일선 × 0.96 아래로 내려가면 매도 (현재가가 아니라 5일선 기준 — 하루 급락만으로는 매도 아님)'],
                          ['🔵 반등 관찰','하락 추세 속 반등. 매도 기준가 = 최근 20거래일 종가 저점',
                           '저점을 다시 깨면 반등 실패 → 매도. 20일선이 60일선 위로 올라서면 상승 추세 전환(보유로 바뀜)'],
                          ['⛔ 매도','현재가가 매도 기준가 아래, 또는 추세 약화·하락 추세',
                           '사유가 함께 표시됩니다(기준가 이탈 / 추세 이탈 / 하락 추세 / 반등 실패)'],
                        ].map(([a,b,c]) => <tr key={a}><td style={{whiteSpace:'nowrap',fontWeight:700,verticalAlign:'top',paddingRight:'0.5rem'}}>{a}</td><td style={{verticalAlign:'top'}}><b>{b}</b><br/><span style={{color:'var(--text-muted)',whiteSpace:'pre-line'}}>{c}</span></td></tr>)}
                      </tbody></table>
                      <div style={{fontSize:'0.62rem',color:'var(--text-muted)',marginTop:'0.4rem',lineHeight:1.6}}>
                        평단 대비 −8%를 이미 넘긴 종목은 '손절가 이미 하회'로 안내만 하고, 판단은 지금부터의 추세로 합니다(지나간 손절가로 반등 중에 매도 표시하지 않음).
                        칸에 마우스를 올리면 근거와 모든 기준선 가격이 보입니다.
                      </div>
                    </div>
                  </div>
                  <div style={{marginTop:'0.7rem',fontSize:'0.62rem',color:'var(--text-muted)',lineHeight:1.7}}>
                    <b>보조 지표</b> · 5일수급: 최근 5거래일 외국인·기관 순매수(억원) · 대차잔고: 당일·5일·10일 평균 차입잔고, 증가(▲)는 공매도 부담 확대
                  </div>
                </div>
              </section>
            );
          })}
            </>
          )
        )}

        {tab==='auto' && (
          <div style={{display:'flex',flexDirection:'column',gap:'0.9rem'}}>
            <div style={{display:'flex',justifyContent:'space-between',alignItems:'center'}}>
              <h3 style={{fontSize:'0.95rem',fontWeight:700,color:'var(--accent-mint)'}}>KIS 자동매매 계좌현황</h3>
              <button onClick={loadAutoTrading} style={{padding:'0.35rem 0.8rem',borderRadius:'8px',background:'rgba(37,99,235,0.15)',border:'1px solid rgba(37,99,235,0.35)',color:'var(--accent-mint)',cursor:'pointer'}}>새로고침</button>
            </div>
            {autoLoading && (
              <div style={{fontSize:'0.78rem',color:'#2563eb'}}>계좌 예수금/잔고 조회 중...</div>
            )}
            {!!autoError && (
              <div style={{fontSize:'0.78rem',color:'#b91c1c',padding:'0.55rem 0.7rem',border:'1px solid rgba(220,38,38,0.35)',borderRadius:'8px',background:'rgba(220,38,38,0.08)'}}>
                {autoError}
              </div>
            )}
            <div style={{fontSize:'0.76rem',color:'var(--text-secondary)',marginTop:'-0.3rem'}}>
              계좌: <span style={{color:'var(--text-primary)',fontWeight:700}}>{autoSummary?.account_no || autoSummary?.account_no_masked || '-'}</span>
              <span style={{marginLeft:'0.6rem'}}>상품코드: {autoSummary?.account_prod || '-'}</span>
            </div>

            <div style={{display:'grid',gridTemplateColumns:'repeat(4,1fr)',gap:'0.6rem'}}>
              <div className="glass-panel" style={{padding:'0.9rem'}}><p style={{fontSize:'0.72rem',color:'var(--text-secondary)'}}>예수금(주문가능)</p><h3>{autoSummary?.summary?.cash_available != null ? `${fp(autoSummary.summary.cash_available)}원` : '-'}</h3></div>
              <div className="glass-panel" style={{padding:'0.9rem'}}><p style={{fontSize:'0.72rem',color:'var(--text-secondary)'}}>D+2 예수금</p><h3>{autoSummary?.summary?.cash_d2 != null ? `${fp(autoSummary.summary.cash_d2)}원` : '-'}</h3></div>
              <div className="glass-panel" style={{padding:'0.9rem'}}><p style={{fontSize:'0.72rem',color:'var(--text-secondary)'}}>평가금액</p><h3>{autoSummary?.summary?.total_eval != null ? `${fp(autoSummary.summary.total_eval)}원` : '-'}</h3></div>
              <div className="glass-panel" style={{padding:'0.9rem'}}><p style={{fontSize:'0.72rem',color:'var(--text-secondary)'}}>평가손익</p><h3 style={{color:pc(autoSummary?.summary?.total_profit || 0)}}>{autoSummary?.summary?.total_profit != null ? `${fp(autoSummary.summary.total_profit)}원` : '-'}</h3></div>
            </div>

            <section className="glass-panel" style={{padding:'0.9rem'}}>
              <div style={{display:'flex',justifyContent:'space-between',marginBottom:'0.5rem'}}>
                <span style={{fontWeight:700,fontSize:'0.82rem'}}>실계좌 보유잔고 ({autoSummary?.holdings_count || 0}종목)</span>
                <span style={{fontSize:'0.72rem',color:'var(--text-secondary)'}}>업데이트: {autoSummary?.updated_at || '-'}</span>
              </div>
              <table className="premium-table" style={{width:'100%'}}>
                <thead><tr><th>종목</th><th style={{textAlign:'right'}}>수량</th><th style={{textAlign:'right'}}>평균단가</th><th style={{textAlign:'right'}}>현재가</th><th style={{textAlign:'right'}}>손익</th><th style={{textAlign:'right'}}>수익률</th></tr></thead>
                <tbody>
                  {(autoSummary?.holdings || []).slice(0, 20).map((h, i) => (
                    <tr key={`${h.stock_code}-${i}`}>
                      <td>{h.stock_name} <span style={{fontSize:'0.72rem',color:'var(--text-secondary)'}}>{h.stock_code}</span></td>
                      <td style={{textAlign:'right'}}>{fp(h.quantity)}</td>
                      <td style={{textAlign:'right'}}>{fp(h.avg_price)}</td>
                      <td style={{textAlign:'right'}}>{fp(h.current_price)}</td>
                      <td style={{textAlign:'right',color:pc(h.profit)}}>{fp(h.profit)}</td>
                      <td style={{textAlign:'right',color:pc(h.profit_pct)}}>{pct(h.profit_pct)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          </div>
        )}

        {/* 거래 내역 탭 */}
        {tab==='tx' && (
          <section className="glass-panel" style={{overflow:'clip'}}>
            <table className="premium-table" style={{width:'100%'}}>
              <thead><tr>
                <th>날짜</th><th>종목</th><th>구분</th>
                <th style={{textAlign:'right'}}>수량</th>
                <th style={{textAlign:'right'}}>단가</th>
                <th style={{textAlign:'right'}}>금액</th>
                <th>메모</th>
              </tr></thead>
              <tbody>
                {transactions.map(t=>(
                  <tr key={t.id}>
                    <td style={{fontSize:'0.8rem',color:'var(--text-secondary)'}}>{t.tx_date}</td>
                    <td style={{fontWeight:600}}>{t.stock_name} <span style={{fontSize:'0.7rem',color:'var(--text-secondary)'}}>{t.stock_code}</span></td>
                    <td><span style={{padding:'0.15rem 0.5rem',borderRadius:'4px',fontSize:'0.75rem',
                      background:t.tx_type==='buy'?'rgba(220,38,38,0.15)':'rgba(37,99,235,0.15)',
                      color:t.tx_type==='buy'?'#dc2626':'#2563eb'}}>
                      {t.tx_type==='buy'?'매수':'매도'}
                    </span></td>
                    <td style={{textAlign:'right'}}>{Math.round(t.quantity).toLocaleString('ko-KR')}</td>
                    <td style={{textAlign:'right'}}>{fp(t.price)}</td>
                    <td style={{textAlign:'right'}}>{fp(t.quantity*t.price)}</td>
                    <td style={{fontSize:'0.75rem',color:'var(--text-secondary)',maxWidth:'180px',overflow:'hidden',textOverflow:'ellipsis'}}>{t.memo}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        )}

        {/* 카카오 파싱 탭 — 제거됨 */}
        {false && (
          <div style={{display:'flex',flexDirection:'column',gap:'1rem'}}>
            <div className="glass-panel" style={{padding:'1.2rem'}}>
              <textarea value={kakaoText} onChange={e=>setKakaoText(e.target.value)}/>
            </div>
            {parsedTx.length>0 && (
              <section className="glass-panel" style={{overflow:'clip'}}>
                <table className="premium-table" style={{width:'100%'}}>
                  <tbody>
                    {parsedTx.map((item,i)=>(
                      <tr key={i}>
                        <td>{item.raw}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            )}
          </div>
        )}

        {/* 거래 입력 모달 */}
        {showModal && (() => {
          // 현재 입력한 종목코드로 보유 종목 찾기
          const matchHolding = portfolio.find(h => h.stock_code === form.stock_code);
          return (
          <div style={{position:'fixed',inset:0,background:'rgba(0,0,0,0.6)',display:'flex',alignItems:'center',justifyContent:'center',zIndex:100}}
            onClick={(e)=>{if(e.target===e.currentTarget)setShowModal(false);}}>
            <div className="glass-panel" style={{width:'440px',padding:'1.5rem',display:'flex',flexDirection:'column',gap:'0.75rem'}}
              onClick={e=>e.stopPropagation()}>
              <div style={{display:'flex',justifyContent:'space-between',alignItems:'center'}}>
                <h3 style={{fontSize:'1rem',fontWeight:700}}>거래 입력</h3>
                <button onClick={()=>setShowModal(false)} style={{background:'none',border:'none',color:'rgba(15,23,42,0.88)',cursor:'pointer',fontSize:'1.2rem'}}>×</button>
              </div>

              {/* 구분 선택 (맨 위로) */}
              <div style={{display:'flex',alignItems:'center',gap:'0.5rem'}}>
                <label style={{width:'80px',fontSize:'0.8rem',color:'var(--text-secondary)'}}>구분*</label>
                <div style={{display:'flex',gap:'0.5rem'}}>
                  {['buy','sell'].map(t=>(
                    <button key={t} onClick={()=>setForm(p=>({...p,tx_type:t}))} style={{
                      padding:'0.4rem 1.2rem',borderRadius:'6px',cursor:'pointer',fontWeight:700,fontSize:'0.9rem',
                      border:form.tx_type===t?`1px solid ${t==='buy'?'#dc2626':'#2563eb'}`:'1px solid var(--glass-border)',
                      background:form.tx_type===t?(t==='buy'?'rgba(220,38,38,0.2)':'rgba(37,99,235,0.2)'):'transparent',
                      color:form.tx_type===t?(t==='buy'?'#dc2626':'#2563eb'):'var(--text-secondary)',
                    }}>{t==='buy'?'매수':'매도'}</button>
                  ))}
                </div>
              </div>

              {/* 종목명 검색 → 코드 자동완성 */}
              <div style={{display:'flex',alignItems:'flex-start',gap:'0.5rem'}}>
                <label style={{width:'80px',fontSize:'0.8rem',color:'var(--text-secondary)',flexShrink:0,paddingTop:'0.4rem'}}>종목명 검색*</label>
                <div style={{flex:1,position:'relative'}}>
                  <input value={form.stock_name}
                    onChange={e=>{
                      const v = e.target.value;
                      setForm(p=>({...p, stock_name:v, stock_code:'', sector:''}));
                    }}
                    placeholder="종목명 입력 (예: 에이엘티, 삼성전자)"
                    style={{width:'100%',padding:'0.4rem 0.7rem',borderRadius:'6px',
                      background:'rgba(15,23,42,0.07)',border:'1px solid rgba(37,99,235,0.5)',
                      color:'var(--text-primary)',fontSize:'0.85rem'}}/>
                  {/* 보유종목 드롭다운 */}
                  {form.stock_name && !form.stock_code && (() => {
                    const matches = portfolio.filter(h =>
                      h.stock_name?.includes(form.stock_name) ||
                      h.stock_code?.includes(form.stock_name)
                    ).slice(0,6);
                    if(!matches.length) return null;
                    return (
                      <div style={{position:'absolute',top:'100%',left:0,right:0,marginTop:'2px',
                        borderRadius:'6px',background:'#ffffff',border:'1px solid var(--glass-border)',
                        zIndex:20,overflow:'hidden',boxShadow:'0 4px 20px rgba(0,0,0,0.5)'}}>
                        {matches.map(h=>(
                          <div key={h.stock_code}
                            onClick={()=>setForm(p=>({...p,
                              stock_code:h.stock_code,
                              stock_name:h.stock_name,
                              sector:h.sector||'',
                              price: String(Math.round(h.current_price||h.avg_price||0))
                            }))}
                            style={{padding:'0.45rem 0.7rem',cursor:'pointer',fontSize:'0.82rem',
                              borderBottom:'1px solid rgba(15,23,42,0.2)',
                              display:'flex',justifyContent:'space-between',alignItems:'center'}}
                            onMouseEnter={e=>e.currentTarget.style.background='rgba(37,99,235,0.1)'}
                            onMouseLeave={e=>e.currentTarget.style.background='transparent'}>
                            <span>
                              <span style={{fontWeight:700,color:'var(--text-primary)'}}>{h.stock_name}</span>
                              <span style={{fontSize:'0.7rem',color:'var(--text-secondary)',marginLeft:'0.4rem'}}>{h.stock_code}</span>
                            </span>
                            <span style={{fontSize:'0.72rem',color:'var(--accent-mint)'}}>
                              {Math.round(h.quantity).toLocaleString()}주
                            </span>
                          </div>
                        ))}
                      </div>
                    );
                  })()}
                  {/* 선택된 종목 표시 */}
                  {form.stock_code && (
                    <div style={{marginTop:'4px',padding:'0.3rem 0.6rem',borderRadius:'4px',
                      background:'rgba(37,99,235,0.12)',border:'1px solid rgba(37,99,235,0.3)',
                      fontSize:'0.72rem',color:'var(--accent-mint)',display:'flex',justifyContent:'space-between'}}>
                      <span>✓ {form.stock_name} ({form.stock_code}) — 보유 {Math.round(matchHolding?.quantity||0).toLocaleString()}주 @ {Math.round(matchHolding?.avg_price||0).toLocaleString()}원</span>
                      {form.tx_type==='sell' && matchHolding && (
                        <span style={{color:'#2563eb',cursor:'pointer',fontWeight:700,marginLeft:'0.5rem'}}
                          onClick={()=>setForm(p=>({...p,quantity:String(Math.round(matchHolding.quantity))}))}>
                          전량↓
                        </span>
                      )}
                    </div>
                  )}
                </div>
              </div>

              {/* 나머지 필드 */}
              {[{label:'날짜',key:'tx_date',ph:'2026-03-31'},
                {label:'수량*',key:'quantity',ph:'100'},
                {label:'단가*',key:'price',ph:'75000'},
                {label:'메모',key:'memo',ph:''}].map(({label,key,ph})=>(
                <div key={key} style={{display:'flex',alignItems:'center',gap:'0.5rem'}}>
                  <label style={{width:'80px',fontSize:'0.8rem',color:'var(--text-secondary)',flexShrink:0}}>{label}</label>
                  <input value={form[key]} onChange={e=>setForm(p=>({...p,[key]:e.target.value}))}
                    placeholder={ph} style={{flex:1,padding:'0.4rem 0.7rem',borderRadius:'6px',
                      background:'rgba(15,23,42,0.07)',border:'1px solid var(--glass-border)',
                      color:'var(--text-primary)',fontSize:'0.85rem'}}/>
                </div>
              ))}

              {/* 예상 거래금액 */}
              {form.quantity && form.price && (
                <div style={{padding:'0.4rem 0.7rem',borderRadius:'6px',background:'rgba(15,23,42,0.04)',
                  border:'1px solid var(--glass-border)',fontSize:'0.78rem',color:'var(--text-secondary)'}}>
                  예상 {form.tx_type==='buy'?'매수':'매도'}금액:
                  <span style={{color:'var(--text-primary)',fontWeight:700,marginLeft:'0.4rem'}}>
                    {(Number(form.quantity)*Number(form.price)).toLocaleString('ko-KR')}원
                  </span>
                </div>
              )}

              <div style={{display:'flex',gap:'0.5rem',marginTop:'0.25rem'}}>
                <button onClick={saveTx} style={{flex:1,padding:'0.55rem',borderRadius:'8px',
                  background:form.tx_type==='buy'?'rgba(220,38,38,0.8)':'rgba(37,99,235,0.8)',
                  border:'none',color:'var(--text-primary)',cursor:'pointer',fontWeight:700,fontSize:'0.95rem'}}>
                  {form.tx_type==='buy'?'매수 저장':'매도 저장'}
                </button>
                <button onClick={()=>{setShowModal(false);setForm({stock_code:"",stock_name:"",sector:"",tx_type:"buy",quantity:"",price:"",tx_date:"",memo:""}); }}
                  style={{flex:1,padding:'0.55rem',borderRadius:'8px',background:'transparent',
                    border:'1px solid var(--glass-border)',color:'var(--text-secondary)',cursor:'pointer'}}>취소</button>
              </div>
            </div>
          </div>
          );
        })()}
      </div>
    );
  };

// ── SectorReports (module-level: App 재렌더와 무관하게 안정적인 컴포넌트 identity 유지, changeStock/changeTab 등은 props로 전달) ──
  const SectorReports = ({ changeStock, setActiveTab }) => {
    const isMobile = useIsMobile();
    const [sectors,  setSectors]  = React.useState([]);
    const [selected, setSelected] = React.useState('');
    const [reports,  setReports]  = React.useState([]);
    const [loading,  setLoading]  = React.useState(false);

    React.useEffect(() => {
      fetch(API('/api/reports/sectors'))
        .then(r => r.ok ? r.json() : [])
        .then(d => { setSectors(d); if(d.length>0) setSelected(d[0].sector); })
        .catch(() => {});
    }, []);

    React.useEffect(() => {
      if (!selected) return;
      setLoading(true);
      fetch(API(`/api/reports/sector/${encodeURIComponent(selected)}`))
        .then(r => r.ok ? r.json() : [])
        .then(d => { setReports(d||[]); setLoading(false); })
        .catch(() => setLoading(false));
    }, [selected]);

    const ICONS = {
      '반도체':'💾','IT/전자':'📱','2차전지/EV':'🔋','자동차':'🚗',
      '정유/화학':'🛢️','바이오/제약':'💊','금융':'🏦','통신':'📡',
      '건설/부동산':'🏗️','철강/소재':'⚙️','조선/기계':'🚢','유통/소비재':'🛍️',
      '게임/엔터':'🎮','해운/물류':'📦','전력/신재생':'⚡',
      '코스피시장':'📈','코스닥시장':'📊','해외/글로벌':'🌏',
    };

    return (
      <div className="fade-in" style={{display:'flex',flexDirection:'column',gap:'1rem'}}>
        <div style={{display:'flex',alignItems:'center',justifyContent:'space-between'}}>
          <h2 style={{fontSize:'1rem',fontWeight:700}}>📄 섹터별 보고서</h2>
          <span style={{fontSize:'0.75rem',color:'var(--text-secondary)'}}>
            총 {sectors.reduce((s,x)=>s+x.count,0)}건
          </span>
        </div>
        {/* 섹터 탭 */}
        <div style={{display:'flex',flexWrap:'wrap',gap:'0.4rem'}}>
          {sectors.map(s => (
            <button key={s.sector} onClick={()=>setSelected(s.sector)} style={{
              padding:'0.35rem 0.8rem',borderRadius:'20px',fontSize:'0.78rem',cursor:'pointer',
              fontWeight: selected===s.sector?700:400,
              border: selected===s.sector?'1px solid var(--accent-mint)':'1px solid var(--glass-border)',
              background: selected===s.sector?'rgba(37,99,235,0.2)':'rgba(15,23,42,0.04)',
              color: selected===s.sector?'var(--accent-mint)':'var(--text-secondary)',
            }}>
              {ICONS[s.sector]||'📄'} {s.sector}
              <span style={{marginLeft:'0.3rem',fontSize:'0.7rem',opacity:0.6}}>{s.count}</span>
            </button>
          ))}
        </div>
        {/* 보고서 목록 */}
        <div className="glass-panel" style={{padding:'1rem'}}>
          {loading ? (
            <div style={{textAlign:'center',padding:'2rem',color:'var(--accent-mint)'}}>로딩 중...</div>
          ) : reports.length===0 ? (
            <p style={{color:'var(--text-secondary)',textAlign:'center',padding:'2rem',fontSize:'0.85rem'}}>
              보고서가 없습니다.
            </p>
          ) : (
            <div style={{display:'flex',flexDirection:'column',gap:'0.35rem'}}>
              {reports.map(r => (
                <div key={r.id} style={{display:'flex',alignItems:'center',
                  justifyContent:'space-between',padding:'0.5rem 0.75rem',
                  borderRadius:'6px',background:'rgba(15,23,42,0.03)',
                  border:'1px solid rgba(15,23,42,0.2)'}}>
                  <div style={{flex:1,minWidth:0}}>
                    <div style={{display:'flex',alignItems:'center',gap:'0.4rem',flexWrap:'wrap'}}>
                      <p style={{fontSize:'0.82rem',fontWeight:600,
                        overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap',maxWidth:'100%'}}>
                        {r.file_name}
                      </p>
                      {r.stock_code && (
                        <button onClick={()=>{ changeStock(r.stock_code); setActiveTab('analysis'); }}
                          style={{flexShrink:0,padding:'0.1rem 0.45rem',borderRadius:'4px',fontSize:'0.68rem',
                            border:'1px solid rgba(37,99,235,0.4)',background:'rgba(37,99,235,0.12)',
                            color:'#2563eb',cursor:'pointer',whiteSpace:'nowrap'}}>
                          📊 {r.stock_name||r.stock_code}
                        </button>
                      )}
                    </div>
                    <p style={{fontSize:'0.7rem',color:'var(--text-secondary)',marginTop:'0.1rem'}}>
                      {r.report_date} | {r.channel_id}
                      {r.file_size?` | ${(r.file_size/1024).toFixed(0)}KB`:''}
                    </p>
                    {r.caption && (
                      <p style={{fontSize:'0.7rem',color:'rgba(15,23,42,0.88)',
                        overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap'}}>
                        {r.caption}
                      </p>
                    )}
                  </div>
                  <a href={API(`/api/reports/download/${r.id}`)} download={r.saved_name}
                    style={{marginLeft:'0.75rem',padding:'0.3rem 0.7rem',borderRadius:'5px',
                      background:'rgba(37,99,235,0.12)',border:'1px solid rgba(37,99,235,0.25)',
                      color:'var(--accent-mint)',fontSize:'0.72rem',textDecoration:'none',
                      whiteSpace:'nowrap',flexShrink:0}}>
                    ⬇
                  </a>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    );
  };

// ── TenbaggerView (module-level: App 재렌더와 무관하게 안정적인 컴포넌트 identity 유지, changeStock/changeTab 등은 props로 전달) ──
  const TenbaggerView = ({ changeStock, changeTab }) => {
    const [latest,   setLatest]   = React.useState(null);   // {run_time, results, count}
    const [history,  setHistory]  = React.useState([]);      // 회차 목록
    const [selRun,   setSelRun]   = React.useState(null);    // 선택된 회차 run_time
    const [selData,  setSelData]  = React.useState(null);    // 선택된 회차 상세
    const [status,   setStatus]   = React.useState(null);
    const [running,  setRunning]  = React.useState(false);
    const [expanded, setExpanded] = React.useState({});      // {id: bool} AI 분석 펼침

    // 탭 관련 상태 ('main' | 'filter' | 'undervalued' | 'turnaround' | 'ai_leaders' | 'custom_builder' | 'pro_logic')
    const [viewMode, setViewMode] = React.useState('main');
    // 특수 필터
    const [filterLoading, setFilterLoading] = React.useState(false);
    const [filterError, setFilterError] = React.useState('');
    const [filterData, setFilterData] = React.useState(null);
    const [filterSettings, setFilterSettings] = React.useState({
      opm_threshold: 3.0,
      depr_threshold: 40.0,
      emp_months: 3,
      min_score: 2
    });
    // 저평가 종목
    const [undervaluedData, setUndervaluedData] = React.useState(null);
    const [undervaluedLoading, setUndervaluedLoading] = React.useState(false);
    const [undervaluedError, setUndervaluedError] = React.useState('');
    const [undervaluedCfg, setUndervaluedCfg] = React.useState({
      pbr_threshold: 1.0,
      per_threshold: 12.0,
      qoq_streak: 2,
      yoy_streak: 2,
      min_score: 1,
      limit: 100,
      pbr_mode: 'and',
      per_mode: 'and',
      qoq_mode: 'score',
      yoy_mode: 'score',
    });
    // 텐어라운드
    const [turnaroundData, setTurnaroundData] = React.useState(null);
    const [turnaroundLoading, setTurnaroundLoading] = React.useState(false);
    const [turnaroundError, setTurnaroundError] = React.useState('');
    const [turnaroundCfg, setTurnaroundCfg] = React.useState({
      depr_threshold: 20.0,
      revenue_qoq_streak: 1,
      revenue_yoy_streak: 1,
      loss_improve_threshold: 20.0,
      min_score: 3,
      limit: 100,
    });
    // AI 섹터 선도
    const [aiLeadersData, setAiLeadersData] = React.useState(null);
    const [aiLeadersLoading, setAiLeadersLoading] = React.useState(false);
    const [aiLeadersError, setAiLeadersError] = React.useState('');
    // 커스텀 조건 빌더
    const [customLoading, setCustomLoading] = React.useState(false);
    const [customError, setCustomError] = React.useState('');
    const [customData, setCustomData] = React.useState(null);
    const [customPresetName, setCustomPresetName] = React.useState('');
    const [customPresets, setCustomPresets] = React.useState(() => {
      try { return JSON.parse(localStorage.getItem('tenbagger_custom_presets') || '[]'); } catch { return []; }
    });
    const [customCfg, setCustomCfg] = React.useState({
      opm_threshold: 3.0,
      depr_threshold: 40.0,
      emp_threshold: 0.0,
      export_threshold: 0.0,
      foreign_threshold: 0.0,
      revenue_qoq_streak_min: 3,
      op_qoq_streak_min: 2,
      emp_months: 3,
      min_score: 3,
      opm_mode: 'score',
      depr_mode: 'score',
      emp_mode: 'score',
      export_mode: 'score',
      foreign_mode: 'score',
      revenue_qoq_mode: 'and',
      op_qoq_mode: 'score',
    });
    // 전문가 전략(신규 제안)
    const [proLoading, setProLoading] = React.useState(false);
    const [proError, setProError] = React.useState('');
    const [proData, setProData] = React.useState(null);

    const load = async () => {
      try {
        const [r1, r2, r3] = await Promise.all([
          fetch(API('/api/tenbagger/results')),
          fetch(API('/api/tenbagger/history')),
          fetch(API('/api/tenbagger/status')),
        ]);
        if (r1.ok) setLatest(await r1.json());
        if (r2.ok) setHistory(await r2.json());
        if (r3.ok) setStatus(await r3.json());
      } catch { /* 의도적으로 무시 */ }
    };

    const loadFilterData = React.useCallback(async () => {
      setFilterLoading(true); setFilterError('');
      try {
        const params = new URLSearchParams({
          opm_threshold: (filterSettings.opm_threshold / 100).toString(),
          depr_threshold: (filterSettings.depr_threshold / 100).toString(),
          emp_months: filterSettings.emp_months.toString(),
          min_score: filterSettings.min_score.toString()
        });
        const r = await fetch(API(`/api/sector-define/special-filter?${params}`));
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        const d = await r.json();
        setFilterData(d.stocks);
      } catch (e) { setFilterError('필터 데이터 로드 실패: ' + e.message); }
      finally { setFilterLoading(false); }
    }, [API, filterSettings]);

    const loadUndervalued = React.useCallback(async () => {
      setUndervaluedLoading(true); setUndervaluedError('');
      try {
        const p = new URLSearchParams();
        Object.entries(undervaluedCfg).forEach(([k,v]) => p.set(k, String(v)));
        const r = await fetch(API(`/api/tenbagger/undervalued-filter?${p.toString()}`));
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        setUndervaluedData(await r.json());
      } catch (e) { setUndervaluedError('로드 실패: ' + e.message); }
      finally { setUndervaluedLoading(false); }
    }, [API, undervaluedCfg]);

    const loadTurnaround = React.useCallback(async () => {
      setTurnaroundLoading(true); setTurnaroundError('');
      try {
        const p = new URLSearchParams();
        Object.entries(turnaroundCfg).forEach(([k,v]) => p.set(k, String(v)));
        const r = await fetch(API(`/api/tenbagger/turnaround-filter?${p.toString()}`));
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        setTurnaroundData(await r.json());
      } catch (e) { setTurnaroundError('로드 실패: ' + e.message); }
      finally { setTurnaroundLoading(false); }
    }, [API, turnaroundCfg]);

    const loadAiLeaders = React.useCallback(async () => {
      setAiLeadersLoading(true); setAiLeadersError('');
      try {
        const r = await fetch(API('/api/tenbagger/sector-ai-leaders'));
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        setAiLeadersData(await r.json());
      } catch (e) { setAiLeadersError('로드 실패: ' + e.message); }
      finally { setAiLeadersLoading(false); }
    }, [API]);

    const loadCustomBuilder = React.useCallback(async () => {
      setCustomLoading(true); setCustomError('');
      try {
        const p = new URLSearchParams();
        Object.entries(customCfg).forEach(([k,v]) => p.set(k, String(v)));
        p.set('limit', '150');
        const r = await fetch(API(`/api/tenbagger/custom-filter?${p.toString()}`));
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        setCustomData(await r.json());
      } catch (e) { setCustomError('로드 실패: ' + e.message); }
      finally { setCustomLoading(false); }
    }, [API, customCfg]);

    const loadProLogic = React.useCallback(async () => {
      setProLoading(true); setProError('');
      try {
        const p = new URLSearchParams({
          opm_threshold: '15',
          depr_threshold: '10',
          emp_threshold: '0',
          export_threshold: '5',
          foreign_threshold: '0.2',
          revenue_qoq_streak_min: '3',
          op_qoq_streak_min: '2',
          emp_months: '3',
          min_score: '1',
          opm_mode: 'and',
          depr_mode: 'score',
          emp_mode: 'score',
          export_mode: 'score',
          foreign_mode: 'score',
          revenue_qoq_mode: 'and',
          op_qoq_mode: 'and',
          limit: '120',
        });
        const r = await fetch(API(`/api/tenbagger/custom-filter?${p.toString()}`));
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        setProData(await r.json());
      } catch (e) { setProError('로드 실패: ' + e.message); }
      finally { setProLoading(false); }
    }, [API]);

    React.useEffect(() => { load(); }, []);
    React.useEffect(() => { if (viewMode === 'filter') loadFilterData(); }, [viewMode, loadFilterData]);
    React.useEffect(() => { if (viewMode === 'undervalued') loadUndervalued(); }, [viewMode, loadUndervalued]);
    React.useEffect(() => { if (viewMode === 'turnaround') loadTurnaround(); }, [viewMode, loadTurnaround]);
    React.useEffect(() => { if (viewMode === 'ai_leaders') loadAiLeaders(); }, [viewMode, loadAiLeaders]);
    React.useEffect(() => { if (viewMode === 'custom_builder') loadCustomBuilder(); }, [viewMode, loadCustomBuilder]);
    React.useEffect(() => { if (viewMode === 'pro_logic') loadProLogic(); }, [viewMode, loadProLogic]);

    // 상태 폴링 (수동 실행 중일 때)
    React.useEffect(() => {
      if (!running) return;
      const iv = setInterval(async () => {
        try {
          const r = await fetch(API('/api/tenbagger/status'));
          if (r.ok) {
            const s = await r.json();
            setStatus(s);
            if (!s.running) { setRunning(false); load(); clearInterval(iv); }
          }
        } catch { /* 의도적으로 무시 */ }
      }, 3000);
      return () => clearInterval(iv);
    }, [running]);

    const handleRun = async () => {
      setRunning(true);
      try {
        await fetch(API('/api/tenbagger/run'), { method: 'POST' });
      } catch { setRunning(false); }
    };

    const loadRunDetail = async (runTime) => {
      setSelRun(runTime);
      try {
        const r = await fetch(API(`/api/tenbagger/run-history?run_time=${encodeURIComponent(runTime)}`));
        if (r.ok) setSelData(await r.json());
      } catch { /* 의도적으로 무시 */ }
    };

    const displayData = selData || latest;
    const displayRows = displayData?.results || [];

    const fmtScore = (s) => {
      if (s >= 80) return { color: '#b45309', label: '★★★' };
      if (s >= 65) return { color: '#2563eb', label: '★★☆' };
      return { color: '#334155', label: '★☆☆' };
    };

    const ScoreBar = ({ label, val, max, color }) => (
      <div style={{ display:'flex', alignItems:'center', gap:'0.4rem', fontSize:'0.72rem' }}>
        <span style={{ width:'70px', color:'var(--text-secondary)', flexShrink:0 }}>{label}</span>
        <div style={{ flex:1, height:'5px', background:'rgba(15,23,42,0.08)', borderRadius:'3px', overflow:'hidden' }}>
          <div style={{ width:`${Math.max(0,val/max*100)}%`, height:'100%', background: color || 'var(--accent-mint)', borderRadius:'3px', transition:'width 0.4s' }}/>
        </div>
        <span style={{ width:'28px', textAlign:'right', color: color || 'var(--accent-mint)', fontWeight:700 }}>{val?.toFixed(0) ?? '-'}</span>
      </div>
    );

    return (
      <div className="fade-in" style={{ display:'flex', flexDirection:'column', gap:'1rem' }}>

        {/* 헤더 */}
        <div className="glass-panel" style={{ padding:'1.2rem', display:'flex', alignItems:'center', justifyContent:'space-between', flexWrap:'wrap', gap:'0.8rem' }}>
          <div className="section-title" style={{ marginBottom:0 }}>
            <span style={{ fontSize:'1.3rem' }}>💎</span>
            <h2 style={{ fontSize:'1.1rem' }}>조건 필터</h2>
            <div style={{ display:'flex', background:'rgba(15,23,42,0.05)', borderRadius:'8px', padding:'2px', marginLeft:'1rem' }}>
              <button onClick={() => setViewMode('main')} style={{
                padding:'0.3rem 0.8rem', borderRadius:'6px', fontSize:'0.75rem', fontWeight:600, border:'none', cursor:'pointer',
                background: viewMode === 'main' ? 'var(--accent-mint)' : 'transparent',
                color: viewMode === 'main' ? 'black' : 'var(--text-secondary)',
                transition:'all 0.2s'
              }}>💎 발굴 결과</button>
              <button onClick={() => setViewMode('filter')} style={{
                padding:'0.3rem 0.8rem', borderRadius:'6px', fontSize:'0.75rem', fontWeight:600, border:'none', cursor:'pointer',
                background: viewMode === 'filter' ? 'var(--accent-mint)' : 'transparent',
                color: viewMode === 'filter' ? 'black' : 'var(--text-secondary)',
                transition:'all 0.2s'
              }}>✨ 특수 필터</button>
              <button onClick={() => setViewMode('undervalued')} style={{
                padding:'0.3rem 0.8rem', borderRadius:'6px', fontSize:'0.75rem', fontWeight:600, border:'none', cursor:'pointer',
                background: viewMode === 'undervalued' ? '#047857' : 'transparent',
                color: viewMode === 'undervalued' ? 'black' : 'var(--text-secondary)',
                transition:'all 0.2s'
              }}>📉 저평가 종목</button>
              <button onClick={() => setViewMode('turnaround')} style={{
                padding:'0.3rem 0.8rem', borderRadius:'6px', fontSize:'0.75rem', fontWeight:600, border:'none', cursor:'pointer',
                background: viewMode === 'turnaround' ? '#dc2626' : 'transparent',
                color: viewMode === 'turnaround' ? 'black' : 'var(--text-secondary)',
                transition:'all 0.2s'
              }}>🔄 텐어라운드</button>
              <button onClick={() => setViewMode('ai_leaders')} style={{
                padding:'0.3rem 0.8rem', borderRadius:'6px', fontSize:'0.75rem', fontWeight:600, border:'none', cursor:'pointer',
                background: viewMode === 'ai_leaders' ? '#7c3aed' : 'transparent',
                color: viewMode === 'ai_leaders' ? 'black' : 'var(--text-secondary)',
                transition:'all 0.2s'
              }}>🤖 AI 섹터 선도</button>
              <button onClick={() => setViewMode('custom_builder')} style={{
                padding:'0.3rem 0.8rem', borderRadius:'6px', fontSize:'0.75rem', fontWeight:600, border:'none', cursor:'pointer',
                background: viewMode === 'custom_builder' ? '#0891b2' : 'transparent',
                color: viewMode === 'custom_builder' ? 'black' : 'var(--text-secondary)',
                transition:'all 0.2s'
              }}>🧩 조건 빌더</button>
              <button onClick={() => setViewMode('pro_logic')} style={{
                padding:'0.3rem 0.8rem', borderRadius:'6px', fontSize:'0.75rem', fontWeight:600, border:'none', cursor:'pointer',
                background: viewMode === 'pro_logic' ? '#b45309' : 'transparent',
                color: viewMode === 'pro_logic' ? 'black' : 'var(--text-secondary)',
                transition:'all 0.2s'
              }}>🧠 프로 전략</button>
            </div>
          </div>
          {viewMode === 'main' && status && (
            <span style={{ fontSize:'0.73rem', color:'var(--text-secondary)' }}>
              기준: {status.last_run ? status.last_run.slice(0,16) : '없음'}
              {status.last_count > 0 && ` · ${status.last_count}종목`}
            </span>
          )}
        </div>

        {viewMode === 'main' && (
          <div style={{ display:'flex', flexDirection:'column', gap:'0.8rem' }}>

            {/* 로직 설명 박스 */}
            <div className="glass-panel" style={{ padding:'0.85rem 1.1rem', background:'rgba(217,119,6,0.05)', border:'1px solid rgba(217,119,6,0.2)', fontSize:'0.73rem', lineHeight:1.7 }}>
              <div style={{ fontWeight:700, color:'#b45309', marginBottom:'0.4rem' }}>📐 선정 로직 (종합 스코어링)</div>
              <div style={{ display:'grid', gridTemplateColumns:'repeat(auto-fill,minmax(240px,1fr))', gap:'0.25rem 1.5rem', color:'rgba(15,23,42,0.88)' }}>
                <div>🟢 <b style={{color:'#2563eb'}}>매출성장 (max 20점)</b>: YoY +20%↑ = 최고점, +10%↑ 보너스</div>
                <div>🟢 <b style={{color:'#2563eb'}}>영업이익성장 (max 20점)</b>: YoY +30%↑ = 최고점, 분기 연속성장 가점</div>
                <div>🟣 <b style={{color:'#7c3aed'}}>수익성 (max 15점)</b>: 영업이익률 10%↑ / 흑자전환 / ROE 15%↑</div>
                <div>🔵 <b style={{color:'#2563eb'}}>추세 (max 15점)</b>: MA60&gt;MA120 정배열 + 52주 고점 근접 + 거래량</div>
                <div>🟡 <b style={{color:'#b45309'}}>수급 (max 15점)</b>: 기관+외국인 동반 순매수 / 프로그램 매매</div>
                <div>🟩 <b style={{color:'#047857'}}>밸류 (max 15점)</b>: PBR&lt;1.0·PER&lt;12·저PBR+성장 결합</div>
              </div>
              <div style={{ marginTop:'0.4rem', color:'rgba(15,23,42,0.88)', fontSize:'0.68rem' }}>
                ★★★ 80점+ / ★★☆ 65점+ / ★☆☆ 65점 미만 · 매일 평일 09:00 / 12:00 / 15:00 자동 업데이트 · 상위 10종목 표시
              </div>
            </div>

            {displayRows.length === 0 ? (
              <div className="glass-panel" style={{ padding:'3rem', textAlign:'center', color:'var(--text-secondary)' }}>
                <div style={{ fontSize:'2.5rem', marginBottom:'0.8rem' }}>💎</div>
                <p style={{ fontWeight:600 }}>아직 발굴된 종목이 없습니다.</p>
                <p style={{ fontSize:'0.8rem', marginTop:'0.4rem' }}>매일 평일 09:00 / 12:00 / 15:00에 자동 발굴됩니다.</p>
              </div>
            ) : (
              displayRows.slice(0, 10).map((s, idx) => {
                  const star = fmtScore(s.total_score);
                  const isOpen = expanded[s.id];
                  return (
                    <div key={s.id || idx} className="glass-panel"
                      style={{ padding:'1rem', borderLeft:`3px solid ${star.color}` }}>

                      {/* 종목명 헤더 */}
                      <div style={{ display:'flex', alignItems:'center', justifyContent:'space-between', flexWrap:'wrap', gap:'0.5rem', marginBottom:'0.7rem' }}>
                        <div style={{ display:'flex', alignItems:'center', gap:'0.6rem' }}>
                          <span style={{ fontSize:'0.9rem', fontWeight:700, color: star.color }}>{star.label}</span>
                          <button onClick={() => { changeStock(s.stock_code); changeTab('analysis'); }}
                            style={{ background:'none', border:'none', cursor:'pointer', padding:0,
                              fontSize:'1rem', fontWeight:700, color:'var(--text-primary)', textDecoration:'underline dotted' }}>
                            {s.stock_name}
                          </button>
                          <span style={{ fontSize:'0.78rem', color:'var(--text-secondary)' }}>({s.stock_code})</span>
                        </div>
                        <div style={{ display:'flex', alignItems:'center', gap:'1rem', flexWrap:'wrap' }}>
                          <span style={{ fontSize:'0.85rem', fontWeight:700, color: star.color }}>
                            {(s.risk_adjusted_score ?? s.total_score)?.toFixed(1)}점
                            {s.risk_adjusted_score != null && s.risk_adjusted_score !== s.total_score && (
                              <span style={{ marginLeft:'0.35rem', color:'var(--text-secondary)', fontSize:'0.72rem' }}>
                                원점수 {s.total_score?.toFixed(1)}
                              </span>
                            )}
                          </span>
                          {s.price_risk && s.price_risk !== 'OK' && (
                            <span style={{
                              fontSize:'0.7rem', fontWeight:800, borderRadius:'999px', padding:'0.15rem 0.45rem',
                              color: s.price_risk === 'AVOID' ? '#b91c1c' : '#a16207',
                              background: s.price_risk === 'AVOID' ? 'rgba(220,38,38,0.16)' : 'rgba(217,119,6,0.16)',
                              border: `1px solid ${s.price_risk === 'AVOID' ? 'rgba(220,38,38,0.35)' : 'rgba(217,119,6,0.35)'}`
                            }}>
                              {s.price_risk_label}
                              {s.price_return_3m != null ? ` · 3M ${s.price_return_3m}%` : ''}
                            </span>
                          )}
                          {s.current_price && (
                            <span style={{ fontSize:'0.82rem', color:'var(--text-primary)' }}>
                              {fmtKrw(s.current_price)}
                            </span>
                          )}
                          {s.market_cap && (
                            <span style={{ fontSize:'0.78rem', color:'var(--text-secondary)' }}>
                              시총 {s.market_cap.toLocaleString('ko-KR', { maximumFractionDigits:0 })}억
                            </span>
                          )}
                        </div>
                      </div>

                      {/* 주요 지표 */}
                      <div style={{ display:'flex', gap:'1.5rem', flexWrap:'wrap', marginBottom:'0.7rem' }}>
                        {[
                          { label:'PER',   val: s.per,   fmt: v => `${v.toFixed(1)}배` },
                          { label:'PBR',   val: s.pbr,   fmt: v => `${v.toFixed(1)}배` },
                          { label:'ROE',   val: s.roe,   fmt: v => `${v.toFixed(1)}%` },
                          { label:'매출성장', val: s.revenue_growth, fmt: v => `${v > 0 ? '+' : ''}${v.toFixed(1)}%` },
                          { label:'영익성장', val: s.op_growth, fmt: v => `${v > 0 ? '+' : ''}${v.toFixed(1)}%` },
                          { label:'영익률', val: s.op_margin, fmt: v => `${v.toFixed(1)}%` },
                        ].filter(x => x.val != null).map(x => (
                          <div key={x.label} style={{ textAlign:'center' }}>
                            <div style={{ fontSize:'0.68rem', color:'var(--text-secondary)' }}>{x.label}</div>
                            <div style={{ fontSize:'0.85rem', fontWeight:700, color:'var(--text-primary)' }}>{x.fmt(x.val)}</div>
                          </div>
                        ))}
                      </div>

                      {/* 점수 바 */}
                      {s.score_detail && Object.keys(s.score_detail).length > 0 && (
                        <div style={{ display:'grid', gridTemplateColumns:'1fr 1fr', gap:'0.3rem 1.2rem', marginBottom:'0.7rem' }}>
                          <ScoreBar label="매출성장" val={s.score_detail.growth_rev} max={20} color="#2563eb" />
                          <ScoreBar label="영익성장" val={s.score_detail.growth_op}  max={20} color="#2563eb" />
                          <ScoreBar label="수익성"   val={s.score_detail.profit}     max={15} color="#7c3aed" />
                          <ScoreBar label="추세"     val={s.score_detail.trend}      max={15} color="#2563eb" />
                          <ScoreBar label="수급"     val={s.score_detail.supply}     max={15} color="#b45309" />
                          <ScoreBar label="밸류"     val={s.score_detail.value}      max={15} color="#047857" />
                        </div>
                      )}

                      {/* 선정 사유 */}
                      {s.reasons?.length > 0 && (
                        <div style={{ marginBottom:'0.6rem' }}>
                          <p style={{ fontSize:'0.72rem', color:'var(--text-secondary)', fontWeight:700, marginBottom:'0.3rem' }}>📌 선정 사유</p>
                          <div style={{ display:'flex', flexWrap:'wrap', gap:'0.3rem' }}>
                            {s.reasons.map((r, i) => (
                              <span key={i} style={{ fontSize:'0.72rem', padding:'0.15rem 0.5rem', borderRadius:'12px',
                                background:'rgba(15,23,42,0.06)', border:'1px solid var(--glass-border)',
                                color:'var(--text-primary)' }}>
                                {r}
                              </span>
                            ))}
                          </div>
                        </div>
                      )}

                      {/* Quality & Catalyst Explanation Layer */}
                      {(() => {
                        const hasCatalyst = s.reasons?.some(r => r.includes('선수금') || r.includes('수주공시') || r.includes('수주급증'));
                        const hasRisk = s.reasons?.some(r => r.includes('현금전환 위험') || r.includes('악성재고'));
                        const hasNormalQuality = s.reasons?.some(r => (r.includes('현금전환 양호') || r.includes('재고·매출·수주')) && !r.includes('위험'));

                        if (!hasCatalyst && !hasRisk && !hasNormalQuality) return null;

                        return (
                          <div style={{
                            margin: '0.6rem 0',
                            padding: '0.65rem 0.8rem',
                            borderRadius: '8px',
                            background: 'rgba(15,23,42,0.02)',
                            border: '1px solid rgba(15,23,42,0.2)',
                            display: 'flex',
                            flexDirection: 'column',
                            gap: '0.4rem'
                          }}>
                            <div style={{ fontSize: '0.74rem', fontWeight: 700, color: 'var(--text-secondary)', borderBottom: '1px solid rgba(15,23,42,0.2)', paddingBottom: '0.25rem' }}>
                              🔍 퀄리티 & 촉매 팩터 입체 진단
                            </div>

                            {hasCatalyst && (
                              <div style={{ display: 'flex', gap: '0.4rem', fontSize: '0.72rem', alignItems: 'flex-start' }}>
                                <span style={{ color: '#15803d', fontWeight: 800, flexShrink: 0 }}>[🔥 긍정적 촉매]</span>
                                <span style={{ color: 'rgba(15,23,42,0.88)' }}>
                                  선수성부채(선수금, 계약부채) 증가 및 신규 수주 계약이 확인되어, 향후 분기 매출 및 이익으로 인식될 실적 모멘텀이 매우 강력합니다.
                                </span>
                              </div>
                            )}

                            {hasRisk && (
                              <div style={{ display: 'flex', gap: '0.4rem', fontSize: '0.72rem', alignItems: 'flex-start' }}>
                                <span style={{ color: '#dc2626', fontWeight: 800, flexShrink: 0 }}>[⚠️ 리스크 유의]</span>
                                <span style={{ color: 'rgba(15,23,42,0.88)' }}>
                                  영업이익 흑자 대비 영업현금흐름(OCF)이 지속 음수이거나, 매출 증가가 수반되지 않는 재고 급증이 확인되어 미회수 채권 및 악성재고 리스크가 존재합니다.
                                </span>
                              </div>
                            )}

                            {hasNormalQuality && (
                              <div style={{ display: 'flex', gap: '0.4rem', fontSize: '0.72rem', alignItems: 'flex-start' }}>
                                <span style={{ color: '#2563eb', fontWeight: 800, flexShrink: 0 }}>[ℹ️ 참고 사항]</span>
                                <span style={{ color: 'rgba(15,23,42,0.88)' }}>
                                  현금전환 품질이 양호하거나 건전한 재고 소화가 일어나고 있으나, 이는 안정적인 보조적 재무 품질 요소이며 단독적인 강력한 매수 트리거로는 사용하지 않는 것을 권장합니다.
                                </span>
                              </div>
                            )}
                          </div>
                        );
                      })()}

                      {/* AI 분석 */}
                      {s.ai_analysis && (
                        <div>
                          <button onClick={() => setExpanded(p => ({ ...p, [s.id]: !isOpen }))}
                            style={{ fontSize:'0.75rem', background:'none', border:'none', cursor:'pointer',
                              color:'var(--accent-purple)', padding:0, fontWeight:600 }}>
                            🤖 AI 분석 {isOpen ? '▲ 접기' : '▼ 보기'}
                          </button>
                          {isOpen && (
                            <div style={{ marginTop:'0.5rem', padding:'0.8rem', borderRadius:'8px',
                              background:'rgba(124,58,237,0.07)', border:'1px solid rgba(124,58,237,0.2)',
                              fontSize:'0.82rem', lineHeight:1.7, color:'var(--text-primary)', whiteSpace:'pre-wrap' }}>
                              {s.ai_analysis}
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  );
              })
            )}
          </div>
        )}

        {viewMode === 'filter' && (
          <div className="fade-in" style={{ display:'flex', flexDirection:'column', gap:'0.8rem' }}>
            <div className="glass-panel" style={{ padding:'1rem', display:'flex', gap:'1.2rem', flexWrap:'wrap', alignItems:'flex-end' }}>
              <div style={{ display:'flex', flexDirection:'column', gap:'0.3rem' }}>
                <label style={{ fontSize:'0.7rem', color:'var(--text-secondary)', fontWeight:600 }}>영업이익률 임계치 (≤ %)</label>
                <input type="number" step="0.1" value={filterSettings.opm_threshold}
                  onChange={e => setFilterSettings({...filterSettings, opm_threshold: parseFloat(e.target.value)})}
                  style={{ width:'70px', padding:'0.3rem', borderRadius:'4px', border:'1px solid var(--glass-border)', background:'rgba(0,0,0,0.2)', color:'var(--text-primary)', fontSize:'0.8rem' }} />
              </div>
              <div style={{ display:'flex', flexDirection:'column', gap:'0.3rem' }}>
                <label style={{ fontSize:'0.7rem', color:'var(--text-secondary)', fontWeight:600 }}>감가상각비율 (≥ %)</label>
                <input type="number" step="1" value={filterSettings.depr_threshold}
                  onChange={e => setFilterSettings({...filterSettings, depr_threshold: parseFloat(e.target.value)})}
                  style={{ width:'70px', padding:'0.3rem', borderRadius:'4px', border:'1px solid var(--glass-border)', background:'rgba(0,0,0,0.2)', color:'var(--text-primary)', fontSize:'0.8rem' }} />
              </div>
              <div style={{ display:'flex', flexDirection:'column', gap:'0.3rem' }}>
                <label style={{ fontSize:'0.7rem', color:'var(--text-secondary)', fontWeight:600 }}>고용 확인 기간 (개월)</label>
                <select value={filterSettings.emp_months}
                  onChange={e => setFilterSettings({...filterSettings, emp_months: parseInt(e.target.value)})}
                  style={{ width:'80px', padding:'0.3rem', borderRadius:'4px', border:'1px solid var(--glass-border)', background:'rgba(0,0,0,0.2)', color:'var(--text-primary)', fontSize:'0.8rem' }}>
                  <option value={3}>3개월</option>
                  <option value={6}>6개월</option>
                  <option value={12}>12개월</option>
                </select>
              </div>
              <div style={{ display:'flex', flexDirection:'column', gap:'0.3rem' }}>
                <label style={{ fontSize:'0.7rem', color:'var(--text-secondary)', fontWeight:600 }}>최소 점수</label>
                <select value={filterSettings.min_score}
                  onChange={e => setFilterSettings({...filterSettings, min_score: parseInt(e.target.value)})}
                  style={{ width:'80px', padding:'0.3rem', borderRadius:'4px', border:'1px solid var(--glass-border)', background:'rgba(0,0,0,0.2)', color:'var(--text-primary)', fontSize:'0.8rem' }}>
                  <option value={1}>1점+</option>
                  <option value={2}>2점+</option>
                  <option value={3}>3점+</option>
                  <option value={4}>4점 전체</option>
                </select>
              </div>
              <button onClick={loadFilterData} disabled={filterLoading} style={{ padding:'0.4rem 1rem', borderRadius:'4px', background:'var(--accent-mint)', color:'black', border:'none', fontWeight:700, cursor:'pointer', fontSize:'0.8rem' }}>
                {filterLoading ? '로딩...' : '필터 적용'}
              </button>
            </div>

            {filterError && <div style={{ color:'#dc2626', fontSize:'0.8rem', padding:'0.5rem' }}>{filterError}</div>}

            <div className="glass-panel" style={{ overflow:'auto', padding:'0' }}>
              <table style={{ width:'100%', borderCollapse:'collapse', fontSize:'0.8rem' }}>
                <thead>
                  <tr style={{ background:'rgba(0,0,0,0.2)', borderBottom:'1px solid var(--glass-border)' }}>
                    <th style={{ padding:'0.6rem', textAlign:'center' }}>점수</th>
                    <th style={{ padding:'0.6rem', textAlign:'left' }}>종목명</th>
                    <th style={{ padding:'0.6rem', textAlign:'right' }}>현재가</th>
                    <th style={{ padding:'0.6rem', textAlign:'center' }}>재무(OPM)</th>
                    <th style={{ padding:'0.6rem', textAlign:'center' }}>감가상각</th>
                    <th style={{ padding:'0.6rem', textAlign:'center' }}>고용</th>
                    <th style={{ padding:'0.6rem', textAlign:'center' }}>수출</th>
                  </tr>
                </thead>
                <tbody>
                  {filterData?.map((s, i) => (
                    <tr key={i} style={{ borderBottom:'1px solid rgba(15,23,42,0.2)' }}>
                      <td style={{ padding:'0.5rem', textAlign:'center' }}>
                        <span style={{ display:'inline-block', width:'22px', height:'22px', lineHeight:'22px', borderRadius:'50%', background: s.score >= 3 ? '#047857' : '#2563eb', color:'var(--text-primary)', fontWeight:700, fontSize:'0.7rem' }}>{s.score}</span>
                      </td>
                      <td style={{ padding:'0.5rem', fontWeight:600 }}>
                        <button onClick={() => { changeStock(s.stock_code); changeTab('analysis'); }} style={{ background:'none', border:'none', color:'var(--text-primary)', cursor:'pointer', padding:0, fontSize:'0.8rem', fontWeight:600 }}>{s.stock_name}</button>
                        <span style={{ fontSize:'0.7rem', color:'var(--text-secondary)', marginLeft:'0.3rem' }}>({s.stock_code})</span>
                      </td>
                      <td style={{ padding:'0.5rem', textAlign:'right' }}>
                        <div style={{ display:'flex', flexDirection:'column', alignItems:'flex-end' }}>
                          <span>{s.price?.toLocaleString()}원</span>
                          <span style={{ fontSize:'0.7rem', color: s.chg_pct > 0 ? '#dc2626' : s.chg_pct < 0 ? '#2563eb' : 'inherit' }}>{s.chg_pct > 0 ? '+' : ''}{s.chg_pct?.toFixed(1)}%</span>
                        </div>
                      </td>
                      <td style={{ padding:'0.5rem', textAlign:'center' }}>{s.cond2 ? <span style={{ color:'#dc2626' }}>✅ {s.details.opm != null ? s.details.opm + '%' : '적자'}</span> : '-'}</td>
                      <td style={{ padding:'0.5rem', textAlign:'center' }}>{s.cond1 ? <span style={{ color:'#b45309' }}>✅ {s.details.depr_ratio}%</span> : '-'}</td>
                      <td style={{ padding:'0.5rem', textAlign:'center' }}>{s.cond3 ? <span style={{ color:'#047857' }}>✅ +{s.details.emp_inc}</span> : '-'}</td>
                      <td style={{ padding:'0.5rem', textAlign:'center' }}>{s.cond4 ? <span style={{ color:'#9333ea' }}>✅ +{s.details.export_inc_pct}%</span> : '-'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {(!filterData || filterData.length === 0) && !filterLoading && (
                <div style={{ padding:'2rem', textAlign:'center', color:'var(--text-secondary)' }}>결과가 없습니다.</div>
              )}
            </div>
          </div>
        )}

        {/* 저평가 종목 탭 */}
        {viewMode === 'undervalued' && (
          <div className="fade-in" style={{ display:'flex', flexDirection:'column', gap:'0.8rem' }}>
            <div className="glass-panel" style={{ padding:'0.8rem', display:'grid', gridTemplateColumns:'repeat(5,minmax(120px,1fr))', gap:'0.5rem', alignItems:'end' }}>
              {[
                ['PBR 상한','pbr_threshold',0.1],
                ['PER 상한','per_threshold',0.5],
                ['QoQ 연속','qoq_streak',1],
                ['YoY 연속','yoy_streak',1],
                ['최소점수','min_score',1],
              ].map(([label,key,step])=>(
                <label key={key} style={{fontSize:'0.72rem',color:'var(--text-secondary)',display:'flex',flexDirection:'column',gap:'0.2rem'}}>
                  {label}
                  <input type="number" step={step} value={undervaluedCfg[key]} onChange={e=>setUndervaluedCfg(p=>({...p,[key]:Number(e.target.value)}))}
                    style={{padding:'0.35rem',borderRadius:'6px',border:'1px solid var(--glass-border)',background:'rgba(0,0,0,0.2)',color:'var(--text-primary)'}}/>
                </label>
              ))}
              {[
                ['PBR 모드','pbr_mode'],
                ['PER 모드','per_mode'],
                ['QoQ 모드','qoq_mode'],
                ['YoY 모드','yoy_mode'],
              ].map(([label,key])=>(
                <label key={key} style={{fontSize:'0.72rem',color:'var(--text-secondary)',display:'flex',flexDirection:'column',gap:'0.2rem'}}>
                  {label}
                  <select value={undervaluedCfg[key]} onChange={e=>setUndervaluedCfg(p=>({...p,[key]:e.target.value}))}
                    style={{padding:'0.35rem',borderRadius:'6px',border:'1px solid var(--glass-border)',background:'rgba(0,0,0,0.2)',color:'var(--text-primary)'}}>
                    <option value="and">AND</option><option value="or">OR</option><option value="score">SCORE</option>
                  </select>
                </label>
              ))}
              <button onClick={loadUndervalued} style={{padding:'0.4rem 0.8rem',borderRadius:'6px',border:'none',background:'#047857',color:'#062017',fontWeight:700,cursor:'pointer'}}>조건 적용</button>
            </div>
            {undervaluedLoading && <div style={{ padding:'2rem', textAlign:'center', color:'var(--text-secondary)' }}>로딩 중...</div>}
            {undervaluedError && <div style={{ color:'#dc2626', padding:'0.5rem', fontSize:'0.8rem' }}>{undervaluedError}</div>}
            {undervaluedData && (
              <>
                <div style={{ fontSize:'0.78rem', color:'var(--text-secondary)', padding:'0 0.2rem' }}>
                  <span style={{ color:'#047857', fontWeight:700 }}>PBR≤1 · PER≤12 · 분기 매출 연속 성장(QoQ/YoY)</span> 조건 기반 저평가 종목 — {undervaluedData.count}종목
                </div>
                <div className="glass-panel" style={{ overflow:'auto', padding:0 }}>
                  <table style={{ width:'100%', borderCollapse:'collapse', fontSize:'0.8rem' }}>
                    <thead>
                      <tr style={{ background:'rgba(0,0,0,0.2)', borderBottom:'1px solid var(--glass-border)' }}>
                        <th style={{ padding:'0.6rem', textAlign:'center', whiteSpace:'nowrap' }}>점수</th>
                        <th style={{ padding:'0.6rem', textAlign:'left' }}>종목명</th>
                        <th style={{ padding:'0.6rem', textAlign:'center' }}>섹터</th>
                        <th style={{ padding:'0.6rem', textAlign:'right', whiteSpace:'nowrap' }}>현재가</th>
                        <th style={{ padding:'0.6rem', textAlign:'right', whiteSpace:'nowrap' }}>시총(억)</th>
                        <th style={{ padding:'0.6rem', textAlign:'right' }}>PER</th>
                        <th style={{ padding:'0.6rem', textAlign:'right' }}>PBR</th>
                        <th style={{ padding:'0.6rem', textAlign:'right' }}>ROE</th>
                        <th style={{ padding:'0.6rem', textAlign:'center', whiteSpace:'nowrap' }}>분기매출QoQ</th>
                        <th style={{ padding:'0.6rem', textAlign:'center', whiteSpace:'nowrap' }}>분기매출YoY</th>
                        <th style={{ padding:'0.6rem', textAlign:'left' }}>충족 조건</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(undervaluedData.stocks || []).map((s, i) => (
                        <tr key={i} style={{ borderBottom:'1px solid rgba(15,23,42,0.2)', background: i % 2 === 0 ? 'transparent' : 'rgba(15,23,42,0.01)' }}>
                          <td style={{ padding:'0.5rem', textAlign:'center' }}>
                            <span style={{ display:'inline-block', width:'22px', height:'22px', lineHeight:'22px', borderRadius:'50%', background: s.score >= 3 ? '#047857' : '#2563eb', color:'black', fontWeight:700, fontSize:'0.72rem' }}>{s.score}</span>
                          </td>
                          <td style={{ padding:'0.5rem' }}>
                            <button onClick={() => { changeStock(s.stock_code); changeTab('analysis'); }} style={{ background:'none', border:'none', color:'var(--text-primary)', cursor:'pointer', padding:0, fontSize:'0.8rem', fontWeight:600 }}>{s.stock_name}</button>
                            <span style={{ fontSize:'0.68rem', color:'var(--text-secondary)', marginLeft:'0.3rem' }}>{s.stock_code}</span>
                          </td>
                          <td style={{ padding:'0.5rem', textAlign:'center', fontSize:'0.72rem', color:'var(--text-secondary)', whiteSpace:'nowrap' }}>{s.sector || '-'}</td>
                          <td style={{ padding:'0.5rem', textAlign:'right', whiteSpace:'nowrap' }}>{fmtKrw(s.current_price)}</td>
                          <td style={{ padding:'0.5rem', textAlign:'right' }}>{s.market_cap_억?.toLocaleString('ko-KR')}</td>
                          <td style={{ padding:'0.5rem', textAlign:'right', color: s.per != null && s.per <= 12 ? '#047857' : 'inherit' }}>{s.per != null ? s.per.toFixed(1) : '-'}</td>
                          <td style={{ padding:'0.5rem', textAlign:'right', color: s.pbr != null && s.pbr <= 1 ? '#047857' : 'inherit' }}>{s.pbr != null ? s.pbr.toFixed(2) : '-'}</td>
                          <td style={{ padding:'0.5rem', textAlign:'right', color: s.roe != null && s.roe >= 10 ? '#047857' : 'inherit' }}>{s.roe != null ? s.roe.toFixed(1) + '%' : '-'}</td>
                          <td style={{ padding:'0.5rem', textAlign:'center', color: (s.qoq_streak || 0) >= 2 ? '#047857' : 'var(--text-secondary)' }}>{s.qoq_streak}개분기↑</td>
                          <td style={{ padding:'0.5rem', textAlign:'center', color: (s.yoy_streak || 0) >= 2 ? '#047857' : 'var(--text-secondary)' }}>{s.yoy_streak}개분기↑</td>
                          <td style={{ padding:'0.5rem' }}>
                            <div style={{ display:'flex', flexWrap:'wrap', gap:'0.2rem' }}>
                              {(s.matched_indicators || []).map((m, j) => (
                                <span key={j} style={{ fontSize:'0.68rem', padding:'0.1rem 0.35rem', borderRadius:'10px', background:'rgba(5,150,105,0.15)', color:'#047857', border:'1px solid rgba(5,150,105,0.3)' }}>{m}</span>
                              ))}
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {(!undervaluedData.stocks || undervaluedData.stocks.length === 0) && (
                    <div style={{ padding:'2rem', textAlign:'center', color:'var(--text-secondary)' }}>조건에 맞는 종목이 없습니다.</div>
                  )}
                </div>
              </>
            )}
          </div>
        )}

        {/* 텐어라운드 탭 */}
        {viewMode === 'turnaround' && (
          <div className="fade-in" style={{ display:'flex', flexDirection:'column', gap:'0.8rem' }}>
            <div className="glass-panel" style={{ padding:'0.8rem', display:'grid', gridTemplateColumns:'repeat(6,minmax(120px,1fr))', gap:'0.5rem', alignItems:'end' }}>
              {[
                ['감가상각비율 하한','depr_threshold',1],
                ['매출 QoQ 연속','revenue_qoq_streak',1],
                ['매출 YoY 연속','revenue_yoy_streak',1],
                ['손실축소 하한(%)','loss_improve_threshold',1],
                ['최소점수','min_score',1],
                ['결과수','limit',10],
              ].map(([label,key,step])=>(
                <label key={key} style={{fontSize:'0.72rem',color:'var(--text-secondary)',display:'flex',flexDirection:'column',gap:'0.2rem'}}>
                  {label}
                  <input type="number" step={step} value={turnaroundCfg[key]} onChange={e=>setTurnaroundCfg(p=>({...p,[key]:Number(e.target.value)}))}
                    style={{padding:'0.35rem',borderRadius:'6px',border:'1px solid var(--glass-border)',background:'rgba(0,0,0,0.2)',color:'var(--text-primary)'}}/>
                </label>
              ))}
              <button onClick={loadTurnaround} style={{padding:'0.4rem 0.8rem',borderRadius:'6px',border:'none',background:'#dc2626',color:'#250808',fontWeight:700,cursor:'pointer'}}>조건 적용</button>
            </div>
            {turnaroundLoading && <div style={{ padding:'2rem', textAlign:'center', color:'var(--text-secondary)' }}>로딩 중...</div>}
            {turnaroundError && <div style={{ color:'#dc2626', padding:'0.5rem', fontSize:'0.8rem' }}>{turnaroundError}</div>}
            {turnaroundData && (
              <>
                <div style={{ fontSize:'0.78rem', color:'var(--text-secondary)', padding:'0 0.2rem' }}>
                  <span style={{ color:'#dc2626', fontWeight:700 }}>적자 + 흑자전환 가능성</span> 종목 (감가상각 레버리지 · 매출성장 · 수출·고용·수주 복합) — {turnaroundData.count}종목
                </div>
                <div className="glass-panel" style={{ overflow:'auto', padding:0 }}>
                  <table style={{ width:'100%', borderCollapse:'collapse', fontSize:'0.8rem' }}>
                    <thead>
                      <tr style={{ background:'rgba(0,0,0,0.2)', borderBottom:'1px solid var(--glass-border)' }}>
                        <th style={{ padding:'0.6rem', textAlign:'center' }}>점수</th>
                        <th style={{ padding:'0.6rem', textAlign:'left' }}>종목명</th>
                        <th style={{ padding:'0.6rem', textAlign:'center' }}>섹터</th>
                        <th style={{ padding:'0.6rem', textAlign:'right', whiteSpace:'nowrap' }}>현재가</th>
                        <th style={{ padding:'0.6rem', textAlign:'right', whiteSpace:'nowrap' }}>영업손실(억)</th>
                        <th style={{ padding:'0.6rem', textAlign:'right', whiteSpace:'nowrap' }}>손실축소</th>
                        <th style={{ padding:'0.6rem', textAlign:'right', whiteSpace:'nowrap' }}>감가상각률</th>
                        <th style={{ padding:'0.6rem', textAlign:'right', whiteSpace:'nowrap' }}>수출증가</th>
                        <th style={{ padding:'0.6rem', textAlign:'center', whiteSpace:'nowrap' }}>고용</th>
                        <th style={{ padding:'0.6rem', textAlign:'left' }}>전환 근거</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(turnaroundData.stocks || []).map((s, i) => (
                        <tr key={i} style={{ borderBottom:'1px solid rgba(15,23,42,0.2)', background: i % 2 === 0 ? 'transparent' : 'rgba(15,23,42,0.01)' }}>
                          <td style={{ padding:'0.5rem', textAlign:'center' }}>
                            <span style={{ display:'inline-block', width:'22px', height:'22px', lineHeight:'22px', borderRadius:'50%', background: s.score >= 5 ? '#dc2626' : s.score >= 4 ? '#c2410c' : '#2563eb', color:'black', fontWeight:700, fontSize:'0.72rem' }}>{s.score}</span>
                          </td>
                          <td style={{ padding:'0.5rem' }}>
                            <button onClick={() => { changeStock(s.stock_code); changeTab('analysis'); }} style={{ background:'none', border:'none', color:'var(--text-primary)', cursor:'pointer', padding:0, fontSize:'0.8rem', fontWeight:600 }}>{s.stock_name}</button>
                            <span style={{ fontSize:'0.68rem', color:'var(--text-secondary)', marginLeft:'0.3rem' }}>{s.stock_code}</span>
                          </td>
                          <td style={{ padding:'0.5rem', textAlign:'center', fontSize:'0.72rem', color:'var(--text-secondary)', whiteSpace:'nowrap' }}>{s.sector || '-'}</td>
                          <td style={{ padding:'0.5rem', textAlign:'right', whiteSpace:'nowrap' }}>{fmtKrw(s.current_price)}</td>
                          <td style={{ padding:'0.5rem', textAlign:'right', color:'#dc2626', whiteSpace:'nowrap' }}>{s.op_loss_억 != null ? s.op_loss_억.toFixed(0) + '억' : '-'}</td>
                          <td style={{ padding:'0.5rem', textAlign:'right', color: s.loss_improve_pct != null && s.loss_improve_pct > 0 ? '#047857' : 'inherit', whiteSpace:'nowrap' }}>
                            {s.loss_improve_pct != null ? (s.loss_improve_pct > 0 ? '+' : '') + s.loss_improve_pct.toFixed(1) + '%' : '-'}
                          </td>
                          <td style={{ padding:'0.5rem', textAlign:'right', color: s.depr_ratio != null && s.depr_ratio >= 20 ? '#b45309' : 'inherit' }}>{s.depr_ratio != null ? s.depr_ratio.toFixed(1) + '%' : '-'}</td>
                          <td style={{ padding:'0.5rem', textAlign:'right', color: s.export_growth_pct != null && s.export_growth_pct > 0 ? '#047857' : 'var(--text-secondary)' }}>
                            {s.export_growth_pct != null ? (s.export_growth_pct > 0 ? '+' : '') + s.export_growth_pct.toFixed(1) + '%' : '-'}
                          </td>
                          <td style={{ padding:'0.5rem', textAlign:'center', color: (s.emp_change_count || 0) > 0 ? '#047857' : 'var(--text-secondary)' }}>
                            {(s.emp_change_count || 0) > 0 ? `+${s.emp_change_count}명` : s.emp_change_count < 0 ? `${s.emp_change_count}명` : '-'}
                          </td>
                          <td style={{ padding:'0.5rem' }}>
                            <div style={{ display:'flex', flexWrap:'wrap', gap:'0.2rem' }}>
                              {(s.reasons || []).map((r, j) => (
                                <span key={j} style={{ fontSize:'0.68rem', padding:'0.1rem 0.35rem', borderRadius:'10px', background:'rgba(220,38,38,0.12)', color:'#dc2626', border:'1px solid rgba(220,38,38,0.3)' }}>{r}</span>
                              ))}
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {(!turnaroundData.stocks || turnaroundData.stocks.length === 0) && (
                    <div style={{ padding:'2rem', textAlign:'center', color:'var(--text-secondary)' }}>조건에 맞는 종목이 없습니다.</div>
                  )}
                </div>
              </>
            )}
          </div>
        )}

        {/* AI 섹터 선도 탭 */}
        {viewMode === 'ai_leaders' && (
          <div className="fade-in" style={{ display:'flex', flexDirection:'column', gap:'0.8rem' }}>
            {aiLeadersLoading && <div style={{ padding:'2rem', textAlign:'center', color:'var(--text-secondary)' }}>AI 분석 중...</div>}
            {aiLeadersError && <div style={{ color:'#dc2626', padding:'0.5rem', fontSize:'0.8rem' }}>{aiLeadersError}</div>}
            {aiLeadersData && (
              <>
                {/* AI 시황 요약 */}
                {(aiLeadersData.ai_summary || aiLeadersData.market_view) && (
                  <div className="glass-panel" style={{ padding:'1rem', borderLeft:'3px solid #7c3aed' }}>
                    <p style={{ fontSize:'0.72rem', color:'#7c3aed', fontWeight:700, marginBottom:'0.4rem' }}>🤖 AI 시황 ({aiLeadersData.as_of})</p>
                    {aiLeadersData.ai_summary && <p style={{ fontSize:'0.85rem', color:'var(--text-primary)', marginBottom:'0.3rem' }}>{aiLeadersData.ai_summary}</p>}
                    {aiLeadersData.market_view && <p style={{ fontSize:'0.8rem', color:'var(--text-secondary)' }}>{aiLeadersData.market_view}</p>}
                  </div>
                )}
                {/* 주도 섹터 카드 */}
                {(aiLeadersData.sectors || []).length > 0 && (
                  <div style={{ display:'flex', gap:'0.8rem', flexWrap:'wrap' }}>
                    {(aiLeadersData.sectors || []).map((sec, i) => (
                      <div key={i} className="glass-panel" style={{ flex:'1', minWidth:'200px', padding:'0.8rem', borderTop:`3px solid ${['#7c3aed','#2563eb','#047857'][i] || '#7c3aed'}` }}>
                        <div style={{ display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:'0.4rem' }}>
                          <span style={{ fontWeight:700, fontSize:'0.9rem' }}>{sec.kr || sec.ticker}</span>
                          <span style={{ fontSize:'0.72rem', color:'var(--text-secondary)' }}>{sec.ticker}</span>
                        </div>
                        {sec.chg_5d != null && (
                          <div style={{ fontSize:'0.75rem', color: sec.chg_5d > 0 ? '#047857' : '#dc2626', marginBottom:'0.3rem' }}>
                            5일 수익률 {sec.chg_5d > 0 ? '+' : ''}{sec.chg_5d?.toFixed(2)}%
                          </div>
                        )}
                        {sec.ai_reason && <p style={{ fontSize:'0.75rem', color:'var(--text-secondary)', lineHeight:1.5, marginBottom:'0.3rem' }}>{sec.ai_reason}</p>}
                        {sec.ai_risk && <p style={{ fontSize:'0.72rem', color:'#b45309', lineHeight:1.5 }}>⚠️ {sec.ai_risk}</p>}
                      </div>
                    ))}
                  </div>
                )}
                {/* 국내 선도 종목 */}
                <div className="glass-panel" style={{ overflow:'auto', padding:0 }}>
                  <p style={{ padding:'0.7rem 1rem', fontSize:'0.75rem', color:'var(--text-secondary)', fontWeight:700, borderBottom:'1px solid var(--glass-border)', margin:0 }}>
                    🇰🇷 국내 관련 선도주 ({aiLeadersData.count}종목)
                  </p>
                  <table style={{ width:'100%', borderCollapse:'collapse', fontSize:'0.8rem' }}>
                    <thead>
                      <tr style={{ background:'rgba(0,0,0,0.2)', borderBottom:'1px solid var(--glass-border)' }}>
                        <th style={{ padding:'0.6rem', textAlign:'left' }}>종목명</th>
                        <th style={{ padding:'0.6rem', textAlign:'center' }}>관련 섹터</th>
                        <th style={{ padding:'0.6rem', textAlign:'right', whiteSpace:'nowrap' }}>현재가</th>
                        <th style={{ padding:'0.6rem', textAlign:'right' }}>PER</th>
                        <th style={{ padding:'0.6rem', textAlign:'right' }}>PBR</th>
                        <th style={{ padding:'0.6rem', textAlign:'right' }}>ROE</th>
                        <th style={{ padding:'0.6rem', textAlign:'left' }}>선정 근거</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(aiLeadersData.stocks || []).map((s, i) => (
                        <tr key={i} style={{ borderBottom:'1px solid rgba(15,23,42,0.2)', background: i % 2 === 0 ? 'transparent' : 'rgba(15,23,42,0.01)' }}>
                          <td style={{ padding:'0.5rem' }}>
                            <button onClick={() => { changeStock(s.stock_code); changeTab('analysis'); }} style={{ background:'none', border:'none', color:'var(--text-primary)', cursor:'pointer', padding:0, fontSize:'0.8rem', fontWeight:600 }}>{s.stock_name}</button>
                            <span style={{ fontSize:'0.68rem', color:'var(--text-secondary)', marginLeft:'0.3rem' }}>{s.stock_code}</span>
                          </td>
                          <td style={{ padding:'0.5rem', textAlign:'center', fontSize:'0.75rem' }}>
                            <span style={{ padding:'0.15rem 0.5rem', borderRadius:'10px', background:'rgba(124,58,237,0.15)', color:'#7c3aed', border:'1px solid rgba(124,58,237,0.3)' }}>{s.source_sector || '-'}</span>
                          </td>
                          <td style={{ padding:'0.5rem', textAlign:'right', whiteSpace:'nowrap' }}>{fmtKrw(s.close)}</td>
                          <td style={{ padding:'0.5rem', textAlign:'right', color: s.per != null && s.per <= 20 ? '#047857' : 'inherit' }}>{s.per != null ? Number(s.per).toFixed(1) : '-'}</td>
                          <td style={{ padding:'0.5rem', textAlign:'right', color: s.pbr != null && s.pbr <= 2 ? '#047857' : 'inherit' }}>{s.pbr != null ? Number(s.pbr).toFixed(2) : '-'}</td>
                          <td style={{ padding:'0.5rem', textAlign:'right', color: s.roe != null && s.roe >= 10 ? '#047857' : 'inherit' }}>{s.roe != null ? Number(s.roe).toFixed(1) + '%' : '-'}</td>
                          <td style={{ padding:'0.5rem', fontSize:'0.72rem', color:'var(--text-secondary)' }}>{s.source_sector_reason || '-'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {(!aiLeadersData.stocks || aiLeadersData.stocks.length === 0) && (
                    <div style={{ padding:'2rem', textAlign:'center', color:'var(--text-secondary)' }}>데이터가 없습니다. 새로고침을 눌러보세요.</div>
                  )}
                </div>
              </>
            )}
          </div>
        )}

        {viewMode === 'custom_builder' && (
          <div className="fade-in" style={{ display:'flex', flexDirection:'column', gap:'0.8rem' }}>
            <div className="glass-panel" style={{ padding:'0.9rem', display:'grid', gridTemplateColumns:'repeat(4,minmax(160px,1fr))', gap:'0.6rem' }}>
              {[
                ['매출 QoQ 연속(분기)', 'revenue_qoq_streak_min', 'number'],
                ['영익 QoQ 연속(분기)', 'op_qoq_streak_min', 'number'],
                ['영익률 하한(%)', 'opm_threshold', 'number'],
                ['수출증가 하한(%)', 'export_threshold', 'number'],
                ['외국인수급 하한(%)', 'foreign_threshold', 'number'],
                ['감가상각비율 하한(%)', 'depr_threshold', 'number'],
                ['고용 확인 개월', 'emp_months', 'number'],
                ['최소 score', 'min_score', 'number'],
              ].map(([label,key,tp]) => (
                <label key={key} style={{display:'flex',flexDirection:'column',gap:'0.25rem',fontSize:'0.72rem',color:'var(--text-secondary)'}}>
                  {label}
                  <input type={tp} value={customCfg[key]}
                    onChange={e => setCustomCfg(p => ({...p, [key]: Number(e.target.value)}))}
                    style={{padding:'0.35rem', borderRadius:'6px', border:'1px solid var(--glass-border)', background:'rgba(0,0,0,0.25)', color:'var(--text-primary)'}}/>
                </label>
              ))}
              {[
                ['매출QoQ 모드','revenue_qoq_mode'],
                ['영익QoQ 모드','op_qoq_mode'],
                ['영익률 모드','opm_mode'],
                ['수출 모드','export_mode'],
              ].map(([label,key]) => (
                <label key={key} style={{display:'flex',flexDirection:'column',gap:'0.25rem',fontSize:'0.72rem',color:'var(--text-secondary)'}}>
                  {label}
                  <select value={customCfg[key]} onChange={e => setCustomCfg(p => ({...p, [key]: e.target.value}))}
                    style={{padding:'0.35rem', borderRadius:'6px', border:'1px solid var(--glass-border)', background:'rgba(0,0,0,0.25)', color:'var(--text-primary)'}}>
                    <option value="and">AND</option><option value="or">OR</option><option value="score">SCORE</option>
                  </select>
                </label>
              ))}
            </div>
            <div className="glass-panel" style={{padding:'0.8rem', display:'flex', gap:'0.5rem', alignItems:'center', flexWrap:'wrap'}}>
              <input value={customPresetName} onChange={e=>setCustomPresetName(e.target.value)} placeholder="프리셋 이름"
                style={{padding:'0.35rem 0.5rem', borderRadius:'6px', border:'1px solid var(--glass-border)', background:'rgba(0,0,0,0.25)', color:'var(--text-primary)'}}/>
              <button onClick={() => {
                if(!customPresetName.trim()) return;
                const arr = [{name: customPresetName.trim(), cfg: customCfg, at: Date.now()}, ...customPresets].slice(0,12);
                setCustomPresets(arr); localStorage.setItem('tenbagger_custom_presets', JSON.stringify(arr));
              }} style={{padding:'0.35rem 0.7rem', borderRadius:'6px', border:'none', background:'#0891b2', color:'#001018', fontWeight:700, cursor:'pointer'}}>프리셋 저장</button>
              <button onClick={loadCustomBuilder} style={{padding:'0.35rem 0.7rem', borderRadius:'6px', border:'none', background:'var(--accent-mint)', color:'#00130f', fontWeight:700, cursor:'pointer'}}>조건 실행</button>
              <select onChange={e => {
                const p = customPresets.find(x => x.name === e.target.value);
                if (p) setCustomCfg(p.cfg);
              }} defaultValue=""
                style={{padding:'0.35rem 0.5rem', borderRadius:'6px', border:'1px solid var(--glass-border)', background:'rgba(0,0,0,0.25)', color:'var(--text-primary)'}}>
                <option value="">프리셋 불러오기</option>
                {customPresets.map((p,i)=><option key={i} value={p.name}>{p.name}</option>)}
              </select>
            </div>
            {customError && <div style={{ color:'#dc2626', fontSize:'0.78rem' }}>{customError}</div>}
            <div className="glass-panel" style={{overflow:'auto', padding:0}}>
              <table style={{ width:'100%', borderCollapse:'collapse', fontSize:'0.78rem' }}>
                <thead><tr style={{background:'rgba(0,0,0,0.25)'}}>{['종목','점수','시총(억)','매출QoQ','영익QoQ','수출%','외인수급%','충족'].map(h=><th key={h} style={{padding:'0.5rem',textAlign:h==='종목'?'left':'right'}}>{h}</th>)}</tr></thead>
                <tbody>
                  {(customData?.stocks || []).map((s,i)=>(
                    <tr key={i} style={{borderTop:'1px solid rgba(15,23,42,0.2)'}}>
                      <td style={{padding:'0.45rem'}}><button onClick={()=>{changeStock(s.stock_code);changeTab('analysis');}} style={{background:'none',border:'none',color:'var(--text-primary)',cursor:'pointer'}}>{s.stock_name}</button></td>
                      <td style={{padding:'0.45rem',textAlign:'right'}}>{s.score}</td>
                      <td style={{padding:'0.45rem',textAlign:'right'}}>{s.market_cap_억?.toLocaleString('ko-KR')}</td>
                      <td style={{padding:'0.45rem',textAlign:'right'}}>{s.revenue_qoq_streak}</td>
                      <td style={{padding:'0.45rem',textAlign:'right'}}>{s.op_qoq_streak}</td>
                      <td style={{padding:'0.45rem',textAlign:'right'}}>{s.export_growth_pct ?? '-'}</td>
                      <td style={{padding:'0.45rem',textAlign:'right'}}>{s.foreign_supply_pct ?? '-'}</td>
                      <td style={{padding:'0.45rem',textAlign:'right',color:'#047857'}}>{(s.matched_indicators||[]).join(', ')}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {customLoading && <div style={{padding:'1rem', color:'var(--text-secondary)'}}>로딩 중...</div>}
            </div>
          </div>
        )}

        {viewMode === 'pro_logic' && (
          <div className="fade-in" style={{ display:'flex', flexDirection:'column', gap:'0.8rem' }}>
            <div className="glass-panel" style={{padding:'0.9rem'}}>
              <div style={{fontSize:'0.86rem', fontWeight:700, color:'#b45309'}}>프로 전략: Quality Momentum + Demand Check</div>
              <div style={{fontSize:'0.75rem', color:'var(--text-secondary)', marginTop:'0.35rem'}}>
                매출 3분기 연속 QoQ 상승(AND) + 영업이익 2분기 연속 QoQ 상승(AND) + 수출 증가(AND) 기반.
                과열/저유동성 종목을 줄이기 위해 시총·수급·감가상각 신호를 score로 보조합니다.
              </div>
            </div>
            {proError && <div style={{ color:'#dc2626', fontSize:'0.78rem' }}>{proError}</div>}
            <div className="glass-panel" style={{overflow:'auto', padding:0}}>
              <table style={{ width:'100%', borderCollapse:'collapse', fontSize:'0.78rem' }}>
                <thead><tr style={{background:'rgba(0,0,0,0.25)'}}>{['종목','점수','매출QoQ','영익QoQ','수출%','외인수급%','PER','PBR','ROE'].map(h=><th key={h} style={{padding:'0.5rem',textAlign:h==='종목'?'left':'right'}}>{h}</th>)}</tr></thead>
                <tbody>
                  {(proData?.stocks || []).map((s,i)=>(
                    <tr key={i} style={{borderTop:'1px solid rgba(15,23,42,0.2)'}}>
                      <td style={{padding:'0.45rem'}}><button onClick={()=>{changeStock(s.stock_code);changeTab('analysis');}} style={{background:'none',border:'none',color:'var(--text-primary)',cursor:'pointer'}}>{s.stock_name}</button></td>
                      <td style={{padding:'0.45rem',textAlign:'right',color:'#b45309',fontWeight:700}}>{s.score}</td>
                      <td style={{padding:'0.45rem',textAlign:'right'}}>{s.revenue_qoq_streak}</td>
                      <td style={{padding:'0.45rem',textAlign:'right'}}>{s.op_qoq_streak}</td>
                      <td style={{padding:'0.45rem',textAlign:'right'}}>{s.export_growth_pct ?? '-'}</td>
                      <td style={{padding:'0.45rem',textAlign:'right'}}>{s.foreign_supply_pct ?? '-'}</td>
                      <td style={{padding:'0.45rem',textAlign:'right'}}>{s.per ?? '-'}</td>
                      <td style={{padding:'0.45rem',textAlign:'right'}}>{s.pbr ?? '-'}</td>
                      <td style={{padding:'0.45rem',textAlign:'right'}}>{s.roe ?? '-'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {proLoading && <div style={{padding:'1rem', color:'var(--text-secondary)'}}>로딩 중...</div>}
            </div>
          </div>
        )}

        {/* 발굴 기준 안내 */}
        <div className="glass-panel" style={{ padding:'1rem' }}>
          <p style={{ fontSize:'0.75rem', color:'var(--text-secondary)', fontWeight:700, marginBottom:'0.5rem' }}>💡 발굴 기준 (6축 스코어링, 100점 만점 · 55점 이상 선정)</p>
          <div style={{ display:'flex', flexWrap:'wrap', gap:'0.5rem 2rem' }}>
            {[
              ['매출 성장 (20점)', '연간 매출 YoY 15%+ 기준'],
              ['영업이익 성장 (20점)', '연간 영업이익 YoY 20%+ 기준'],
              ['수익성 (15점)', 'ROE 10%+, 영업이익률 8%+'],
              ['기술적 추세 (15점)', 'MA 정배열, 52주 고점 근접'],
              ['수급 모멘텀 (15점)', '최근 10일 기관/외국인 순매수'],
              ['밸류에이션 (15점)', 'PER ≤ 30배, PBR ≤ 5배'],
            ].map(([t, d]) => (
              <div key={t} style={{ fontSize:'0.72rem' }}>
                <span style={{ color:'var(--accent-mint)', fontWeight:700 }}>{t}</span>
                <span style={{ color:'var(--text-secondary)', marginLeft:'0.3rem' }}>— {d}</span>
              </div>
            ))}
          </div>
          <p style={{ fontSize:'0.7rem', color:'var(--text-secondary)', marginTop:'0.5rem' }}>
            ※ 시가총액 500억~3조 · 5일 거래대금 3억+ 기본 필터 적용 · 투자 판단 및 손익은 투자자 본인 책임
          </p>
        </div>
      </div>
    );
  };

// ── MegatrendView (module-level: App 재렌더와 무관하게 안정적인 컴포넌트 identity 유지, changeStock/changeTab 등은 props로 전달) ──
  const MegatrendView = ({ setActiveTab, changeStock }) => {
    const [tab,   setTab]   = React.useState('v12');  // v10 | v11 | v12
    const [data,  setData]  = React.useState({v10:[], v11:[], v12:[]});
    const [loading, setLoading] = React.useState({v10:false, v11:false, v12:false});
    const [error, setError] = React.useState('');

    const ENDPOINTS = {
      v10: '/api/signals/v10-earnings-explosion',
      v11: '/api/signals/v11-turnaround',
      v12: '/api/signals/v12-sector-megatrend',
    };
    const TAB_INFO = {
      v10: { label: 'V10 이익 폭발', emoji: '🚀', desc: '영업이익YoY>80% + 매출YoY>30% + 이익 가속화 (에이피알·삼양식품 유형)' },
      v11: { label: 'V11 흑자전환', emoji: '🔄', desc: '적자→흑자 전환 + 이익 증가세 + 매출YoY>15% (이수페타시스·엘앤에프 유형)' },
      v12: { label: 'V12 섹터 대세', emoji: '⚡', desc: 'KOSPI 초과 +15% 이상 대세 섹터 내 RS 상위 종목 (효성중공업·LS Electric 유형)' },
    };

    const loadTab = async (t) => {
      if (data[t]?.length > 0) return;  // 이미 로드됨
      setLoading(p => ({...p, [t]: true}));
      setError('');
      try {
        const r = await fetch(API(ENDPOINTS[t]));
        if (!r.ok) throw new Error(`API ${r.status}`);
        const d = await r.json();
        setData(p => ({...p, [t]: Array.isArray(d) ? d : []}));
      } catch (e) { setError(`대세종목 데이터를 불러오지 못했습니다: ${e.message}`); }
      setLoading(p => ({...p, [t]: false}));
    };

    React.useEffect(() => { loadTab(tab); }, [tab]);

    const pct = (v) => v == null ? '-' : (v >= 0 ? '+' : '') + Number(v).toFixed(1) + '%';
    const fmtMc = (v) => !v ? '-' : v >= 10000 ? (v/10000).toFixed(1)+'조' : v.toLocaleString()+'억';
    const pcol = (v) => !v ? '#aaa' : v > 0 ? '#dc2626' : '#2563eb';

    const rows = data[tab] || [];
    const info = TAB_INFO[tab];

    return (
      <div style={{display:'flex', flexDirection:'column', gap:'1rem'}}>
        {/* 헤더 */}
        <div style={{background:'rgba(15,23,42,0.04)', borderRadius:'12px', padding:'16px 20px',
            border:'1px solid rgba(15,23,42,0.2)'}}>
          <h2 style={{margin:0, fontSize:'1.1rem', color:'#0f172a', fontWeight:700}}>
            📈 대세종목 발굴 — 3~5배 상승 주도 종목을 사전에 발굴
          </h2>
          <p style={{margin:'6px 0 0', fontSize:'0.78rem', color:'#334155', lineHeight:1.5}}>
            <b style={{color:'#b45309'}}>V10</b> 이익 폭발: 에이피알·삼양식품 유형 |&nbsp;
            <b style={{color:'#047857'}}>V11</b> 흑자전환: 이수페타시스·엘앤에프 유형 |&nbsp;
            <b style={{color:'#2563eb'}}>V12</b> 섹터 대세: 효성중공업·LS Electric 유형
          </p>
        </div>

        {/* 탭 */}
        <div style={{display:'flex', gap:'8px', flexWrap:'wrap'}}>
          {Object.entries(TAB_INFO).map(([k, v]) => (
            <button key={k} onClick={() => setTab(k)}
              style={{padding:'8px 18px', borderRadius:'8px', border:'1px solid',
                background: tab===k ? 'rgba(37,99,235,0.25)' : 'rgba(15,23,42,0.04)',
                borderColor: tab===k ? '#2563eb' : 'rgba(15,23,42,0.2)',
                color: tab===k ? '#2563eb' : '#334155', cursor:'pointer', fontSize:'13px',
                fontWeight: tab===k ? 700 : 400, transition:'all .15s'}}>
              {v.emoji} {v.label}
            </button>
          ))}
          <button onClick={() => {
            setData(p=>({...p,[tab]:[]}));
            setTimeout(()=>loadTab(tab),50);
          }} style={{marginLeft:'auto', padding:'8px 14px', borderRadius:'8px',
            background:'rgba(15,23,42,0.04)', border:'1px solid rgba(15,23,42,0.2)',
            color:'#334155', cursor:'pointer', fontSize:'12px'}}>🔄 새로고침</button>
        </div>

        {/* 전략 설명 */}
        <div style={{background:'rgba(217,119,6,0.06)', border:'1px solid rgba(217,119,6,0.2)',
            borderRadius:'8px', padding:'10px 14px', fontSize:'12px', color:'#b45309'}}>
          <b>{info.emoji} {info.label}:</b> {info.desc}
        </div>

        {error && <div role="alert" style={{color:'#b91c1c', padding:'0.7rem', border:'1px solid rgba(185,28,28,0.25)', background:'rgba(185,28,28,0.06)', borderRadius:'6px'}}>⚠️ {error}</div>}

        {/* 대세 섹터 뱃지 (V12만) */}
        {tab === 'v12' && rows.length > 0 && (() => {
          const hotSectors = [...new Set(rows.map(r => r.sector))].slice(0, 8);
          const kospi3m = rows[0]?.kospi_3m_ret;
          return (
            <div style={{display:'flex', flexWrap:'wrap', gap:'8px', alignItems:'center'}}>
              <span style={{fontSize:'12px', color:'#334155'}}>대세 섹터:</span>
              {hotSectors.map(s => (
                <span key={s} style={{background:'rgba(217,119,6,0.12)', border:'1px solid rgba(217,119,6,0.3)',
                    borderRadius:'20px', padding:'3px 10px', fontSize:'11px', color:'#b45309'}}>
                  {s}
                </span>
              ))}
              {kospi3m != null && (
                <span style={{marginLeft:'auto', fontSize:'11px', color:'#334155'}}>
                  KOSPI 3개월: <b style={{color: pcol(kospi3m)}}>{pct(kospi3m)}</b>
                </span>
              )}
            </div>
          );
        })()}

        {/* 테이블 */}
        {loading[tab] ? (
          <div style={{textAlign:'center', padding:'40px', color:'#334155'}}>⏳ 분석 중... (30초 소요)</div>
        ) : rows.length === 0 ? (
          <div style={{textAlign:'center', padding:'40px', color:'#334155'}}>데이터 없음</div>
        ) : (
          <div style={{background:'rgba(15,23,42,0.03)', borderRadius:'10px',
              border:'1px solid rgba(15,23,42,0.2)', overflow:'auto'}}>
            <table style={{width:'100%', borderCollapse:'collapse', fontSize:'12px'}}>
              <thead>
                <tr style={{background:'rgba(15,23,42,0.06)', borderBottom:'1px solid rgba(15,23,42,0.2)'}}>
                  <th style={{padding:'10px 12px', textAlign:'left', color:'#334155', fontWeight:600}}>순위</th>
                  <th style={{padding:'10px 12px', textAlign:'left', color:'#334155'}}>종목명</th>
                  <th style={{padding:'10px 12px', textAlign:'left', color:'#334155'}}>섹터</th>
                  <th style={{padding:'10px 8px', textAlign:'right', color:'#334155'}}>시총</th>
                  {tab === 'v10' && <>
                    <th style={{padding:'10px 8px', textAlign:'right', color:'#b45309'}}>영업이익YoY</th>
                    <th style={{padding:'10px 8px', textAlign:'right', color:'#334155'}}>매출YoY</th>
                    <th style={{padding:'10px 8px', textAlign:'right', color:'#334155'}}>이익률</th>
                    <th style={{padding:'10px 8px', textAlign:'right', color:'#334155'}}>Q0영업이익</th>
                    <th style={{padding:'10px 8px', textAlign:'right', color:'#334155'}}>수급5일</th>
                  </>}
                  {tab === 'v11' && <>
                    <th style={{padding:'10px 8px', textAlign:'center', color:'#047857'}}>Q3→Q2→Q1→Q0 이익</th>
                    <th style={{padding:'10px 8px', textAlign:'right', color:'#334155'}}>매출YoY</th>
                    <th style={{padding:'10px 8px', textAlign:'right', color:'#334155'}}>전환강도</th>
                    <th style={{padding:'10px 8px', textAlign:'right', color:'#334155'}}>수급20일</th>
                  </>}
                  {tab === 'v12' && <>
                    <th style={{padding:'10px 8px', textAlign:'right', color:'#2563eb'}}>3개월수익</th>
                    <th style={{padding:'10px 8px', textAlign:'right', color:'#334155'}}>섹터평균</th>
                    <th style={{padding:'10px 8px', textAlign:'right', color:'#b45309'}}>RS초과</th>
                    <th style={{padding:'10px 8px', textAlign:'right', color:'#334155'}}>52주대비</th>
                    <th style={{padding:'10px 8px', textAlign:'right', color:'#334155'}}>수급20일</th>
                  </>}
                  <th style={{padding:'10px 8px', textAlign:'right', color:'#334155'}}>점수</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((s, i) => (
                  <tr key={s.stock_code} onClick={() => { changeStock(s.stock_code); setActiveTab('analysis'); }}
                    style={{borderBottom:'1px solid rgba(15,23,42,0.2)',
                      background: i%2===0?'transparent':'rgba(15,23,42,0.015)',
                      cursor:'pointer', transition:'background .1s'}}
                    onMouseEnter={e=>e.currentTarget.style.background='rgba(37,99,235,0.07)'}
                    onMouseLeave={e=>e.currentTarget.style.background=i%2===0?'transparent':'rgba(15,23,42,0.015)'}>
                    <td style={{padding:'9px 12px', color:'#1e293b'}}>{i+1}</td>
                    <td style={{padding:'9px 12px'}}>
                      <span style={{fontWeight:600, color:'#0f172a'}}>{s.stock_name}</span>
                      <br/><span style={{fontSize:'10px', color:'#1e293b'}}>{s.stock_code}</span>
                    </td>
                    <td style={{padding:'9px 12px', color:'#334155', fontSize:'11px'}}>{s.sector}</td>
                    <td style={{padding:'9px 8px', textAlign:'right', color:'#1e293b'}}>{fmtMc(s.market_cap_억)}</td>
                    {tab === 'v10' && <>
                      <td style={{padding:'9px 8px', textAlign:'right', fontWeight:700,
                          color: s.op_yoy > 200 ? '#dc2626' : '#c2410c'}}>{pct(s.op_yoy)}</td>
                      <td style={{padding:'9px 8px', textAlign:'right', color: pcol(s.rev_yoy)}}>{pct(s.rev_yoy)}</td>
                      <td style={{padding:'9px 8px', textAlign:'right', color:'#7c3aed'}}>{s.op_margin}%</td>
                      <td style={{padding:'9px 8px', textAlign:'right', color:'#1e293b'}}>{(s.op_q0_억||0).toLocaleString()}억</td>
                      <td style={{padding:'9px 8px', textAlign:'right', color: pcol(s.supply_5d_억)}}>{(s.supply_5d_억||0)>0?'+':''}{(s.supply_5d_억||0).toLocaleString()}억</td>
                    </>}
                    {tab === 'v11' && <>
                      <td style={{padding:'9px 8px', textAlign:'center'}}>
                        {[s.op_q3_억, s.op_q2_억, s.op_q1_억, s.op_q0_억].map((v,j) => (
                          <span key={j} style={{
                            color: v < 0 ? '#dc2626' : v < 20 ? '#b45309' : '#047857',
                            fontWeight: j===3?700:400, marginRight:'4px', fontSize:'11px'}}>
                            {v != null ? (v > 0 ? '+' : '') + v + '억' : '-'}
                            {j < 3 ? '→' : ''}
                          </span>
                        ))}
                      </td>
                      <td style={{padding:'9px 8px', textAlign:'right', color: pcol(s.rev_yoy)}}>{pct(s.rev_yoy)}</td>
                      <td style={{padding:'9px 8px', textAlign:'right', color:'#b45309'}}>{(s.reversal_power||0).toLocaleString()}억</td>
                      <td style={{padding:'9px 8px', textAlign:'right', color: pcol(s.supply_20d_억)}}>{(s.supply_20d_억||0)>0?'+':''}{(s.supply_20d_억||0).toLocaleString()}억</td>
                    </>}
                    {tab === 'v12' && <>
                      <td style={{padding:'9px 8px', textAlign:'right', fontWeight:700, color: pcol(s.ret_3m_pct)}}>{pct(s.ret_3m_pct)}</td>
                      <td style={{padding:'9px 8px', textAlign:'right', color:'#334155'}}>{pct(s.sector_avg_ret)}</td>
                      <td style={{padding:'9px 8px', textAlign:'right', color:'#b45309', fontWeight:700}}>+{pct(s.rs_excess)}</td>
                      <td style={{padding:'9px 8px', textAlign:'right', color: s.high52_pct > -5 ? '#047857' : '#334155'}}>{pct(s.high52_pct)}</td>
                      <td style={{padding:'9px 8px', textAlign:'right', color: pcol(s.supply_20d_억)}}>{(s.supply_20d_억||0)>0?'+':''}{(s.supply_20d_억||0).toLocaleString()}억</td>
                    </>}
                    <td style={{padding:'9px 8px', textAlign:'right'}}>
                      <span style={{background:`hsl(${Math.min(s.score/1.2,120)},70%,40%)`,
                          borderRadius:'4px', padding:'2px 6px', color:'var(--text-primary)', fontWeight:700, fontSize:'11px'}}>
                        {Math.round(s.score)}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    );
  };

// ── TelegramMentions (module-level: App 재렌더와 무관하게 안정적인 컴포넌트 identity 유지, changeStock/changeTab 등은 props로 전달) ──
  const TelegramMentions = ({ changeStock, changeTab }) => {
    const [allData,  setAllData]  = React.useState({ dates: [], stocks: [] });
    const [weekly,   setWeekly]   = React.useState([]);
    const [monthly,  setMonthly]  = React.useState([]);
    const [loading,  setLoading]  = React.useState(true);
    const [activeDay, setActiveDay] = React.useState(null); // null = 전체보기

    // 이번주 월~일 7일 고정 날짜 계산
    const getWeekDates = () => {
      const today  = new Date();
      const monday = new Date(today);
      monday.setDate(today.getDate() - today.getDay() + 1); // 이번주 월요일
      return Array.from({length: 7}, (_, i) => {
        const d = new Date(monday);
        d.setDate(monday.getDate() + i);
        return d.toISOString().slice(0, 10);
      });
    };
    const WEEK_DATES = React.useMemo(() => getWeekDates(), []);
    const DAYS_KO    = ['월','화','수','목','금','토','일'];

    React.useEffect(() => {
      const load = async () => {
        setLoading(true);
        try {
          const [d, w, m] = await Promise.all([
            fetch(API('/api/telegram/mentions/daily')).then(r => r.ok ? r.json() : { dates:[], stocks:[] }),
            fetch(API('/api/telegram/mentions/weekly')).then(r => r.ok ? r.json() : []),
            fetch(API('/api/telegram/mentions/monthly')).then(r => r.ok ? r.json() : []),
          ]);
          setAllData(d); setWeekly(w); setMonthly(m);
          setActiveDay(null);
        } catch(e) { console.error(e); }
        finally { setLoading(false); }
      };
      load();
    }, []);

    const marketColor = (m) => m === 'KOSPI' ? '#2563eb' : m === 'KOSDAQ' ? '#15803d' : '#334155';
    const marketTag   = (m) => m === 'KOSPI' ? '🔵' : m === 'KOSDAQ' ? '🟢' : '⚪';

    // 선택된 요일 또는 전체 기준으로 TOP 20 계산
    const displayStocks = React.useMemo(() => {
      if (!allData.stocks.length) return [];
      if (activeDay === null) {
        // 전체: 7일 합계 기준 정렬
        return [...allData.stocks]
          .sort((a, b) => b.total - a.total)
          .slice(0, 20);
      } else {
        // 특정 날짜: 해당 날 언급 횟수 기준 정렬
        return [...allData.stocks]
          .map(s => ({...s, dayCount: s.daily[activeDay] || 0}))
          .filter(s => s.dayCount > 0)
          .sort((a, b) => b.dayCount - a.dayCount)
          .slice(0, 20);
      }
    }, [allData, activeDay]);

    const maxCnt = displayStocks.length
      ? Math.max(...displayStocks.map(s => activeDay ? s.dayCount : s.total), 1)
      : 1;

    if (loading) return (
      <div style={{display:'flex',alignItems:'center',justifyContent:'center',height:'300px',color:'var(--accent-mint)'}}>
        데이터 로딩 중...
      </div>
    );

    const today = new Date().toISOString().slice(0,10);

    return (
      <div className="fade-in" style={{display:'flex',flexDirection:'column',gap:'1.5rem'}}>

        {/* ── 일별 TOP 20 테이블 (요일 탭 고정) ── */}
        <div className="glass-panel" style={{overflow:'clip'}}>
          {/* 헤더 */}
          <div style={{padding:'0.8rem 1rem',borderBottom:'1px solid var(--glass-border)',display:'flex',alignItems:'center',gap:'0.5rem'}}>
            <Globe size={16} color="#0284c7"/>
            <span style={{fontWeight:700,color:'#0284c7'}}>일별 언급 종목 TOP 20</span>
            <span style={{fontSize:'0.72rem',color:'var(--text-secondary)',marginLeft:'auto'}}>이번주 · 오전/오후 합산</span>
          </div>

          {/* 가로 7컬럼 테이블 */}
          {allData.stocks.length === 0 ? (
            <div style={{padding:'3rem',textAlign:'center',color:'var(--text-secondary)'}}>
              아직 수집된 데이터가 없습니다.<br/>
              <span style={{fontSize:'0.8rem'}}>telegram_monitor.py를 실행하면 데이터가 쌓입니다.</span>
            </div>
          ) : (
            <div style={{overflowX:'auto'}}>
              <table className="premium-table" style={{width:'100%',minWidth:'700px'}}>
                <thead>
                  <tr>
                    <th style={{minWidth:'28px',position:'sticky',left:0,background:'var(--bg-dark)'}}>#</th>
                    <th style={{minWidth:'90px',position:'sticky',left:'28px',background:'var(--bg-dark)'}}>종목명</th>
                    <th style={{minWidth:'55px'}}>시장</th>
                    {WEEK_DATES.map((date, i) => {
                      const isToday   = date === today;
                      const hasFuture = date > today;
                      return (
                        <th key={date} style={{
                          textAlign:'center', minWidth:'52px',
                          color: hasFuture ? 'rgba(15,23,42,0.88)' : isToday ? '#0284c7' : 'var(--text-secondary)',
                          fontSize:'0.7rem',
                        }}>
                          {DAYS_KO[i]}
                          {isToday && <span style={{display:'block',fontSize:'0.55rem',color:'#0284c7'}}>오늘</span>}
                        </th>
                      );
                    })}
                    <th style={{textAlign:'right',minWidth:'55px',color:'#0284c7'}}>합계</th>
                  </tr>
                </thead>
                <tbody>
                  {allData.stocks.slice(0,20).map((s, i) => {
                    const maxDay = Math.max(...WEEK_DATES.map(d => s.daily[d] || 0), 1);
                    return (
                      <tr key={s.stock_name}>
                        <td style={{color:'var(--text-secondary)',fontSize:'0.78rem',position:'sticky',left:0,background:'var(--bg-dark)'}}>{i+1}</td>
                        <td style={{position:'sticky',left:'28px',background:'var(--bg-dark)'}}>
                          <span style={{fontWeight:600,cursor:'pointer',fontSize:'0.85rem'}}
                            onClick={()=>{
                              const targetCode = (s.stock_code || '').trim();
                              if (!targetCode) return;
                              changeStock(targetCode);
                              changeTab('analysis');
                            }}>
                            {s.stock_name}
                          </span>
                        </td>
                        <td>
                          <span style={{fontSize:'0.7rem',color:marketColor(s.market)}}>
                            {marketTag(s.market)} {s.market}
                          </span>
                        </td>
                        {WEEK_DATES.map(date => {
                          const cnt       = s.daily[date] || 0;
                          const hasFuture = date > today;
                          return (
                            <td key={date} style={{textAlign:'center',padding:'0.6rem 0.3rem'}}>
                              {hasFuture ? (
                                <span style={{color:'rgba(15,23,42,0.88)'}}>-</span>
                              ) : cnt > 0 ? (
                                <div style={{display:'flex',flexDirection:'column',alignItems:'center',gap:'2px'}}>
                                  <span style={{
                                    fontSize:'0.82rem', fontWeight:700,
                                    color: cnt>=5?'#b45309':cnt>=3?'#0284c7':'var(--text-primary)',
                                  }}>{cnt}</span>
                                  <div style={{width:'28px',height:'3px',borderRadius:'2px',background:'rgba(15,23,42,0.07)'}}>
                                    <div style={{
                                      width:`${(cnt/maxDay)*100}%`, height:'100%', borderRadius:'2px',
                                      background: cnt>=5?'#b45309':cnt>=3?'#0284c7':'rgba(37,99,235,0.6)',
                                    }}/>
                                  </div>
                                </div>
                              ) : (
                                <span style={{color:'rgba(15,23,42,0.88)',fontSize:'0.75rem'}}>-</span>
                              )}
                            </td>
                          );
                        })}
                        <td style={{textAlign:'right',fontWeight:700,color:'#0284c7',fontSize:'0.88rem'}}>{s.total}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* ── 주간 / 월간 테이블 ── */}
        <div style={{display:'grid',gridTemplateColumns:'1fr 1fr',gap:'1rem'}}>

          {/* 주간 TOP 20 */}
          <div className="glass-panel" style={{overflow:'clip'}}>
            <div style={{padding:'0.8rem 1rem',borderBottom:'1px solid var(--glass-border)',display:'flex',alignItems:'center',gap:'0.5rem'}}>
              <TrendingUp size={15} color="#7c3aed"/>
              <span style={{fontWeight:700,color:'#7c3aed',fontSize:'0.9rem'}}>최근 6일 TOP 20</span>
              <span style={{fontSize:'0.68rem',color:'var(--text-secondary)',marginLeft:'auto'}}>최근 6일 rolling</span>
            </div>
            {weekly.length === 0 ? (
              <div style={{padding:'2rem',textAlign:'center',color:'var(--text-secondary)',fontSize:'0.8rem'}}>데이터 없음</div>
            ) : (
              <table className="premium-table" style={{width:'100%'}}>
                <thead><tr>
                  <th style={{width:'28px'}}>#</th>
                  <th>종목명</th>
                  <th style={{minWidth:'55px'}}>시장</th>
                  <th style={{textAlign:'right'}}>언급</th>
                </tr></thead>
                <tbody>
                  {weekly.map((s, i) => (
                    <tr key={s.stock_name}>
                      <td style={{color:'var(--text-secondary)',fontSize:'0.8rem'}}>{i+1}</td>
                      <td style={{fontWeight:600,cursor:'pointer'}}
                        onClick={()=>{
                          const targetCode = (s.stock_code || '').trim();
                          if (!targetCode) return;
                          changeStock(targetCode);
                          changeTab('analysis');
                        }}>
                        {s.stock_name}
                      </td>
                      <td style={{fontSize:'0.72rem',color:marketColor(s.market)}}>{marketTag(s.market)} {s.market}</td>
                      <td style={{textAlign:'right',fontWeight:700,color:'#7c3aed'}}>{s.count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          {/* 월간 TOP 20 */}
          <div className="glass-panel" style={{overflow:'clip'}}>
            <div style={{padding:'0.8rem 1rem',borderBottom:'1px solid var(--glass-border)',display:'flex',alignItems:'center',gap:'0.5rem'}}>
              <BarChart3 size={15} color="#b45309"/>
              <span style={{fontWeight:700,color:'#b45309',fontSize:'0.9rem'}}>이번달 TOP 20</span>
              <span style={{fontSize:'0.68rem',color:'var(--text-secondary)',marginLeft:'auto'}}>1일~오늘</span>
            </div>
            {monthly.length === 0 ? (
              <div style={{padding:'2rem',textAlign:'center',color:'var(--text-secondary)',fontSize:'0.8rem'}}>데이터 없음</div>
            ) : (
              <table className="premium-table" style={{width:'100%'}}>
                <thead><tr>
                  <th style={{width:'28px'}}>#</th>
                  <th>종목명</th>
                  <th style={{minWidth:'55px'}}>시장</th>
                  <th style={{textAlign:'right'}}>언급</th>
                </tr></thead>
                <tbody>
                  {monthly.map((s, i) => (
                    <tr key={s.stock_name}>
                      <td style={{color:'var(--text-secondary)',fontSize:'0.8rem'}}>{i+1}</td>
                      <td style={{fontWeight:600,cursor:'pointer'}}
                        onClick={()=>{
                          const targetCode = (s.stock_code || '').trim();
                          if (!targetCode) return;
                          changeStock(targetCode);
                          changeTab('analysis');
                        }}>
                        {s.stock_name}
                      </td>
                      <td style={{fontSize:'0.72rem',color:marketColor(s.market)}}>{marketTag(s.market)} {s.market}</td>
                      <td style={{textAlign:'right',fontWeight:700,color:'#b45309'}}>{s.count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>
      </div>
    );
  };

// ── ExportHealthView (module-level: App 재렌더와 무관하게 안정적인 컴포넌트 identity 유지, changeStock/changeTab 등은 props로 전달) ──
  const ExportHealthView = ({ changeStock, changeTab }) => {
    const [data, setData]           = React.useState(null);
    const [loading, setLoading]     = React.useState(true);
    const [viewTab, setViewTab]     = React.useState('sector');
    const [selHs, setSelHs]         = React.useState(null);
    const [hsCompData, setHsCompData] = React.useState(null);
    const [hsCompLoading, setHsCompLoading] = React.useState(false);

    React.useEffect(() => {
      fetch('/hs/api/analysis2/export-health')
        .then(r => r.json())
        .then(d => { setData(d); setLoading(false); })
        .catch(() => setLoading(false));
    }, []);

    const loadHsCompanies = async (hsCode) => {
      setSelHs(hsCode);
      setHsCompLoading(true);
      try {
        const r = await fetch(`/hs/api/analysis2/hs/${hsCode}/companies`);
        setHsCompData(await r.json());
      } finally {
        setHsCompLoading(false);
      }
    };

    const healthIcon  = (s) => s === 'good' ? '🟢' : s === 'bad' ? '🔴' : '🟡';
    const healthColor = (s) => s === 'good' ? '#047857' : s === 'bad' ? '#dc2626' : '#b45309';
    const fmtPct = (v) => { if (v == null) return '-'; return `${v >= 0 ? '+' : ''}${v.toFixed(1)}%`; };

    if (loading) return <div style={{ padding: '2rem', color: 'var(--text-secondary)', textAlign: 'center' }}>데이터 로딩 중...</div>;
    if (!data)   return <div style={{ padding: '2rem', color: '#dc2626' }}>수출경쟁력 데이터를 불러오지 못했습니다.</div>;

    const sectors   = data.sectors   || [];
    const companies = data.companies || [];
    const sharedHs  = data.shared_hs || [];
    const sortedComp = [...companies].sort((a, b) => (b.export_yoy ?? -999) - (a.export_yoy ?? -999));
    const gainers = sortedComp.filter(c => c.export_yoy != null).slice(0, 10);
    const losers  = [...sortedComp].reverse().filter(c => c.export_yoy != null).slice(0, 10);

    return (
      <div style={{ padding: '1.5rem', maxWidth: 1200, margin: '0 auto' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '1rem', marginBottom: '1.5rem' }}>
          <span style={{ fontSize: '1.5rem' }}>🌐</span>
          <div>
            <h2 style={{ margin: 0, fontSize: '1.3rem', color: 'var(--text-primary)' }}>수출경쟁력 분석</h2>
            <p style={{ margin: 0, fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
              관세청 통관 데이터 기반 · 한국 수출입 트렌드 · {data.updated_at || ''}
            </p>
          </div>
        </div>
        <div style={{ display: 'flex', gap: '0.5rem', marginBottom: '1.5rem', borderBottom: '1px solid rgba(15,23,42,0.2)', paddingBottom: '0.5rem' }}>
          {[['sector','🏭 섹터 건강도'],['company','🏢 기업 순위'],['shared','🔗 공유 HS 코드']].map(([k, lbl]) => (
            <button key={k} onClick={() => setViewTab(k)} style={{
              padding: '0.4rem 1rem', borderRadius: 6, border: 'none', cursor: 'pointer',
              background: viewTab === k ? 'var(--accent-mint)' : 'rgba(15,23,42,0.06)',
              color: viewTab === k ? '#0f172a' : 'var(--text-secondary)', fontWeight: viewTab === k ? 700 : 400,
              fontSize: '0.85rem'
            }}>{lbl}</button>
          ))}
        </div>

        {viewTab === 'sector' && (
          <div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(340px, 1fr))', gap: '1rem' }}>
              {sectors.map(s => {
                const momColor = v => v == null ? '#888' : v >= 5 ? '#047857' : v >= -5 ? '#b45309' : '#dc2626';
                return (
                  <div key={s.sector_key} className="glass-panel" style={{ padding: '1rem' }}>
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '0.5rem' }}>
                      <span style={{ fontWeight: 700, fontSize: '0.95rem', color: 'var(--text-primary)' }}>{s.sector_label}</span>
                      <div style={{ display: 'flex', gap: '0.5rem' }}>
                        <span title={`수출 ${s.export_health}`}>{healthIcon(s.export_health)}</span>
                        <span title={`수입 ${s.import_health}`} style={{ opacity: 0.7, fontSize: '0.8rem' }}>수입{healthIcon(s.import_health)}</span>
                      </div>
                    </div>
                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.5rem', fontSize: '0.8rem' }}>
                      {[['수출 전월비', s.export_mom],['수출 전년비', s.export_yoy],['수입 전월비', s.import_mom],['수입 전년비', s.import_yoy]].map(([lbl,v]) => (
                        <div key={lbl} style={{ background: 'rgba(15,23,42,0.04)', borderRadius: 6, padding: '0.4rem 0.6rem' }}>
                          <div style={{ color: 'var(--text-secondary)' }}>{lbl}</div>
                          <div style={{ color: momColor(v), fontWeight: 600 }}>{fmtPct(v)}</div>
                        </div>
                      ))}
                    </div>
                    {s.monthly_export && s.monthly_export.length > 1 && (() => {
                      const bars = s.monthly_export.slice(-6);
                      const mx = Math.max(...bars.map(b => b.value || 0), 1);
                      const W = 280, H = 36, bw = Math.floor(W / bars.length) - 2;
                      return (
                        <svg width={W} height={H} style={{ marginTop: '0.6rem', display: 'block' }}>
                          {bars.map((b, i) => {
                            const h = Math.max(2, ((b.value || 0) / mx) * (H - 12));
                            const isProv = b.is_provisional;
                            return (
                              <g key={i}>
                                <rect x={i*(bw+2)} y={H-12-h} width={bw} height={h}
                                  fill={isProv ? 'rgba(234,88,12,0.32)' : 'rgba(5,150,105,0.55)'}
                                  stroke={isProv ? '#c2410c' : 'none'} strokeDasharray={isProv ? '3,2' : '0'} rx={2} />
                                <text x={i*(bw+2)+bw/2} y={H} textAnchor="middle" fontSize={7} fill="#888">
                                  {(b.period_ym || '').slice(5)}
                                </text>
                              </g>
                            );
                          })}
                        </svg>
                      );
                    })()}
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {viewTab === 'company' && (
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1.5rem' }}>
            {[['📈 수출 증가 상위 10', gainers, '#047857'],['📉 수출 감소 상위 10', losers, '#dc2626']].map(([title, list, col]) => (
              <div key={title} className="glass-panel" style={{ padding: '1rem' }}>
                <h4 style={{ margin: '0 0 0.75rem', color: col, fontSize: '0.95rem' }}>{title}</h4>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.82rem' }}>
                  <thead>
                    <tr style={{ borderBottom: '1px solid rgba(15,23,42,0.2)' }}>
                      {['기업','전년비','섹터'].map(h => (
                        <th key={h} style={{ padding: '0.3rem 0.4rem', color: 'var(--text-secondary)', textAlign: h === '기업' ? 'left' : 'right', fontWeight: 500 }}>{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {list.map(c => (
                      <tr key={c.stock_code} style={{ borderBottom: '1px solid rgba(15,23,42,0.2)' }}>
                        <td style={{ padding: '0.35rem 0.4rem' }}>
                          <button onClick={() => { changeStock(c.stock_code); changeTab('analysis'); }}
                            style={{ background: 'none', border: 'none', cursor: 'pointer', color: '#2563eb', fontSize: '0.82rem', padding: 0 }}>
                            {c.stock_name}
                          </button>
                        </td>
                        <td style={{ padding: '0.35rem 0.4rem', textAlign: 'right', color: col, fontWeight: 600 }}>{fmtPct(c.export_yoy)}</td>
                        <td style={{ padding: '0.35rem 0.4rem', textAlign: 'right', color: 'var(--text-secondary)' }}>{c.sector_label || '-'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ))}
            <div className="glass-panel" style={{ padding: '1rem', gridColumn: '1 / -1' }}>
              <h4 style={{ margin: '0 0 0.75rem', color: 'var(--text-primary)', fontSize: '0.95rem' }}>📊 전체 기업 수출입 현황</h4>
              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.8rem' }}>
                  <thead>
                    <tr style={{ borderBottom: '1px solid rgba(15,23,42,0.2)' }}>
                      {['기업명','섹터','수출 전월비','수출 전년비','수입 전월비','수입 전년비','수출','수입'].map(h => (
                        <th key={h} style={{ padding: '0.35rem 0.5rem', color: 'var(--text-secondary)', fontWeight: 500, textAlign: h.startsWith('기') || h === '섹터' ? 'left' : 'right', whiteSpace: 'nowrap' }}>{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {companies.map(c => {
                      const mc = v => v == null ? '#888' : v >= 5 ? '#047857' : v >= -5 ? '#b45309' : '#dc2626';
                      return (
                        <tr key={c.stock_code} style={{ borderBottom: '1px solid rgba(15,23,42,0.2)' }}>
                          <td style={{ padding: '0.3rem 0.5rem' }}>
                            <button onClick={() => { changeStock(c.stock_code); changeTab('analysis'); }}
                              style={{ background: 'none', border: 'none', cursor: 'pointer', color: '#2563eb', fontSize: '0.8rem', padding: 0 }}>
                              {c.stock_name}
                            </button>
                          </td>
                          <td style={{ padding: '0.3rem 0.5rem', color: 'var(--text-secondary)' }}>{c.sector_label || '-'}</td>
                          <td style={{ padding: '0.3rem 0.5rem', textAlign: 'right', color: mc(c.export_mom) }}>{fmtPct(c.export_mom)}</td>
                          <td style={{ padding: '0.3rem 0.5rem', textAlign: 'right', color: mc(c.export_yoy) }}>{fmtPct(c.export_yoy)}</td>
                          <td style={{ padding: '0.3rem 0.5rem', textAlign: 'right', color: mc(c.import_mom) }}>{fmtPct(c.import_mom)}</td>
                          <td style={{ padding: '0.3rem 0.5rem', textAlign: 'right', color: mc(c.import_yoy) }}>{fmtPct(c.import_yoy)}</td>
                          <td style={{ padding: '0.3rem 0.5rem', textAlign: 'right' }}>{healthIcon(c.export_health)}</td>
                          <td style={{ padding: '0.3rem 0.5rem', textAlign: 'right' }}>{healthIcon(c.import_health)}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}

        {viewTab === 'shared' && (
          <div style={{ display: 'grid', gridTemplateColumns: '320px 1fr', gap: '1rem' }}>
            <div className="glass-panel" style={{ padding: '1rem', height: 'fit-content' }}>
              <h4 style={{ margin: '0 0 0.75rem', fontSize: '0.9rem', color: 'var(--text-secondary)' }}>다수 기업 공유 HS 코드</h4>
              {sharedHs.map(h => (
                <div key={h.hs_code} onClick={() => loadHsCompanies(h.hs_code)}
                  style={{
                    padding: '0.5rem 0.6rem', borderRadius: 6, marginBottom: 4, cursor: 'pointer',
                    background: selHs === h.hs_code ? 'rgba(5,150,105,0.15)' : 'rgba(15,23,42,0.04)',
                    border: selHs === h.hs_code ? '1px solid #047857' : '1px solid transparent'
                  }}>
                  <div style={{ fontWeight: 600, fontSize: '0.82rem', color: 'var(--text-primary)' }}>{h.hs_name || h.hs_code}</div>
                  <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)', marginTop: 2 }}>
                    {h.hs_code} · {h.company_count}개 기업
                  </div>
                </div>
              ))}
              {sharedHs.length === 0 && <div style={{ color: 'var(--text-secondary)', fontSize: '0.82rem' }}>공유 HS 코드 없음</div>}
            </div>
            <div className="glass-panel" style={{ padding: '1rem' }}>
              {!selHs && <div style={{ color: 'var(--text-secondary)', padding: '2rem', textAlign: 'center' }}>왼쪽에서 HS 코드를 선택하세요</div>}
              {hsCompLoading && <div style={{ color: 'var(--text-secondary)', textAlign: 'center', padding: '2rem' }}>로딩 중...</div>}
              {selHs && hsCompData && !hsCompLoading && (() => {
                const comps = hsCompData.companies || [];
                const hsInfo = hsCompData.hs_info || {};
                const totalShare = comps.reduce((s, c) => s + (c.market_share_pct || 0), 0);
                const isEqualSplit = totalShare <= 0;
                const basisLabel = isEqualSplit ? '균등분할(추정)' : '시장점유율 기반';
                const colors = ['#047857','#2563eb','#b45309','#dc2626','#7c3aed','#c2410c'];
                return (
                  <div>
                    <div style={{ marginBottom: '1rem' }}>
                      <div style={{ fontWeight: 700, fontSize: '1rem', color: 'var(--text-primary)' }}>{hsInfo.hs_name || selHs}</div>
                      <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: 2, display:'flex', alignItems:'center', gap:'0.5rem', flexWrap:'wrap' }}>
                        <span>HS {selHs} · {comps.length}개 기업</span>
                        <span
                          style={{
                            fontSize:'0.68rem',
                            padding:'0.12rem 0.45rem',
                            borderRadius:'999px',
                            border:'1px solid rgba(15,23,42,0.2)',
                            background: isEqualSplit ? 'rgba(234,88,12,0.18)' : 'rgba(5,150,105,0.16)',
                            color: isEqualSplit ? '#c2410c' : '#047857',
                            fontWeight:700
                          }}
                          title={isEqualSplit
                            ? '시장점유율 데이터가 없어 현재는 참여 기업 수 기준으로 균등분할 추정값을 사용합니다.'
                            : '저장된 기업별 시장점유율 데이터 기준으로 비율을 계산합니다.'}
                        >
                          {basisLabel}
                        </span>
                      </div>
                    </div>
                    <div style={{ height: 28, borderRadius: 6, overflow: 'hidden', display: 'flex', background: 'rgba(15,23,42,0.06)', marginBottom: '0.5rem' }}>
                      {comps.map((c, i) => {
                        const pct = totalShare > 0 ? ((c.market_share_pct || 0) / totalShare) * 100 : (100 / comps.length);
                        return (
                          <div key={c.stock_code} title={`${c.stock_name}: ${pct.toFixed(1)}%`}
                            style={{ width: `${pct}%`, background: colors[i % colors.length], display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: '0.72rem', fontWeight: 700, color: '#0f172a', overflow: 'hidden', whiteSpace: 'nowrap' }}>
                            {pct > 8 ? c.stock_name : ''}
                          </div>
                        );
                      })}
                    </div>
                    <div style={{ display: 'flex', gap: '1rem', marginBottom: '1rem', flexWrap: 'wrap' }}>
                      {comps.map((c, i) => {
                        const pct = totalShare > 0 ? ((c.market_share_pct || 0) / totalShare) * 100 : (100 / comps.length);
                        const compBasis = c.market_share_pct != null ? '점유율' : '균등';
                        return (
                          <div key={c.stock_code} style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: '0.78rem' }}>
                            <div style={{ width: 10, height: 10, borderRadius: 2, background: colors[i % colors.length] }} />
                            <span style={{ color: 'var(--text-primary)' }}>{c.stock_name}</span>
                            <span style={{ color: 'var(--text-secondary)' }}>{pct.toFixed(1)}%</span>
                            <span style={{
                              fontSize:'0.62rem',
                              color: c.market_share_pct != null ? '#047857' : '#b45309',
                              border:'1px solid rgba(15,23,42,0.2)',
                              borderRadius:'999px',
                              padding:'0.05rem 0.28rem'
                            }}>
                              {compBasis}
                            </span>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                );
              })()}
            </div>
          </div>
        )}

        <div style={{ marginTop: '1.5rem', padding: '0.75rem 1rem', background: 'rgba(15,23,42,0.03)', borderRadius: 8, borderLeft: '3px solid rgba(5,150,105,0.4)', fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
          <strong style={{ color: 'var(--text-primary)' }}>데이터 방법론</strong> · 관세청 통관 HS 코드 → 텔레그램 검증 매핑 → 기업별 시장비율 분배(삼성/SK하이닉스 메모리 TrendForce 2024 기준, 그 외 균등 분할) ·
          건강도 기준: 전월비 ≥+5% 또는 전년비 ≥+10% → 🟢, 전월비 ≤-5% 또는 전년비 ≤-10% → 🔴, 그 외 → 🟡
        </div>
      </div>
    );
  };

// 정확도 강화계획 패널 (2026-08-25 신규) — /api/backtest/hardening-plan 기반
// "자동매매 데이터소스로 쓸 수 있을 만큼 정확한가?" 질문에서 출발한 데이터검증·버그개선·
// 사후검증(forward validation) 3갈래 계획을 DB에서 실시간으로 보여준다(정적 하드코딩 아님 —
// 스케줄 잡이 진행하면서 status를 갱신하면 화면도 자동으로 최신화됨).
const HardeningPlanPanel = () => {
  const [data, setData] = React.useState(null);
  const [loading, setLoading] = React.useState(true);
  const [catFilter, setCatFilter] = React.useState('all');

  const load = React.useCallback(() => {
    setLoading(true);
    fetch(API('/api/backtest/hardening-plan'))
      .then(r => r.ok ? r.json() : null)
      .then(d => setData(d))
      .catch(() => setData(null))
      .finally(() => setLoading(false));
  }, []);
  React.useEffect(() => { load(); }, [load]);

  const CAT_LABEL = {
    forward_validation: { label: '🕐 사후검증(실전전환) 착수', color: '#c2410c' },
    data_verification:  { label: '🔍 데이터 정확도 강화검증', color: '#0284c7' },
    bug_fix:             { label: '🐛 운영 버그 개선', color: '#dc2626' },
  };
  const STATUS_LABEL = {
    planned: { label: '계획', color: '#334155' },
    in_progress: { label: '진행중', color: '#a16207' },
    done: { label: '완료', color: '#15803d' },
    blocked: { label: '차단됨', color: '#dc2626' },
  };

  if (loading && !data) return <div className="glass-panel" style={{padding:'1rem'}}>불러오는 중...</div>;
  if (!data) return <div className="glass-panel" style={{padding:'1rem'}}>불러오지 못했습니다.</div>;

  const cats = catFilter === 'all' ? data.categories : [catFilter];

  return (
    <div style={{display:'flex', flexDirection:'column', gap:'0.8rem'}}>
      <div className="glass-panel" style={{padding:'1rem 1.2rem'}}>
        <div style={{fontSize:'1.05rem', fontWeight:700}}>🛡️ 정확도 강화 계획</div>
        <div style={{fontSize:'0.75rem', color:'var(--text-secondary)', marginTop:'0.3rem', lineHeight:1.6}}>
          2026-08-25 착수. "자동매매 기본 데이터 소스로 쓸 만큼 정확한가?"라는 질문에서 출발 —
          사후검증(라이브 계좌 개설·60일+거래20건 카운트다운) · 데이터 정확도 강화검증(외부소스 교차대조) ·
          운영 버그 개선 3갈래로 진행합니다. 하드코딩된 목록이 아니라 스케줄 잡이 실행되며 status가
          실시간으로 갱신되는 살아있는 계획입니다.
        </div>
        <div style={{display:'flex', gap:'0.6rem', marginTop:'0.6rem', flexWrap:'wrap'}}>
          {Object.entries(data.status_counts).map(([st, cnt]) => (
            <span key={st} style={{fontSize:'0.72rem', padding:'0.2rem 0.55rem', borderRadius:6,
              background: (STATUS_LABEL[st]?.color || '#334155') + '22', color: STATUS_LABEL[st]?.color || '#334155', fontWeight:700}}>
              {STATUS_LABEL[st]?.label || st} {cnt}건
            </span>
          ))}
          <span style={{fontSize:'0.72rem', color:'var(--text-secondary)'}}>전체 {data.total}건</span>
        </div>
      </div>

      <div className="glass-panel" style={{padding:'0.4rem', display:'flex', gap:'0.3rem'}}>
        <button onClick={() => setCatFilter('all')} style={{flex:1, padding:'0.4rem', borderRadius:8, fontSize:'0.76rem', fontWeight:700, cursor:'pointer',
          background: catFilter==='all' ? 'rgba(15,23,42,0.08)' : 'transparent', color: catFilter==='all' ? '#fff' : 'var(--text-secondary)', border:'none'}}>
          전체
        </button>
        {data.categories.map(c => (
          <button key={c} onClick={() => setCatFilter(c)} style={{flex:1, padding:'0.4rem', borderRadius:8, fontSize:'0.76rem', fontWeight:700, cursor:'pointer',
            background: catFilter===c ? (CAT_LABEL[c]?.color || '#888') + '22' : 'transparent',
            color: catFilter===c ? (CAT_LABEL[c]?.color || '#888') : 'var(--text-secondary)', border:'none'}}>
            {CAT_LABEL[c]?.label || c}
          </button>
        ))}
        <button onClick={load} style={{padding:'0.4rem 0.8rem', borderRadius:8, fontSize:'0.76rem', cursor:'pointer',
          background:'rgba(15,23,42,0.04)', color:'var(--text-secondary)', border:'1px solid rgba(15,23,42,0.2)'}}>
          🔄 새로고침
        </button>
      </div>

      {cats.map(cat => (
        <div key={cat} className="glass-panel" style={{padding:'0.9rem 1rem'}}>
          <div style={{fontSize:'0.92rem', fontWeight:700, color: CAT_LABEL[cat]?.color || '#fff', marginBottom:'0.6rem'}}>
            {CAT_LABEL[cat]?.label || cat} <span style={{fontSize:'0.72rem', color:'var(--text-secondary)', fontWeight:400}}>({(data.items_by_category[cat]||[]).length}건)</span>
          </div>
          <div style={{display:'flex', flexDirection:'column', gap:'0.5rem'}}>
            {(data.items_by_category[cat] || []).map(item => (
              <div key={item.id} style={{padding:'0.6rem 0.7rem', borderRadius:8, background:'rgba(15,23,42,0.03)', border:'1px solid rgba(15,23,42,0.2)'}}>
                <div style={{display:'flex', justifyContent:'space-between', alignItems:'flex-start', gap:'0.5rem'}}>
                  <div style={{fontSize:'0.82rem', fontWeight:700}}>
                    {item.phase && <span style={{fontSize:'0.68rem', color:'var(--text-secondary)', fontWeight:400}}>[{item.phase}] </span>}
                    {item.title}
                  </div>
                  <div style={{display:'flex', gap:'0.3rem', flexShrink:0}}>
                    <span style={{fontSize:'0.68rem', padding:'0.1rem 0.4rem', borderRadius:4,
                      background:'rgba(15,23,42,0.06)', color:'var(--text-secondary)'}}>P{item.priority}</span>
                    <span style={{fontSize:'0.68rem', padding:'0.1rem 0.4rem', borderRadius:4,
                      background:(STATUS_LABEL[item.status]?.color||'#334155')+'22', color:STATUS_LABEL[item.status]?.color||'#334155', fontWeight:700}}>
                      {STATUS_LABEL[item.status]?.label || item.status}
                    </span>
                  </div>
                </div>
                <div style={{fontSize:'0.75rem', color:'var(--text-secondary)', marginTop:'0.35rem', lineHeight:1.55}}>{item.description}</div>
                {item.evidence && (
                  <div style={{fontSize:'0.7rem', color:'#2563eb', marginTop:'0.3rem'}}>📎 근거: {item.evidence}</div>
                )}
                {item.target_note && (
                  <div style={{fontSize:'0.7rem', color:'#b45309', marginTop:'0.2rem'}}>📌 {item.target_note}</div>
                )}
                <div style={{fontSize:'0.65rem', color:'var(--text-secondary)', marginTop:'0.3rem', opacity:0.7}}>
                  담당: {item.owner === 'scheduled_job' ? '자동(스케줄)' : '수동검토'}
                </div>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
};

// ══ 실험 로드맵 (2026-07-12 수립: 랭킹 품질 × 직교 데이터 집중 4주 계획) ══
// 턴어라운드 후보 추적 패널 (2026-07-18 신규) — /api/tenbagger/turnaround-watch 기반
// "적자→흑자전환 종목/시그널 연구"를 지속 개선하는 살아있는 패널. 순수 로직(AI 미사용).
const TurnaroundWatchPanel = () => {
  const [data, setData] = React.useState(null);
  const [loading, setLoading] = React.useState(true);
  const [sub, setSub] = React.useState('score'); // score | confirmed | flips | reattempt | quality | candidates
  // 2026-07-27 신규 — 사용자: "페이지에 상세 표시해야지"(엑셀 대신 페이지 내 상세 펼치기 요청)
  const [expandedCode, setExpandedCode] = React.useState(null);
  const [detailData, setDetailData] = React.useState(null);
  const [detailLoading, setDetailLoading] = React.useState(false);
  const toggleExpand = React.useCallback((code) => {
    if (expandedCode === code) { setExpandedCode(null); setDetailData(null); return; }
    setExpandedCode(code);
    setDetailData(null);
    setDetailLoading(true);
    fetch(API(`/api/tenbagger/turnaround-watch/detail/${code}`))
      .then(r => r.ok ? r.json() : null)
      .then(d => setDetailData(d))
      .catch(() => setDetailData(null))
      .finally(() => setDetailLoading(false));
  }, [expandedCode]);

  const load = React.useCallback(() => {
    setLoading(true);
    fetch(API('/api/tenbagger/turnaround-watch'))
      .then(r => r.ok ? r.json() : null)
      .then(d => setData(d))
      .catch(() => setData(null))
      .finally(() => setLoading(false));
  }, []);
  React.useEffect(() => { load(); }, [load]);

  // 2026-07-28 신규 — 사용자: "50개 종목을 좀더 빠르게 검토를 하거나?" 대응 — 핵심후보만
  // 빠르게 추리는 퀵필터 + 컬럼 정렬. "핵심후보"는 이미 검증된 신호만 조합(소형고성장 필수 +
  // 성장투자형(좋은부채) + 희석위험<=1) — 새로 지어낸 점수가 아니라 기존 채택 신호의 AND 필터.
  const [candCoreOnly, setCandCoreOnly] = React.useState(false);
  const [candSort, setCandSort] = React.useState(null); // {key, dir}
  const rows = React.useMemo(() => {
    if (!data) return [];
    let base = (
      sub === 'confirmed' ? data.confirmed_turnarounds :
      sub === 'flips' ? data.quarterly_flip_ttm_still_negative :
      sub === 'reattempt' ? data.reattempt_turnaround :
      sub === 'quality' || sub === 'score' ? [] :
      data.candidates_loss_but_revenue_growth
    ) || [];
    if (sub === 'candidates') {
      if (candCoreOnly) {
        base = base.filter(r => r.small_cap_high_growth && r.debt_quality === '성장투자형' && (r.dilution_risk || 0) <= 1);
      }
      if (candSort) {
        const { key, dir } = candSort;
        base = [...base].sort((a, b) => {
          const av = a[key] ?? -Infinity, bv = b[key] ?? -Infinity;
          return dir === 'asc' ? av - bv : bv - av;
        });
      }
    }
    return base;
  }, [data, sub, candCoreOnly, candSort]);
  const toggleCandSort = (key) => {
    setCandSort(prev => prev && prev.key === key ? (prev.dir === 'desc' ? { key, dir: 'asc' } : null) : { key, dir: 'desc' });
  };
  const qualityRows = data ? data.quality_of_loss : [];
  const scoreRows = data ? data.comprehensive_score : [];
  const contractRows = data ? (data.contract_momentum || []) : [];

  const DilutionBadge = ({ risk }) => {
    if (risk == null || risk === 0) return <span style={{color:'rgba(15,23,42,0.88)'}}>-</span>;
    if (risk <= 2) return (
      <span style={{padding:'0.1rem 0.4rem', borderRadius:10, fontSize:'0.64rem', fontWeight:700,
        background:'rgba(202,138,4,0.15)', color:'#a16207'}}>주의 {risk}건</span>
    );
    return (
      <span style={{padding:'0.1rem 0.4rem', borderRadius:10, fontSize:'0.64rem', fontWeight:800,
        background:'rgba(220,38,38,0.2)', color:'#dc2626', border:'1px solid rgba(220,38,38,0.5)'}}>⚠️ 위험 {risk}건</span>
    );
  };

  return (
    <div style={{display:'flex', flexDirection:'column', gap:'0.9rem'}}>
      <div className="glass-panel" style={{padding:'1rem 1.2rem'}}>
        <div style={{display:'flex', justifyContent:'space-between', alignItems:'center', flexWrap:'wrap', gap:'0.5rem'}}>
          <div>
            <div style={{fontSize:'1.05rem', fontWeight:700}}>📉→📈 턴어라운드 후보 추적</div>
            <div style={{fontSize:'0.75rem', color:'var(--text-secondary)', marginTop:'0.25rem'}}>
              적자에서 흑자로 전환하는 종목/시그널 연구 — 지속 개선 대상
            </div>
          </div>
          <button onClick={load} style={{padding:'0.3rem 0.7rem', borderRadius:6, fontSize:'0.72rem',
            background:'rgba(79,70,229,0.15)', border:'1px solid rgba(79,70,229,0.4)', color:'#4f46e5', cursor:'pointer'}}>
            {loading ? '불러오는 중...' : '새로고침'}
          </button>
        </div>
      </div>

      {data?.research_note && (
        <div className="glass-panel" style={{padding:'0.9rem 1.2rem', borderLeft:'3px solid #b45309'}}>
          <div style={{fontSize:'0.8rem', fontWeight:700, marginBottom:'0.5rem'}}>
            📌 연구 현황 — <span style={{color:'#b45309'}}>{data.research_note.status}</span>
          </div>
          <div style={{fontSize:'0.72rem', color:'var(--text-secondary)', marginBottom:'0.5rem'}}>
            기준율: {data.research_note.base_rate}
          </div>
          <div style={{display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(240px, 1fr))', gap:'0.4rem', marginBottom:'0.5rem'}}>
            {(data.research_note.findings || []).map((f, i) => (
              <div key={i} style={{fontSize:'0.7rem', color:'var(--text-secondary)', padding:'0.4rem 0.6rem',
                borderRadius:6, background:'rgba(15,23,42,0.03)', lineHeight:1.4}}>{f}</div>
            ))}
          </div>
          <div style={{fontSize:'0.7rem', color:'#dc2626', marginBottom:'0.3rem'}}>⚠ {data.research_note.caveat}</div>
          <div style={{fontSize:'0.7rem', color:'#2563eb'}}>다음 단계: {data.research_note.next_steps}</div>
        </div>
      )}

      <div className="glass-panel" style={{overflow:'hidden'}}>
        <div style={{display:'flex', borderBottom:'1px solid var(--glass-border)', flexWrap:'wrap'}}>
          <button onClick={() => setSub('score')} style={{flex:1, padding:'0.6rem', fontSize:'0.78rem', fontWeight:700, cursor:'pointer',
            background: sub==='score' ? 'rgba(202,138,4,0.12)' : 'transparent',
            color: sub==='score' ? '#a16207' : 'var(--text-secondary)', border:'none',
            borderBottom: sub==='score' ? '2px solid #a16207' : '2px solid transparent'}}>
            🎯 종합 턴어라운드 발굴 {data ? `· ${data.comprehensive_score.length}` : ''}
          </button>
          <button onClick={() => setSub('confirmed')} style={{flex:1, padding:'0.6rem', fontSize:'0.78rem', fontWeight:700, cursor:'pointer',
            background: sub==='confirmed' ? 'rgba(22,163,74,0.12)' : 'transparent',
            color: sub==='confirmed' ? '#15803d' : 'var(--text-secondary)', border:'none',
            borderBottom: sub==='confirmed' ? '2px solid #15803d' : '2px solid transparent'}}>
            ✅ 확정 흑자전환 (최근 200일) {data ? `· ${data.confirmed_turnarounds.length}` : ''}
          </button>
          <button onClick={() => setSub('flips')} style={{flex:1, padding:'0.6rem', fontSize:'0.78rem', fontWeight:700, cursor:'pointer',
            background: sub==='flips' ? 'rgba(234,88,12,0.12)' : 'transparent',
            color: sub==='flips' ? '#c2410c' : 'var(--text-secondary)', border:'none',
            borderBottom: sub==='flips' ? '2px solid #c2410c' : '2px solid transparent'}}>
            ⚡ 단일분기 흑자전환 (강한 신호) {data ? `· ${data.quarterly_flip_ttm_still_negative.length}` : ''}
          </button>
          <button onClick={() => setSub('reattempt')} style={{flex:1, padding:'0.6rem', fontSize:'0.78rem', fontWeight:700, cursor:'pointer',
            background: sub==='reattempt' ? 'rgba(244,63,94,0.12)' : 'transparent',
            color: sub==='reattempt' ? '#e11d48' : 'var(--text-secondary)', border:'none',
            borderBottom: sub==='reattempt' ? '2px solid #e11d48' : '2px solid transparent'}}>
            🔁 재도전 턴어라운드 (최강 신호) {data ? `· ${data.reattempt_turnaround.length}` : ''}
          </button>
          <button onClick={() => setSub('quality')} style={{flex:1, padding:'0.6rem', fontSize:'0.78rem', fontWeight:700, cursor:'pointer',
            background: sub==='quality' ? 'rgba(13,148,136,0.12)' : 'transparent',
            color: sub==='quality' ? '#2563eb' : 'var(--text-secondary)', border:'none',
            borderBottom: sub==='quality' ? '2px solid #2563eb' : '2px solid transparent'}}>
            🏭 감가상각주도적자 (세션 최강) {data ? `· ${data.quality_of_loss.length}` : ''}
          </button>
          <button onClick={() => setSub('candidates')} style={{flex:1, padding:'0.6rem', fontSize:'0.78rem', fontWeight:700, cursor:'pointer',
            background: sub==='candidates' ? 'rgba(37,99,235,0.12)' : 'transparent',
            color: sub==='candidates' ? '#2563eb' : 'var(--text-secondary)', border:'none',
            borderBottom: sub==='candidates' ? '2px solid #2563eb' : '2px solid transparent'}}>
            🔍 적자+매출성장 후보 (약한 신호) {data ? `· ${data.candidates_loss_but_revenue_growth.length}` : ''}
          </button>
          <button onClick={() => setSub('contract')} style={{flex:1, padding:'0.6rem', fontSize:'0.78rem', fontWeight:700, cursor:'pointer',
            background: sub==='contract' ? 'rgba(2,132,199,0.12)' : 'transparent',
            color: sub==='contract' ? '#0284c7' : 'var(--text-secondary)', border:'none',
            borderBottom: sub==='contract' ? '2px solid #0284c7' : '2px solid transparent'}}>
            🚢 수주모멘텀 (분기환산) {data ? `· ${contractRows.length}` : ''}
          </button>
        </div>
        {sub === 'score' && (
          <div style={{padding:'0.5rem 1rem', fontSize:'0.68rem', color:'#a16207', background:'rgba(202,138,4,0.06)'}}>
            🎯 <b>종합 턴어라운드 발굴</b> = 재도전(🔁)·매출YoY성장(📈)·이익의질(🏭 감가상각/현금흐름 양호) 3개 독립
            신호를 <b style={{color:'#0284c7'}}>학습된 가중치의 로지스틱 회귀(예측확률, 2026-07-24 신규)</b>로 결합한
            순위입니다. 기존 "0~3점 동일가중 합산"은 재도전·매출성장·이익의질을 똑같이 1점씩 취급했지만, 실제로는
            재도전(가중치 0.83) &gt; 이익의질(0.53) &gt; 매출성장(0.22) 순으로 예측력 차이가 커서, 학습(~2022)/검증
            (2023+) 분리 검증 결과 예측확률 <b>상위 20% 구간이 lift 2.24배로 기존 3점버킷(1.60배)보다 더 정교하게
            골라냅니다</b>. 정렬은 이 예측확률이 최우선 기준(점수는 참고용 배지로 유지)입니다. 🌙꿈촉매는 확률이
            아니라 상승폭(fat-tail) 신호라 이 모델에는 포함하지 않고 별도 배지로만 표시합니다. ⚠️ 이 예측확률은
            발굴/리스트업 전용이며 실제 매매전략(V-MOONSHOT 등)의 매수 로직에는 연결되어 있지 않습니다 — 매매는
            기존 검증된 로직을 그대로 유지합니다. 사용자 사례인 에이엘티(172670)는 예측확률 59.7%(3점 만점) — 재도전
            (25Q4 흑자)+매출YoY +37%+영업현금흐름 양호를 모두 충족합니다.
          </div>
        )}
        {sub === 'quality' && (
          <div style={{padding:'0.5rem 1rem', fontSize:'0.68rem', color:'#0d9488', background:'rgba(13,148,136,0.06)'}}>
            🏭 <b>감가상각 주도 적자</b> = 회계상으로는 순손실이지만, "순손실+분기 감가상각비"가 플러스이거나(=감가상각을
            제외하면 흑자) 영업활동현금흐름이 플러스인 종목(매출원가 문제로 인한 실질 적자가 아니라, 설비투자에 따른
            비현금성 감가상각 비용이 회계상 적자를 만드는 자본집약적 사업의 특징). walk-forward 검증 결과 "감가상각주도"
            단독 lift 1.31배(학습)/1.43배(검증), 영업현금흐름 플러스 단독 1.25배/1.38배, <b>둘 다 충족(✅둘다) 시
            1.40배/1.67배로 이번 세션에서 검증한 신호 중 가장 강했습니다</b>(검증기간에 더 강해짐 — 재현성 확인).
            사용자 사례인 에이엘티(172670)의 2025년 분기 손실이 정확히 이 패턴 — 분기 감가상각비(53~82억)가
            순손실(38~45억)보다 커서 감가상각을 빼면 흑자였고, 영업현금흐름도 매분기 플러스였습니다.
            ⚠️ 감가상각 데이터는 최신 2026Q1 기준 약 95.7%, 2025년 분기 기준 약 83~84%까지 보강되었습니다.
            다만 2020~2021년의 분기 감가상각은 과거 DART 원천 공시·누적값 변환 한계로 아직 약 24~40% 수준이라,
            과거 백테스트에서는 감가상각 신호가 있는 종목만 보조 근거로 사용합니다.
          </div>
        )}
        {sub === 'flips' && (
          <div style={{padding:'0.5rem 1rem', fontSize:'0.68rem', color:'#b45309', background:'rgba(234,88,12,0.06)'}}>
            ⚡ 최신 분기 단독으로는 흑자 전환했으나(TTM 기준으로는 아직 적자) — walk-forward 검증 결과 1년 내 진짜
            흑자전환 확률이 기준율 대비 1.33~1.70배 높은 가장 강한 리딩시그널입니다. 다만 바로 다음 분기에도 흑자가
            유지되는 비율은 47~55%뿐이라 개별 종목 단위로는 되돌아갈 위험도 큽니다(사용자 사례: 에이엘티 172670이
            2025년 4분기 흑자전환 후 2026년 1분기 다시 적자 전환 — 전형적인 패턴).
          </div>
        )}
        {sub === 'reattempt' && (
          <div style={{padding:'0.5rem 1rem', fontSize:'0.68rem', color:'#be123c', background:'rgba(244,63,94,0.06)'}}>
            🔁 최근 4분기 내에 단일분기 흑자를 한 번 냈다가 지금은 다시 적자로 돌아온 종목(TTM만 보면 그냥 "적자
            기업"으로 지나칠 수 있음)입니다. walk-forward 검증 결과 이런 "재도전 이력"만으로도 1년 내 진짜 흑자전환
            확률이 기준율 대비 1.13배(학습)/1.22배(검증), <b>매출까지 전년동기 대비 성장 중이면 1.18배/1.31배로
            이번 세션에서 검증한 신호 중 가장 강했습니다</b>(검증기간에 더 강해짐 — 재현성 확인). 사용자 사례인
            에이엘티(172670, 2025년 4분기 흑자→2026년 1분기 재적자, 매출은 계속 우상향)가 정확히 이 패턴이며 이
            탭에 포착됩니다. 매출성장 확인(✅매출확인)이 붙은 종목이 상대적으로 더 근거가 강합니다.
          </div>
        )}
        {(sub === 'confirmed' || sub === 'flips' || sub === 'reattempt') && (
          <div style={{padding:'0.5rem 1rem', fontSize:'0.68rem', color:'#6d28d9', background:'rgba(124,58,237,0.06)'}}>
            🌙 <b>꿈(테마) 촉매</b> = 최근 1년 내 특허/기술이전/R&D계약/라이선스 공시가 있었던 종목. "주식은 꿈을 먹고
            산다"는 가설을 walk-forward로 검증한 결과, 이 촉매가 있으면 대부분의 결과(중앙값)는 달라지지 않지만
            <b> 12개월 내 50%+ 급등 확률이 뚜렷이 높아짐</b>(확정흑자전환 기준 검증기간 14.3%→25.0%, 학습기간도 같은
            방향으로 재현됨) — 터지면 크게 터지는 fat-tail 신호입니다. 표본이 작아(검증기간 n=44) 과신은 금물.
          </div>
        )}
        {sub === 'contract' && (
          <div style={{padding:'0.5rem 1rem', fontSize:'0.68rem', color:'#0284c7', background:'rgba(2,132,199,0.06)'}}>
            🚢 <b>수주모멘텀(계약기간 정규화)</b> = DART 대형계약공시(최근 180일, 매출대비 10%+)를 단순 합산비율이
            아니라 <b>계약기간(분기수)으로 나눈 분기환산임팩트</b>로 재계산한 순위입니다(2026-07-25 신규, 사용자
            지시: 아이크래프트 052460 사례). 6개월 계약과 5년 계약을 똑같이 취급하면 오도될 수 있어서 — 예를 들어
            아이크래프트의 단순합산은 128.74%지만 5.5년 장기계약 2건이 대부분을 희석시킨 값이고, 실제 근시일
            임팩트(2027-03-31 만기 단기계약 3건만 합산)는 분기당 약 +31%로 훨씬 집중된 신호입니다.
            <b style={{color:'#a16207'}}> ⚠️ 국내(자국) 계약은 해외계약보다 신호품질이 뚜렷이 낮음을 홀드아웃으로
            확인했습니다</b>(검증기 25.4%/최대낙폭-42.7% vs 해외전용 154.3%/-27.9%) — 이 탭은 실전매매 전략이
            아니라 발굴 도구라 국내계약도 표시하되 국내/해외 배지로 구분합니다. <b style={{color:'#15803d'}}>계약부채
            교차확인(✅)</b>이 붙은 종목은 Codex가 추가한 재무제표상 고객선수금(계약부채) 급증 신호와 겹치는
            경우 — 공시(예고)+실제 현금 수취(계약부채)가 이중으로 확인된 것이라 신뢰도가 더 높습니다. 단 계약부채
            데이터는 아직 시가총액 상위 63개 종목만 수집되어 있어(전종목 확장 전) 대부분 종목은 "-"로 표시됩니다.
          </div>
        )}
        {sub === 'candidates' && (
          <div style={{padding:'0.5rem 1rem', fontSize:'0.68rem', color:'#15803d', background:'rgba(22,163,74,0.06)'}}>
            🔎 <b>소형고성장(에이엘티류 "숨은 진주")</b> = 시가총액 1,000억 미만 + 매출YoY +20%↑. "시총 낮은 종목이
            텐버거 확률 높다"는 가설을 walk-forward(학습~2023/검증2024~)로 직접 검증한 결과, 이 조건을 만족하는
            그룹은 12개월 내 3배(3x) 달성률이 <b>학습 11.15% / 검증 12.10%</b>로 전체 평균(6.75%/7.71%)의
            1.5~1.7배였고 검증기간에 오히려 더 강해졌습니다(재현성 확인). ⚠️ 반대로 <b>이미 흑자인 소형
            성장주는 오히려 더 약했습니다</b>(8.13%/5.28%) — "아직 적자인데 매출만 빠르게 크는" 종목이 핵심이라는
            뜻입니다(에이팩트처럼 이미 흑자인 성장가속주는 이 신호가 아니라 수급/거래량 신호 영역). 이 배지가
            붙은 종목을 목록 최상단에 정렬했습니다. <b style={{color:'#b91c1c'}}>리스크 관리</b>: 희석위험으로
            추가 필터링을 시도했으나 뚜렷한 효과를 확인하지 못해 배제하지 않았습니다 — 소형주는 필터보다
            <b> 분산(단일종목 집중 금지, 최소 10종목 이상)</b>과 <b>엄격한 손절 규율</b>로 리스크를 관리하세요.
            <br/><b style={{color:'#b45309'}}>💰 부채의 질(2026-07-28 개정)</b>: 이전 버전은 재도전·이익의질·꿈촉매
            3개를 단순합산한 "점수"로 정렬했는데, 사용자 지적대로 <b>의미가 약했습니다</b> — 꿈촉매는 흑자전환
            "확률"이 아니라 터지면 크게 터지는 "폭"(fat-tail) 신호라 확률성 점수에 섞으면 안 됐습니다(다른 탭에서는
            이미 지키던 원칙을 여기서만 어겼습니다). 대신 <b>"좋은 부채 vs 나쁜 부채"</b>를 새로 검증해 정렬 기준으로
            바꿨습니다: 자금조달이 있었던 분기에 capex(성장투자)가 영업현금소진액보다 크면 <b style={{color:'#15803d'}}>성장투자형(좋은부채)</b>,
            작으면 <b style={{color:'#b91c1c'}}>생존형(나쁜부채, 운영손실을 메우는 조달)</b>입니다. walk-forward 검증
            결과 성장투자형이 학습/검증 양쪽에서 평균수익률도 높고(3.58%/17.34% vs -1.01%/6.66%) -30%이하 손실확률도
            8~10%p 낮았습니다(재현성 확인, 채택). 부채비율 추세나 영업이익률 개선추세도 같이 검증했지만 학습·검증
            방향이 불안정해 채택하지 않았습니다 — 정직하게 빼뒀습니다. 🔁🏭🌙 아이콘(재도전/이익의질/꿈촉매)은
            참고정보로 계속 표시하되 더 이상 점수로 합산하거나 정렬 기준으로 쓰지 않습니다.
            <br/><b style={{color:'#0284c7'}}>📈 매출·이익 예측</b>: 애널리스트 컨센서스(analyst_pdf_extracts)를 확인해봤지만
            이 소형주 58종목 중 단 1종목만 커버리지가 있어(증권사가 이런 작은 회사는 아예 안 봅니다) 신뢰할 만한
            예측치를 보여드릴 수 없습니다. 검증된 예측모델도 아직 없어서, 지어내는 대신 종목 클릭 시 상세보기에
            실제 분기별 매출/이익 추세(사실 그대로)만 보여드립니다.
          </div>
        )}
        {(sub === 'reattempt' || sub === 'quality' || sub === 'score' || sub === 'candidates') && (
          <div style={{padding:'0.5rem 1rem', fontSize:'0.68rem', color:'#b91c1c', background:'rgba(220,38,38,0.06)'}}>
            🚨 <b>희석위험</b> = 최근 1년 내 전환사채(CB)·신주인수권부사채(BW)·교환사채(EB)·유상증자(RIGHTS) 공시
            건수. 사용자 지적 계기(젬백스 082270 — 재도전·매출성장·이익의질 신호를 전부 충족했지만 실제로는
            2025년 8월부터 거의 매달 CB/BW/유상증자가 이어진 희석 스파이럴로 고점 대비 -84%)로 walk-forward
            검증한 결과, <b>희석공시가 잦을수록 흑자전환율도, 12개월 뒤 주가수익률도 반대로 나빠졌습니다</b>
            (0건 대비 4건+ 종목은 향후 1년 내 -30% 이상 하락할 확률이 29~31%→42.6~49.3%로 거의 두 배). 재무
            신호가 아무리 좋아도 이 배지가 "위험"이면 신중하게 접근하세요 — 점수 계산에는 넣지 않고 별도
            경고로만 표시하되, 같은 등급 안에서는 희석위험이 낮은 종목을 먼저 보여줍니다.
          </div>
        )}
        {sub === 'candidates' && (
          <div style={{display:'flex', alignItems:'center', gap:'0.6rem', padding:'0.4rem 1rem 0.6rem'}}>
            <button onClick={() => setCandCoreOnly(v => !v)} style={{
              padding:'0.3rem 0.7rem', borderRadius:8, fontSize:'0.7rem', fontWeight:700, cursor:'pointer',
              border: candCoreOnly ? '1px solid #15803d' : '1px solid rgba(15,23,42,0.2)',
              background: candCoreOnly ? 'rgba(22,163,74,0.18)' : 'transparent',
              color: candCoreOnly ? '#15803d' : 'var(--text-secondary)'}}>
              {candCoreOnly ? `✅ 핵심후보만 (${rows.length}개)` : '⚡ 핵심후보만 보기'}
            </button>
            <span style={{fontSize:'0.66rem', color:'var(--text-secondary)'}}>
              핵심후보 = 소형고성장 + 성장투자형(좋은부채) + 희석위험 1건 이하 (검증된 신호끼리 AND 조합, 새 점수 아님).
              컬럼 헤더 클릭 시 정렬됩니다.
            </span>
          </div>
        )}
        {sub !== 'quality' && sub !== 'score' && sub !== 'contract' && (
        <div style={{overflowX:'auto'}}>
          <table style={{width:'100%', borderCollapse:'collapse', fontSize:'0.76rem'}}>
            <thead>
              <tr style={{color:'var(--text-secondary)', textAlign:'left'}}>
                <th style={{padding:'0.4rem 1rem'}}>종목</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'right', cursor: sub==='candidates'?'pointer':'default'}}
                  onClick={sub==='candidates' ? () => toggleCandSort('mktcap_억') : undefined}>
                  시총(억){sub==='candidates' && candSort?.key==='mktcap_억' && (candSort.dir==='desc'?' ▼':' ▲')}
                </th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'right'}}>{sub === 'confirmed' ? '확정일' : '기준일'}</th>
                {(sub === 'flips' || sub === 'reattempt') && <th style={{padding:'0.4rem 0.6rem', textAlign:'right'}}>당분기 순이익</th>}
                {sub === 'reattempt' && <th style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>최근 흑자분기</th>}
                <th style={{padding:'0.4rem 0.6rem', textAlign:'right', cursor: sub==='candidates'?'pointer':'default'}}
                  onClick={sub==='candidates' ? () => toggleCandSort('ttm_net_income') : undefined}>
                  TTM순이익{sub==='candidates' && candSort?.key==='ttm_net_income' && (candSort.dir==='desc'?' ▼':' ▲')}
                </th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'right', cursor: sub==='candidates'?'pointer':'default'}}
                  onClick={sub==='candidates' ? () => toggleCandSort('revenue_yoy_pct') : undefined}>
                  매출YoY{sub==='candidates' && candSort?.key==='revenue_yoy_pct' && (candSort.dir==='desc'?' ▼':' ▲')}
                </th>
                {sub === 'reattempt' && <th style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>매출확인</th>}
                {(sub === 'confirmed' || sub === 'flips' || sub === 'reattempt') && <th style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>🌙꿈촉매</th>}
                {sub === 'candidates' && <th style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>🔎소형고성장</th>}
                {sub === 'candidates' && <th style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>💰부채의질</th>}
                {sub === 'candidates' && <th style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>🔬참고근거</th>}
                {sub === 'reattempt' && <th style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>🚨희석위험</th>}
                {sub === 'candidates' && (
                  <th style={{padding:'0.4rem 0.6rem', textAlign:'center', cursor:'pointer'}}
                    onClick={() => toggleCandSort('dilution_risk')}>
                    🚨희석위험{candSort?.key==='dilution_risk' && (candSort.dir==='desc'?' ▼':' ▲')}
                  </th>
                )}
                {(sub === 'flips' || sub === 'candidates') && <th style={{padding:'0.4rem 0.6rem'}}>최근 임원매수</th>}
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 ? (
                <tr><td colSpan={6} style={{padding:'1rem', textAlign:'center', color:'var(--text-secondary)'}}>
                  {loading ? '불러오는 중...' : '데이터 없음'}
                </td></tr>
              ) : rows.map(r => (
                <React.Fragment key={r.stock_code}>
                <tr style={{borderTop:'1px solid rgba(15,23,42,0.2)',
                    cursor: sub === 'candidates' ? 'pointer' : 'default',
                    background: sub === 'candidates' && expandedCode === r.stock_code ? 'rgba(2,132,199,0.06)' : undefined}}
                  onClick={sub === 'candidates' ? () => toggleExpand(r.stock_code) : undefined}>
                  <td style={{padding:'0.4rem 1rem', whiteSpace:'nowrap'}}>
                    {sub === 'candidates' && (
                      <span style={{marginRight:'0.35rem', color:'#0284c7', fontSize:'0.7rem'}}>
                        {expandedCode === r.stock_code ? '▼' : '▶'}
                      </span>
                    )}
                    <span style={{fontWeight:600}}>{r.stock_name}</span>
                    <span style={{color:'var(--text-secondary)', marginLeft:'0.4rem', fontSize:'0.68rem'}}>{r.stock_code}</span>
                  </td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'right', color:'rgba(15,23,42,0.88)'}}>{r.mktcap_억?.toLocaleString()}</td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'right', color:'var(--text-secondary)', fontSize:'0.68rem'}}>{r.confirmed_date || r.as_of}</td>
                  {(sub === 'flips' || sub === 'reattempt') && (
                    <td style={{padding:'0.4rem 0.6rem', textAlign:'right', color:'#c2410c', fontWeight:600}}>
                      {r.quarter_net_income != null ? (r.quarter_net_income/1e8).toFixed(1) + '억' : '-'}
                    </td>
                  )}
                  {sub === 'reattempt' && (
                    <td style={{padding:'0.4rem 0.6rem', textAlign:'center', color:'#be123c', fontSize:'0.7rem'}}>
                      {r.last_flip_quarter || '-'}
                    </td>
                  )}
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'right',
                    color: (r.ttm_net_income||0) > 0 ? '#dc2626' : '#2563eb'}}>
                    {r.ttm_net_income != null ? (r.ttm_net_income/1e8).toFixed(1) + '억' : '-'}
                  </td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'right',
                    color: r.revenue_yoy_pct == null ? 'rgba(15,23,42,0.88)' : r.revenue_yoy_pct > 0 ? '#dc2626' : '#2563eb'}}>
                    {r.revenue_yoy_pct != null ? (r.revenue_yoy_pct >= 0 ? '+' : '') + r.revenue_yoy_pct + '%' : '-'}
                  </td>
                  {sub === 'reattempt' && (
                    <td style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>
                      {r.revenue_confirmed ? (
                        <span style={{padding:'0.1rem 0.45rem', borderRadius:10, fontSize:'0.66rem', fontWeight:700,
                          background:'rgba(22,163,74,0.18)', color:'#15803d', border:'1px solid rgba(22,163,74,0.4)'}}>✅ 매출확인</span>
                      ) : <span style={{color:'rgba(15,23,42,0.88)'}}>-</span>}
                    </td>
                  )}
                  {sub === 'candidates' && (
                    <td style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>
                      {r.small_cap_high_growth ? (
                        <span style={{padding:'0.1rem 0.45rem', borderRadius:10, fontSize:'0.66rem', fontWeight:700,
                          background:'rgba(22,163,74,0.18)', color:'#15803d', border:'1px solid rgba(22,163,74,0.4)'}}>🔎 숨은진주</span>
                      ) : <span style={{color:'rgba(15,23,42,0.88)'}}>-</span>}
                    </td>
                  )}
                  {sub === 'candidates' && (
                    <td style={{padding:'0.4rem 0.6rem', textAlign:'center', whiteSpace:'nowrap'}}
                      title="financing 조달 시 capex(성장투자)가 영업현금소진액보다 크면 성장투자형(좋은부채), 작으면 생존형(나쁜부채) — walk-forward 검증됨">
                      {r.debt_quality === '성장투자형' ? (
                        <span style={{padding:'0.1rem 0.45rem', borderRadius:10, fontSize:'0.64rem', fontWeight:700,
                          background:'rgba(22,163,74,0.18)', color:'#15803d', border:'1px solid rgba(22,163,74,0.4)'}}>💰성장투자형</span>
                      ) : r.debt_quality === '생존형' ? (
                        <span style={{padding:'0.1rem 0.45rem', borderRadius:10, fontSize:'0.64rem', fontWeight:700,
                          background:'rgba(220,38,38,0.18)', color:'#b91c1c', border:'1px solid rgba(220,38,38,0.4)'}}>⚠️생존형</span>
                      ) : r.debt_quality === '조달없음' ? (
                        <span style={{color:'rgba(15,23,42,0.88)', fontSize:'0.66rem'}}>조달없음</span>
                      ) : <span style={{color:'rgba(15,23,42,0.88)', fontSize:'0.66rem'}}>데이터부족</span>}
                    </td>
                  )}
                  {sub === 'candidates' && (
                    <td style={{padding:'0.4rem 0.6rem', textAlign:'center', whiteSpace:'nowrap'}}
                      title={[
                        r.has_reattempt ? `재도전: ${r.last_flip_quarter} 흑자 이력` : null,
                        r.dep_driven ? '이익의질: 감가상각주도 적자(회계상 적자, NI+감가상각 플러스)' : null,
                        r.cash_positive ? '이익의질: 영업현금흐름 양호' : null,
                        r.dream_catalyst ? '꿈촉매: 특허/기술이전/R&D/라이선스 공시 有' : null,
                      ].filter(Boolean).join(' · ') || '해당 근거 없음(매출YoY만 충족) — 더 신중하게 접근'}>
                      {r.has_reattempt && <span style={{marginRight:'0.2rem'}}>🔁</span>}
                      {(r.dep_driven || r.cash_positive) && <span style={{marginRight:'0.2rem'}}>🏭</span>}
                      {r.dream_catalyst && <span>🌙</span>}
                      {!r.has_reattempt && !r.dep_driven && !r.cash_positive && !r.dream_catalyst && (
                        <span style={{color:'rgba(15,23,42,0.88)'}}>-</span>
                      )}
                    </td>
                  )}
                  {(sub === 'confirmed' || sub === 'flips' || sub === 'reattempt') && (
                    <td style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>
                      {r.dream_catalyst ? (
                        <span style={{padding:'0.1rem 0.45rem', borderRadius:10, fontSize:'0.66rem', fontWeight:700,
                          background:'rgba(124,58,237,0.18)', color:'#6d28d9', border:'1px solid rgba(124,58,237,0.4)'}}>🌙 有</span>
                      ) : <span style={{color:'rgba(15,23,42,0.88)'}}>-</span>}
                    </td>
                  )}
                  {(sub === 'reattempt' || sub === 'candidates') && (
                    <td style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>
                      <DilutionBadge risk={r.dilution_risk} />
                    </td>
                  )}
                  {(sub === 'flips' || sub === 'candidates') && (
                    <td style={{padding:'0.4rem 0.6rem', fontSize:'0.68rem', color:'var(--text-secondary)'}}>
                      {r.insider_buy_recent || '-'}
                    </td>
                  )}
                </tr>
                {sub === 'candidates' && expandedCode === r.stock_code && (
                  <tr>
                    <td colSpan={10} style={{padding:'0.8rem 1.2rem', background:'rgba(2,132,199,0.04)',
                      borderTop:'1px solid rgba(2,132,199,0.2)', borderBottom:'1px solid rgba(2,132,199,0.2)'}}>
                      {detailLoading ? (
                        <div style={{fontSize:'0.72rem', color:'var(--text-secondary)'}}>상세 데이터 불러오는 중...</div>
                      ) : !detailData ? (
                        <div style={{fontSize:'0.72rem', color:'var(--text-secondary)'}}>상세 데이터를 불러오지 못했습니다.</div>
                      ) : (
                        <div style={{display:'grid', gridTemplateColumns:'1fr 1fr', gap:'1rem'}}>
                          <div>
                            <div style={{fontSize:'0.7rem', fontWeight:700, color:'#0284c7', marginBottom:'0.3rem'}}>📊 분기재무추이 (최근 8분기)</div>
                            <table style={{width:'100%', fontSize:'0.66rem', borderCollapse:'collapse'}}>
                              <thead><tr style={{color:'var(--text-secondary)'}}>
                                <th style={{textAlign:'left', padding:'0.15rem 0.3rem'}}>분기</th>
                                <th style={{textAlign:'right', padding:'0.15rem 0.3rem'}}>매출(억)</th>
                                <th style={{textAlign:'right', padding:'0.15rem 0.3rem'}}>매출YoY</th>
                                <th style={{textAlign:'right', padding:'0.15rem 0.3rem'}}>영업이익(억)</th>
                                <th style={{textAlign:'right', padding:'0.15rem 0.3rem'}}>순이익(억)</th>
                              </tr></thead>
                              <tbody>
                                {(detailData.quarterly || []).map((q, i) => (
                                  <tr key={i} style={{borderTop:'1px solid rgba(15,23,42,0.2)'}}>
                                    <td style={{padding:'0.15rem 0.3rem'}}>{q.year}Q{q.quarter}</td>
                                    <td style={{padding:'0.15rem 0.3rem', textAlign:'right'}}>{q.revenue_억?.toLocaleString()}</td>
                                    <td style={{padding:'0.15rem 0.3rem', textAlign:'right',
                                      color: q.revenue_yoy_pct == null ? 'rgba(15,23,42,0.88)' : q.revenue_yoy_pct > 0 ? '#dc2626' : '#2563eb'}}>
                                      {q.revenue_yoy_pct != null ? (q.revenue_yoy_pct >= 0 ? '+' : '') + q.revenue_yoy_pct + '%' : '-'}
                                    </td>
                                    <td style={{padding:'0.15rem 0.3rem', textAlign:'right'}}>{q.operating_profit_억?.toLocaleString() ?? '-'}</td>
                                    <td style={{padding:'0.15rem 0.3rem', textAlign:'right',
                                      color: (q.net_income_억 || 0) < 0 ? '#2563eb' : '#dc2626'}}>{q.net_income_억?.toLocaleString() ?? '-'}</td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                            <div style={{fontSize:'0.7rem', fontWeight:700, color:'#15803d', margin:'0.6rem 0 0.3rem'}}>🏭 이익의질(감가상각 vs 현금흐름)</div>
                            <table style={{width:'100%', fontSize:'0.66rem', borderCollapse:'collapse'}}>
                              <thead><tr style={{color:'var(--text-secondary)'}}>
                                <th style={{textAlign:'left', padding:'0.15rem 0.3rem'}}>분기</th>
                                <th style={{textAlign:'right', padding:'0.15rem 0.3rem'}}>순이익(억)</th>
                                <th style={{textAlign:'right', padding:'0.15rem 0.3rem'}}>감가상각(억)</th>
                                <th style={{textAlign:'right', padding:'0.15rem 0.3rem'}}>영업CF(억)</th>
                                <th style={{textAlign:'left', padding:'0.15rem 0.3rem'}}>판정</th>
                              </tr></thead>
                              <tbody>
                                {(detailData.quality_of_loss || []).length === 0 ? (
                                  <tr><td colSpan={5} style={{padding:'0.3rem', color:'var(--text-secondary)'}}>cash_flow_data 미수집</td></tr>
                                ) : (detailData.quality_of_loss || []).map((q, i) => (
                                  <tr key={i} style={{borderTop:'1px solid rgba(15,23,42,0.2)'}}>
                                    <td style={{padding:'0.15rem 0.3rem'}}>{q.year}Q{q.quarter}</td>
                                    <td style={{padding:'0.15rem 0.3rem', textAlign:'right', color: (q.net_income_억||0)<0 ? '#2563eb':'#dc2626'}}>{q.net_income_억?.toLocaleString() ?? '-'}</td>
                                    <td style={{padding:'0.15rem 0.3rem', textAlign:'right'}}>{q.depreciation_억?.toLocaleString() ?? '-'}</td>
                                    <td style={{padding:'0.15rem 0.3rem', textAlign:'right'}}>{q.operating_cf_억?.toLocaleString() ?? '-'}</td>
                                    <td style={{padding:'0.15rem 0.3rem', color: q.verdict !== '-' ? '#15803d' : 'var(--text-secondary)'}}>{q.verdict}</td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                            <div style={{fontSize:'0.7rem', fontWeight:700, color:'#b45309', margin:'0.6rem 0 0.3rem'}}>💰 부채의 질(조달 시 성장투자 여부)</div>
                            {(detailData.debt_financing || []).length === 0 ? (
                              <div style={{fontSize:'0.66rem', color:'var(--text-secondary)'}}>최근 8분기 내 자금조달(financing) 없음</div>
                            ) : (
                              <table style={{width:'100%', fontSize:'0.66rem', borderCollapse:'collapse'}}>
                                <thead><tr style={{color:'var(--text-secondary)'}}>
                                  <th style={{textAlign:'left', padding:'0.15rem 0.3rem'}}>분기</th>
                                  <th style={{textAlign:'right', padding:'0.15rem 0.3rem'}}>조달액(억)</th>
                                  <th style={{textAlign:'right', padding:'0.15rem 0.3rem'}}>capex(억)</th>
                                  <th style={{textAlign:'right', padding:'0.15rem 0.3rem'}}>영업현금소진(억)</th>
                                  <th style={{textAlign:'left', padding:'0.15rem 0.3rem'}}>판정</th>
                                </tr></thead>
                                <tbody>
                                  {(detailData.debt_financing || []).map((d, i) => (
                                    <tr key={i} style={{borderTop:'1px solid rgba(15,23,42,0.2)'}}>
                                      <td style={{padding:'0.15rem 0.3rem'}}>{d.year}Q{d.quarter}</td>
                                      <td style={{padding:'0.15rem 0.3rem', textAlign:'right'}}>{d.financing_cf_억?.toLocaleString()}</td>
                                      <td style={{padding:'0.15rem 0.3rem', textAlign:'right'}}>{d.capex_억?.toLocaleString() ?? '-'}</td>
                                      <td style={{padding:'0.15rem 0.3rem', textAlign:'right'}}>{d.operating_cf_burn_억?.toLocaleString()}</td>
                                      <td style={{padding:'0.15rem 0.3rem', color: d.verdict.includes('좋은') ? '#15803d' : d.verdict.includes('생존') ? '#b91c1c' : 'var(--text-secondary)'}}>{d.verdict}</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            )}
                          </div>
                          <div>
                            <div style={{fontSize:'0.7rem', fontWeight:700, color:'#b91c1c', marginBottom:'0.3rem'}}>🚨 희석이력(CB/BW/EB, 최근 3년)</div>
                            {(detailData.dilution_history || []).length === 0 ? (
                              <div style={{fontSize:'0.66rem', color:'var(--text-secondary)'}}>최근 3년 내 희석 이벤트 없음</div>
                            ) : (
                              <table style={{width:'100%', fontSize:'0.66rem', borderCollapse:'collapse'}}>
                                <thead><tr style={{color:'var(--text-secondary)'}}>
                                  <th style={{textAlign:'left', padding:'0.15rem 0.3rem'}}>일자</th>
                                  <th style={{textAlign:'left', padding:'0.15rem 0.3rem'}}>유형</th>
                                  <th style={{textAlign:'right', padding:'0.15rem 0.3rem'}}>금액(억)</th>
                                  <th style={{textAlign:'right', padding:'0.15rem 0.3rem'}}>희석%</th>
                                  <th style={{textAlign:'left', padding:'0.15rem 0.3rem'}}>풋옵션일</th>
                                </tr></thead>
                                <tbody>
                                  {(detailData.dilution_history || []).map((d, i) => (
                                    <tr key={i} style={{borderTop:'1px solid rgba(15,23,42,0.2)'}}>
                                      <td style={{padding:'0.15rem 0.3rem'}}>{d.date}</td>
                                      <td style={{padding:'0.15rem 0.3rem', color:'#dc2626'}}>{d.type}</td>
                                      <td style={{padding:'0.15rem 0.3rem', textAlign:'right'}}>{d.issue_amount_억?.toLocaleString() ?? '-'}</td>
                                      <td style={{padding:'0.15rem 0.3rem', textAlign:'right'}}>{d.dilution_pct != null ? d.dilution_pct.toFixed(1)+'%' : '-'}</td>
                                      <td style={{padding:'0.15rem 0.3rem'}}>{d.put_option_date || '-'}</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            )}
                            <div style={{fontSize:'0.7rem', fontWeight:700, color:'#6d28d9', margin:'0.6rem 0 0.3rem'}}>🌙 특허/기술이전 공시(최근 3년)</div>
                            {(detailData.patent_history || []).length === 0 ? (
                              <div style={{fontSize:'0.66rem', color:'var(--text-secondary)'}}>최근 3년 내 공시 없음</div>
                            ) : (
                              <table style={{width:'100%', fontSize:'0.66rem', borderCollapse:'collapse'}}>
                                <tbody>
                                  {(detailData.patent_history || []).map((p, i) => (
                                    <tr key={i} style={{borderTop:'1px solid rgba(15,23,42,0.2)'}}>
                                      <td style={{padding:'0.15rem 0.3rem', whiteSpace:'nowrap'}}>{p.date}</td>
                                      <td style={{padding:'0.15rem 0.3rem', color:'#6d28d9'}}>{p.type}</td>
                                      <td style={{padding:'0.15rem 0.3rem'}}>{p.report}</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            )}
                          </div>
                        </div>
                      )}
                    </td>
                  </tr>
                )}
                </React.Fragment>
              ))}
            </tbody>
          </table>
        </div>
        )}
        {sub === 'quality' && (
        <div style={{overflowX:'auto'}}>
          <table style={{width:'100%', borderCollapse:'collapse', fontSize:'0.76rem'}}>
            <thead>
              <tr style={{color:'var(--text-secondary)', textAlign:'left'}}>
                <th style={{padding:'0.4rem 1rem'}}>종목</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'right'}}>시총(억)</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'right'}}>기준일</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'right'}}>당분기 순이익</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'right'}}>분기 감가상각비</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'right'}}>순이익+감가상각</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'right'}}>영업현금흐름</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>판정</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'right'}}>매출YoY</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>🚨희석위험</th>
              </tr>
            </thead>
            <tbody>
              {qualityRows.length === 0 ? (
                <tr><td colSpan={10} style={{padding:'1rem', textAlign:'center', color:'var(--text-secondary)'}}>
                  {loading ? '불러오는 중...' : '데이터 없음(최신 분기 현금흐름표 수집 진행 중일 수 있습니다)'}
                </td></tr>
              ) : qualityRows.map(r => (
                <tr key={r.stock_code} style={{borderTop:'1px solid rgba(15,23,42,0.2)'}}>
                  <td style={{padding:'0.4rem 1rem', whiteSpace:'nowrap'}}>
                    <span style={{fontWeight:600}}>{r.stock_name}</span>
                    <span style={{color:'var(--text-secondary)', marginLeft:'0.4rem', fontSize:'0.68rem'}}>{r.stock_code}</span>
                  </td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'right', color:'rgba(15,23,42,0.88)'}}>{r.mktcap_억?.toLocaleString()}</td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'right', color:'var(--text-secondary)', fontSize:'0.68rem'}}>{r.as_of}</td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'right', color:'#dc2626', fontWeight:600}}>
                    {r.quarter_net_income != null ? (r.quarter_net_income/1e8).toFixed(1) + '억' : '-'}
                  </td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'right', color:'#334155'}}>
                    {r.depreciation_q != null ? (r.depreciation_q/1e8).toFixed(1) + '억' : '-'}
                  </td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'right',
                    color: (r.ni_plus_depreciation||0) > 0 ? '#15803d' : '#dc2626', fontWeight:600}}>
                    {r.ni_plus_depreciation != null ? (r.ni_plus_depreciation >= 0 ? '+' : '') + (r.ni_plus_depreciation/1e8).toFixed(1) + '억' : '-'}
                  </td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'right',
                    color: (r.operating_cf_q||0) > 0 ? '#15803d' : '#dc2626'}}>
                    {r.operating_cf_q != null ? (r.operating_cf_q >= 0 ? '+' : '') + (r.operating_cf_q/1e8).toFixed(1) + '억' : '-'}
                  </td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>
                    {r.both_confirmed ? (
                      <span style={{padding:'0.1rem 0.45rem', borderRadius:10, fontSize:'0.66rem', fontWeight:700,
                        background:'rgba(13,148,136,0.2)', color:'#2563eb', border:'1px solid rgba(13,148,136,0.45)'}}>✅ 둘다</span>
                    ) : r.dep_driven ? (
                      <span style={{padding:'0.1rem 0.45rem', borderRadius:10, fontSize:'0.66rem', fontWeight:700,
                        background:'rgba(13,148,136,0.1)', color:'#0d9488'}}>감가상각</span>
                    ) : r.cash_positive ? (
                      <span style={{padding:'0.1rem 0.45rem', borderRadius:10, fontSize:'0.66rem', fontWeight:700,
                        background:'rgba(13,148,136,0.1)', color:'#0d9488'}}>현금흐름</span>
                    ) : '-'}
                  </td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'right',
                    color: r.revenue_yoy_pct == null ? 'rgba(15,23,42,0.88)' : r.revenue_yoy_pct > 0 ? '#dc2626' : '#2563eb'}}>
                    {r.revenue_yoy_pct != null ? (r.revenue_yoy_pct >= 0 ? '+' : '') + r.revenue_yoy_pct + '%' : '-'}
                  </td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>
                    <DilutionBadge risk={r.dilution_risk} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        )}
        {sub === 'score' && (
        <div style={{overflowX:'auto'}}>
          <table style={{width:'100%', borderCollapse:'collapse', fontSize:'0.76rem'}}>
            <thead>
              <tr style={{color:'var(--text-secondary)', textAlign:'left'}}>
                <th style={{padding:'0.4rem 1rem'}}>종목</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>예측확률</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>점수</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'right'}}>시총(억)</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'right'}}>기준일</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'right'}}>당분기 순이익</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>🔁재도전</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>📈매출성장</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>🏭이익의질</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>🌙꿈촉매</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>🚨희석위험</th>
              </tr>
            </thead>
            <tbody>
              {scoreRows.length === 0 ? (
                <tr><td colSpan={11} style={{padding:'1rem', textAlign:'center', color:'var(--text-secondary)'}}>
                  {loading ? '불러오는 중...' : '데이터 없음'}
                </td></tr>
              ) : scoreRows.map(r => (
                <tr key={r.stock_code} style={{borderTop:'1px solid rgba(15,23,42,0.2)'}}>
                  <td style={{padding:'0.4rem 1rem', whiteSpace:'nowrap'}}>
                    <span style={{fontWeight:600}}>{r.stock_name}</span>
                    <span style={{color:'var(--text-secondary)', marginLeft:'0.4rem', fontSize:'0.68rem'}}>{r.stock_code}</span>
                  </td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>
                    <span style={{padding:'0.15rem 0.55rem', borderRadius:10, fontSize:'0.74rem', fontWeight:800,
                      background: r.predicted_probability_pct>=55 ? 'rgba(2,132,199,0.22)' : r.predicted_probability_pct>=40 ? 'rgba(2,132,199,0.1)' : 'rgba(15,23,42,0.06)',
                      color: r.predicted_probability_pct>=40 ? '#0284c7' : 'var(--text-secondary)',
                      border: r.predicted_probability_pct>=55 ? '1px solid rgba(2,132,199,0.5)' : '1px solid transparent'}}>
                      {r.predicted_probability_pct}%
                    </span>
                  </td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>
                    <span style={{padding:'0.15rem 0.55rem', borderRadius:10, fontSize:'0.72rem', fontWeight:800,
                      background: r.score>=3 ? 'rgba(202,138,4,0.22)' : r.score===2 ? 'rgba(202,138,4,0.1)' : 'rgba(15,23,42,0.06)',
                      color: r.score>=2 ? '#a16207' : 'var(--text-secondary)',
                      border: r.score>=3 ? '1px solid rgba(202,138,4,0.5)' : '1px solid transparent'}}>
                      {r.score}/3
                    </span>
                  </td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'right', color:'rgba(15,23,42,0.88)'}}>{r.mktcap_억?.toLocaleString()}</td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'right', color:'var(--text-secondary)', fontSize:'0.68rem'}}>{r.as_of}</td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'right', color:'#dc2626', fontWeight:600}}>
                    {r.quarter_net_income != null ? (r.quarter_net_income/1e8).toFixed(1) + '억' : '-'}
                  </td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'center', fontSize:'0.68rem', color:'var(--text-secondary)'}}>
                    {r.has_reattempt ? <span style={{color:'#e11d48', fontWeight:700}}>✅ {r.last_flip_quarter}</span> : '-'}
                  </td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'center', fontSize:'0.68rem'}}>
                    {r.has_revenue_growth ? <span style={{color:'#15803d', fontWeight:700}}>✅ {r.revenue_yoy_pct>=0?'+':''}{r.revenue_yoy_pct}%</span> : <span style={{color:'var(--text-secondary)'}}>-</span>}
                  </td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'center', fontSize:'0.68rem'}}>
                    {r.has_quality_loss ? <span style={{color:'#2563eb', fontWeight:700}}>✅</span> : <span style={{color:'var(--text-secondary)'}}>-</span>}
                  </td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>
                    {r.dream_catalyst ? (
                      <span style={{padding:'0.1rem 0.45rem', borderRadius:10, fontSize:'0.66rem', fontWeight:700,
                        background:'rgba(124,58,237,0.18)', color:'#6d28d9', border:'1px solid rgba(124,58,237,0.4)'}}>🌙 有</span>
                    ) : <span style={{color:'rgba(15,23,42,0.88)'}}>-</span>}
                  </td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>
                    <DilutionBadge risk={r.dilution_risk} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        )}
        {sub === 'contract' && (
        <div style={{overflowX:'auto'}}>
          <table style={{width:'100%', borderCollapse:'collapse', fontSize:'0.76rem'}}>
            <thead>
              <tr style={{color:'var(--text-secondary)', textAlign:'left'}}>
                <th style={{padding:'0.4rem 1rem'}}>종목</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'right'}}>시총(억)</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>180일내 건수</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'right'}}>분기환산 임팩트</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>국내/해외</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>계약부채확인</th>
                <th style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>🚨희석위험</th>
                <th style={{padding:'0.4rem 0.6rem'}}>최근 계약</th>
              </tr>
            </thead>
            <tbody>
              {contractRows.length === 0 ? (
                <tr><td colSpan={8} style={{padding:'1rem', textAlign:'center', color:'var(--text-secondary)'}}>
                  {loading ? '불러오는 중...' : '데이터 없음'}
                </td></tr>
              ) : contractRows.map(r => (
                <tr key={r.stock_code} style={{borderTop:'1px solid rgba(15,23,42,0.2)'}}>
                  <td style={{padding:'0.4rem 1rem', whiteSpace:'nowrap'}}>
                    <span style={{fontWeight:600}}>{r.stock_name}</span>
                    <span style={{color:'var(--text-secondary)', marginLeft:'0.4rem', fontSize:'0.68rem'}}>{r.stock_code}</span>
                  </td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'right', color:'rgba(15,23,42,0.88)'}}>{r.mktcap_억?.toLocaleString()}</td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'center', color:'var(--text-secondary)'}}>{r.events_180d}</td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'right', color:'#0284c7', fontWeight:700}}>
                    +{r.total_quarterly_impact_pct}%/분기
                  </td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'center', fontSize:'0.66rem'}}>
                    {r.all_domestic ? (
                      <span style={{padding:'0.1rem 0.4rem', borderRadius:10, fontWeight:700,
                        background:'rgba(202,138,4,0.12)', color:'#a16207'}}>국내</span>
                    ) : r.any_overseas ? (
                      <span style={{padding:'0.1rem 0.4rem', borderRadius:10, fontWeight:700,
                        background:'rgba(22,163,74,0.15)', color:'#15803d'}}>해외포함</span>
                    ) : '-'}
                  </td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>
                    {r.cross_confirmed ? (
                      <span style={{padding:'0.1rem 0.45rem', borderRadius:10, fontSize:'0.66rem', fontWeight:700,
                        background:'rgba(22,163,74,0.18)', color:'#15803d', border:'1px solid rgba(22,163,74,0.4)'}}>✅ 확인됨</span>
                    ) : r.advance_signal_score != null ? (
                      <span style={{color:'var(--text-secondary)', fontSize:'0.66rem'}}>점수 {r.advance_signal_score}</span>
                    ) : <span style={{color:'rgba(15,23,42,0.88)'}}>-</span>}
                  </td>
                  <td style={{padding:'0.4rem 0.6rem', textAlign:'center'}}>
                    <DilutionBadge risk={r.dilution_risk} />
                  </td>
                  <td style={{padding:'0.4rem 0.6rem', fontSize:'0.66rem', color:'var(--text-secondary)'}}>
                    {r.contracts && r.contracts[0] ? (
                      <>
                        {r.contracts[0].disclosed_at} · {r.contracts[0].amount_억.toLocaleString()}억
                        ({r.contracts[0].ratio_pct}%, {r.contracts[0].duration_quarters}분기)
                        {r.contracts.length > 1 ? ` 외 ${r.contracts.length - 1}건` : ''}
                      </>
                    ) : '-'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        )}
      </div>
    </div>
  );
};

// 체리형부 채널 분석방식 학습→전종목 적용 스크리너 (2026-08-09 신규)
// /api/cherry-screener 기반. 체리형부 원문 리포트(피델릭스_종합분석_260805.pdf,
// 뉴엔AI_분석글.pdf)를 직접 읽고 역설계한 "3대 스크리닝"(①적자후흑자전환 ②매출
// 역대최대 ③주가 미반영/사업가치 저평가)을 중소형주 전체에 기계적으로 적용한 결과.
// 2026-08-23 신규 — 실험 로드맵 footer의 "컨센서스(2024-05~, 라이브 전용, 데이터 짧아
// 백테스트 불가)" 미착수 항목 후속. consensus_targets가 2024-05~2026-08(2년+)로 누적돼
// 처음으로 walk-forward 검증이 가능해짐 — /api/signals/consensus-revisions 참조
// (학습·검증 방향 일치, 검증기에서 격차 강화된 "목표주가 상향조정폭" 신호만 채택).
const ConsensusRevisionPanel = () => {
  const [data, setData] = React.useState(null);
  const [loading, setLoading] = React.useState(true);
  const [days, setDays] = React.useState(60);

  const load = React.useCallback((d) => {
    setLoading(true);
    fetch(API(`/api/signals/consensus-revisions?days=${d}&limit=60`))
      .then(r => r.ok ? r.json() : null)
      .then(setData)
      .catch(() => setData(null))
      .finally(() => setLoading(false));
  }, []);
  React.useEffect(() => { load(days); }, [days, load]);

  return (
    <div style={{display:'flex', flexDirection:'column', gap:'0.9rem'}}>
      <div className="glass-panel" style={{padding:'1rem 1.2rem'}}>
        <div style={{display:'flex', justifyContent:'space-between', alignItems:'center', flexWrap:'wrap', gap:'0.5rem'}}>
          <div>
            <div style={{fontSize:'1.05rem', fontWeight:700}}>📈 컨센서스 목표주가 상향조정</div>
            <div style={{fontSize:'0.75rem', color:'var(--text-secondary)', marginTop:'0.25rem'}}>
              증권사 리포트가 직전 대비 목표주가를 올린 종목 — 발굴/참고용{data && ` · ${data.count}건`}
            </div>
          </div>
          <div style={{display:'flex', gap:'0.3rem'}}>
            {[30, 60, 90].map(d => (
              <button key={d} onClick={() => setDays(d)} style={{padding:'0.3rem 0.65rem', borderRadius:6, fontSize:'0.72rem', cursor:'pointer',
                background: days === d ? 'rgba(79,70,229,0.2)' : 'rgba(15,23,42,0.04)',
                border: days === d ? '1px solid rgba(79,70,229,0.5)' : '1px solid var(--glass-border)',
                color: days === d ? '#4f46e5' : 'var(--text-secondary)'}}>
                최근{d}일
              </button>
            ))}
          </div>
        </div>
      </div>

      {data?.evidence && (
        <div className="glass-panel" style={{padding:'0.9rem 1.2rem', borderLeft:'3px solid #4f46e5'}}>
          <div style={{fontSize:'0.8rem', fontWeight:700, marginBottom:'0.5rem'}}>📌 검증 근거 (2026-08-23 walk-forward)</div>
          <div style={{display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(220px, 1fr))', gap:'0.5rem', fontSize:'0.72rem', color:'var(--text-secondary)', lineHeight:1.55}}>
            <div style={{padding:'0.5rem 0.7rem', borderRadius:6, background:'rgba(15,23,42,0.03)'}}>
              <b style={{color:'#4f46e5'}}>신호 재현성</b><br/>{data.evidence.walkforward}
            </div>
            <div style={{padding:'0.5rem 0.7rem', borderRadius:6, background:'rgba(15,23,42,0.03)'}}>
              <b style={{color:'#4f46e5'}}>상관계수</b><br/>{data.evidence.correlation}
            </div>
            <div style={{padding:'0.5rem 0.7rem', borderRadius:6, background:'rgba(220,38,38,0.06)'}}>
              <b style={{color:'#dc2626'}}>⚠ 주의</b><br/>{data.evidence.caveat}
            </div>
          </div>
        </div>
      )}

      <div className="glass-panel" style={{padding:'1rem', overflowX:'auto'}}>
        {loading ? (
          <div style={{padding:'2rem', textAlign:'center', color:'var(--text-secondary)'}}>불러오는 중...</div>
        ) : !data?.items?.length ? (
          <div style={{padding:'2rem', textAlign:'center', color:'var(--text-secondary)'}}>해당 기간 상향조정 종목이 없습니다.</div>
        ) : (
          <table style={{width:'100%', borderCollapse:'collapse', fontSize:'0.8rem', minWidth:'720px'}}>
            <thead>
              <tr style={{borderBottom:'1px solid var(--glass-border)'}}>
                {['종목','섹터','보고서일','증권사','의견','목표주가','직전 목표주가','상향폭'].map(h => (
                  <th key={h} style={{padding:'0.4rem 0.5rem', textAlign: h==='상향폭'||h==='목표주가'||h==='직전 목표주가' ? 'right' : 'left', color:'var(--text-secondary)', fontWeight:500}}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.items.map((it, i) => (
                <tr key={`${it.stock_code}-${i}`} style={{borderBottom:'1px solid rgba(15,23,42,0.2)'}}>
                  <td style={{padding:'0.35rem 0.5rem', fontWeight:600}}>{it.stock_name} <span style={{color:'var(--text-secondary)', fontWeight:400}}>({it.stock_code})</span></td>
                  <td style={{padding:'0.35rem 0.5rem', color:'var(--text-secondary)'}}>{it.sector || '-'}</td>
                  <td style={{padding:'0.35rem 0.5rem', color:'var(--text-secondary)'}}>{it.report_date}</td>
                  <td style={{padding:'0.35rem 0.5rem', color:'var(--text-secondary)'}}>{it.securities_firm || '-'}</td>
                  <td style={{padding:'0.35rem 0.5rem', color:'var(--text-secondary)'}}>{it.opinion || '-'}</td>
                  <td style={{padding:'0.35rem 0.5rem', textAlign:'right'}}>{it.target_price?.toLocaleString()}</td>
                  <td style={{padding:'0.35rem 0.5rem', textAlign:'right', color:'var(--text-secondary)'}}>{it.prev_target_price?.toLocaleString()}</td>
                  <td style={{padding:'0.35rem 0.5rem', textAlign:'right', color:'#15803d', fontWeight:700}}>+{it.revision_pct}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
};

const CherryScreenerPanel = () => {
  const [data, setData] = React.useState(null);
  const [loading, setLoading] = React.useState(true);
  const [minScore, setMinScore] = React.useState(3);
  const [familyStatus, setFamilyStatus] = React.useState(null);
  const [familyLoading, setFamilyLoading] = React.useState(true);

  const load = React.useCallback((force) => {
    setLoading(true);
    fetch(API(`/api/cherry-screener${force ? '?force=true' : ''}`))
      .then(r => r.ok ? r.json() : null)
      .then(d => setData(d))
      .catch(() => setData(null))
      .finally(() => setLoading(false));
  }, []);
  React.useEffect(() => { load(false); }, [load]);

  const loadFamilyStatus = React.useCallback(() => {
    setFamilyLoading(true);
    fetch(API('/api/company-intelligence/cherry-family/status'))
      .then(r => r.ok ? r.json() : null)
      .then(d => setFamilyStatus(d))
      .catch(() => setFamilyStatus(null))
      .finally(() => setFamilyLoading(false));
  }, []);
  React.useEffect(() => { loadFamilyStatus(); }, [loadFamilyStatus]);

  const rows = React.useMemo(() => {
    if (!data) return [];
    const pool = minScore >= 3 ? data.three_screen_pass : (minScore === 2 ? [...data.three_screen_pass, ...data.two_screen_pass] : data.all_candidates);
    return pool || [];
  }, [data, minScore]);

  const ScoreBadge = ({ score }) => {
    const colors = { 3: ['#15803d', 'rgba(22,163,74,0.15)'], 2: ['#a16207', 'rgba(202,138,4,0.15)'], 1: ['#334155', 'rgba(100,116,139,0.12)'], 0: ['#1e293b', 'rgba(100,116,139,0.08)'] };
    const [c, bg] = colors[score] || colors[0];
    return <span style={{padding:'0.15rem 0.5rem', borderRadius:10, fontSize:'0.7rem', fontWeight:800, color:c, background:bg}}>{score}/3</span>;
  };
  const DilutionBadge = ({ risk }) => {
    if (!risk) return <span style={{color:'rgba(15,23,42,0.88)'}}>-</span>;
    return <span style={{padding:'0.1rem 0.4rem', borderRadius:10, fontSize:'0.64rem', fontWeight:700,
      background: risk >= 3 ? 'rgba(220,38,38,0.2)' : 'rgba(202,138,4,0.15)', color: risk >= 3 ? '#dc2626' : '#a16207'}}>{risk}건</span>;
  };

  return (
    <div style={{display:'flex', flexDirection:'column', gap:'0.9rem'}}>
      <div className="glass-panel" style={{padding:'1rem 1.2rem'}}>
        <div style={{display:'flex', justifyContent:'space-between', alignItems:'center', flexWrap:'wrap', gap:'0.5rem'}}>
          <div>
            <div style={{fontSize:'1.05rem', fontWeight:700}}>🍒 체리형부식 3대 스크리닝</div>
            <div style={{fontSize:'0.75rem', color:'var(--text-secondary)', marginTop:'0.25rem'}}>
              체리형부 채널 원문 리포트를 학습해 역설계한 방법론을 중소형주 전체에 적용
              {data && ` · 스캔 ${data.universe_scanned}종목 · 3스크린 통과 ${data.three_screen_pass?.length || 0}건`}
            </div>
          </div>
          <button onClick={() => load(true)} style={{padding:'0.3rem 0.7rem', borderRadius:6, fontSize:'0.72rem',
            background:'rgba(79,70,229,0.15)', border:'1px solid rgba(79,70,229,0.4)', color:'#4f46e5', cursor:'pointer'}}>
            {loading ? '계산 중...' : '재계산'}
          </button>
        </div>
      </div>

      <div className="glass-panel" style={{padding:'0.9rem 1.2rem', display:'grid', gap:'0.75rem'}}>
        <div style={{display:'flex', justifyContent:'space-between', alignItems:'center', gap:'0.6rem', flexWrap:'wrap'}}>
          <div>
            <div style={{fontSize:'0.82rem', fontWeight:800}}>체리형부 Family 학습 상태</div>
            <div style={{fontSize:'0.72rem', color:'var(--text-secondary)', marginTop:'0.2rem'}}>
              4개 family 채널의 등록·수집·재학습 진행 현황
            </div>
          </div>
          <button
            onClick={loadFamilyStatus}
            style={{padding:'0.28rem 0.65rem', borderRadius:6, fontSize:'0.7rem',
              background:'rgba(236,72,153,0.12)', border:'1px solid rgba(236,72,153,0.35)', color:'#be185d', cursor:'pointer'}}
          >
            {familyLoading ? '불러오는 중...' : '상태 새로고침'}
          </button>
        </div>

        {familyStatus ? (
          <>
            <div style={{display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(180px, 1fr))', gap:'0.65rem'}}>
              <div className="glass-panel" style={{padding:'0.75rem'}}>
                <div style={{fontSize:'0.69rem', color:'var(--text-secondary)', marginBottom:'0.2rem'}}>등록 채널</div>
                <div style={{fontSize:'0.95rem', fontWeight:800}}>{familyStatus.family_channels_registered || 0} / {familyStatus.family_channels_expected || 4}</div>
              </div>
              <div className="glass-panel" style={{padding:'0.75rem'}}>
                <div style={{fontSize:'0.69rem', color:'var(--text-secondary)', marginBottom:'0.2rem'}}>누적 메시지</div>
                <div style={{fontSize:'0.95rem', fontWeight:800}}>{(familyStatus.telegram_message_count || 0).toLocaleString()}건</div>
              </div>
              <div className="glass-panel" style={{padding:'0.75rem'}}>
                <div style={{fontSize:'0.69rem', color:'var(--text-secondary)', marginBottom:'0.2rem'}}>누적 첨부파일</div>
                <div style={{fontSize:'0.95rem', fontWeight:800}}>{(familyStatus.report_file_count || 0).toLocaleString()}건</div>
              </div>
              <div className="glass-panel" style={{padding:'0.75rem'}}>
                <div style={{fontSize:'0.69rem', color:'var(--text-secondary)', marginBottom:'0.2rem'}}>마지막 학습 완료</div>
                <div style={{fontSize:'0.88rem', fontWeight:800}}>
                  {familyStatus.latest_learning_run?.completed_at
                    ? String(familyStatus.latest_learning_run.completed_at).slice(0, 16).replace('T', ' ')
                    : '-'}
                </div>
              </div>
            </div>

            <div style={{display:'grid', gap:'0.45rem'}}>
              {(familyStatus.channels || []).map((ch) => (
                <div key={ch.channel_id} className="glass-panel" style={{padding:'0.7rem 0.85rem', display:'grid', gap:'0.28rem'}}>
                  <div style={{display:'flex', justifyContent:'space-between', alignItems:'center', gap:'0.6rem', flexWrap:'wrap'}}>
                    <div style={{fontSize:'0.78rem', fontWeight:700}}>
                      {ch.channel_name}
                      <span style={{marginLeft:'0.45rem', fontSize:'0.67rem', color:'var(--text-secondary)'}}>{ch.channel_id}</span>
                    </div>
                    <span style={{
                      padding:'0.12rem 0.45rem', borderRadius:999, fontSize:'0.66rem', fontWeight:700,
                      color: ch.telegram_messages > 0 || ch.report_files > 0 ? '#15803d' : '#b45309',
                      background: ch.telegram_messages > 0 || ch.report_files > 0 ? 'rgba(22,163,74,0.12)' : 'rgba(217,119,6,0.12)'
                    }}>
                      {ch.telegram_messages > 0 || ch.report_files > 0 ? '학습 데이터 존재' : '등록만 완료'}
                    </span>
                  </div>
                  <div style={{fontSize:'0.71rem', color:'var(--text-secondary)', display:'flex', gap:'0.8rem', flexWrap:'wrap'}}>
                    <span>메시지 {(ch.telegram_messages || 0).toLocaleString()}건</span>
                    <span>첨부 {(ch.report_files || 0).toLocaleString()}건</span>
                    {ch.last_sync ? <span>마지막 수집 {String(ch.last_sync).slice(0, 16).replace('T', ' ')}</span> : <span>마지막 수집 없음</span>}
                  </div>
                </div>
              ))}
            </div>
          </>
        ) : (
          <div style={{fontSize:'0.74rem', color:'var(--text-secondary)'}}>
            {familyLoading ? '체리형부 family 상태를 불러오는 중입니다.' : '체리형부 family 상태를 아직 불러오지 못했습니다.'}
          </div>
        )}
      </div>

      {data?.research_note && (
        <div className="glass-panel" style={{padding:'0.9rem 1.2rem', borderLeft:'3px solid #b45309'}}>
          <div style={{fontSize:'0.8rem', fontWeight:700, marginBottom:'0.4rem'}}>📌 프레임워크 개요</div>
          <div style={{fontSize:'0.72rem', color:'var(--text-secondary)', lineHeight:1.6}}>{data.research_note}</div>
          <div style={{fontSize:'0.68rem', color:'var(--text-secondary)', marginTop:'0.5rem', opacity:0.8}}>
            ① 적자후흑자전환(재도전 1회만으로는 불충족) ② 당분기 매출이 역대 분기 중 최고치 ③ 시총-순현금(사업가치)이 업종 중위 대비 저평가
          </div>
        </div>
      )}

      <div className="glass-panel" style={{padding:'0.4rem', display:'flex', gap:'0.3rem'}}>
        {[[3, '🟢 3/3 스크리닝 통과'], [2, '🟡 2/3 이상'], [0, '전체 후보(참고용)']].map(([v, label]) => (
          <button key={v} onClick={() => setMinScore(v)} style={{flex:1, padding:'0.5rem', borderRadius:8, fontSize:'0.78rem', fontWeight:700, cursor:'pointer',
            background: minScore===v ? 'rgba(22,163,74,0.15)' : 'transparent',
            color: minScore===v ? '#15803d' : 'var(--text-secondary)', border:'none'}}>{label}</button>
        ))}
      </div>

      <div className="glass-panel" style={{padding:'0', overflowX:'auto'}}>
        <table style={{width:'100%', borderCollapse:'collapse', fontSize:'0.76rem'}}>
          <thead>
            <tr style={{borderBottom:'1px solid rgba(15,23,42,0.2)', textAlign:'left'}}>
              {['종목', '시총(억)', '점수', '①흑자전환', '②매출ATH', '매출ATH%', '③ex-cash PSR', '업종중위', '희석위험', '기관매집', '선행상관'].map(h => (
                <th key={h} style={{padding:'0.5rem 0.6rem', color:'var(--text-secondary)', fontWeight:600, whiteSpace:'nowrap'}}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.stock_code} style={{borderBottom:'1px solid rgba(15,23,42,0.2)'}}>
                <td style={{padding:'0.45rem 0.6rem', fontWeight:600}}>{r.stock_name} <span style={{color:'var(--text-secondary)', fontSize:'0.68rem'}}>{r.stock_code}</span></td>
                <td style={{padding:'0.45rem 0.6rem'}}>{r.mktcap_억?.toLocaleString()}</td>
                <td style={{padding:'0.45rem 0.6rem'}}><ScoreBadge score={r.score} /></td>
                <td style={{padding:'0.45rem 0.6rem'}}>{r.screen1_turnaround ? '✅' : '—'}{r.screen1_last_flip_quarter && <span style={{fontSize:'0.64rem', color:'var(--text-secondary)'}}> ({r.screen1_last_flip_quarter}재도전)</span>}</td>
                <td style={{padding:'0.45rem 0.6rem'}}>{r.screen2_revenue_ath ? '✅' : '—'}</td>
                <td style={{padding:'0.45rem 0.6rem', color:'var(--text-secondary)'}}>{r.revenue_ath_pct_of_record != null ? `${r.revenue_ath_pct_of_record}%` : '-'}</td>
                <td style={{padding:'0.45rem 0.6rem'}}>{r.ex_cash_psr != null ? r.ex_cash_psr : (r.below_cash_value ? '순현금이하' : '-')}</td>
                <td style={{padding:'0.45rem 0.6rem', color:'var(--text-secondary)'}}>{r.sector_median_ex_cash_psr != null ? r.sector_median_ex_cash_psr : '-'}</td>
                <td style={{padding:'0.45rem 0.6rem'}}><DilutionBadge risk={r.dilution_risk} /></td>
                <td style={{padding:'0.45rem 0.6rem'}}>{r.institutional_accumulation ? `📈${r.institutional_accumulation.count_90d}건` : '-'}</td>
                <td style={{padding:'0.45rem 0.6rem', color:'var(--text-secondary)'}}>{r.backlog_correlation != null ? `${r.backlog_correlation} (n=${r.backlog_pairs_n})` : '-'}</td>
              </tr>
            ))}
            {rows.length === 0 && !loading && (
              <tr><td colSpan={11} style={{padding:'1.2rem', textAlign:'center', color:'var(--text-secondary)'}}>해당 조건의 종목이 없습니다.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};

// 2026-08-23 신규 — 사용자 지적: "실험 로드맵 페이지에 기록된 계획이 완료되지 않은 것으로
// 보여" → 점검 결과 16개 작업 전부 signal_experiment_ledger(162건)·CLAUDE.md 변경이력으로
// 실제 실행·기록이 확인됨(대부분 로드맵 작성 당일인 7/12에 즉시 실행됨). "미완료로 보임"의
// 원인은 완료 체크박스가 순수 브라우저 localStorage 상태라, 실제로는 백그라운드 스크립트로
// 실행된 작업에 대해 아무도 체크박스를 눌러준 적이 없어서였음(작업 자체의 미완료가 아님).
// 아래 맵은 그 감사(audit) 결과 — 데이터 기반 기본값으로 반영해 어느 브라우저에서 열어도
// 정확한 완료 상태가 보이도록 한다. 사용자가 로컬에서 명시적으로 체크 해제하면 그 값이 우선.
const EXP_ROADMAP_AUDIT = {
  w1t0: '완료 · 기각 — gc_prog(+10pt) avg6 63.8% (2026-07-12)',
  w1t1: '완료 · 기각 — gc_export 강건성 미달 (2026-07-12)',
  w1t2: '완료 · 기각 — rec_bb(+15pt) 개선없음 avg6 26.8% (2026-07-12)',
  w1t3: '완료 · 채택 — rec_flow(+20pt) avg6 26.9→29.5% (2026-07-12)',
  w2t0: '완료 — customs_sector_trade 44종→sector_mid 매핑 구축 (2026-07-12)',
  w2t1: '완료 — 2개월 시차 as-of YoY 지표 시계열 구현 (2026-07-12)',
  w2t2: '완료 · 기각 — sector_export_bonus 5/10/15pt 전부 악화, 조합 소진 판정 (2026-07-12)',
  w2t3: '완료 · 기각 — 동일 결론(느린 실물지표가 실시간 가격랭킹 오염) (2026-07-12)',
  w3t0: '완료 — 2016~2019 홀드아웃 4/4 구간 양수, 과최적화 아님 실증 (2026-07-12)',
  w3t1: '완료 — 가상매매 vs 백테스트 체계적 편향 없음 확인 (2026-07-12)',
  w3t2: '완료 — 슬리피지 실측(급등추격 꼬리만 관찰, 평균 편향 없음) (2026-07-12)',
  w3t3: '완료 — V-GC(15/25/40/top3)·V-RECOVERY(10/20/30pt) 민감도 전수 스윕 (2026-07-11~12)',
  w4t0: '완료 — 4전략 배분 그리드, GC70/SEC30 등 도출 (2026-07-12)',
  w4t1: '완료 — /api/backtest/matrix에 MDD·샤프 포함, 전략센터에 표시 중',
  w4t2: '완료 — CLAUDE.md 변경이력 + 전략센터 "🧪 검증 이력" 탭(ExperimentLedgerPanel)으로 상시 기록',
  w4t3: '완료 — docs/live_trading_checklist_20260712.md + 이후 리스크게이트 9종·주문생애주기 인프라까지 구축',
};

// 2026-09-27(사용자 지시): 내부 탭(로드맵/턴어라운드/카페/컨센서스/하드닝)을 왼쪽 메뉴에서 바로 열 수 있게 initialPageTab을 받는다.
const P = ({children, c}) => <span style={{color: c || 'inherit'}}>{children}</span>;

const ExperimentRoadmapView = ({ initialPageTab = 'roadmap' } = {}) => {
  const [pageTab, setPageTab] = React.useState(initialPageTab); // roadmap | turnaround | cherry | consensus | hardening
  const [checks, setChecks] = React.useState(() => {
    const audited = Object.fromEntries(Object.keys(EXP_ROADMAP_AUDIT).map(id => [id, true]));
    try {
      const stored = JSON.parse(localStorage.getItem('exp_roadmap_checks') || '{}');
      return { ...audited, ...stored };
    } catch { return audited; }
  });
  const toggle = (id) => {
    const next = { ...checks, [id]: !checks[id] };
    setChecks(next);
    try { localStorage.setItem('exp_roadmap_checks', JSON.stringify(next)); } catch { /* 의도적으로 무시 */ }
  };

  const WEEKS = [
    {
      no: 1, range: '7/13 ~ 7/19', theme: '직교 데이터 랭킹 보너스 발굴', color: '#c2410c',
      goal: '성공 패턴(랭킹 보너스)을 새 데이터로 확장 — V-GC·V-RECOVERY의 후보 선별 품질 개선',
      tasks: [
        'V-GC 랭킹 + 프로그램매매 순매수 보너스 (broker_program_stock_daily, 160만행) 6기간 실측',
        'V-GC 랭킹 + 수출 YoY 전환 보너스 (V9 검증 메커니즘의 랭킹 버전) 6기간 실측',
        'V-RECOVERY 랭킹 + 자사주 취득공시 보너스 (최신구간 +39.3%·승률58% 실증) 6기간 실측',
        'V-RECOVERY 랭킹 + 기관 5일 순매수 전환 보너스 6기간 실측',
      ],
      expand: '개선 시: 민감도(보너스 ±50%) 검증 후 기본값 채택 → 가상매매 로직 동기화. 2개 이상 성공 시 보너스 중첩 조합 실험 추가.',
      criteria: 'avg6 개선 + 6/6 양수 유지 + 민감도 강건성 (3개 값 전부 개선)',
    },
    {
      no: 2, range: '7/20 ~ 7/26', theme: '섹터 타이밍 × 실물지표 결합', color: '#0891b2',
      goal: 'quant_major_indicator_series 168종(관세수출·철강가·BDI·카드소비)을 섹터 선택 품질에 결합',
      tasks: [
        '섹터별 실물지표 매핑 테이블 구축 (customs_sector_trade 44종 → sector_large 연결)',
        '발표시차(익월 중순) 엄격 처리한 as-of 지표 시계열 준비 — 룩어헤드 검증 필수',
        'V-GC 주도섹터 랭킹을 "가격 ret20 + 실물지표 YoY 전환" 이중 확인으로 강화 실험',
        'V-SECTOR 섹터 BUY 점수에 실물지표 성분 추가 실험 (6기간 전수)',
      ],
      expand: '개선 시: V10 섹터대세(avg6 +10.2%, 최하위권)에도 이식. 실패 시: 지표-섹터 매핑 정밀도부터 재점검 (매핑 오류 vs 신호 부재 구분).',
      criteria: 'V-GC 과열회피 기준 avg6 +17.8% 또는 V-SECTOR avg6 +29.4% 초과. 하락장과 MDD 개선 필수.',
    },
    {
      no: 3, range: '7/27 ~ 8/2', theme: '검증 강화 — 과최적화 방어', color: '#7c3aed',
      goal: '같은 6기간 반복 최적화의 커브피팅 위험 차단 — 아웃오브샘플 + 전방 검증',
      tasks: [
        '홀드아웃 검증: KRX 백필 데이터(2016~2019)로 V-GC·V-RECOVERY 아웃오브샘플 실측',
        '가상매매 vs 백테스트 괴리 측정: v_gc·v_recovery 2주+ 가상매매 성적과 동기간 백테스트 비교',
        '슬리피지 실측: 가상매매 체결가(20분 지연) vs 당일 종가 차이 분포 산출',
        '채택 로직 전체 재현성 점검: 주도섹터부스트·흑자전환보너스 파라미터 ±30% 재민감도',
      ],
      expand: '괴리 크면: 백테스트에 슬리피지 모델 반영 후 전 전략 재실측. 홀드아웃 실패 로직은 기본값 롤백.',
      criteria: '홀드아웃 기간 양수 + 가상매매/백테스트 방향 일치. 실패 시 해당 로직 채택 철회.',
    },
    {
      no: 4, range: '8/3 ~ 8/9', theme: '포트폴리오 조합 + 실전 준비', color: '#15803d',
      goal: '검증 통과 전략들의 자본 배분 확정 — 실전 투입 판단 자료 완성',
      tasks: [
        '앙상블 배분 실험: V-GC×V-RECOVERY 배분비 그리드(100/0~50/50) — avg6·최악기간·MDD 전면 산출',
        'MDD·샤프 지표를 6기간 리포트에 추가 (현재 수익률만 비교 중)',
        '월간 종합 리포트: 4주 실험 전체 결과 + 채택/기각 이력 CLAUDE.md 정리',
        '실전 투입 체크리스트 작성: 가상매매 4주 성적, 슬리피지, 주문 규모 상한, 손실 한도 규칙',
      ],
      expand: '가상매매 성적 양호 시: KIS 실계좌 연동 검토는 소액·수동 승인 방식부터. 성적 미달 시: 가상매매 연장 4주.',
      criteria: '가상매매 4주 누적 양수 + 백테스트 대비 괴리 <30% + 최대 낙폭이 백테스트 MDD 이내',
    },
  ];


  return (
    <div style={{display:'flex', flexDirection:'column', gap:'0.9rem'}}>
      {/* 페이지 내부 탭 (2026-07-18 신규: 턴어라운드 후보 추적) */}
      <div className="glass-panel" style={{padding:'0.4rem', display:'flex', gap:'0.3rem'}}>
        <button onClick={() => setPageTab('roadmap')} style={{flex:1, padding:'0.5rem', borderRadius:8, fontSize:'0.8rem', fontWeight:700, cursor:'pointer',
          background: pageTab==='roadmap' ? 'rgba(234,88,12,0.15)' : 'transparent',
          color: pageTab==='roadmap' ? '#c2410c' : 'var(--text-secondary)', border:'none'}}>
          🧪 실험 로드맵
        </button>
        <button onClick={() => setPageTab('turnaround')} style={{flex:1, padding:'0.5rem', borderRadius:8, fontSize:'0.8rem', fontWeight:700, cursor:'pointer',
          background: pageTab==='turnaround' ? 'rgba(22,163,74,0.15)' : 'transparent',
          color: pageTab==='turnaround' ? '#15803d' : 'var(--text-secondary)', border:'none'}}>
          📉→📈 턴어라운드 후보
        </button>
        <button onClick={() => setPageTab('cherry')} style={{flex:1, padding:'0.5rem', borderRadius:8, fontSize:'0.8rem', fontWeight:700, cursor:'pointer',
          background: pageTab==='cherry' ? 'rgba(236,72,153,0.15)' : 'transparent',
          color: pageTab==='cherry' ? '#ec4899' : 'var(--text-secondary)', border:'none'}}>
          🍒 체리형부식 스크리닝
        </button>
        <button onClick={() => setPageTab('consensus')} style={{flex:1, padding:'0.5rem', borderRadius:8, fontSize:'0.8rem', fontWeight:700, cursor:'pointer',
          background: pageTab==='consensus' ? 'rgba(79,70,229,0.15)' : 'transparent',
          color: pageTab==='consensus' ? '#4f46e5' : 'var(--text-secondary)', border:'none'}}>
          📈 컨센서스 상향
        </button>
        <button onClick={() => setPageTab('hardening')} style={{flex:1, padding:'0.5rem', borderRadius:8, fontSize:'0.8rem', fontWeight:700, cursor:'pointer',
          background: pageTab==='hardening' ? 'rgba(2,132,199,0.15)' : 'transparent',
          color: pageTab==='hardening' ? '#0284c7' : 'var(--text-secondary)', border:'none'}}>
          🛡️ 정확도 강화계획
        </button>
      </div>

      {pageTab === 'turnaround' && <TurnaroundWatchPanel />}
      {pageTab === 'cherry' && <CherryScreenerPanel />}
      {pageTab === 'consensus' && <ConsensusRevisionPanel />}
      {pageTab === 'hardening' && <HardeningPlanPanel />}
      {pageTab === 'roadmap' && (<>
      {/* 헤더 */}
      <div className="glass-panel" style={{padding:'1rem 1.2rem'}}>
        <div style={{display:'flex', justifyContent:'space-between', alignItems:'center', flexWrap:'wrap', gap:'0.5rem'}}>
          <div>
            <div style={{fontSize:'1.05rem', fontWeight:700}}>🧪 전략 실험 로드맵 <span style={{fontSize:'0.75rem', color:'var(--text-secondary)', fontWeight:400}}>2026-07-13 ~ 08-09 (4주) · 완료됨</span></div>
            <div style={{fontSize:'0.75rem', color:'var(--text-secondary)', marginTop:'0.25rem'}}>
              목표: 랭킹 품질 × 직교 데이터 패턴 집중 → 검증 통과 로직만 가상매매 → 실전 투입 판단
            </div>
          </div>
          <div style={{fontSize:'0.72rem', color:'var(--text-secondary)', textAlign:'right'}}>
            진행률 {Object.values(checks).filter(Boolean).length} / {WEEKS.reduce((a,w)=>a+w.tasks.length,0)} 완료
          </div>
        </div>
        <div style={{marginTop:'0.6rem', padding:'0.5rem 0.7rem', borderRadius:6, background:'rgba(5,150,105,0.06)', border:'1px solid rgba(5,150,105,0.2)', fontSize:'0.72rem', color:'#047857', lineHeight:1.5}}>
          ✅ 2026-08-23 감사 완료 — 16개 작업 전부 signal_experiment_ledger(162건)·CLAUDE.md 변경이력으로 실행·기록 확인(로드맵 작성 당일인 7/12에 대부분 즉시 실행됨).
          체크박스는 원래 브라우저 localStorage 전용이라 실제로는 백그라운드 스크립트로 실행된 작업에 아무도 체크를 남기지 않아 "미완료"로 보였던 것 — 아래 각 항목에 근거를 표시하도록 수정했습니다.
          이 로드맵 이후의 신규 실험은 <b>전략센터 → 🧪 검증 이력</b> 탭(살아있는 원장)을 참고하세요.
        </div>
      </div>

      {/* 원칙 박스 — 2일간 ~80회 실험의 누적 결론 */}
      <div className="glass-panel" style={{padding:'0.9rem 1.2rem', borderLeft:'3px solid #b45309'}}>
        <div style={{fontSize:'0.8rem', fontWeight:700, marginBottom:'0.5rem'}}>📌 실험 원칙 (7/11~12 누적 ~80회 실험, 채택 2건의 결론)</div>
        <div style={{display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(260px, 1fr))', gap:'0.6rem', fontSize:'0.73rem', color:'var(--text-secondary)', lineHeight:1.55}}>
          <div style={{padding:'0.6rem 0.8rem', borderRadius:8, background:'rgba(22,163,74,0.06)', border:'1px solid rgba(22,163,74,0.2)'}}>
            <P c="#15803d"><b>✅ 성공 패턴</b></P><br/>
            후보가 여럿일 때 <b>무엇을 먼저 살지</b>를 독립(직교) 데이터로 정하는 랭킹 보너스<br/>
            · V-GC: as-of 기준선 -0.6%, 과열회피 적용 +17.8%이나 프로덕션 기각 유지<br/>
            · V-RECOVERY 흑자전환 보너스: +25.8→+26.9%
          </div>
          <div style={{padding:'0.6rem 0.8rem', borderRadius:8, background:'rgba(220,38,38,0.06)', border:'1px solid rgba(220,38,38,0.2)'}}>
            <P c="#dc2626"><b>❌ 실패 패턴 (반복 금지)</b></P><br/>
            진입 차단 필터 · 청산 타이트닝 · 같은 모멘텀 재활용<br/>
            · 신용잔고 페널티/breadth 필터/ATR 트레일/부분익절/RS랭킹(가치·재무형) 전부 악화<br/>
            · 원인: 이 시스템의 알파 = 낮은 승률 × 초대형 꼬리 → 위험을 줄이면 알파가 같이 깎임
          </div>
          <div style={{padding:'0.6rem 0.8rem', borderRadius:8, background:'rgba(37,99,235,0.06)', border:'1px solid rgba(37,99,235,0.2)'}}>
            <P c="#2563eb"><b>⚖️ 채택 기준 (모두 충족)</b></P><br/>
            ⓪ <b>as-of 시총 유니버스 + 엄격체결 의무</b> (현재시총 필터=룩어헤드: V-GC +71%→-0.6% 사례)<br/>
            ① 6기간 전수 실측 (부분 기간 판단 금지)<br/>
            ② avg6 개선 + 양수 기간 수 유지<br/>
            ③ 파라미터 민감도 강건 (±50% 범위 전부 개선)<br/>
            악화 시: 결과만 CLAUDE.md 기록 + 코드 원복
          </div>
        </div>
      </div>

      {/* 주차별 카드 */}
      {WEEKS.map(w => (
        <div key={w.no} className="glass-panel" style={{padding:'1rem 1.2rem', borderLeft:`3px solid ${w.color}`}}>
          <div style={{display:'flex', justifyContent:'space-between', alignItems:'baseline', flexWrap:'wrap', gap:'0.4rem'}}>
            <div style={{fontSize:'0.92rem', fontWeight:700}}>
              <span style={{color:w.color}}>Week {w.no}</span> · {w.theme}
              <span style={{fontSize:'0.72rem', color:'var(--text-secondary)', fontWeight:400, marginLeft:'0.5rem'}}>{w.range}</span>
            </div>
            <div style={{fontSize:'0.7rem', color:'var(--text-secondary)'}}>
              {w.tasks.filter((_,i)=>checks[`w${w.no}t${i}`]).length}/{w.tasks.length} 완료
            </div>
          </div>
          <div style={{fontSize:'0.74rem', color:'var(--text-secondary)', margin:'0.35rem 0 0.6rem'}}>🎯 {w.goal}</div>

          <div style={{display:'flex', flexDirection:'column', gap:'0.3rem'}}>
            {w.tasks.map((t, i) => {
              const id = `w${w.no}t${i}`;
              const evidence = EXP_ROADMAP_AUDIT[id];
              return (
                <div key={id} style={{padding:'0.4rem 0.6rem', borderRadius:6, background:'rgba(15,23,42,0.03)'}}>
                  <label style={{display:'flex', alignItems:'flex-start', gap:'0.5rem', fontSize:'0.76rem', cursor:'pointer',
                    textDecoration: checks[id] ? 'line-through' : 'none', opacity: checks[id] ? 0.65 : 1}}>
                    <input type="checkbox" checked={!!checks[id]} onChange={()=>toggle(id)} style={{marginTop:'2px', accentColor:w.color}} />
                    <span>{t}</span>
                  </label>
                  {evidence && (
                    <div style={{fontSize:'0.66rem', color:'#047857', marginTop:'0.2rem', marginLeft:'1.4rem'}}>✅ {evidence}</div>
                  )}
                </div>
              );
            })}
          </div>

          <div style={{display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(280px, 1fr))', gap:'0.5rem', marginTop:'0.6rem', fontSize:'0.7rem', color:'var(--text-secondary)', lineHeight:1.5}}>
            <div style={{padding:'0.45rem 0.7rem', borderRadius:6, background:'rgba(15,23,42,0.02)', border:'1px solid rgba(15,23,42,0.2)'}}>
              <b style={{color:'rgba(15,23,42,0.88)'}}>🔀 확장/분기</b> — {w.expand}
            </div>
            <div style={{padding:'0.45rem 0.7rem', borderRadius:6, background:'rgba(15,23,42,0.02)', border:'1px solid rgba(15,23,42,0.2)'}}>
              <b style={{color:'rgba(15,23,42,0.88)'}}>⚖️ 판정 기준</b> — {w.criteria}
            </div>
          </div>
        </div>
      ))}

      {/* 하단 참고 — 2026-08-23(2차) 갱신: 마지막 두 미착수 항목도 처리 완료 */}
      <div className="glass-panel" style={{padding:'0.8rem 1.2rem', fontSize:'0.7rem', color:'var(--text-secondary)', lineHeight:1.6}}>
        <b>2026-08-23(2차) 처리 완료</b> — <b>신용잔고+수급 결합 신호를 레짐(시장전체 일별) 게이트로 재구성</b>해 V-MEGATREND에 재시도:
        1단계 라벨검증(forward20일수익률과 상관계수 학습0.40/검증0.19, 3분위 방향 일치)은 재현됐으나, 2단계 실행 백테스트(임계값 3종×학습/검증)에서는
        검증기(독립 아웃오브샘플) 수익률이 3종 전부 baseline보다 낮아 <b>최종 기각</b>(signal_experiment_ledger 참조 — 라벨수준 예측력이
        실행수익률로 이어지지 않는, 이 프로젝트에서 반복 확인된 패턴). <b>컨센서스 목표주가</b>는 데이터가 2024-05~2026-08(2년+)로 늘어 처음으로
        walk-forward 검증 가능해짐 — "직전 대비 상향조정폭"만 학습·검증 방향 일치(격차 학습+2.96%p→검증+5.70%p, 강화)로 재현되어
        <b>📈 컨센서스 상향</b> 탭(발굴용, 실행백테스트 미검증)으로 반영. 둘 다 상세 근거는 각 탭과 전략센터 검증 이력 참조.
        전략별 최신 실측 수익률·MDD·샤프는 이 페이지 대신 <b>전략센터 → 성과 매트릭스</b>(살아있는 API 기반)를 참고하세요 — 이 로드맵 시점 이후로도 계속 개정되고 있어 여기 고정된 숫자는 신뢰하지 마세요.
        체크 상태는 이 브라우저(localStorage)에 저장되며, 위 감사 결과가 기본값으로 미리 채워져 있습니다.
      </div>
      </>)}
    </div>
  );
};

// 2026-07-17: StrategyHub 내부에서 매 렌더마다 재생성되던 정적 상수들을 module-level로
// 이동 (외부 상태 참조 없음 — 순수 상수).


// 2026-07-17: NAV_ITEMS/BOTTOM_NAV는 완전 정적(외부 상태 참조 없음)인데 App 내부에
// 정의되어 있어 App이 리렌더될 때마다(activeTab 변경, 300초 매크로 폴링 등) 사이드바



  // NAV_ITEMS/BOTTOM_NAV는 module-level로 이동됨 (2026-07-17, 위 참조)


export {
  SettingsView, EmploymentView, TradeAnalysis2, DartContractView, GlobalEconView,
  DetailedAnalysisView, USStocksView, BuyCandidateView, PortfolioView, SectorReports,
  TenbaggerView, MegatrendView, TelegramMentions, ExportHealthView, ExperimentRoadmapView
};

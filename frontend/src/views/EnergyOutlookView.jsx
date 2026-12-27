/**
 * EnergyOutlookView — Stock Lab「에너지 투자 가이드」(2026-10-17 신규, 같은 날 초보자용 전면 개편)
 * 트릴리온 텔레그램 채널(@Trillion_labs) 원문을 읽고, 이 사람이 "무슨 뜻으로·왜" 말하는지 풀어 쓰고
 * 어떤 업종·종목으로 이어지는지 안내한다. 종목 이름을 누르면 분석 창(국내=국내종목 화면과 같은 숫자 + DART 사업의 개요,
 * 미국=미국주식 상세 + 영문 사업 설명)이 열린다. 보름마다 구독형 Gemini Deep Research 보고서가 붙는다.
 *
 * API: /api/energy-outlook/summary · /posts · /company/{code} · /research
 * 정리 글(아래 상수)은 2026-10-17 기준 고정, 숫자·원문·보고서는 매번 갱신.
 */
import React, { useEffect, useState } from 'react';
import { API } from '../utils';
import CompanyDrawer from './CompanyDrawer';

const AS_OF = '2026-10-17';
const TG = (id) => `https://t.me/Trillion_labs/${id}`;
const UP = 'var(--danger)';
const DOWN = '#2563eb';
const pctColor = (v) => (v === null || v === undefined ? 'var(--text-muted)' : v > 0 ? UP : v < 0 ? DOWN : 'var(--text)');
const fmtPct = (v, d = 1) => (v === null || v === undefined || Number.isNaN(v) ? '-' : `${v > 0 ? '+' : ''}${Number(v).toFixed(d)}%`);
const fmtNum = (v, d = 2) => (v === null || v === undefined ? '-' : Number(v).toLocaleString(undefined, { maximumFractionDigits: d }));
const fmtEok = (v) => (v === null || v === undefined ? '-' : Math.abs(v) >= 10000 ? `${(v / 10000).toFixed(2)}조` : `${Math.round(v).toLocaleString()}억`);
const fmtUsd = (v) => (v === null || v === undefined ? '-' : Math.abs(v) >= 1e9 ? `$${(v / 1e9).toFixed(2)}B` : Math.abs(v) >= 1e6 ? `$${(v / 1e6).toFixed(0)}M` : `$${fmtNum(v)}`);

const card = (style = {}) => ({
  background: 'var(--surface)', border: '1px solid var(--line)', borderRadius: 'var(--radius)',
  boxShadow: 'var(--shadow-sm)', padding: '1rem 1.1rem', marginBottom: '0.9rem', ...style,
});
const table = { width: '100%', borderCollapse: 'collapse', fontSize: '12.5px' };
const th = { textAlign: 'left', padding: '6px 8px', borderBottom: '2px solid var(--line-strong)', whiteSpace: 'nowrap' };
const td = { padding: '6px 8px', borderBottom: '1px solid var(--line)', verticalAlign: 'top' };

const H2 = ({ children, sub, n }) => (
  <div style={{ margin: '0 0 0.7rem' }}>
    <div style={{ fontSize: '17px', fontWeight: 800, color: 'var(--text)' }}>
      {n && <span style={{ color: 'var(--primary)', marginRight: 6 }}>{n}</span>}{children}
    </div>
    {sub && <div style={{ fontSize: '12.5px', color: 'var(--text-muted)', marginTop: 3, lineHeight: 1.55 }}>{sub}</div>}
  </div>
);
const Refs = ({ ids }) => (
  <span style={{ fontSize: '11px', color: 'var(--text-muted)' }}>
    {' '}원문{' '}{ids.map((id) => <a key={id} href={TG(id)} target="_blank" rel="noreferrer" style={{ color: 'var(--primary)', marginRight: 4 }}>#{id}</a>)}
  </span>
);
const Tag = ({ kind }) => {
  const m = { ch: ['채널 의견', '#0f766e', '#ccfbf1'], me: ['정리자 해석', '#7c3aed', '#ede9fe'], data: ['데이터', '#1a73e8', '#e8f0fe'], ai: ['Gemini 보고서', '#b45309', '#fef3c7'] }[kind];
  return <span style={{ fontSize: '10.5px', fontWeight: 700, color: m[1], background: m[2], borderRadius: 4, padding: '1px 6px', marginRight: 6, whiteSpace: 'nowrap' }}>{m[0]}</span>;
};
const VERDICT = {
  buy: ['분할 매수 관심', '#b91c1c', '#fee2e2'], hold: ['보유 · 추격 금지', '#9a3412', '#ffedd5'], core: ['기초 보유', '#166534', '#dcfce7'],
  pick: ['골라서', '#1e40af', '#dbeafe'], long: ['장기 분할', '#5b21b6', '#ede9fe'], wait: ['관망', '#475569', '#e2e8f0'], avoid: ['피하기', '#334155', '#cbd5e1'],
};
const Verdict = ({ v }) => { const m = VERDICT[v]; return <span style={{ fontSize: '11.5px', fontWeight: 800, color: m[1], background: m[2], borderRadius: 6, padding: '2px 8px', whiteSpace: 'nowrap' }}>{m[0]}</span>; };

// 종목 표시 이름(분석 창 열기 전 칩 라벨)
const NAMES = {
  VLO: '발레로', MPC: '마라톤페트롤리엄', PSX: '필립스66', PBF: 'PBF에너지', DINO: 'HF싱클레어', FRO: '프론트라인', ECO: '오케아니스', DHT: 'DHT',
  INSW: '인터내셔널시웨이즈', TNK: '티케이탱커스', STNG: '스콜피오탱커스', RIG: '트랜스오션', NE: '노블', VAL: '발라리스', TDW: '타이드워터',
  SLB: 'SLB', HAL: '핼리버튼', BKR: '베이커휴즈', XOM: '엑슨모빌', CVX: '셰브론', SHEL: '셸', TTE: '토탈에너지', BP: 'BP', COP: '코노코필립스',
  OXY: '옥시덴탈', CNQ: '캐나다내추럴', SU: '선코어', LNG: '셰니어', VG: '벤처글로벌', EQT: 'EQT', AR: '안테로', RRC: '레인지리소스', KMI: '킨더모건',
  WMB: '윌리엄스', ET: '에너지트랜스퍼', BTU: '피바디', AMR: '알파메탈러지컬', HCC: '워리어멧콜', ARLP: '얼라이언스', CCJ: '카메코', LEU: '센트러스',
  UEC: '우라늄에너지', NXE: '넥스젠', CEG: '컨스텔레이션', TLN: '탈렌', SMR: '뉴스케일', OKLO: '오클로', VST: '비스트라', NRG: 'NRG', GEV: 'GE버노바',
  BE: '블룸에너지', XLE: 'XLE', XOP: 'XOP', OIH: 'OIH', URA: 'URA',
  '010950': 'S-Oil', '096770': 'SK이노베이션', '078930': 'GS', '267250': 'HD현대', '036460': '한국가스공사', '018670': 'SK가스', '017940': 'E1',
  '004690': '삼천리', '009540': 'HD한국조선해양', '042660': '한화오션', '010140': '삼성중공업', '033500': '동성화인텍', '017960': '한국카본',
  '306200': '세아제강', '005010': '휴스틸', '014620': '성광벤드', '023160': '태광', '028050': '삼성E&A', '034020': '두산에너빌리티', '052690': '한전기술',
  '051600': '한전KPS', '105840': '우진', '083650': '비에이치아이', '267260': 'HD현대일렉트릭', '298040': '효성중공업', '010120': 'LS ELECTRIC',
  '001440': '대한전선', '015760': '한국전력', '047050': '포스코인터내셔널',
};

// ── 정리 내용 (2026-10-17) ───────────────────────────────────────────────
const SUMMARY = [
  '뉴스에 나오는 "유가"가 내려도 실제로 쓰는 경유·휘발유·항공유는 계속 비싸다. 원유가 없어서가 아니라, 원유를 제품으로 바꾸는 공장과 실어 나르는 배가 모자라서다.',
  '그래서 돈은 "원유를 캐는 회사"보다 "아직 멀쩡한 공장(미국 정유)"과 "배(유조선)"로 갔다. 이미 주가가 많이 올랐다.',
  '채널이 지금 가장 좋게 보는 다음 차례는 석탄과 해양시추다. 둘 다 아직 주가가 안 올랐다. 우라늄은 오래 보고 사 모으는 자리로 본다.',
  '한국은 비싼 배삯을 내고 기름·가스를 사 오는 나라라 손해 보는 쪽이다. 한전·가스공사는 요금이 묶여 피하고, 국내 정유·조선은 전쟁이 끝날 때 반등을 노리는 자리다.',
  '전쟁이 언제 끝나느냐가 전부를 바꾼다. 그래서 한 번에 사지 말고 나눠 사고, 아래 "볼 지표"가 바뀌면 비중을 옮긴다.',
];

const BASICS = [
  { t: '① 캐는 회사 (생산)', d: '땅·바다에서 원유·가스·석탄·우라늄을 캐서 판다. 원자재 값이 오르면 그대로 이익이 는다.', ex: ['XOM', 'COP', 'BTU', 'CCJ'], now: '보통 — 원유 값 자체는 "실물만큼" 안 올랐다' },
  { t: '② 바꾸는 회사 (정유)', d: '원유(밀가루)를 경유·휘발유·항공유(빵)로 바꾼다. 빵값 − 밀가루값 = 정제마진이 이익이다.', ex: ['VLO', 'MPC', '010950'], now: '최고 — 중동·러시아 공장이 부서져 빵값만 폭등' },
  { t: '③ 나르는 회사 (운송)', d: '유조선, LNG 운반선, 파이프라인, 그리고 그 배를 짓는 조선소.', ex: ['FRO', 'ECO', 'KMI', '009540'], now: '유조선 최고 — 먼 길로 돌아 배가 모자람' },
  { t: '④ 전기로 바꾸는 회사 (발전·전력)', d: '가스·석탄·원자력으로 전기를 만들거나, 그 장비(터빈·변압기)를 만든다.', ex: ['GEV', 'CEG', '034020', '267260'], now: '장기 강세 — 데이터센터 전기 부족' },
];

const GLOSSARY = [
  ['WTI · 브렌트 (원유 선물)', '뉴스에 나오는 유가. 미래에 원유를 사고팔기로 한 "약속" 가격이라 분위기(휴전 소식 등)에 크게 흔들린다.'],
  ['데이티드 브렌트 (실물 원유)', '지금 당장 배에 실어 넘기는 진짜 원유 가격. 10/13 약 150달러로 선물(WTI 99달러)보다 훨씬 비쌌다 = 실제로는 기름이 모자란다는 뜻.'],
  ['정제마진 · 크랙 스프레드', '제품(경유·휘발유) 가격 − 원유 가격. 정유회사의 이익률. "디젤 크랙"은 경유 − 원유.'],
  ['경유(디젤) · 중간유분', '트럭·배·농기계·난방·발전기에 쓰는 기름. 지금 가장 부족한 제품이라 물가를 가장 많이 밀어 올린다.'],
  ['호르무즈 해협', '페르시아만 입구의 좁은 바닷길. 전쟁 전 세계 원유의 약 20%가 지나갔다. 2월 말 이란 공습 후 사실상 막혔다.'],
  ['VLCC · 수에즈막스 · 아프라막스', '원유를 나르는 배 크기. VLCC(약 200만 배럴) > 수에즈막스(100만) > 아프라막스(70만). 큰 배부터 모자라 작은 배까지 번진다.'],
  ['톤마일', '실어 나르는 양 × 거리. 같은 양을 더 먼 곳에서 실어 오면 배가 더 오래 묶여 배가 모자란다.'],
  ['용선료 (TCE)', '배를 하루 빌리는 값. 유조선 회사의 매출. 중동→중국 VLCC가 하루 100만 달러를 넘었다(평소 4~5만 달러).'],
  ['LNG · 불가항력', 'LNG = 영하 162도로 얼린 천연가스(배로 수출). 불가항력 = "공급 약속을 못 지켜도 책임 못 진다"는 선언. 카타르가 했다.'],
  ['헨리허브 · TTF · JKM', '천연가스 가격. 헨리허브=미국(약 3달러, 쌈), TTF=유럽, JKM=아시아(비쌈). 이 차이로 LNG 수출 회사가 돈을 번다.'],
  ['SMP (계통한계가격)', '한전이 발전소에서 전기를 사 오는 도매가격. LNG가 비싸면 오른다. 1월 103원 → 8월 148원.'],
  ['FID (최종투자결정)', '"이 공장(유전·LNG 설비) 짓겠다"고 돈을 확정하는 단계. FID가 늘면 장비·배·플랜트 주문이 뒤따른다.'],
  ['SPR (전략비축유)', '나라가 비상용으로 쌓아 둔 원유. 3~4월에 많이 풀어 써서 "버틸 여유가 줄었다"는 게 채널의 경고.'],
  ['해양시추선 (드릴십·반잠수식·잭업)', '바다 밑 유전에 구멍을 뚫는 배. 혹한 해역(북해)용은 비싸고 희소하다.'],
  ['HALEU', '차세대 원전 연료(고순도 저농축 우라늄). 지금까지 러시아 의존이 컸다.'],
  ['BTM (자체 발전)', '전력망을 거치지 않고 데이터센터 옆에서 직접 전기를 만드는 것(주로 가스터빈·연료전지).'],
  ['횡재세 (초과이익세)', '갑자기 큰돈을 번 에너지 기업에 정부가 추가로 매기는 세금. 유럽·영국이 했고, 한국도 논의될 수 있는 위험.'],
  ['TACO', '"Trump Always Chickens Out" — 트럼프의 강경 발언이 결국 물러선다는 시장 은어. 채널은 이번엔 그 카드도 다 썼다고 본다.'],
];

const THESES = [
  { title: '"유가"가 내려도 기름값은 안 내려간다', quote: 'WTI 내려간다고 에너지 인플레이션 안잡힘', refs: [7098, 4862, 9983],
    plain: '뉴스의 유가(원유 선물)가 떨어져도 주유소 경유값, 항공유, 난방유는 내려가지 않는다는 말이다.',
    why: '원유 자체는 나오고 있는데, 그걸 제품으로 바꾸는 중동·러시아 정유공장이 공격받아 멈췄다. 밀가루는 있는데 빵집이 불탄 상황이라 빵값(제품)만 오른다. 그래서 "휴전 뉴스에 유가가 빠졌다 = 위기 끝"이라고 착각하지 말라는 경고다.',
    invest: '원유를 캐는 회사보다 "아직 멀쩡한 빵집"이 돈을 번다 → 미국 정유. 물가가 안 잡히면 금리도 안 내려가 성장주에는 부담.',
    stocks: ['VLO', 'MPC', 'PBF', 'DINO'] },
  { title: '같은 정유회사라도 미국은 대호황, 한국은 아프다', quote: '원유 바로 받아오는 미국산 정유업체들은 대호황', refs: [10571, 8924, 8833],
    plain: '미국 정유사는 원유를 집 앞(텍사스)에서 사 오고, 한국 정유사는 중동에서 비싼 배삯과 전쟁보험료를 내고 사 온다.',
    why: '제품은 둘 다 같은 국제 가격에 판다. 원료 원가가 다르니 이익이 다르다. 전 세계 원유 운송비가 배럴당 4달러(1년 전) → 30달러가 됐다.',
    invest: '정유는 미국이 우선. 한국 정유(S-Oil 등)는 전쟁이 끝나 배삯이 내려갈 때 오히려 마진이 회복되는 반등 후보다. 다만 S-Oil은 아람코 장기계약 덕분에 주가가 이미 강했다.',
    stocks: ['VLO', 'MPC', '010950', '096770'] },
  { title: '배가 모자라다 — 톤마일', quote: '호르무즈 막히면 미국·브라질·서아프리카에서 기름을 사와야', refs: [931, 8960, 10033, 9124],
    plain: '같은 양의 기름을 2~3배 먼 곳에서 실어 와야 해서 배 한 척이 오래 묶이고, 그래서 배가 모자라 배 빌리는 값이 폭등한다.',
    why: '중동→아시아는 5~6천 해리인데 미국→아시아는 1만~1.5만 해리. 큰 배(VLCC)부터 모자라 작은 배까지 번진다.',
    invest: '유조선 회사. 다만 전쟁이 끝나면 가장 먼저, 가장 크게 떨어지는 업종이다. 이미 많이 올랐으니 새로 사기보다 보유·일부 차익.',
    stocks: ['FRO', 'ECO', 'DHT', 'INSW', 'STNG'] },
  { title: '화면 가격은 분위기, 실물은 진짜로 없다', quote: '석유는 페이퍼 자산이 아니다', refs: [1645, 2096, 10391, 10636],
    plain: '선물 가격은 협상 소식에 출렁이지만 실제 기름은 시설이 부서져서 없다. 실제 거래 가격은 화면보다 훨씬 비싸다(150달러 vs 99달러).',
    why: '"트럼프가 좋은 말 했으니 끝났다"는 낙관론에 휩쓸려 에너지 주식을 헐값에 팔지 말라는 의도다. 부서진 시설은 말로 복구되지 않는다.',
    invest: '헤드라인이 아니라 지표(해협 통과 선박 수 등)로 판단한다. 흔들려도 가져갈 "기초 보유"는 배당이 있는 메이저.',
    stocks: ['XOM', 'CVX', 'COP'] },
  { title: '경유값이 원유값의 두 배', quote: '빵값에서 밀값 뺀 금액이 밀값하고 같아진 것', refs: [6560, 9996, 10501, 9817],
    plain: '디젤 정제마진이 원유 가격만큼 커졌다 = 경유 가격이 원유의 약 2배.',
    why: '러시아(디젤 수출 세계 2위)는 우크라이나 드론에 정유소를 맞아 디젤 수출을 막았고, 중동도 줄었다. 합쳐 하루 160만 배럴(과거 해상 디젤의 절반)이 사라졌다. IEA는 2027년까지 갈 수 있다고 본다.',
    invest: '경유를 많이 만드는 정유사(S-Oil은 경유가 매출의 약 29%), 경유를 나르는 제품선. 반대로 트럭·항공·농업·물가에는 부담.',
    stocks: ['VLO', '010950', 'STNG'] },
  { title: '가스가 비싸면 석탄이 웃는다', quote: '석탄 , 시추 -> 베스트', refs: [120, 10536, 9904, 9936, 10073],
    plain: '발전소는 가스가 비싸면 석탄을 땐다. 지금 가장 좋게 보는 업종 중 하나가 석탄이라는 말이다.',
    why: '카타르 LNG 공장이 망가져 복구에 3년. 가스가 오래 비싸면 석탄 수요도 오래간다. 인도는 2035년까지 발전의 절반이 석탄, 미국은 석탄 발전 현대화를 지원, 중국 석탄 가격은 3년 최고. 남들이 "친환경"이라 외면해서 아직 싸다는 계산이다.',
    invest: '석탄 생산 기업. 단, 미국 석탄주는 전쟁 후 오히려 내렸다 — 석탄 가격 오름세를 확인하며 나눠 산다.',
    stocks: ['BTU', 'HCC', 'AMR', 'ARLP'] },
  { title: '바다에 구멍 뚫는 배가 모자라다 — 해양시추', quote: '석탄 , 시추 -> 베스트', refs: [406, 409, 9121, 9354, 10539],
    plain: '고유가가 길어지면 석유회사들은 새 유전을 찾는다. 그러려면 바다에 구멍을 뚫는 시추선이 필요한데, 지난 10년 저유가로 새로 짓지 않아 부족하다.',
    why: '혹한 해역용 시추선은 척수가 매우 적고, 2027년 가동률이 100%에 가까울 전망. 하루 50만 달러대 장기계약이 나오고 있다. "아직 주가가 안 오른 다음 차례"라는 것이 채널의 의도.',
    invest: '해양시추 회사·시추 ETF(OIH). 부채가 많고 실적까지 시간이 걸려, 기다릴 수 있는 돈으로 나눠 산다.',
    stocks: ['RIG', 'NE', 'VAL', 'TDW', 'OIH'] },
  { title: 'LNG: 유럽·아시아는 모자라고 미국은 남는다', quote: '카타르 라스라판 LNG 설비 복구에 3년', refs: [9217, 4625, 10663, 10581, 10586],
    plain: '세계 LNG의 약 20%를 만들던 카타르 공장이 고장 나 유럽·아시아 가스값이 폭등했다. 반대로 미국은 가스가 남아돌아(퍼미안에선 돈을 내고 버릴 정도) 싸다.',
    why: '이 가격 차이(미국 3달러 vs 아시아 14달러)를 메우는 회사가 돈을 번다. 카타르가 빠진 아시아 물량의 63%를 북미가 대신 채웠다.',
    invest: '미국 가스를 얼려 수출하는 회사(셰니어, 벤처글로벌 — 채널이 10/15 비중 있게 다룸), 가스를 나르는 파이프라인. 미국 가스 생산회사는 수혜가 작다. 국내에선 가스를 "사는" 가스공사·한전은 손해, "파는" 포스코인터내셔널은 유리.',
    stocks: ['LNG', 'VG', 'KMI', 'WMB', '047050'] },
  { title: 'AI 데이터센터는 전기가 모자라 가스로 직접 만든다', quote: '재생에너지만으로는 24시간 돌아가는 AI 서버를 감당할 수 없다', refs: [491, 4351, 5387, 10581],
    plain: '데이터센터가 전력망에 연결되려면 3년, 변압기는 1~2년을 기다려야 한다. 그래서 옆에 가스터빈·연료전지를 놓고 전기를 직접 만든다.',
    why: '전력 부족은 수요 문제가 아니라 "장비와 연결이 늦는" 병목. 가스터빈은 몇 년치 주문이 밀려 있다. 다만 고금리로 데이터센터 계획의 절반이 지연될 수 있다는 경고도 같이 올렸다.',
    invest: '가스터빈(GE버노바, 두산에너빌리티), 연료전지(블룸에너지), 변압기(HD현대일렉트릭·효성중공업), 가스복합 보일러(비에이치아이).',
    stocks: ['GEV', 'BE', '034020', '267260', '298040', '083650'] },
  { title: '우라늄은 사 모을 때, 꿈(SMR)보다 실물', quote: '우라늄에 대한 투자 비중을 높여될 시기', refs: [4963, 4964, 4965, 7530, 10240],
    plain: '원전 연료를 러시아에서 많이 샀던 미국이 자국 공급망을 새로 만들고 있어 우라늄을 늘릴 때라고 본다. 단, 소형원전(SMR) 같은 미래 기술보다 지금 돌아가는 대형 원전과 실제 우라늄이 낫다는 입장.',
    why: '안정적인 전기는 결국 대형 원전이 맡는다는 판단. 다만 미국 금리(10년물 5.3%)가 높으면 원전 건설이 늦어진다고 스스로도 경계한다. 그래서 주가는 전쟁 후 크게 빠졌다.',
    invest: '오래 보고 나눠 사는 자리. 우라늄 생산(카메코·넥스젠), 농축(센트러스), 대형 원전 운영(컨스텔레이션), 국내 두산에너빌리티·한전기술.',
    stocks: ['CCJ', 'LEU', 'NXE', 'CEG', '034020', '052690'] },
  { title: '한전·가스공사는 지금 손해 보는 쪽', quote: '슬슬 한전 적자로 돌아서는 SMP', refs: [7310, 8857, 9016, 4927],
    plain: '한전은 발전소에서 전기를 사서(SMP) 가정에 판다. 사 오는 값은 올랐는데 파는 값(전기요금)은 정부가 묶어 둔다 → 적자.',
    why: '가스공사도 같다. LNG는 비싸게 사 오는데 요금은 마음대로 못 올린다. 게다가 투자해 둔 호주 LNG에 "국내에 먼저 공급하라"는 규제가 걸릴 수 있다.',
    invest: '전기·가스 요금 인상이 확정되기 전에는 피한다. 인상 발표는 반대로 매수 신호가 될 수 있다.',
    stocks: ['015760', '036460'] },
  { title: '에너지 위기를 말한다고 다 팔라는 게 아니다', quote: '에너지와 숏은 동의어가 아니다', refs: [8749, 10662, 10506],
    plain: '에너지 주식도 결국 사람들이 기름을 계속 써야 돈을 번다. 너무 오래 비싸면 사람들이 덜 쓰고, 그러면 에너지 주식도 같이 떨어진다.',
    why: '"에너지 걱정 = 시장 하락에 베팅"으로 오해하는 사람들에게 하는 말이다. 이 사람은 에너지 섹터가 올해도 내년도 지수를 이긴다고 보면서 주식을 들고 있다.',
    invest: '에너지는 전체 자산의 일부(예: 10~25%)로 담고, 휘발유·경유 소비가 꺾이는 신호가 보이면 비중을 줄인다.',
    stocks: ['XLE', 'XOM', 'KMI'] },
];

const SECTORS = [
  { name: '미국 정유', g: ['us', 'refining'], v: 'hold', why: '"대호황 그 자체". 미국 원유를 싸게 받아 비싼 경유로 판다.', risk: '디젤 수출 금지 정책, 휴전 시 급락', stocks: ['VLO', 'MPC', 'PSX', 'DINO', 'PBF'] },
  { name: '유조선', g: ['us', 'tanker'], v: 'hold', why: '먼 길로 돌아 배가 모자람. 하루 용선료 폭등.', risk: '해협 정상화·송유관 복구 시 가장 먼저 하락', stocks: ['FRO', 'ECO', 'DHT', 'INSW', 'TNK', 'STNG'] },
  { name: '해양시추', g: ['us', 'drilling'], v: 'buy', why: '채널 10/15 "베스트". 시추선 부족, 아직 주가 미반영.', risk: '부채, 고금리, 실적까지 시간', stocks: ['RIG', 'NE', 'VAL', 'TDW', 'OIH', 'BKR'] },
  { name: '석탄', g: ['us', 'coal'], v: 'buy', why: '채널 10/15 "베스트". 비싼 가스를 대신함, 아직 주가 미반영.', risk: '정책·규제, 중국 수요', stocks: ['BTU', 'HCC', 'AMR', 'ARLP'] },
  { name: '메이저·생산', g: ['us', 'major'], v: 'core', why: '고유가 직접 수혜 + 배당. 흔들려도 가져갈 바구니의 바닥.', risk: '횡재세', stocks: ['XOM', 'CVX', 'COP', 'SU', 'CNQ', 'SHEL', 'XLE'] },
  { name: 'LNG 수출·파이프라인', g: ['us', 'gas'], v: 'pick', why: '미국 싼 가스 → 유럽·아시아 비싼 가스. 생산자보다 수출·운송.', risk: '미국 가스값 약세, 대규모 투자(VG)', stocks: ['LNG', 'VG', 'KMI', 'WMB', 'ET'] },
  { name: '우라늄·원전(미국)', g: ['us', 'nuclear'], v: 'long', why: '6월부터 비중 확대 주장, 대형 원전 선호.', risk: '고금리로 지연, SMR은 특히 위험', stocks: ['CCJ', 'LEU', 'NXE', 'CEG', 'URA'] },
  { name: '전력·가스발전 장비', g: ['us', 'power'], v: 'pick', why: '데이터센터 전기 부족, 가스터빈 주문 적체.', risk: '데이터센터 계획 지연', stocks: ['GEV', 'BE', 'VST'] },
  { name: '국내 정유', g: ['kr', 'refining'], v: 'wait', why: '마진은 좋지만 배삯·보험 부담("아프다"). 휴전 시 반등 후보.', risk: '도착 원가, 가격 통제', stocks: ['010950', '096770', '078930'] },
  { name: '국내 가스·전력 공기업', g: ['kr', 'utility'], v: 'avoid', why: '요금이 묶여 비싼 원료비를 떠안음.', risk: '요금 인상 발표 시 반전', stocks: ['015760', '036460'] },
  { name: '국내 조선·LNG선 기자재', g: ['kr', 'ship'], v: 'long', why: '유조선 부족·LNG 설비 투자 → 장기 수주. 국내 증시와 함께 크게 빠짐.', risk: '국내 증시 하락, 수주 시점', stocks: ['009540', '042660', '010140', '033500', '017960'] },
  { name: '국내 원전·전력기기', g: ['kr', 'nuclear'], v: 'long', why: '대형 원전·가스터빈·변압기 장기 수요.', risk: '고금리, 국내 증시 하락', stocks: ['034020', '052690', '267260', '298040', '083650'] },
  { name: '국내 가스를 "파는" 쪽', g: [null, null], v: 'pick', why: '가스전·LNG 트레이딩 — 국내에서 드문 수혜 구조.', risk: '미얀마 정치', stocks: ['047050', '018670'] },
];

const SCENARIOS = [
  { name: '① 전쟁이 겨울 지나 봄까지 간다', note: '채널의 기본 시나리오. "봄 운전철까지 가면 재앙"', win: ['VLO', 'FRO', 'BTU', 'RIG', 'LNG', 'XOM'], lose: '한국 정유·한전·가스공사, 항공, 화학, 소비',
    sign: '해협 통과 선박 수 정체, 사우디 송유관 복구 지연, 미국 경유 갤런당 6달러 돌파' },
  { name: '② 휴전·해협 정상화', note: '협상 소식은 여러 번 나왔지만 실제 정상화는 아직', win: ['010950', '009540', '042660'], lose: '유조선(가장 먼저 하락), 미국 정유, 석탄',
    sign: '통과 선박이 평소(하루 138척)에 가까워짐, 전쟁보험료·유조선 운임 급락, 경유 마진 하락' },
  { name: '③ 너무 비싸서 소비가 꺾인다(침체)', note: '고가가 오래가면 결국 오는 단계 — 채널도 경고', win: ['XOM', 'KMI', 'WMB'], lose: '경기 민감 에너지, 유조선, 정유, 성장주',
    sign: '휘발유·경유 판매량 감소, 항공편 감축, 신용 위험 뉴스' },
];

const HOW_TO = [
  ['얼마나 담나', '에너지는 전체 자산의 일부로. 예) 보수 10% · 보통 15% · 적극 25%. 그 안에서 기초 보유(메이저·파이프라인) 40% + 지금 버는 쪽(미국 정유·유조선) 30% + 다음 차례(시추·석탄·우라늄) 30%. 한 시나리오가 틀려도 버티게 나눈다.'],
  ['어떻게 사나', '3~4번에 나눠 산다. 급등한 날은 사지 않고, "휴전 기대"로 급락한 날에 산다. 이미 크게 오른 미국 정유(+130%)·유조선(+48%)은 쫓아가지 않는다.'],
  ['어디서 사나', '미국 종목은 증권사 해외주식 계좌에서 티커로 산다(환율 영향도 같이 받음). 개별 종목이 어렵다면 ETF: XLE(대형 에너지), XOP(생산), OIH(시추·서비스), URA(우라늄).'],
  ['언제 파나', '시나리오가 바뀌면 판다. 해협 통과 선박이 평소 수준에 가까워지거나, 사우디 송유관이 복구되거나, 경유 마진이 꺾이면 유조선·정유를 절반 줄인다. 그때는 국내 정유·조선이 반대로 살 후보가 된다.'],
  ['조심할 것', '이 채널 운영자도 매 글에 "개인 포트폴리오 공유, 저를 따라하지 마세요"라고 쓴다. 한 사람의 시각이고 에너지 강세 쪽으로 기울어 있다. 아래 Gemini 보고서의 반론·검증도 함께 본다.'],
];

const WATCH = [
  ['호르무즈 해협 통과 선박 수', '평소 하루 138척 → 3월 말 5척', '늘어나 평소에 가까워지면 = 전쟁 위기 완화 → 유조선·정유 비중 축소'],
  ['경유(디젤) 마진', '10/3 배럴당 약 78.6달러', '꺾이면 = 정유주 이익 정점'],
  ['미국 경유 소매가', '9/2 갤런당 5.69달러, 캘리포니아 8달러+', '6달러를 넘으면 = 미국 정부가 수출을 막을 위험(정유주에 악재)'],
  ['유조선 하루 용선료', '중동→중국 VLCC 하루 124만 달러(9/18)', '급락하면 = 유조선 매도 신호'],
  ['실물 원유 vs 선물 가격 차이', '실물 150달러 vs WTI 99달러', '차이가 크면 = 진짜로 기름이 모자람(뉴스 유가에 속지 말 것)'],
  ['유럽 가스값 · 저장률', '74달러, 2009년 이후 최저 보충', '겨울 가스 부족 = 석탄 수요 증가'],
  ['사우디 송유관·카타르 LNG 복구 뉴스', '송유관 8곳 손상, LNG 설비 3년', '복구 소식 = 유조선 매도, 국내 정유 매수 후보'],
  ['미국 10년물 금리', '약 5.3%', '높게 유지되면 = 원전·데이터센터·시추처럼 오래 걸리는 사업에 부담'],
  ['한국 SMP(전력 도매가)', '1월 103원 → 8월 148원', '전기요금 인상 발표 = 한전 반등 신호'],
];

// ── 작은 부품 ───────────────────────────────────────────────────────────
function Chip({ code, onOpen }) {
  const kr = /^\d{6}$/.test(code);
  return (
    <button onClick={() => onOpen(code)} title="누르면 분석 창이 열립니다"
      style={{ fontSize: '12px', padding: '3px 9px', margin: '2px 4px 2px 0', borderRadius: 999, cursor: 'pointer',
        border: '1px solid var(--primary)', background: 'var(--primary-soft)', color: 'var(--primary)', fontWeight: 600, whiteSpace: 'nowrap' }}>
      {NAMES[code] || code}{!kr && NAMES[code] && NAMES[code] !== code ? ` ${code}` : ''}{kr ? ' 🇰🇷' : ''}
    </button>
  );
}

function GroupTable({ groups, market, onOpen }) {
  const [open, setOpen] = useState(null);
  if (!groups?.length) return null;
  return (
    <table style={table}>
      <thead><tr>
        <th style={th}>{market === 'kr' ? '국내 묶음' : '미국 묶음'}</th>
        <th style={{ ...th, textAlign: 'right' }}>전쟁 후 평균</th><th style={{ ...th, textAlign: 'right' }}>최근 1개월</th>
        <th style={th}>종목 (전쟁 후) — 이름을 누르면 분석 창</th>
      </tr></thead>
      <tbody>
        {groups.map((g) => {
          const isOpen = open === g.key;
          return (
            <React.Fragment key={g.key}>
              <tr>
                <td style={{ ...td, fontWeight: 700, cursor: 'pointer', whiteSpace: 'nowrap' }} onClick={() => setOpen(isOpen ? null : g.key)}>{isOpen ? '▾' : '▸'} {g.label}</td>
                <td style={{ ...td, textAlign: 'right', fontWeight: 800, color: pctColor(g.avg_war) }}>{fmtPct(g.avg_war)}</td>
                <td style={{ ...td, textAlign: 'right', color: pctColor(g.avg_1m) }}>{fmtPct(g.avg_1m)}</td>
                <td style={td}>
                  {g.stocks.map((s) => {
                    const c = s.code || s.ticker;
                    return (
                      <span key={c} onClick={() => onOpen(c)} style={{ marginRight: 10, whiteSpace: 'nowrap', cursor: 'pointer', textDecoration: 'underline dotted' }}>
                        {NAMES[c] || s.name} <span style={{ color: pctColor(s.war) }}>{fmtPct(s.war)}</span>
                      </span>
                    );
                  })}
                </td>
              </tr>
              {isOpen && (
                <tr><td colSpan={4} style={{ ...td, background: 'var(--page)' }}>
                  <table style={{ ...table, fontSize: '12px' }}>
                    <thead><tr><th style={th}>종목</th><th style={{ ...th, textAlign: 'right' }}>종가</th><th style={{ ...th, textAlign: 'right' }}>1개월</th><th style={{ ...th, textAlign: 'right' }}>3개월</th><th style={{ ...th, textAlign: 'right' }}>연초 이후</th><th style={{ ...th, textAlign: 'right' }}>전쟁 후</th><th style={th}>기준일</th></tr></thead>
                    <tbody>{g.stocks.map((s) => {
                      const c = s.code || s.ticker;
                      return (
                        <tr key={c}><td style={{ ...td, cursor: 'pointer', color: 'var(--primary)' }} onClick={() => onOpen(c)}>{NAMES[c] || s.name} ({c})</td>
                          <td style={{ ...td, textAlign: 'right' }}>{fmtNum(s.last)}</td>
                          {['r1m', 'r3m', 'ytd', 'war'].map((f) => <td key={f} style={{ ...td, textAlign: 'right', color: pctColor(s[f]) }}>{fmtPct(s[f])}</td>)}
                          <td style={{ ...td, color: 'var(--text-muted)' }}>{s.date}</td></tr>
                      );
                    })}</tbody>
                  </table>
                </td></tr>
              )}
            </React.Fragment>
          );
        })}
      </tbody>
    </table>
  );
}

function ResearchPanel() {
  const [r, setR] = useState(null);
  const [full, setFull] = useState(false);
  useEffect(() => { fetch(API('/api/energy-outlook/research')).then((x) => (x.ok ? x.json() : null)).then(setR).catch(() => setR(null)); }, []);
  const latest = r?.latest;
  const lastRun = r?.runs?.[0];
  return (
    <div style={card({ borderColor: '#f59e0b' })}>
      <H2 n="7" sub={`보름마다(${r?.schedule || '매월 1일·16일 05:30'}) 최근 15일 트릴리온 글 + 이 사이트 숫자 + 직전 보고서를 구독형 Gemini Deep Research에 넣어, 최신 뉴스로 채널 주장을 검증·확장한 보고서. 채널 의견의 반론도 여기서 확인한다.`}>
        Gemini 딥 리서치 보고서 <Tag kind="ai" />
      </H2>
      {!latest && (
        <div style={{ fontSize: '13px', color: 'var(--text-muted)', lineHeight: 1.6 }}>
          아직 완성된 보고서가 없다.
          {lastRun && <> 마지막 실행: {lastRun.started_at} — <b>{({ login_required: 'Gemini 구독 계정 로그인 필요', failed: '실패', running: '진행 중' })[lastRun.status] || lastRun.status}</b>{lastRun.error ? ` (${lastRun.error})` : ''}</>}
        </div>
      )}
      {latest && (
        <>
          <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginBottom: 6 }}>
            {latest.finished_at} 완성 · 원문 {latest.source_posts}건({latest.window_from} ~ {latest.window_to}) 반영
            {latest.chat_url && <> · <a href={latest.chat_url} target="_blank" rel="noreferrer" style={{ color: 'var(--primary)' }}>Gemini에서 원본 보기(출처 링크 포함)</a></>}
          </div>
          <div style={{ fontSize: '13px', lineHeight: 1.75, whiteSpace: 'pre-wrap', maxHeight: full ? 'none' : 520, overflow: 'hidden', borderTop: '1px solid var(--line)', paddingTop: 8 }}>{latest.report_text}</div>
          <button onClick={() => setFull(!full)} style={{ marginTop: 6, fontSize: '12.5px', border: '1px solid var(--line)', background: 'var(--surface)', borderRadius: 8, padding: '4px 12px', cursor: 'pointer' }}>{full ? '접기' : '보고서 전체 펼치기'}</button>
        </>
      )}
      {r?.runs?.length > 0 && (
        <details style={{ marginTop: 8, fontSize: '12px' }}>
          <summary style={{ cursor: 'pointer', color: 'var(--text-muted)' }}>실행 이력 {r.runs.length}건</summary>
          {r.runs.map((x) => <div key={x.id} style={{ padding: '2px 0' }}>#{x.id} {x.started_at} · {x.status}{x.error ? ` · ${x.error}` : ''}</div>)}
        </details>
      )}
    </div>
  );
}

function PostFeed({ topics, onOpen }) {
  const [topic, setTopic] = useState('all');
  const [data, setData] = useState(null);
  useEffect(() => {
    let alive = true; setData(null);
    fetch(API(`/api/energy-outlook/posts?topic=${topic}&limit=30`)).then((r) => (r.ok ? r.json() : null)).then((d) => alive && setData(d)).catch(() => alive && setData({ posts: [] }));
    return () => { alive = false; };
  }, [topic]);
  return (
    <div style={card()}>
      <H2 n="9" sub="원문 그대로(최근 120일, 매일 08:30 자동 수집). 키워드로 분류해 관련 없는 글이 섞일 수 있다.">트릴리온 최신 에너지 글</H2>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 10 }}>
        {['all', ...Object.keys(topics)].map((k) => (
          <button key={k} onClick={() => setTopic(k)} style={{ fontSize: '12px', padding: '4px 10px', borderRadius: 999, cursor: 'pointer',
            border: `1px solid ${topic === k ? 'var(--primary)' : 'var(--line)'}`, background: topic === k ? 'var(--primary-soft)' : 'var(--surface)', color: topic === k ? 'var(--primary)' : 'var(--text)' }}>
            {k === 'all' ? '전체' : topics[k]}
          </button>
        ))}
      </div>
      {!data && <div style={{ fontSize: '12.5px', color: 'var(--text-muted)' }}>불러오는 중…</div>}
      {data?.posts?.map((p) => (
        <div key={p.id} style={{ borderTop: '1px solid var(--line)', padding: '8px 0' }}>
          <div style={{ fontSize: '11.5px', color: 'var(--text-muted)', marginBottom: 3 }}>
            {p.date?.slice(0, 16)} · 조회 {fmtNum(p.views, 0)} · {p.topics.map((t) => topics[t] || t).join(', ')} · <a href={p.url} target="_blank" rel="noreferrer" style={{ color: 'var(--primary)' }}>원문 #{p.id}</a>
          </div>
          <div style={{ fontSize: '12.5px', whiteSpace: 'pre-wrap', wordBreak: 'break-word', lineHeight: 1.55 }}>{p.excerpt}</div>
          {p.stocks?.length > 0 && <div style={{ marginTop: 5 }}>{p.stocks.map((x) => <Chip key={`${p.id}-${x.code}`} code={x.code} onOpen={onOpen} />)}</div>}
        </div>
      ))}
    </div>
  );
}

function TopicBrowser({ onOpen }) {
  const [data, setData] = useState(null);
  const [selected, setSelected] = useState('all');
  useEffect(() => {
    let alive = true;
    fetch(API('/api/energy-outlook/topics?limit=160')).then((r) => r.ok ? r.json() : null).then((d) => alive && setData(d)).catch(() => alive && setData(null));
    return () => { alive = false; };
  }, []);
  const posts = data?.posts?.filter((p) => selected === 'all' || p.topics.includes(selected)) || [];
  return <div style={card()}>
    <H2 n="9" sub="에너지뿐 아니라 트릴리온 전체 글을 주제별로 분류합니다. 종목은 본문에 실제로 등장한 정식 종목명만 연결하고, 미국 바이오는 Stock Info의 sector/industry 분류를 보조 표기로 사용합니다.">트릴리온 전체 주제·관련 종목</H2>
    {!data && <div style={{ fontSize: '12.5px', color: 'var(--text-muted)' }}>불러오는 중…</div>}
    {data && <>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 10 }}>
        <button onClick={() => setSelected('all')} style={{ fontSize: 12, padding: '4px 10px', borderRadius: 999, border: '1px solid var(--primary)', background: selected === 'all' ? 'var(--primary-soft)' : 'var(--surface)', cursor: 'pointer' }}>전체 {data.post_count}</button>
        {data.categories.map((c) => <button key={c.key} onClick={() => setSelected(c.key)} style={{ fontSize: 12, padding: '4px 10px', borderRadius: 999, border: '1px solid var(--line)', background: selected === c.key ? 'var(--primary-soft)' : 'var(--surface)', cursor: 'pointer' }}>{c.label} {c.post_count}</button>)}
      </div>
      {data.categories.slice(0, 12).map((c) => <div key={c.key} style={{ display: selected === 'all' || selected === c.key ? 'block' : 'none', marginBottom: 8, fontSize: 12.5 }}><b>{c.label}</b>{c.stocks?.length > 0 && <span style={{ color: 'var(--text-muted)' }}> · 관련 종목: {c.stocks.slice(0, 8).map((x) => x.code).join(', ')}</span>}</div>)}
      <div style={{ maxHeight: 620, overflowY: 'auto' }}>{posts.map((p) => <div key={p.id} style={{ borderTop: '1px solid var(--line)', padding: '8px 0' }}><div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>{p.date?.slice(0, 16)} · {p.topics.map((x) => topicsLabel(x, data)).join(', ')} · <a href={p.url} target="_blank" rel="noreferrer" style={{ color: 'var(--primary)' }}>원문 #{p.id}</a></div><div style={{ fontSize: 12.5, lineHeight: 1.55, whiteSpace: 'pre-wrap' }}>{p.excerpt}</div>{p.stocks?.length > 0 && <div style={{ marginTop: 5 }}>{p.stocks.map((x) => <Chip key={`${p.id}-${x.code}`} code={x.code} onOpen={onOpen} />)}</div>}</div>)}</div>
    </>}
  </div>;
}

const topicsLabel = (key, data) => data?.categories?.find((x) => x.key === key)?.label || key;

// ── 본문 ───────────────────────────────────────────────────────────────
export default function EnergyOutlookView({ changeStock, changeTab }) {
  const [s, setS] = useState(null);
  const [err, setErr] = useState('');
  const [drawer, setDrawer] = useState(null);
  const [gloss, setGloss] = useState(false);
  useEffect(() => {
    fetch(API('/api/energy-outlook/summary')).then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`)))).then(setS).catch((e) => setErr(String(e.message || e)));
  }, []);
  const avg = (m, key) => s?.[m]?.find((g) => g.key === key)?.avg_war;
  const open = (c) => setDrawer(c);
  const topics = s?.trillion?.topics || { oil: '원유·정유', diesel: '경유·디젤', gas: '천연가스·LNG', coal: '석탄', nuclear: '원자력·우라늄', power: '전력·전력망' };

  return (
    <div style={{ maxWidth: 1180, margin: '0 auto', padding: '0.25rem 0 2rem' }}>
      <div style={card({ background: 'var(--primary-soft)', borderColor: 'var(--primary)' })}>
        <div style={{ fontSize: '21px', fontWeight: 800 }}>에너지 투자 가이드 — 처음 보는 사람을 위한 트릴리온 해설</div>
        <div style={{ fontSize: '13px', color: 'var(--text-muted)', marginTop: 6, lineHeight: 1.65 }}>
          텔레그램 '트릴리온' 채널의 원문 {s ? fmtNum(s.trillion.posts_total, 0) : '9,083'}건 중 에너지 글 {s ? fmtNum(s.trillion.energy_posts, 0) : '2,165'}건을 중심으로,
          <b> 이 사람이 무슨 뜻으로·왜 그 말을 하는지</b>, 그래서 <b>어떤 업종·종목</b>으로 이어지는지 풀어 썼다({AS_OF} 기준, 숫자·원문은 실시간).
          <br />에너지 외에도 바이오·반도체·방산·거시·AI 등 전체 주제를 아래에서 분류하고 관련 종목을 연결한다. 파란 종목 이름을 누르면 회사 분석 창이 열린다.
          <br /><Tag kind="ch" />채널이 실제로 한 말 · <Tag kind="me" />이 페이지가 덧붙인 해석 · <Tag kind="ai" />Gemini 보고서. 모두 <b>투자 권유가 아니다</b>.
        </div>
      </div>

      <div style={card()}>
        <H2 n="1">3분 요약 — 쉬운 말로</H2>
        <ol style={{ margin: 0, paddingLeft: '1.2rem', fontSize: '14px', lineHeight: 1.8 }}>
          {SUMMARY.map((t, i) => <li key={i} style={{ marginBottom: 4 }}>{t}</li>)}
        </ol>
        <div style={{ marginTop: 10, padding: '10px 12px', borderRadius: 10, background: 'var(--page)', fontSize: '13.5px', lineHeight: 1.7 }}>
          <b>그래서 한 줄로:</b> 에너지는 자산의 일부만, 나눠서. <b>지금 버는 쪽</b>(미국 정유·유조선)은 가지고 있되 쫓지 말고,
          <b> 다음 차례</b>(해양시추·석탄)와 <b>오래 볼 곳</b>(우라늄·원전·전력기기)을 나눠 담고, <b>한전·가스공사</b>는 요금 인상 전까지 피한다.
        </div>
      </div>

      <div style={card()}>
        <H2 n="2" sub="에너지 주식은 하나가 아니다. 지금은 ②·③이 가장 많이 벌고 있다.">기초 — 에너지로 돈 버는 4가지 방법</H2>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: 10 }}>
          {BASICS.map((b) => (
            <div key={b.t} style={{ border: '1px solid var(--line)', borderRadius: 10, padding: '10px 12px' }}>
              <div style={{ fontSize: '14px', fontWeight: 800 }}>{b.t}</div>
              <div style={{ fontSize: '12.8px', lineHeight: 1.6, margin: '4px 0' }}>{b.d}</div>
              <div style={{ fontSize: '12px', color: 'var(--text-muted)' }}>지금: <b style={{ color: 'var(--text)' }}>{b.now}</b></div>
              <div style={{ marginTop: 4 }}>{b.ex.map((c) => <Chip key={c} code={c} onOpen={open} />)}</div>
            </div>
          ))}
        </div>
        <button onClick={() => setGloss(!gloss)} style={{ marginTop: 12, fontSize: '13px', border: '1px solid var(--line)', background: 'var(--surface)', borderRadius: 8, padding: '5px 12px', cursor: 'pointer', fontWeight: 700 }}>
          {gloss ? '용어 사전 접기' : `📖 용어 사전 펼치기 (${GLOSSARY.length}개) — 채널 글이 어렵다면 먼저 읽기`}
        </button>
        {gloss && (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: 6, marginTop: 8 }}>
            {GLOSSARY.map(([k, v]) => (
              <div key={k} style={{ border: '1px solid var(--line)', borderRadius: 8, padding: '6px 10px', fontSize: '12.5px', lineHeight: 1.55 }}><b>{k}</b><br />{v}</div>
            ))}
          </div>
        )}
      </div>

      <div style={card()}>
        <H2 n="3" sub="채널 글을 그대로 읽으면 어렵다. 핵심 주장 12개를 '그가 한 말 → 쉬운 말 → 왜 그렇게 말하나 → 투자에서의 의미 → 관련 종목'으로 풀었다.">트릴리온의 주장, 이런 뜻이다</H2>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: 10 }}>
          {THESES.map((t, i) => (
            <div key={t.title} style={{ border: '1px solid var(--line)', borderRadius: 10, padding: '10px 12px' }}>
              <div style={{ fontSize: '14.5px', fontWeight: 800 }}>{i + 1}. {t.title}</div>
              <div style={{ fontSize: '12px', color: '#0f766e', margin: '4px 0', fontStyle: 'italic' }}><Tag kind="ch" />“{t.quote}”<Refs ids={t.refs} /></div>
              <div style={{ fontSize: '13px', lineHeight: 1.65 }}><b>쉬운 말로</b> — {t.plain}</div>
              <div style={{ fontSize: '13px', lineHeight: 1.65, marginTop: 3 }}><b>왜 이렇게 말하나</b> — {t.why}</div>
              <div style={{ fontSize: '13px', lineHeight: 1.65, marginTop: 3 }}><Tag kind="me" /><b>투자에서의 의미</b> — {t.invest}</div>
              <div style={{ marginTop: 6 }}>{t.stocks.map((c) => <Chip key={c} code={c} onOpen={open} />)}</div>
            </div>
          ))}
        </div>
      </div>

      <div style={card()}>
        <H2 n="4" sub="채널 관점과 실제 주가 반영 정도(전쟁 후 수익률, 실시간)를 함께 놓고 정리한 판단. 종목 이름을 눌러 회사를 확인한 뒤 결정한다.">어디에 투자할까 — 업종별 안내 <Tag kind="me" /></H2>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(330px, 1fr))', gap: 10 }}>
          {SECTORS.map((x) => {
            const v = avg(x.g[0], x.g[1]);
            return (
              <div key={x.name} style={{ border: '1px solid var(--line)', borderRadius: 10, padding: '10px 12px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                  <div style={{ fontSize: '14.5px', fontWeight: 800 }}>{x.name}</div><Verdict v={x.v} />
                </div>
                <div style={{ fontSize: '12px', color: 'var(--text-muted)', margin: '2px 0 4px' }}>전쟁 후 묶음 평균 <b style={{ color: pctColor(v) }}>{fmtPct(v)}</b></div>
                <div style={{ fontSize: '12.8px', lineHeight: 1.6 }}><b>왜</b> — {x.why}</div>
                <div style={{ fontSize: '12.8px', lineHeight: 1.6 }}><b>주의</b> — {x.risk}</div>
                <div style={{ marginTop: 5 }}>{x.stocks.map((c) => <Chip key={c} code={c} onOpen={open} />)}</div>
              </div>
            );
          })}
        </div>
        <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: 10, lineHeight: 1.6 }}>
          판정 뜻: <Verdict v="buy" /> 아직 덜 올랐고 채널이 강하게 봄 · <Verdict v="hold" /> 이미 많이 올라 새로 쫓지 않음 · <Verdict v="core" /> 흔들려도 가져갈 바닥 · <Verdict v="pick" /> 종목을 골라서 ·{' '}
          <Verdict v="long" /> 오래 보고 나눠 담기 · <Verdict v="wait" /> 상황 변화(휴전) 확인 후 · <Verdict v="avoid" /> 지금은 손해 보는 구조.
          국내 관련주는 국내 증시 급락(코스피 1개월 −18%, 코스닥 전쟁 후 −33%)과 함께 빠졌으니 업종 문제와 시장 전체 문제를 나눠 봐야 한다.
        </div>
      </div>

      <div style={card()}>
        <H2 n="5" sub={`'전쟁 후' = ${s?.war_start || '2026-02-27'}(이란 공습 직전 거래일) 대비. 국내는 확정 기업행위만 보정한 조정 가격, 미국은 수정주가.`}>지금 숫자로 보기 <Tag kind="data" /></H2>
        {err && <div style={{ color: 'var(--danger)', fontSize: '12.5px' }}>불러오기 실패: {err}</div>}
        {!s && !err && <div style={{ color: 'var(--text-muted)', fontSize: '12.5px' }}>불러오는 중…</div>}
        {s && (
          <>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: 8, marginBottom: 12 }}>
              {[...s.commodities, ...s.benchmarks].map((c) => (
                <div key={c.label} style={{ border: '1px solid var(--line)', borderRadius: 10, padding: '8px 10px' }}>
                  <div style={{ fontSize: '11.5px', color: 'var(--text-muted)' }}>{c.label}{c.unit ? ` (${c.unit})` : ''}</div>
                  <div style={{ fontSize: '18px', fontWeight: 800 }}>{fmtNum(c.last)}</div>
                  <div style={{ fontSize: '11.5px' }}>전쟁 후 <b style={{ color: pctColor(c.war) }}>{fmtPct(c.war)}</b> · 1개월 <span style={{ color: pctColor(c.r1m) }}>{fmtPct(c.r1m)}</span></div>
                  <div style={{ fontSize: '10.5px', color: 'var(--text-muted)' }}>{c.date}</div>
                </div>
              ))}
            </div>
            <div style={{ overflowX: 'auto' }}><GroupTable groups={s.us} market="us" onOpen={open} /></div>
            <div style={{ height: 10 }} />
            <div style={{ overflowX: 'auto' }}><GroupTable groups={s.kr} market="kr" onOpen={open} /></div>
          </>
        )}
      </div>

      <div style={card()}>
        <H2 n="6" sub="미래를 하나로 맞히려 하지 말고, 지표를 보며 비중을 옮긴다.">세 가지 시나리오와 볼 지표 <Tag kind="me" /></H2>
        {SCENARIOS.map((x) => (
          <div key={x.name} style={{ borderLeft: '3px solid var(--primary)', padding: '2px 0 2px 12px', marginBottom: 12 }}>
            <div style={{ fontSize: '14px', fontWeight: 800 }}>{x.name} <span style={{ fontWeight: 400, fontSize: '12px', color: 'var(--text-muted)' }}>— {x.note}</span></div>
            <div style={{ fontSize: '12.8px', marginTop: 3 }}><b style={{ color: UP }}>유리</b> {x.win.map((c) => <Chip key={c} code={c} onOpen={open} />)}</div>
            <div style={{ fontSize: '12.8px' }}><b style={{ color: DOWN }}>불리</b> {x.lose}</div>
            <div style={{ fontSize: '12.8px' }}><b>이런 신호가 보이면</b> {x.sign}</div>
          </div>
        ))}
        <div style={{ overflowX: 'auto', marginTop: 6 }}>
          <table style={table}>
            <thead><tr><th style={th}>매주 볼 지표</th><th style={th}>최근 값(채널 인용)</th><th style={th}>이게 바뀌면 무슨 뜻?</th></tr></thead>
            <tbody>{WATCH.map(([a, b, c]) => <tr key={a}><td style={{ ...td, fontWeight: 700 }}>{a}</td><td style={td}>{b}</td><td style={td}>{c}</td></tr>)}</tbody>
          </table>
        </div>
      </div>

      <ResearchPanel />

      <div style={card()}>
        <H2 n="8">어떻게 투자할까 — 실행 방법 <Tag kind="me" /></H2>
        {HOW_TO.map(([t, b]) => (
          <div key={t} style={{ marginBottom: 10 }}>
            <div style={{ fontSize: '14px', fontWeight: 800 }}>{t}</div>
            <div style={{ fontSize: '13px', lineHeight: 1.7, marginTop: 2 }}>{b}</div>
          </div>
        ))}
      </div>

      <TopicBrowser onOpen={open} />
      <PostFeed topics={topics} onOpen={open} />

      <div style={card({ fontSize: '12px', color: 'var(--text-muted)', lineHeight: 1.65 })}>
        <b style={{ color: 'var(--text)' }}>한계와 주의</b><br />
        · 한 채널의 의견이며 에너지 강세 쪽으로 기울어 있다(운영자도 포지션 보유). 반론은 Gemini 보고서와 함께 볼 것.<br />
        · 에너지 글은 키워드로 골랐다. 원문 링크로 직접 확인할 것. 종목별 '쉬운 설명'은 이 페이지가 쓴 해석이다.<br />
        · 국내 수익률은 확정 기업행위만 보정한 조정 가격, 미국은 수정주가. 호주 WHC·남아공 Thungela·캐나다 GLO는 이 사이트에 시세가 없다.<br />
        · 사업부문 표는 파서 검증(ok·ok_gross)을 통과한 연도만, 내부거래 제거 전 총액 기준 비중으로 보여준다.<br />
        · 전략센터의 백테스트·검증을 거친 신호가 아니며 자동매매와 연결되지 않는다.
      </div>

      {drawer && <CompanyDrawer code={drawer} names={NAMES} onClose={() => setDrawer(null)} changeStock={changeStock} changeTab={changeTab} />}
    </div>
  );
}

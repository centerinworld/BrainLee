"""C-108 supplement: identify the source table for six CapEx excerpts."""
from __future__ import annotations
import json,re,zipfile
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/'research_outputs/session1_capex_doc_extract_20261109.json'
OUT=ROOT/'research_outputs/sessionC_capex_table_context_20261109.json'
KEYS=[('089600',2026,1,'OFS'),('039010',2024,0,'CFS'),('065650',2023,0,'CFS'),('089600',2025,0,'OFS'),('448900',2023,0,'CFS'),('448900',2023,0,'OFS')]
def plain(path):
 with zipfile.ZipFile(path) as z:
  s=' '.join(z.read(n).decode('utf8','ignore') for n in z.namelist())
 s=re.sub('<[^>]+>',' ',s); return re.sub(r'\s+',' ',s)
def context(t, term):
 i=t.find(term); return t[max(0,i-450):i+650] if i>=0 else ''
def main():
 p=json.loads(SRC.read_text()); rows=[]
 for k in KEYS:
  x=next(x for x in p['results'] if (x['stock_code'],x['year'],x['quarter'],x['report_type'])==k); t=plain(x['raw_path'])
  term='279,872,000' if k[0]=='089600' and k[1]==2026 else ('차량운반구의 취득' if k[0]=='065650' else '유형자산의 취득')
  c=context(t,term)
  rows.append({'key':list(k),'raw_path':x['raw_path'],'classification':'① 현금흐름표 투자활동' if ('투자활동' in c and ('유형자산 취득' in c or '유형자산의 취득' in c)) else '③ 기타/확인 필요','table_title_excerpt':c,'headers_or_adjacent_rows':c,'extracted_rows':x.get('extraction',{}).get('rows',[])[:20],'unit_extracted':x.get('extraction',{}).get('unit'),'requested_fs':k[3],'fs_note':'원문 문서에서 연결/별도 표가 함께 존재할 수 있어, 표 제목·헤더의 FS 표기를 별도 보존'} )
 out={'read_only':True,'db_writes':0,'rows':rows,'counts':{'cashflow_investing':sum(r['classification']=='① 현금흐름표 투자활동' for r in rows),'other_or_review':sum(r['classification']!='① 현금흐름표 투자활동' for r in rows)},'extractor_logic':{'file':'scripts/review/session1_capex_doc_extract_20261109.py','lines':'60-73','finding':'BeautifulSoup으로 모든 tr을 훑고 CAPEX_TERMS 포함 행을 수집하지만 표 제목·현금흐름표/주석 변동표를 구분하지 않으며, 문서 앞 20,000자에서 처음 찾은 단위만 사용한다.'},'generated_at':datetime.now(timezone.utc).isoformat()}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'counts':out['counts']},ensure_ascii=False))
if __name__=='__main__': main()
